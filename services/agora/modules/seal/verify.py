"""Standalone offline verifier for an Agora seal proof file. Depends only on the standard library,
so a third party can copy this file and run: `python verify.py bundle.json <file-or-sha256> [agora-public-key-hex]`.

It checks: (1) the content hash equals the sealed value (for a blinded seal, through the secret code in the file),
(2) the hash-chain entry recomputes and commits to that value, (3) Agora's Ed25519 signature on the entry, against the
public key you give (get it from Agora, not from the file) or, without one, against the key inside the file,
(4) that an RFC 3161 token contains the hash (its signature: `openssl ts -verify`), (5) that the OpenTimestamps proof
leads from the hash to a Bitcoin block (whether the block has that merkle root: `ots verify`, or any block explorer).

"ok" says the numbers fit together. Only "made_by_agora": true says that Agora made the file: anybody can invent a chain
entry with an old date and sign it with a key of their own. It needs Agora's public key, so without one it stays null and
this program ends with code 3, not 0. A file that says "sandbox" carries a test timestamp, which proves nothing.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import sys
from typing import Any

CHAIN_DOMAIN = "agora-seal-chain/v1"
SALTED = "hmac-sha256-salted/v1"
HEX64 = re.compile(r"[0-9a-f]{64}")

# ---- Ed25519 verification (RFC 8032), public data only -------------------------------------------------------------
_P = 2**255 - 19
_L = 2**252 + 27742317777372353535851937790883648493
_D = -121665 * pow(121666, _P - 2, _P) % _P
_I = pow(2, (_P - 1) // 4, _P)


def _decode(b: bytes) -> tuple[int, int, int, int] | None:
    y = int.from_bytes(b, "little")
    sign, y = y >> 255, y & ((1 << 255) - 1)
    if y >= _P:
        return None
    x2 = (y * y - 1) * pow(_D * y * y + 1, _P - 2, _P) % _P
    x = pow(x2, (_P + 3) // 8, _P)
    if (x * x - x2) % _P:
        x = x * _I % _P
    if (x * x - x2) % _P or (x == 0 and sign):
        return None
    x = _P - x if (x & 1) != sign else x
    return x, y, 1, x * y % _P


def _add(p: tuple[int, int, int, int], q: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    a, b = (p[1] - p[0]) * (q[1] - q[0]) % _P, (p[1] + p[0]) * (q[1] + q[0]) % _P
    c, d = 2 * p[3] * q[3] * _D % _P, 2 * p[2] * q[2] % _P
    e, f, g, h = b - a, d - c, d + c, b + a
    return e * f % _P, g * h % _P, f * g % _P, e * h % _P


def _mul(n: int, p: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    q = (0, 1, 1, 0)
    while n:
        if n & 1:
            q = _add(q, p)
        p, n = _add(p, p), n >> 1
    return q


def ed25519_ok(public_hex: str, message: bytes, signature_hex: str) -> bool:
    try:
        pub, sig = bytes.fromhex(public_hex), bytes.fromhex(signature_hex)
    except (ValueError, TypeError):
        return False
    if len(pub) != 32 or len(sig) != 64:
        return False
    a, r, s = _decode(pub), _decode(sig[:32]), int.from_bytes(sig[32:], "little")
    base = _decode((4 * pow(5, _P - 2, _P) % _P).to_bytes(32, "little"))
    if a is None or r is None or base is None or s >= _L:
        return False
    h = int.from_bytes(hashlib.sha512(sig[:32] + pub + message).digest(), "little") % _L
    left, right = _mul(s, base), _add(r, _mul(h, a))
    return (left[0] * right[2] - right[0] * left[2]) % _P == 0 and (left[1] * right[2] - right[1] * left[2]) % _P == 0


# ---- the checks ----------------------------------------------------------------------------------------------------
def _entry_hash(seq: Any, prev_hash: Any, sha256_hex: Any, seal_id: Any, at: Any) -> str:
    return hashlib.sha256(f"{CHAIN_DOMAIN}|{seq}|{prev_hash}|{sha256_hex}|{seal_id}|{at}".encode()).hexdigest()


def _obj(v: Any) -> dict:
    return v if isinstance(v, dict) else {}


def _hex(v: Any) -> str:
    v = v.lower() if isinstance(v, str) else ""
    return v if HEX64.fullmatch(v) else ""


def sealed_value(content_sha256: str, bundle: dict) -> str | None:
    """What the seal must hold for this content; None when the secret code is missing."""
    blind = _obj(bundle.get("blinding"))
    if blind.get("commit_alg", "sha256") == "sha256":
        return content_sha256
    salt = _hex(blind.get("salt"))
    if blind.get("commit_alg") != SALTED or not salt:
        return None
    return hmac.new(bytes.fromhex(salt), b"agora-seal/v2|commit|" + bytes.fromhex(content_sha256), hashlib.sha256).hexdigest()


def _content(bundle: dict, expected: str, given: str) -> dict:
    # A caller may also hold the sealed value itself (a commitment made elsewhere, such as the vault's).
    want = sealed_value(given, bundle) if given else None
    ok = bool(expected) and expected in (want, given)
    if ok:
        detail = "content hash matches the sealed hash"
    elif given and want is None:
        detail = "this seal is blinded and the file does not carry the secret code, so the content cannot be checked"
    else:
        detail = "content hash differs from the sealed hash"
    return {"name": "content_hash", "ok": ok, "detail": detail}


def verify_bundle(bundle: dict, content: bytes | None = None, sha256_hex: str | None = None,
                  public_keys: list[str] | None = None) -> dict:
    """Return {"ok": bool, "made_by_agora": bool | None, "checks": [{"name", "ok", "detail"}]}. Give the content or its
    sha256 hex. `made_by_agora` is None without `public_keys`. Never raises on a malformed file: it fails the check."""
    bundle = _obj(bundle)
    checks: list[dict] = []
    expected = _hex(bundle.get("sha256"))
    if content is not None:
        sha256_hex = hashlib.sha256(content).hexdigest()
    if sha256_hex is not None:
        checks.append(_content(bundle, expected, _hex(sha256_hex)))
    raw = bundle.get("proofs")
    proofs = [_obj(p) for p in raw[:50]] if isinstance(raw, list) else []
    entry = ""
    for p in [p for p in proofs if p.get("method") == "local_chain"][:1]:
        d = _obj(p.get("data"))
        recomputed = _entry_hash(d.get("seq"), d.get("prev_hash"), d.get("sha256"), d.get("seal_id"), d.get("at"))
        ok = bool(expected) and recomputed == d.get("entry_hash") and d.get("sha256") == expected
        entry = recomputed if ok else ""
        checks.append({"name": "local_chain", "ok": ok,
                       "detail": f"chain entry #{d.get('seq')} at {d.get('at')} commits to the hash" if ok
                       else "chain entry does not recompute or does not commit to this hash"})
    if not any(c["name"] == "local_chain" for c in checks):
        checks.append({"name": "local_chain", "ok": False, "detail": "bundle has no chain entry"})
    sig = _obj(bundle.get("signature"))
    genuine = False
    if not sig:
        checks.append({"name": "signature", "ok": False,
                       "detail": "the file is not signed, so nothing shows that Agora made it or when"})
    else:
        key = str(sig.get("public_key") or "").lower()
        known = public_keys is None or key in [k.lower() for k in public_keys]
        good = bool(entry) and ed25519_ok(key, f"agora-seal-signature/v1|{entry}".encode(), str(sig.get("signature") or ""))
        genuine = good and known
        checks.append({"name": "signature", "ok": genuine, "detail":
                       "signature is not valid" if not good else "signed with a key that is not Agora's" if not known
                       else "signed with one of Agora's published keys" if public_keys is not None
                       else "the signature fits the key inside the file, which anybody could have made; compare that key with Agora's "
                            "published keys"})
    checks += [c for c in (_external(p, expected) for p in proofs) if c]
    required = ("content_hash", "local_chain", "signature", "rfc3161")
    return {"ok": all(c["ok"] for c in checks if c["name"] in required),
            "made_by_agora": genuine if public_keys is not None else None, "checks": checks}


def bitcoin_blocks(ots_file: bytes, digest: bytes) -> list[tuple[int, str]]:
    """(height, merkle root) of every Bitcoin attestation an .ots file reaches from `digest`; ValueError when malformed."""
    head = b"\x00OpenTimestamps\x00\x00Proof\x00\xbf\x89\xe2\xe8\x84\xe8\x92\x94\x01\x08" + digest
    if not ots_file.startswith(head) or len(ots_file) > 100_000:
        raise ValueError("not an OpenTimestamps file for this hash")
    data, pos, blocks = ots_file, len(head), []

    def take(n: int) -> bytes:
        nonlocal pos
        if pos + n > len(data):
            raise ValueError("truncated")
        pos += n
        return data[pos - n:pos]

    def number() -> int:
        out = shift = 0
        while shift <= 35:
            b = take(1)[0]
            out |= (b & 0x7F) << shift
            if b < 0x80:
                return out
            shift += 7
        raise ValueError("number too large")

    todo = [digest]  # messages whose steps are still to be read, the last one first
    while todo:
        msg = todo.pop()
        while True:
            tag = take(1)[0]
            if tag == 0xFF:  # a fork: this branch now, the rest of the same message after it
                if len(todo) > 200:
                    raise ValueError("too deep")
                todo.append(msg)
                tag = take(1)[0]
            if tag == 0x00:
                kind, end = take(8), number() + pos
                if kind == bytes.fromhex("0588960d73d71901"):
                    blocks.append((number(), msg[::-1].hex()))
                    if len(msg) != 32 or pos != end:
                        raise ValueError("malformed block attestation")
                take(end - pos)
                break
            if tag in (0xF0, 0xF1):
                extra = take(number())
                if not extra:
                    raise ValueError("empty step")
                msg = msg + extra if tag == 0xF0 else extra + msg
            elif tag == 0x08:
                msg = hashlib.sha256(msg).digest()
            elif tag == 0x02:
                msg = hashlib.sha1(msg, usedforsecurity=False).digest()
            else:
                raise ValueError("unknown step")
            if len(msg) > 4096:
                raise ValueError("message too long")
    if pos != len(data):
        raise ValueError("unexpected bytes")
    return blocks


def _ots(data: dict, expected: str, test: str) -> dict:
    out = {"name": "opentimestamps", "ok": False}
    if not data.get("ots_b64"):
        return {**out, "detail": f"no Bitcoin block yet; download a new proof file in a day or two{test}"}
    try:
        blocks = bitcoin_blocks(base64.b64decode(str(data["ots_b64"])), bytes.fromhex(expected))
    except ValueError:
        blocks = []
    if not blocks:
        return {**out, "detail": f"the OpenTimestamps proof does not lead from this hash to a Bitcoin block{test}"}
    return {**out, "ok": True, "detail": f"leads to Bitcoin block {blocks[0][0]}, if that block's merkle root is "
                                         f"{blocks[0][1]}; compare it, or use `ots verify`{test}"}


def _external(p: dict, expected: str) -> dict | None:
    data = _obj(p.get("data"))
    test = " (TEST timestamp: proves nothing)" if data.get("sandbox") else ""
    if p.get("method") == "rfc3161" and data.get("tsr_b64"):
        try:
            ok = bool(expected) and bytes.fromhex(expected) in base64.b64decode(str(data["tsr_b64"]))
        except ValueError:
            ok = False
        return {"name": "rfc3161", "ok": ok, "detail": (
            "the token contains the hash; who signed it is not checked here, use `openssl ts -verify`" if ok
            else "TSA token does not contain the hash") + test}
    if p.get("method") == "opentimestamps":
        return _ots(data, expected, test)
    if p.get("method") == "sandbox":
        return {"name": "sandbox", "ok": False, "detail": "a test timestamp: it proves nothing"}
    return None


def main(argv: list[str]) -> int:
    if len(argv) not in (3, 4):
        print("usage: python verify.py bundle.json <file-or-sha256> [agora-public-key-hex]", file=sys.stderr)
        return 2
    with open(argv[1], encoding="utf-8") as fh:
        bundle = json.load(fh)
    target, keys = argv[2], argv[3:] or None
    if _hex(target):
        result = verify_bundle(bundle, sha256_hex=target, public_keys=keys)
    else:
        with open(target, "rb") as fh:  # type: ignore[assignment]
            result = verify_bundle(bundle, content=fh.read(), public_keys=keys)  # type: ignore[arg-type]
    print(json.dumps(result, indent=2))
    if result["ok"] and not keys:
        print("NOT PROVEN: give Agora's public key to check that Agora made this file.", file=sys.stderr)
        return 3
    return 0 if result["ok"] else 1


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main(sys.argv))
