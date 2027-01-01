"""AES-128-CBC decryption for HD Ace Attorney Trilogy scenario files.

The key is not stored here. It is made from two strings in the program file of the
user's own copy of the game (PWAAT_Data/Managed/Assembly-CSharp.dll).
"""

from __future__ import annotations

import hashlib
import re
from functools import lru_cache
from pathlib import Path

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.padding import PKCS7

# Two neighboring eight-letter strings in the .NET string table: size, UTF-16 text, flag.
_STRING = rb"\x11((?:[0-9A-Za-z]\x00){8})[\x00\x01]"
_STRING_PAIR = re.compile(rb"(?=" + _STRING * 2 + rb")")


def decrypt_bytes(ct: bytes, key: bytes, iv: bytes) -> bytes:
    """Decrypt AES-128-CBC ciphertext with PKCS7 unpadding."""
    if not ct or len(ct) % 16 != 0:
        raise ValueError(f"Ciphertext length must be a positive multiple of 16, got {len(ct)}")
    decryptor = Cipher(algorithms.AES(key), modes.CBC(iv)).decryptor()
    padded = decryptor.update(ct) + decryptor.finalize()
    unpadder = PKCS7(128).unpadder()
    return unpadder.update(padded) + unpadder.finalize()


@lru_cache(maxsize=None)
def find_key(scenario_dir: Path) -> tuple[bytes, bytes]:
    """Return the key and IV that decrypt every script in an HD Trilogy scenario folder."""
    dll = scenario_dir.parents[2] / "Managed" / "Assembly-CSharp.dll"
    samples = [p.read_bytes() for p in sorted(scenario_dir.glob("*_u.mdt"))]
    if not samples:
        raise FileNotFoundError(f"no scripts in {scenario_dir}")
    for match in _STRING_PAIR.finditer(dll.read_bytes()):
        password, salt = (s.decode("utf-16-le").encode() for s in match.groups())
        derived = hashlib.pbkdf2_hmac("sha1", password, salt, 1000, dklen=32)
        try:
            for sample in samples:
                decrypt_bytes(sample, derived[:16], derived[16:])
        except ValueError:
            continue
        return derived[:16], derived[16:]
    raise ValueError(f"no key found in {dll}")


def decrypt_file(path: str | Path) -> bytes:
    """Read and decrypt an HD Trilogy scenario file."""
    path = Path(path).resolve()
    return decrypt_bytes(path.read_bytes(), *find_key(path.parent))
