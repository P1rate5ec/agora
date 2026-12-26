"""Text overlap by word shingling and MinHash. Pure functions, no I/O, no outside service."""
from __future__ import annotations

import hashlib
import re
import unicodedata
import zlib

import numpy as np

SHINGLE = 5
PERMS = 128
METHOD = 2  # part of a stored signature: signatures made another way are never compared
_P = np.uint64((1 << 31) - 1)
_EMPTY = int(_P)
# Any script: a Chinese, Japanese or Korean character counts as a word of its own, other letters and digits run together.
_CJK = "\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af"
_WORD = re.compile(rf"[{_CJK}]|[^\W_{_CJK}]+")


def _coeffs() -> tuple[np.ndarray, np.ndarray]:
    a, b = [], []
    for i in range(PERMS):  # deterministic "random" coefficients so signatures are comparable across runs
        h = hashlib.sha256(f"agora-minhash-{i}".encode()).digest()
        a.append(int.from_bytes(h[:8], "big") % (int(_P) - 1) + 1)
        b.append(int.from_bytes(h[8:16], "big") % int(_P))
    return np.array(a, dtype=np.uint64), np.array(b, dtype=np.uint64)


_A, _B = _coeffs()


def words(text: str) -> list[str]:
    return _WORD.findall(unicodedata.normalize("NFKC", text).casefold())


def shingles(text: str, k: int = SHINGLE) -> set[int]:
    """Hashed word k-grams. Fewer than k words gives one shingle."""
    w = words(text)
    if not w:
        return set()
    return {zlib.crc32(" ".join(w[i:i + k]).encode()) % int(_P) for i in range(max(1, len(w) - k + 1))}


def minhash(sh: set[int]) -> list[int]:
    if not sh:
        return [_EMPTY] * PERMS
    x = np.fromiter(sh, dtype=np.uint64, count=len(sh))
    # a and x are below 2^31, so a*x+b fits in 64 bits; one permutation at a time keeps memory flat for long texts
    return [int(((a * x + b) % _P).min()) for a, b in zip(_A, _B, strict=True)]


def signature(text: str) -> dict[str, object]:
    sh = shingles(text)
    return {"m": METHOD, "sig": minhash(sh), "n": len(sh)}


def jaccard_estimate(a: list[int], b: list[int]) -> float:
    return sum(1 for x, y in zip(a, b, strict=True) if x == y) / PERMS


def containment_estimate(jac: float, size_a: int, size_b: int) -> float:
    """Share of A's shingles that also occur in B, derived from the Jaccard estimate and the set sizes."""
    if size_a == 0 or jac <= 0:
        return 0.0
    inter = jac * (size_a + size_b) / (1 + jac)
    return min(1.0, inter / size_a)


def compare(text: str, other: str) -> dict[str, float]:
    a, b = shingles(text), shingles(other)
    j = jaccard_estimate(minhash(a), minhash(b)) if a and b else 0.0
    return {"jaccard": round(j, 3), "contained": round(containment_estimate(j, len(a), len(b)), 3)}
