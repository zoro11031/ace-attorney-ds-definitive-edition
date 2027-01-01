// C interface to a headless melonDS core. Loaded by tools/emu/ds.py through ctypes.
#include <chrono>
#include <condition_variable>
#include <cstdarg>
#include <cstdio>
#include <cstring>
#include <memory>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

#include "Args.h"
#include "NDS.h"
#include "NDSCart.h"
#include "Platform.h"
#include "Savestate.h"

using namespace melonDS;

struct Event {
    u32 kind; // 0 = exec, 1 = read, 2 = write
    u32 pc, addr, val, size, frame;
    u32 regs[16];
};

int g_exec_hooks = 0, g_data_hooks = 0;
static std::vector<u32> g_exec;
static std::vector<std::array<u32, 3>> g_data; // lo, hi, mode mask (1 = read, 2 = write)
static std::vector<Event> g_events;
static u32 g_max_events = 100000;
static NDS* g_nds = nullptr;
static bool g_log = false;
static std::vector<u8> g_cov; // one byte per ARM instruction word
static u32 g_cov_lo = 0, g_cov_hi = 0;

static void push_event(ARM* cpu, u32 kind, u32 addr, u32 val, u32 size, u32 pc) {
    if (g_events.size() >= g_max_events) return;
    Event e{kind, pc, addr, val, size, g_nds->NumFrames, {}};
    memcpy(e.regs, cpu->R, sizeof(e.regs));
    g_events.push_back(e);
}
void harness_exec(ARM* cpu, u32 pc) {
    if (pc >= g_cov_lo && pc < g_cov_hi) g_cov[(pc - g_cov_lo) >> 2] = 1;
    for (u32 a : g_exec)
        if (a == pc) push_event(cpu, 0, pc, 0, 4, pc);
}
void harness_data(ARM* cpu, u32 addr, u32 val, int size, int write) {
    for (auto& r : g_data)
        if (addr + size > r[0] && addr < r[1] && (r[2] & (write ? 2 : 1)))
            push_event(cpu, write ? 2 : 1, addr, val, size, cpu->R[15] - ((cpu->CPSR & 0x20) ? 4 : 8));
}

extern "C" {
int ds_open(const char* rom, const u8* sav, u32 savlen) {
    FILE* f = fopen(rom, "rb");
    if (!f) return -1;
    fseek(f, 0, SEEK_END);
    u32 len = ftell(f);
    rewind(f);
    auto buf = std::make_unique<u8[]>(len);
    if (fread(buf.get(), 1, len, f) != len) { fclose(f); return -2; }
    fclose(f);
    delete g_nds;
    NDSArgs args;
    args.JIT = std::nullopt;
    g_nds = new NDS(std::move(args), nullptr);
    NDS::Current = g_nds;
    auto cart = NDSCart::ParseROM(std::move(buf), len, nullptr);
    if (!cart) return -3;
    g_nds->SetNDSCart(std::move(cart));
    if (sav && savlen) g_nds->SetNDSSave(sav, savlen);
    g_nds->Reset();
    g_nds->SetupDirectBoot("game.nds");
    g_nds->Start();
    return 0;
}
// keys: active-high KEYINPUT order (A B Select Start Right Left Up Down R L X Y).
void ds_frame(u32 keys, int tx, int ty) {
    g_nds->SetKeyMask(~keys & 0xFFF);
    if (tx >= 0) g_nds->TouchScreen(tx, ty);
    else g_nds->ReleaseScreen();
    g_nds->RunFrame();
}
void ds_screen(u32* out) { // 256x384 BGRA, top screen first
    int fb = g_nds->GPU.FrontBuffer;
    for (int s = 0; s < 2; s++)
        memcpy(out + s * 256 * 192, g_nds->GPU.Framebuffer[fb][s].get(), 256 * 192 * 4);
}
static bool tcm(u32 a, u8** p) {
    ARMv5& c = g_nds->ARM9;
    if (a < c.ITCMSize) { *p = &c.ITCM[a & (ITCMPhysicalSize - 1)]; return true; }
    if ((a & c.DTCMMask) == c.DTCMBase) { *p = &c.DTCM[a & (DTCMPhysicalSize - 1)]; return true; }
    return false;
}
void ds_read(u32 addr, u8* out, u32 len) {
    for (u32 i = 0; i < len; i++) {
        u8* p;
        if (addr >= 0x04000000 && addr < 0x05000000) { // I/O needs full-width reads
            u16 v = g_nds->ARM9Read16((addr + i) & ~1);
            out[i] = (addr + i) & 1 ? v >> 8 : v;
            continue;
        }
        out[i] = tcm(addr + i, &p) ? *p : g_nds->ARM9Read8(addr + i);
    }
}
void ds_write(u32 addr, const u8* in, u32 len) {
    for (u32 i = 0; i < len; i++) { // VRAM, palette, and OAM ignore byte writes
        u8* p;
        if (tcm(addr + i, &p)) *p = in[i];
        else if (addr >= 0x04000000 && addr < 0x08000000) {
            if (i + 1 < len) { g_nds->ARM9Write16(addr + i, in[i] | in[i + 1] << 8); i++; }
        } else g_nds->ARM9Write8(addr + i, in[i]);
    }
}
void ds_regs(u32* out) {
    memcpy(out, g_nds->ARM9.R, 64);
    out[16] = g_nds->ARM9.CPSR;
}
// Raw VRAM bank contents (0 = A ... 8 = I) and its VRAMCNT value.
int ds_vram_bank(int bank, u8* out, u32 cap) {
    static const u32 sizes[9] = {0x20000, 0x20000, 0x20000, 0x20000, 0x10000, 0x4000, 0x4000, 0x8000, 0x4000};
    memcpy(out, g_nds->GPU.VRAM[bank], sizes[bank] < cap ? sizes[bank] : cap);
    return g_nds->GPU.VRAMCNT[bank];
}
u32 ds_save_len() { return g_nds->GetNDSSaveLength(); }
void ds_save_get(u8* out) { memcpy(out, g_nds->GetNDSSave(), g_nds->GetNDSSaveLength()); }
u32 ds_state_save(u8* out, u32 cap) {
    Savestate st(Savestate::DEFAULT_SIZE);
    g_nds->DoSavestate(&st);
    st.Finish();
    if (st.Error || st.Length() > cap) return 0;
    memcpy(out, st.Buffer(), st.Length());
    return st.Length();
}
int ds_state_load(u8* in, u32 len) {
    Savestate st(in, len, false);
    if (st.Error) return -1;
    return g_nds->DoSavestate(&st) && !st.Error ? 0 : -2;
}
void ds_break(u32 pc) { g_exec.push_back(pc); g_exec_hooks = 1; }
void ds_watch(u32 lo, u32 hi, u32 mode) { g_data.push_back({lo, hi, mode}); g_data_hooks = 1; }
void ds_cov_start(u32 lo, u32 hi) {
    g_cov_lo = lo; g_cov_hi = hi; g_cov.assign((hi - lo) >> 2, 0); g_exec_hooks = 1;
}
void ds_cov_get(u8* out) { memcpy(out, g_cov.data(), g_cov.size()); }
void ds_clear_hooks() { g_cov_lo = g_cov_hi = 0; g_exec.clear(); g_data.clear(); g_events.clear(); g_exec_hooks = g_data_hooks = 0; }
u32 ds_events(Event* out, u32 cap) {
    u32 n = g_events.size() < cap ? g_events.size() : cap;
    memcpy(out, g_events.data(), n * sizeof(Event));
    g_events.erase(g_events.begin(), g_events.begin() + n);
    return n;
}
void ds_log(int on) { g_log = on; }
}

namespace melonDS::Platform {
void SignalStop(StopReason r, void*) { fprintf(stderr, "[ds] stop reason %d\n", (int)r); }
std::string GetLocalFilePath(const std::string& n) { return n; }
FileHandle* OpenFile(const std::string& path, FileMode mode) {
    if (mode & Write) return nullptr;
    return reinterpret_cast<FileHandle*>(fopen(path.c_str(), "rb"));
}
FileHandle* OpenLocalFile(const std::string&, FileMode) { return nullptr; }
bool FileExists(const std::string&) { return false; }
bool LocalFileExists(const std::string&) { return false; }
bool CheckFileWritable(const std::string&) { return false; }
bool CheckLocalFileWritable(const std::string&) { return false; }
#define F(h) reinterpret_cast<FILE*>(h)
bool CloseFile(FileHandle* f) { return fclose(F(f)) == 0; }
bool IsEndOfFile(FileHandle* f) { return feof(F(f)); }
bool FileReadLine(char* s, int c, FileHandle* f) { return fgets(s, c, F(f)); }
u64 FilePosition(FileHandle* f) { return ftell(F(f)); }
bool FileSeek(FileHandle* f, s64 o, FileSeekOrigin w) { return fseek(F(f), o, (int)w) == 0; }
void FileRewind(FileHandle* f) { rewind(F(f)); }
u64 FileRead(void* d, u64 s, u64 c, FileHandle* f) { return fread(d, s, c, F(f)); }
bool FileFlush(FileHandle* f) { return fflush(F(f)) == 0; }
u64 FileWrite(const void* d, u64 s, u64 c, FileHandle* f) { return fwrite(d, s, c, F(f)); }
u64 FileWriteFormatted(FileHandle*, const char*, ...) { return 0; }
u64 FileLength(FileHandle* f) { long p = ftell(F(f)); fseek(F(f), 0, SEEK_END); long l = ftell(F(f)); fseek(F(f), p, SEEK_SET); return l; }
void Log(LogLevel, const char* fmt, ...) {
    if (!g_log) return;
    va_list a; va_start(a, fmt); vfprintf(stderr, fmt, a); va_end(a);
}
struct Thread { std::thread t; };
Thread* Thread_Create(std::function<void()> f) { return new Thread{std::thread(f)}; }
void Thread_Free(Thread* t) { if (t->t.joinable()) t->t.detach(); delete t; }
void Thread_Wait(Thread* t) { if (t->t.joinable()) t->t.join(); }
struct Semaphore { std::mutex m; std::condition_variable c; int n = 0; };
Semaphore* Semaphore_Create() { return new Semaphore; }
void Semaphore_Free(Semaphore* s) { delete s; }
void Semaphore_Reset(Semaphore* s) { std::lock_guard<std::mutex> l(s->m); s->n = 0; }
void Semaphore_Wait(Semaphore* s) { std::unique_lock<std::mutex> l(s->m); s->c.wait(l, [&] { return s->n > 0; }); s->n--; }
bool Semaphore_TryWait(Semaphore* s, int ms) {
    std::unique_lock<std::mutex> l(s->m);
    if (!s->c.wait_for(l, std::chrono::milliseconds(ms), [&] { return s->n > 0; })) return false;
    s->n--; return true;
}
void Semaphore_Post(Semaphore* s, int c) { { std::lock_guard<std::mutex> l(s->m); s->n += c; } s->c.notify_all(); }
struct Mutex { std::mutex m; };
Mutex* Mutex_Create() { return new Mutex; }
void Mutex_Free(Mutex* m) { delete m; }
void Mutex_Lock(Mutex* m) { m->m.lock(); }
void Mutex_Unlock(Mutex* m) { m->m.unlock(); }
bool Mutex_TryLock(Mutex* m) { return m->m.try_lock(); }
void Sleep(u64) {}
u64 GetMSCount() { return 0; }
u64 GetUSCount() { return 0; }
void WriteNDSSave(const u8*, u32, u32, u32, void*) {}
void WriteGBASave(const u8*, u32, u32, u32, void*) {}
void WriteFirmware(const Firmware&, u32, u32, void*) {}
void WriteDateTime(int, int, int, int, int, int, void*) {}
void MP_Begin(void*) {}
void MP_End(void*) {}
int MP_SendPacket(u8*, int, u64, void*) { return 0; }
int MP_RecvPacket(u8*, u64*, void*) { return 0; }
int MP_SendCmd(u8*, int, u64, void*) { return 0; }
int MP_SendReply(u8*, int, u64, u16, void*) { return 0; }
int MP_SendAck(u8*, int, u64, void*) { return 0; }
int MP_RecvHostPacket(u8*, u64*, void*) { return 0; }
u16 MP_RecvReplies(u8*, u64, u16, void*) { return 0; }
int Net_SendPacket(u8*, int, void*) { return 0; }
int Net_RecvPacket(u8*, void*) { return 0; }
void Camera_Start(int, void*) {}
void Camera_Stop(int, void*) {}
void Camera_CaptureFrame(int, u32*, int, int, bool, void*) {}
void Mic_Start(void*) {}
void Mic_Stop(void*) {}
int Mic_ReadInput(s16*, int, void*) { return 0; }
AACDecoder* AAC_Init() { return nullptr; }
void AAC_DeInit(AACDecoder*) {}
bool AAC_Configure(AACDecoder*, int, int) { return false; }
bool AAC_DecodeFrame(AACDecoder*, const void*, int, void*, int) { return false; }
bool Addon_KeyDown(KeyType, void*) { return false; }
void Addon_RumbleStart(u32, void*) {}
void Addon_RumbleStop(void*) {}
float Addon_MotionQuery(MotionQueryType, void*) { return 0; }
DynamicLibrary* DynamicLibrary_Load(const char*) { return nullptr; }
void DynamicLibrary_Unload(DynamicLibrary*) {}
void* DynamicLibrary_LoadFunction(DynamicLibrary*, const char*) { return nullptr; }
}
