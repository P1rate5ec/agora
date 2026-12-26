"""Timestampers: local hash chain (always on), RFC 3161 TSA and OpenTimestamps (off by default).

External timestampers never run inside the request: sealing stores a `pending` proof and the side effect
`seal.stamp_external` (after commit) or the hourly job completes it. An answer counts as `complete` only after it was
really verified (rfc3161.py, ots.py); anything else is `failed` with the reason and is tried again.
External calls go through an injectable `Transport` so that tests never touch the network; proofs obtained through an
injected transport carry `"sandbox": true`. Env vars:
- AGORA_SEAL_TSA_URL: an RFC 3161 TSA endpoint. AGORA_SEAL_TSA_CA_FILE: PEM file of the authorities you trust.
- AGORA_SEAL_OTS_CALENDARS: comma-separated OpenTimestamps calendar URLs.
- AGORA_SEAL_TIMESTAMP_NETWORK=true: lets the server reach them (the real httpx transport). Off by default, so dev
  and tests never touch the network; an explicit `set_transport(...)` always wins.
- AGORA_SEAL_SANDBOX_TIMESTAMP=1 (never in production): adds a clearly labelled test timestamp that proves nothing.
"""
from __future__ import annotations

import base64
import hashlib
import os
import re
import secrets
from collections.abc import Callable
from dataclasses import replace
from typing import Protocol

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from . import ots
from .models import ChainEntry, Seal
from .rfc3161 import BadTimestamp, build_tsq, verify_response

MAX_ANSWER = 200_000
OTS_HEADERS = {"Accept": "application/vnd.opentimestamps.v1"}
# The calendars the standard OpenTimestamps client follows by default; a reply can never send us anywhere else.
KNOWN_CALENDAR = re.compile(r"https://(?:[a-z0-9-]+\.){1,2}calendar\.(?:opentimestamps\.org|eternitywall\.com|catallaxy\.com)/?")
CHAIN_DOMAIN = "agora-seal-chain/v1"
GENESIS = "0" * 64

# transport(method, url, body, headers) -> response bytes. Raises on failure.
Transport = Callable[[str, str, bytes | None, dict[str, str]], bytes]


def _no_network(method: str, url: str, body: bytes | None, headers: dict[str, str]) -> bytes:
    raise RuntimeError("no transport configured for external timestamping")


_injected: Transport | None = None


def set_transport(transport: Transport | None) -> None:
    """Inject an HTTP transport (a fake in tests). None returns to the settings-chosen transport."""
    global _injected
    _injected = transport


def _transport(method: str, url: str, body: bytes | None, headers: dict[str, str]) -> bytes:
    if _injected is not None:
        return _injected(method, url, body, headers)
    from agora.core.config import get_settings

    send = http_transport if get_settings().seal_timestamp_network else _no_network
    return send(method, url, body, headers)


def http_transport(method: str, url: str, body: bytes | None, headers: dict[str, str]) -> bytes:
    """Real transport using httpx. Never used in tests."""
    import httpx

    with httpx.stream(method, url, content=body, headers=headers, timeout=20, follow_redirects=False) as resp:
        resp.raise_for_status()
        out = b""
        for part in resp.iter_bytes():
            out += part
            if len(out) > MAX_ANSWER:
                raise ValueError("answer too long")
        return out


def chain_entry_hash(seq: int, prev_hash: str, sha256_hex: str, seal_id: str, at: str) -> str:
    msg = f"{CHAIN_DOMAIN}|{seq}|{prev_hash}|{sha256_hex}|{seal_id}|{at}"
    return hashlib.sha256(msg.encode()).hexdigest()


class Timestamper(Protocol):
    method: str

    def stamp(self, db: Session, seal_id: str, sha256_hex: str, at: str) -> tuple[str, dict]:
        """Return (status, proof data)."""
        ...

    def upgrade(self, data: dict) -> tuple[str, dict]:
        """Try to complete a pending proof. Return (status, data)."""
        ...


class LocalChainTimestamper:
    method = "local_chain"

    def stamp(self, db: Session, seal_id: str, sha256_hex: str, at: str) -> tuple[str, dict]:
        if db.get_bind().dialect.name == "postgresql":
            # One writer at a time, held to the end of the caller's transaction: the next one reads our head.
            db.execute(text("SELECT pg_advisory_xact_lock(hashtext('seal.chain'))"))
        last = db.execute(select(ChainEntry).order_by(ChainEntry.seq.desc()).limit(1)).scalar_one_or_none()
        seq = (last.seq + 1) if last else 1
        prev = last.entry_hash if last else GENESIS
        entry_hash = chain_entry_hash(seq, prev, sha256_hex, seal_id, at)
        db.add(ChainEntry(seq=seq, seal_id=seal_id, sha256=sha256_hex, prev_hash=prev, at=at, entry_hash=entry_hash))
        db.flush()
        return "complete", {"seq": seq, "prev_hash": prev, "sha256": sha256_hex, "seal_id": seal_id, "at": at,
                            "entry_hash": entry_hash, "domain": CHAIN_DOMAIN}

    def upgrade(self, data: dict) -> tuple[str, dict]:
        return "complete", data


def verify_chain(db: Session) -> dict:
    """Walk the whole chain and check every link, then that every seal still carries the value its entry committed to.
    Returns {"ok", "length", "head", "broken_at", "mismatched_seals"}."""
    prev = GENESIS
    n = 0
    rows = db.execute(select(ChainEntry.seq, ChainEntry.prev_hash, ChainEntry.sha256, ChainEntry.seal_id, ChainEntry.at,
                             ChainEntry.entry_hash).order_by(ChainEntry.seq).execution_options(yield_per=1000))
    for seq, prev_hash, sha, seal_id, at, entry_hash in rows:
        n += 1
        if seq != n or prev_hash != prev or chain_entry_hash(seq, prev_hash, sha, seal_id, at) != entry_hash:
            return {"ok": False, "length": n, "head": prev, "broken_at": seq, "mismatched_seals": 0}
        prev = entry_hash
    # Seals whose value no longer matches, or whose entry is gone (also catches a chain cut off at the end).
    bad = db.execute(select(Seal.id).outerjoin(ChainEntry, ChainEntry.seal_id == Seal.id).where(
        (ChainEntry.seq.is_(None)) | (ChainEntry.sha256 != Seal.sha256) | (ChainEntry.at != Seal.stamped_at)).limit(1000)).all()
    return {"ok": not bad, "length": n, "head": prev, "broken_at": None, "mismatched_seals": len(bad)}


def _label(data: dict) -> dict:
    """Mark a proof that came from a test double, so it can never be mistaken for a real one."""
    return {**data, "sandbox": True} if _injected is not None else data


def _clean(data: dict) -> dict:
    return {k: v for k, v in data.items() if k != "error"}


class RFC3161Timestamper:
    """A signed timestamp from an RFC 3161 authority. Also checkable with `openssl ts -verify`."""

    method = "rfc3161"

    def __init__(self, url: str):
        self.url = url

    def stamp(self, db: Session, seal_id: str, sha256_hex: str, at: str) -> tuple[str, dict]:
        nonce = secrets.randbits(63)
        # Text, not a number: JavaScript readers of the proof file would round a 63-bit integer.
        return "pending", {"tsa_url": self.url, "nonce": str(nonce), "digest": sha256_hex,
                           "tsq_b64": base64.b64encode(build_tsq(sha256_hex, nonce)).decode()}

    def upgrade(self, data: dict) -> tuple[str, dict]:
        if data.get("tsr_b64") and data.get("verified"):
            return "complete", data
        try:
            tsr = _transport("POST", data["tsa_url"], base64.b64decode(data["tsq_b64"]),
                             {"Content-Type": "application/timestamp-query"})
        except Exception as exc:  # noqa: BLE001
            return "pending", {**data, "error": type(exc).__name__}
        try:
            facts = verify_response(tsr, data["digest"], int(data["nonce"]))
        except BadTimestamp as exc:
            return "failed", {**data, "error": str(exc)}
        return "complete", _label({**_clean(data), "tsr_b64": base64.b64encode(tsr).decode(), "verified": facts})


class OpenTimestampsTimestamper:
    """Submits the digest to OTS calendars. The answer is a promise ("pending"); once the calendar has anchored it in
    Bitcoin (hours), `upgrade` fetches the rest, recomputes every step and stores a standard .ots file."""

    method = "opentimestamps"

    def __init__(self, calendars: list[str]):
        self.calendars = [c.rstrip("/") for c in calendars]

    def stamp(self, db: Session, seal_id: str, sha256_hex: str, at: str) -> tuple[str, dict]:
        # Calendars are run by others: they get SHA-256(value + random bytes), so nobody there learns the sealed value.
        return "pending", {"digest": sha256_hex, "nonce": secrets.token_hex(16), "calendars": self.calendars,
                           "calendar_responses_b64": {}}

    def upgrade(self, data: dict) -> tuple[str, dict]:
        if data.get("ots_b64"):
            return "complete", data
        digest, nonce = bytes.fromhex(data["digest"]), bytes.fromhex(data.get("nonce") or "")
        # The first steps of the proof: append the random bytes, then SHA-256 (proofs from before have none).
        first = b"\xf0" + ots.varint(len(nonce)) + nonce + b"\x08" if nonce else b""
        asked = hashlib.sha256(digest + nonce).digest() if nonce else digest
        answers = dict(data.get("calendar_responses_b64") or {})
        for cal in data.get("calendars") or self.calendars or list(answers):
            try:
                if cal not in answers:
                    resp = _transport("POST", f"{cal}/digest", asked, OTS_HEADERS)
                    ots.parse(resp, asked)
                    answers[cal] = base64.b64encode(resp).decode()
                found = ots.parse(base64.b64decode(answers[cal]), asked)
            except Exception:  # noqa: BLE001, S112 - one calendar down or answering badly must not block the others
                continue
            for att in found:
                try:
                    final = self._finish(cal, att)
                except Exception:  # noqa: BLE001, S112 - try the next attestation
                    continue
                if final is not None:
                    done = {"height": final.height, "merkle_root": ots.block_root(final.message), "calendar": cal}
                    file = ots.ots_file(digest, first + final.path, final.raw)
                    return "complete", _label({**_clean(data), "calendar_responses_b64": answers, "bitcoin": done,
                                               "ots_b64": base64.b64encode(file).decode()})
        return "pending", _label({**_clean(data), "calendar_responses_b64": answers})

    @staticmethod
    def _finish(cal: str, att: ots.Attestation) -> ots.Attestation | None:
        """The Bitcoin attestation at or behind `att`, with the whole path from what we asked; None while there is none."""
        if att.kind != "pending":
            return att if att.kind == "bitcoin" else None
        # The calendar files its answer under the commitment inside its first reply, not under our hash. The reply may
        # name another calendar (a pool address hands work on); only the well-known ones are followed.
        home = att.uri.rstrip("/") if KNOWN_CALENDAR.fullmatch(att.uri) else cal
        more = ots.parse(_transport("GET", f"{home}/timestamp/{att.message.hex()}", None, OTS_HEADERS), att.message)
        final = next((m for m in more if m.kind == "bitcoin"), None)
        return replace(final, path=att.path + final.path) if final else None


class SandboxTimestamper:
    """A labelled stand-in for local walks. Proves nothing and says so."""

    method = "sandbox"

    def stamp(self, db: Session, seal_id: str, sha256_hex: str, at: str) -> tuple[str, dict]:
        return "test", {"sandbox": True, "digest": sha256_hex, "at": at,
                        "note": "TEST TIMESTAMP. No outside authority saw this seal; this line proves nothing."}

    def upgrade(self, data: dict) -> tuple[str, dict]:
        return "test", data


def _calendars() -> list[str]:
    return [c.strip().rstrip("/") for c in os.environ.get("AGORA_SEAL_OTS_CALENDARS", "").split(",") if c.strip()]


def _sandbox_on() -> bool:
    from agora.core.config import get_settings

    return os.environ.get("AGORA_SEAL_SANDBOX_TIMESTAMP", "") == "1" and not get_settings().is_production


def configured_timestampers() -> list[Timestamper]:
    """Local chain always; external ones only when their env var is set."""
    out: list[Timestamper] = [LocalChainTimestamper()]
    tsa = os.environ.get("AGORA_SEAL_TSA_URL", "").strip()
    if tsa:
        out.append(RFC3161Timestamper(tsa))
    if _calendars():
        out.append(OpenTimestampsTimestamper(_calendars()))
    if _sandbox_on():
        out.append(SandboxTimestamper())
    return out


def timestamper_for(method: str) -> Timestamper | None:
    if method == "local_chain":
        return LocalChainTimestamper()
    if method == "rfc3161":
        return RFC3161Timestamper(os.environ.get("AGORA_SEAL_TSA_URL", ""))
    if method == "opentimestamps":
        return OpenTimestampsTimestamper(_calendars())
    return None
