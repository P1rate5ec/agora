"""Reference for the signed OpenPGP message format `agora-pgp/v2` (README, "Message format"). Runs on members' devices;
the server never sees an envelope and never calls this. Tests and the web client share `agora-pgp-v2.json` vectors.

What is signed says which conversation, which message, who sent it from which key, every device it is for, when, until
when, and (in a group) the title and members, so none of that can be changed or reused elsewhere."""
from __future__ import annotations

import json
import re
from collections.abc import Collection, Mapping
from itertools import pairwise
from typing import Any

from .protocol import E2EError, canonical, pad, unpad

FORMAT = "agora-pgp/v2"
VERSION = 2
MAX_BODY_BYTES = 100_000
MAX_TITLE = 80
MAX_RECIPIENTS = 100
MAX_GROUP = 10
MIN_SENT = 1_704_067_200_000  # 2024-01-01T00:00:00Z
MINUTE, DAY = 60_000, 86_400_000
MAX_FUTURE, MAX_AGE, TOMBSTONE_DAYS = 5 * MINUTE, 31 * DAY, 32
_CONV = re.compile(r"[A-Za-z0-9_-]{8,64}")
_MSG = re.compile(r"[A-Za-z0-9_-]{8,64}={0,2}")
_ID = re.compile(r"[A-Za-z0-9_.:@-]{1,64}")
_FPR = re.compile(r"[0-9A-F]{40}|[0-9A-F]{64}")
KEYS = frozenset({"v", "t", "conv", "msg", "from", "to", "sent", "expires_at", "group", "body"})


def _str(v: Any, rx: re.Pattern[str]) -> bool:
    return isinstance(v, str) and rx.fullmatch(v) is not None


def _int(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= 2**53 - 1


def _party(v: Any) -> bool:
    return (isinstance(v, dict) and set(v) == {"user", "device", "fpr"} and _str(v["user"], _ID)
            and _str(v["device"], _ID) and _str(v["fpr"], _FPR))


def _well_formed(s: str) -> bool:
    try:
        s.encode()
        return True
    except UnicodeEncodeError:
        return False


def problem(env: Any) -> str | None:
    """Why `env` is not a valid envelope (shape and limits only), or None."""
    if not isinstance(env, dict) or set(env) != KEYS:
        return "fields"
    if not _int(env["v"]) or env["v"] != VERSION or env["t"] != FORMAT:
        return "version"
    if not _str(env["conv"], _CONV) or not _str(env["msg"], _MSG):
        return "ids"
    to = env["to"]
    if not _party(env["from"]) or not isinstance(to, list) or not 1 <= len(to) <= MAX_RECIPIENTS or not all(map(_party, to)):
        return "people"
    devices = [d["device"] for d in to]
    if any(a >= b for a, b in pairwise(devices)) or env["from"]["device"] in devices:
        return "people"
    sent, ends = env["sent"], env["expires_at"]
    if not _int(sent) or sent < MIN_SENT:
        return "time"
    if ends is not None and not (_int(ends) and sent + MINUTE <= ends <= sent + 365 * DAY):
        return "time"
    if p := _group_problem(env["group"], {env["from"]["user"], *(d["user"] for d in to)}):
        return p
    body = env["body"]
    if not isinstance(body, str) or not body.strip(" \t\r\n") or not _well_formed(body) or len(body.encode()) > MAX_BODY_BYTES:
        return "body"
    return None


def _group_problem(group: Any, users: set[str]) -> str | None:
    if group is None:
        return None if len(users) <= 2 else "group"
    if not isinstance(group, dict) or set(group) != {"title", "members", "version"}:
        return "group"
    title, members = group["title"], group["members"]
    if not isinstance(title, str) or len(title) > MAX_TITLE or not _well_formed(title):
        return "group"
    if not _int(group["version"]) or group["version"] < 1 or not isinstance(members, list):
        return "group"
    if not 2 <= len(members) <= MAX_GROUP or not all(_str(m, _ID) for m in members):
        return "group"
    if any(a >= b for a, b in pairwise(members)) or not users <= set(members):
        return "group"
    return None


def build(*, conv: str, msg: str, sender: Mapping[str, str], to: Collection[Mapping[str, str]], sent: int, body: str,
          expires_at: int | None = None, group: Mapping[str, Any] | None = None) -> dict[str, Any]:
    env = {"v": VERSION, "t": FORMAT, "conv": conv, "msg": msg, "from": dict(sender),
           "to": sorted((dict(d) for d in to), key=lambda d: d["device"]), "sent": sent, "expires_at": expires_at,
           "group": {**group, "members": sorted(group["members"])} if group is not None else None, "body": body}
    if p := problem(env):
        raise E2EError(f"bad envelope: {p}")
    return env


def encode(env: Mapping[str, Any]) -> bytes:
    """The exact bytes to sign and encrypt: u32be length, canonical JSON, zero padding to the smallest bucket."""
    if p := problem(dict(env)):
        raise E2EError(f"bad envelope: {p}")
    return pad(canonical(env))


def decode(padded: bytes) -> dict[str, Any]:
    """Strict inverse of `encode`: any other byte string for the same content is refused."""
    raw = unpad(padded)
    try:
        env = json.loads(raw.decode())
        same = canonical(env) == raw and pad(raw) == padded
    except (ValueError, RecursionError) as exc:
        raise E2EError("bad envelope: json") from exc
    if not same:
        raise E2EError("bad envelope: encoding")
    if p := problem(env):
        raise E2EError(f"bad envelope: {p}")
    return env


def check_received(env: Mapping[str, Any], *, header: Mapping[str, Any], sender_user_id: str, sender_device_id: str,
                   pinned_fpr: str, me: Mapping[str, str], now: int, seen: Collection[tuple[str, str]],
                   group_members: Collection[str] | None = None) -> str | None:
    """Why a decoded, signature-checked envelope must not be shown, or None. `pinned_fpr` is the key that verified the
    signature, from the reader's own pins. `group_members`: the joined members the reader knows for this conversation,
    None when it is a direct one. "expired" and "replay" are dropped quietly; the rest is reported to the member."""
    sender = env["from"]
    if (sender["user"], sender["device"], sender["fpr"]) != (sender_user_id, sender_device_id, pinned_fpr):
        return "sender"
    if env["conv"] != header.get("conv") or env["msg"] != header.get("msg"):
        return "header"
    if [dict(d) for d in env["to"] if d["device"] == me["device"]] != [dict(me)]:
        return "not_for_me"
    if (env["group"] is None) != (group_members is None):
        return "conversation"
    if group_members is not None and (sender["user"] not in group_members or me["user"] not in env["group"]["members"]):
        return "conversation"
    if not now - MAX_AGE <= env["sent"] <= now + MAX_FUTURE:
        return "time"
    if (sender["user"], env["msg"]) in seen:
        return "replay"
    if env["expires_at"] is not None and env["expires_at"] <= now:
        return "expired"
    return None
