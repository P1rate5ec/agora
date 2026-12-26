"""What Agora accepts as a member's OpenPGP public key, key-ownership proof and encrypted message.

A key must be usable (right types and strength, dated, self-signed, not revoked) and must not say who it belongs to:
the only user id allowed is the neutral one, with no signatures by other people, photos, notes or armor comments."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from . import pgp
from .pgp import PgpError, PublicKey, Signature

NEUTRAL_USER_ID = "Agora member"
MIN_DAYS_LEFT = 7
SKEW = 86400
SIGN, ENCRYPT, NEVER = 0x02, 0x0C, 0xFFFFFFFF
SALT_NOTE = b"salt@notations.openpgpjs.org"  # random bytes openpgp.js adds to version 4 signatures
# Signed fields a self-signature may carry: dates, issuer, preferences, usage. Not: notes, links, names, regexes.
_FIELDS = frozenset({2, 3, 9, 11, 16, 20, 21, 22, 23, 25, 27, 30, 32, 33, 34, 39})
_UNSIGNED_FIELDS = frozenset({16, 32, 33})


class KeyRefused(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class CheckedKey:
    fingerprint: str
    armored: str
    primary: PublicKey
    signers: tuple[PublicKey, ...]  # keys of this block that may sign (primary and/or signing subkeys)
    expires: int | None  # unix seconds, the earliest end date that matters


def _check_fields(sig: Signature) -> None:
    for kind, value in sig.hashed:
        if kind == 20 and value[8:8 + len(SALT_NOTE)] == SALT_NOTE and value[4:6] == len(SALT_NOTE).to_bytes(2, "big"):
            continue
        if kind == 29 and len(value) <= 1:  # why a part was cancelled: the code only, no text
            continue
        if kind not in _FIELDS or kind == 20:
            raise KeyRefused("key_has_identity", "this key carries extra notes or links; upload a clean copy")
    if any(kind not in _UNSIGNED_FIELDS for kind, _ in sig.unhashed):
        raise KeyRefused("key_has_identity", "this key carries extra notes or links; upload a clean copy")


def _in_date(sig: Signature, now: int) -> bool:
    ends = sig.number(3)
    return sig.created <= now + SKEW and not (ends and sig.created + ends <= now)


def _key_end(key: PublicKey, sig: Signature) -> int:
    seconds = sig.number(9)
    return key.created + seconds if seconds else NEVER


def _split(blob: list[tuple[int, bytes]]) -> tuple[PublicKey, list[Signature], list[tuple[bytes, list[Signature]]],
                                                  list[tuple[PublicKey, list[Signature]]]]:
    primary: PublicKey | None = None
    direct: list[Signature] = []
    users: list[tuple[bytes, list[Signature]]] = []
    subkeys: list[tuple[PublicKey, list[Signature]]] = []
    for tag, body in blob:
        if tag in (pgp.SECRET_KEY, pgp.SECRET_SUBKEY):
            raise KeyRefused("private_key", "that is a PRIVATE key. Never paste it anywhere; upload only your public key")
        if primary is None:
            if tag != pgp.PUBLIC_KEY:
                raise PgpError("this is not a PGP public key")
            primary = pgp.parse_public_key(body)
        elif tag == pgp.SIGNATURE:
            (subkeys[-1][1] if subkeys else users[-1][1] if users else direct).append(pgp.parse_signature(body))
        elif tag == pgp.USER_ID and not subkeys:
            users.append((body, []))
        elif tag == pgp.PUBLIC_SUBKEY:
            subkeys.append((pgp.parse_public_key(body), []))
        elif tag == 17:
            raise KeyRefused("key_has_identity", "this key carries a photo; upload a copy without it")
        else:
            raise PgpError("the PGP key has parts Agora does not accept (one key at a time)")
    assert primary is not None
    return primary, direct, users, subkeys


def _newest(sigs: list[Signature], now: int) -> Signature | None:
    good = [s for s in sigs if _in_date(s, now)]
    return max(good, key=lambda s: s.created) if good else None


def _need(primary: PublicKey, sig: Signature, data: bytes) -> None:
    _check_fields(sig)
    if not pgp.verify(primary, sig, data):
        raise KeyRefused("bad_key", "the key has a signature that is not its own or does not check out")


def _primary_binding(primary: PublicKey, sub: PublicKey, sig: Signature) -> bool:
    """A signing subkey must itself confirm that it belongs to the primary key (embedded signature)."""
    inner = [v for k, v in sig.hashed + sig.unhashed if k == 32]
    if len(inner) != 1:
        return False
    back = pgp.parse_signature(inner[0])
    _check_fields(back)
    return back.kind == 0x19 and pgp.verify(sub, back, primary.hashed_form() + sub.hashed_form())


def check_public_key(armored: str, now: datetime) -> CheckedKey:
    """Parse and check one armored public key. Raises KeyRefused with a code and a message a member can read."""
    if "PRIVATE KEY" in armored:
        raise KeyRefused("private_key", "that is a PRIVATE key. Never paste it anywhere; upload only your public key")
    try:
        return _check(armored.strip(), int(now.timestamp()))
    except PgpError as exc:
        raise KeyRefused("bad_key", str(exc)) from exc


def _check(armored: str, now: int) -> CheckedKey:
    primary, direct, users, subkeys = _split(pgp.packets(pgp.dearmor(armored, "PUBLIC KEY BLOCK"), 60))
    base = primary.hashed_form()
    if primary.created > now + SKEW:
        raise KeyRefused("bad_key", "this key is dated in the future; check the clock on your device")
    if any(s.kind == 0x20 for s in direct):
        raise KeyRefused("bad_key", "this key was cancelled (revoked) by its owner")
    for s in direct:
        if s.kind != 0x1F:
            raise PgpError("the PGP key has parts Agora does not accept")
        _need(primary, s, base)
    if any(uid != NEUTRAL_USER_ID.encode() for uid, _ in users) or len(users) > 1:
        raise KeyRefused("key_has_identity",
                         f'this key says who it belongs to; upload a copy whose only name is "{NEUTRAL_USER_ID}"')
    certs = users[0][1] if users else []
    for s in certs:
        if not 0x10 <= s.kind <= 0x13:
            raise PgpError("the PGP key has parts Agora does not accept")
        _need(primary, s, base + b"\xb4" + len(users[0][0]).to_bytes(4, "big") + users[0][0])
    main = _newest(direct if primary.version == 6 else certs, now)
    if main is None:
        raise KeyRefused("bad_key", "the key is not signed by itself, or that signature has ended")
    ends = min(_key_end(primary, s) for s in (main, _newest(direct, now), _newest(certs, now)) if s is not None)
    signers = [primary] if primary.alg in pgp.SIGNING_ALGS and main.flags & SIGN else []
    if primary.alg not in pgp.SIGNING_ALGS:
        raise PgpError("the PGP key cannot sign")
    enc_end = 0
    for sub, sigs in subkeys:
        end, flags = _subkey(primary, sub, sigs, now)
        if flags & SIGN and end > now:
            signers.append(sub)
        if flags & ENCRYPT and end > now:
            enc_end = max(enc_end, end)
    for k in [primary, *signers]:
        if problem := k.strength_problem():
            raise KeyRefused("weak_key", problem)
    ends = min(ends, enc_end) if enc_end else ends
    if ends <= now + MIN_DAYS_LEFT * 86400:
        raise KeyRefused("key_expired", f"this key has ended or ends within {MIN_DAYS_LEFT} days; give it a new end date first")
    if not enc_end:
        raise KeyRefused("bad_key", "this key has no part that can receive encrypted messages")
    if not signers:
        raise KeyRefused("bad_key", "this key has no part that can sign messages")
    return CheckedKey(primary.fingerprint, armored, primary, tuple(signers), None if ends >= NEVER else ends)


def _subkey(primary: PublicKey, sub: PublicKey, sigs: list[Signature], now: int) -> tuple[int, int]:
    """(end time, usage flags) of a subkey; (0, 0) for one that is cancelled or out of date."""
    if sub.version != primary.version:
        raise PgpError("the PGP key mixes versions")
    data = primary.hashed_form() + sub.hashed_form()
    for s in sigs:
        if s.kind not in (0x18, 0x28):
            raise PgpError("the PGP key has parts Agora does not accept")
        _need(primary, s, data)
    main = _newest(sigs, now)
    if main is None or any(s.kind == 0x28 for s in sigs):  # a cancelled subkey is simply not used
        return 0, 0
    flags, end = main.flags, _key_end(sub, main)
    if end <= now:
        return 0, 0
    if flags & SIGN and not (sub.alg in pgp.SIGNING_ALGS and _primary_binding(primary, sub, main)):
        raise KeyRefused("bad_key", "a signing part of this key does not check out")
    if flags & ENCRYPT:
        if sub.alg not in pgp.ENCRYPTION_ALGS:
            raise PgpError("the PGP key is damaged")
        if problem := sub.strength_problem():
            raise KeyRefused("weak_key", problem)
    return end, flags


def verify_detached(key: CheckedKey, armored_signature: object, data: bytes, now: datetime) -> bool:
    """One detached signature over `data` by a signing part of `key` (binary, or text without line breaks)."""
    if not isinstance(armored_signature, str) or len(armored_signature) > 8000:
        return False
    try:
        blob = pgp.packets(pgp.dearmor(armored_signature, "SIGNATURE"), 2)
        if len(blob) != 1 or blob[0][0] != pgp.SIGNATURE:
            return False
        sig = pgp.parse_signature(blob[0][1])
        return sig.kind in (0, 1) and _in_date(sig, int(now.timestamp())) and any(
            pgp.verify(k, sig, data) for k in key.signers)
    except PgpError:
        return False


def check_message(armored: str, max_recipients: int) -> int:
    """An armored message must be nothing but encrypted: session keys for public keys, then one integrity-protected
    data packet. Returns the number of session keys. Raises PgpError otherwise."""
    blob = pgp.packets(pgp.dearmor(armored, "MESSAGE"), max_recipients + 1)
    *keys, (tag, data) = blob
    if not keys or any(t != pgp.PKESK or len(b) < 12 or b[0] not in (3, 6) for t, b in keys):
        raise PgpError("the message is not encrypted to a public key")
    if tag != pgp.SEIPD or not data or data[0] not in (1, 2) or len(data) < 40:
        raise PgpError("the message is not properly encrypted")
    return len(keys)
