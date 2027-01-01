#!/usr/bin/env python3
"""Run every test class in tests/ in its own process, in parallel.

    python3 tools/run_tests.py [substring ...]   run only matching classes
"""

import os
import re
import subprocess
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _classes(suite) -> set[str]:
    names = set()
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            names |= _classes(item)
        else:
            names.add(item.id() if "_FailedTest" in item.id() else item.id().rsplit(".", 1)[0])
    return names


# A runtime class starts one emulator for each of the three games. Keep the emulators
# within the number of cores. The slowest classes start first.
JOBS = max(1, (os.cpu_count() or 3) // 3)
SLOW = ("AutoplayStops", "Pacing", "Examine", "Advance", "Save", "Options", "Backlog", "MDT")


def _run(name: str) -> tuple[str, int, str]:
    p = subprocess.run([sys.executable, "-m", "unittest", name], cwd=ROOT / "tests", capture_output=True, text=True)
    return name, p.returncode, p.stderr


def main() -> int:
    os.chdir(ROOT)
    names = sorted(_classes(unittest.defaultTestLoader.discover("tests")))
    if sys.argv[1:]:
        names = [n for n in names if any(s in n for s in sys.argv[1:])]
    names.sort(key=lambda n: next((i for i, s in enumerate(SLOW) if s in n), len(SLOW)))
    failed = total = skipped = 0
    with ThreadPoolExecutor(JOBS) as pool:
        for name, code, err in pool.map(_run, names):
            ran = next((l for l in err.splitlines() if l.startswith("Ran ")), "Ran 0 tests")
            count = int(ran.split()[1])
            skips = sum(map(int, re.findall(r"^(?:OK|FAILED) \(.*?skipped=(\d+)", err, re.M)))
            total += count
            skipped += skips
            # A class whose setup is skipped runs 0 tests.
            status = "FAIL" if code else "skip" if skips and skips >= count else "ok  "
            print(f"{status} {name}: {ran}" + (f", {skips} skipped" if skips else ""))
            if code:
                failed += 1
                print(err)
    print(f"{total} tests, {skipped} skipped, {failed} failed classes")
    return 1 if failed or not total else 0


if __name__ == "__main__":
    raise SystemExit(main())
