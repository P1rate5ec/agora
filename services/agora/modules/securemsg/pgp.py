"""A small, strict reader for the public side of OpenPGP (RFC 9580, and RFC 4880 v4 keys): armor, packets, public keys
and signature checks. It never handles a private key or decrypts anything, and refuses whatever it does not know.
The rules for what a member may upload are in `pgpkeys.py`."""
from __future__ import annotations

import base64
import binascii
import hashlib
import re
from dataclasses import dataclass, field

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa
from cryptography.hazmat.primitives.asymmetric.ed448 import Ed448PublicKey
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.hazmat.primitives.asymmetric.utils import Prehashed, encode_dss_signature

# packet tags
PKESK, SIGNATURE, SECRET_KEY, PUBLIC_KEY, SECRET_SUBKEY = 1, 2, 5, 6, 7
USER_ID, PUBLIC_SUBKEY, SEIPD = 13, 14, 18
# public-key algorithms
RSA, ECDH, ECDSA, EDDSA_LEGACY, X25519, X448, ED25519, ED448 = 1, 18, 19, 22, 25, 26, 27, 28
SIGNING_ALGS = frozenset({RSA, ECDSA, EDDSA_LEGACY, ED25519, ED448})
ENCRYPTION_ALGS = frozenset({RSA, ECDH, X25519, X448})
_RAW_LEN = {X25519: 32, X448: 56, ED25519: 32, ED448: 57}
_SIG_LEN = {ED25519: 64, ED448: 114}
OID_ED25519, OID_CV25519 = bytes.fromhex("2b06010401da470f01"), bytes.fromhex("2b060104019755010501")
NIST: dict[bytes, ec.EllipticCurve] = {
    bytes.fromhex("2a8648ce3d030107"): ec.SECP256R1(),
    bytes.fromhex("2b81040022"): ec.SECP384R1(),
    bytes.fromhex("2b81040023"): ec.SECP521R1(),
}
_CURVES = {ECDSA: tuple(NIST), ECDH: (*NIST, OID_CV25519), EDDSA_LEGACY: (OID_ED25519,)}
# id -> (hash, v6 salt length). SHA-1, MD5, RIPEMD and SHA-224 are not accepted.
HASHES: dict[int, tuple[hashes.HashAlgorithm, int]] = {
    8: (hashes.SHA256(), 16), 9: (hashes.SHA384(), 24), 10: (hashes.SHA512(), 32),
    12: (hashes.SHA3_256(), 16), 14: (hashes.SHA3_512(), 32),
}


class PgpError(ValueError):
    """The data is malformed or uses something this reader does not accept."""


# ---------------------------------------------------------------- armor
_B64 = re.compile(r"[A-Za-z0-9+/]+={0,2}\Z")


def _crc24(data: bytes) -> int:
    crc = 0xB704CE
    for byte in data:
        crc ^= byte << 16
        for _ in range(8):
            crc = (crc << 1) ^ (0x1864CFB if crc & 0x800000 else 0)
    return crc & 0xFFFFFF


def dearmor(text: str, kind: str) -> bytes:
    """The bytes of exactly one armored block of `kind`. Armor headers (Version, Comment, ...) are refused: they can
    carry a name or other text in the clear."""
    lines = [ln.rstrip(" \t\r") for ln in text.strip().split("\n")]
    if len(lines) < 4 or lines[0] != f"-----BEGIN PGP {kind}-----" or lines[-1] != f"-----END PGP {kind}-----":
        raise PgpError(f"expected one PGP {kind} block")
    if lines[1] != "":
        raise PgpError("remove the comment and version lines from the PGP block")
    body = [ln for ln in lines[2:-1] if ln != ""]
    crc = body.pop()[1:] if body and body[-1].startswith("=") else None
    joined = "".join(body)
    if not joined or len(joined) % 4 or not _B64.match(joined) or any(len(ln) > 76 or "=" in ln for ln in body[:-1]):
        raise PgpError("the PGP block is damaged")
    data = base64.b64decode(joined)
    if base64.b64encode(data).decode() != joined:
        raise PgpError("the PGP block is damaged")
    if crc is not None:  # optional in RFC 9580; checked when present (skipped for large messages: slow in Python)
        try:
            want = base64.b64decode(crc, validate=True)
        except binascii.Error as exc:
            raise PgpError("the PGP block is damaged") from exc
        if len(want) != 3 or (len(data) <= 65536 and int.from_bytes(want, "big") != _crc24(data)):
            raise PgpError("the PGP block is damaged")
    return data


# ---------------------------------------------------------------- packets
class Reader:
    def __init__(self, data: bytes) -> None:
        self.data, self.pos = data, 0

    def take(self, n: int) -> bytes:
        if n < 0 or self.pos + n > len(self.data):
            raise PgpError("the PGP data is cut short")
        self.pos += n
        return self.data[self.pos - n:self.pos]

    def num(self, n: int) -> int:
        return int.from_bytes(self.take(n), "big")

    def mpi(self) -> bytes:
        bits = self.num(2)
        raw = self.take((bits + 7) // 8)
        if bits and int.from_bytes(raw, "big").bit_length() != bits:
            raise PgpError("bad number in the PGP data")
        return raw

    @property
    def done(self) -> bool:
        return self.pos >= len(self.data)


def _new_length(r: Reader) -> tuple[int, bool]:
    """(length, partial) of a new-format packet body chunk."""
    first = r.num(1)
    if first < 192:
        return first, False
    if first < 224:
        return ((first - 192) << 8) + r.num(1) + 192, False
    if first == 255:
        return r.num(4), False
    return 1 << (first & 0x1F), True


def packets(data: bytes, max_packets: int = 200) -> list[tuple[int, bytes]]:
    """[(tag, body)]. Partial lengths are accepted for encrypted data only, as the standard says."""
    r, out = Reader(data), []
    while not r.done:
        if len(out) >= max_packets:
            raise PgpError("too many PGP packets")
        head = r.num(1)
        if not head & 0x80:
            raise PgpError("not a PGP packet")
        if head & 0x40:
            tag = head & 0x3F
            n, partial = _new_length(r)
            if partial and (tag != SEIPD or n < 512):
                raise PgpError("bad PGP packet length")
            chunks = [r.take(n)]
            while partial:
                n, partial = _new_length(r)
                chunks.append(r.take(n))
            body = b"".join(chunks)
        else:
            tag, kind = (head >> 2) & 0x0F, head & 3
            if kind == 3:
                raise PgpError("bad PGP packet length")
            body = r.take(r.num(1 << kind))
        out.append((tag, body))
    if not out:
        raise PgpError("empty PGP data")
    return out


# ---------------------------------------------------------------- public keys
@dataclass(frozen=True)
class PublicKey:
    version: int
    created: int
    alg: int
    body: bytes
    numbers: tuple[bytes, ...]  # RSA (n, e); curves (oid, point); Ed/X (raw,)

    @property
    def fingerprint(self) -> str:
        if self.version == 4:
            return hashlib.sha1(self.hashed_form(), usedforsecurity=False).hexdigest().upper()
        return hashlib.sha256(self.hashed_form()).hexdigest().upper()

    def hashed_form(self) -> bytes:
        if self.version == 4:
            return b"\x99" + len(self.body).to_bytes(2, "big") + self.body
        return b"\x9b" + len(self.body).to_bytes(4, "big") + self.body

    def strength_problem(self) -> str | None:
        if self.alg == RSA:
            n = int.from_bytes(self.numbers[0], "big")
            e = int.from_bytes(self.numbers[1], "big")
            if n.bit_length() < 3072 or not n & 1 or e < 65537 or not e & 1:
                return "RSA keys must be at least 3072 bits"
        elif self.numbers[0] not in _CURVES.get(self.alg, (self.numbers[0],)):
            return "this key uses a curve Agora does not accept"
        return None


def parse_public_key(body: bytes) -> PublicKey:
    r = Reader(body)
    version = r.num(1)
    if version not in (4, 6):
        raise PgpError("only version 4 and version 6 PGP keys are accepted")
    created, alg = r.num(4), r.num(1)
    m = Reader(r.take(r.num(4)) if version == 6 else r.take(len(body) - r.pos))
    if not r.done:
        raise PgpError("the PGP key is damaged")
    numbers: tuple[bytes, ...]
    if alg == RSA:
        numbers = (m.mpi(), m.mpi())
    elif alg in (ECDSA, EDDSA_LEGACY, ECDH):
        if version == 6 and alg == EDDSA_LEGACY:
            raise PgpError("this key uses a type PGP version 6 does not allow")
        numbers = (m.take(m.num(1)), m.mpi())
        if alg == ECDH:
            m.take(m.num(1))
    elif alg in _RAW_LEN:
        numbers = (m.take(_RAW_LEN[alg]),)
    else:
        raise PgpError("this key uses an old or unknown type of encryption")
    if not m.done:
        raise PgpError("the PGP key is damaged")
    return PublicKey(version, created, alg, body, numbers)


# ---------------------------------------------------------------- signatures
@dataclass
class Signature:
    version: int
    kind: int
    alg: int
    hash_id: int
    hashed_part: bytes
    left16: bytes
    salt: bytes
    raw: bytes
    hashed: list[tuple[int, bytes]] = field(default_factory=list)
    unhashed: list[tuple[int, bytes]] = field(default_factory=list)

    def sub(self, kind: int) -> bytes | None:
        """The hashed (signed) subpacket of this type, or None. Unhashed ones are never used for a decision."""
        found = [v for k, v in self.hashed if k == kind]
        if len(found) > 1:
            raise PgpError("a PGP signature repeats a field")
        return found[0] if found else None

    def number(self, kind: int) -> int | None:
        v = self.sub(kind)
        if v is None:
            return None
        if len(v) != 4:
            raise PgpError("bad PGP signature field")
        return int.from_bytes(v, "big")

    @property
    def created(self) -> int:
        v = self.number(2)
        if v is None:
            raise PgpError("a PGP signature has no date")
        return v

    @property
    def flags(self) -> int:
        v = self.sub(27)
        return v[0] if v else 0


def _subpackets(data: bytes) -> list[tuple[int, bytes]]:
    r, out = Reader(data), []
    while not r.done:
        n = r.num(1)
        if n == 255:
            n = r.num(4)
        elif n >= 192:
            n = ((n - 192) << 8) + r.num(1) + 192
        if n < 1:
            raise PgpError("bad PGP signature field")
        out.append((r.num(1) & 0x7F, r.take(n - 1)))
    return out


def parse_signature(body: bytes) -> Signature:
    r = Reader(body)
    version = r.num(1)
    if version not in (4, 6):
        raise PgpError("this PGP signature type is not accepted")
    kind, alg, hash_id = r.num(1), r.num(1), r.num(1)
    size = 4 if version == 6 else 2
    hashed = r.take(r.num(size))
    hashed_part = body[:r.pos]
    unhashed = r.take(r.num(size))
    left16 = r.take(2)
    salt = r.take(r.num(1)) if version == 6 else b""
    return Signature(version, kind, alg, hash_id, hashed_part, left16, salt, body[r.pos:],
                     _subpackets(hashed), _subpackets(unhashed))


def verify(key: PublicKey, sig: Signature, signed: bytes) -> bool:
    """Is `sig` a valid signature by `key` over `signed` (the type-specific data, before the trailer)?"""
    if sig.version != key.version or sig.alg != key.alg or sig.hash_id not in HASHES:
        return False
    algo, salt_len = HASHES[sig.hash_id]
    if sig.version == 6 and len(sig.salt) != salt_len:
        return False
    h = hashes.Hash(algo)
    h.update(sig.salt + signed + sig.hashed_part + bytes([sig.version, 0xFF])
             + (len(sig.hashed_part) & 0xFFFFFFFF).to_bytes(4, "big"))
    digest = h.finalize()
    if digest[:2] != sig.left16:
        return False
    try:
        _verify_digest(key, sig.raw, digest, algo)
        return True
    except (InvalidSignature, PgpError, ValueError):
        return False


def _verify_digest(key: PublicKey, raw: bytes, digest: bytes, algo: hashes.HashAlgorithm) -> None:
    if key.alg in (ED25519, ED448):
        if len(raw) != _SIG_LEN[key.alg]:
            raise PgpError("bad signature")
        cls = Ed25519PublicKey if key.alg == ED25519 else Ed448PublicKey
        cls.from_public_bytes(key.numbers[0]).verify(raw, digest)
        return
    r = Reader(raw)
    if key.alg == RSA:
        n, e = (int.from_bytes(x, "big") for x in key.numbers)
        value = r.mpi().rjust((n.bit_length() + 7) // 8, b"\0")
        rsa.RSAPublicNumbers(e, n).public_key().verify(value, digest, padding.PKCS1v15(), Prehashed(algo))
    elif key.alg == ECDSA:
        a, b = int.from_bytes(r.mpi(), "big"), int.from_bytes(r.mpi(), "big")
        pub = ec.EllipticCurvePublicKey.from_encoded_point(NIST[key.numbers[0]], key.numbers[1])
        pub.verify(encode_dss_signature(a, b), digest, ec.ECDSA(Prehashed(algo)))
    elif key.alg == EDDSA_LEGACY and key.numbers[0] == OID_ED25519:
        a, b, point = r.mpi(), r.mpi(), key.numbers[1]
        if len(a) > 32 or len(b) > 32 or len(point) != 33 or point[0] != 0x40:
            raise PgpError("bad signature")
        Ed25519PublicKey.from_public_bytes(point[1:]).verify(a.rjust(32, b"\0") + b.rjust(32, b"\0"), digest)
    else:
        raise PgpError("this key cannot sign")
    if not r.done:
        raise PgpError("bad signature")
