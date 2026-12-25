"""Test clients for secure messages: real OpenPGP v6 keys, signatures and message packets built with pyca/cryptography,
so server tests need no fake keys. (openpgp-samples.json covers keys made by openpgp.js and GnuPG.)"""
from __future__ import annotations

import base64
import os
import time
from dataclasses import dataclass, field

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey

from agora.modules.securemsg import pgp, protocol, service
from tests.conftest import auth

URL = "/v1/securemsg"


def armor(kind: str, data: bytes) -> str:
    b = base64.b64encode(data).decode()
    lines = "\n".join(b[i:i + 64] for i in range(0, len(b), 64))
    return f"-----BEGIN PGP {kind}-----\n\n{lines}\n-----END PGP {kind}-----\n"


def packet(tag: int, body: bytes) -> bytes:
    return bytes([0xC0 | tag, 0xFF]) + len(body).to_bytes(4, "big") + body


def sub(kind: int, value: bytes) -> bytes:
    return bytes([len(value) + 1, kind]) + value


def key_body(alg: int, raw: bytes, created: int) -> bytes:
    return b"\x06" + created.to_bytes(4, "big") + bytes([alg]) + len(raw).to_bytes(4, "big") + raw


@dataclass
class PgpKey:
    """An Ed25519 + X25519 version 6 key. `extra` adds signed subpackets, `uid` a self-signed user id."""

    created: int = field(default_factory=lambda: int(time.time()) - 60)
    ends: int | None = None  # seconds after `created`
    uid: str | None = None
    extra: bytes = b""
    sign: Ed25519PrivateKey = field(default_factory=Ed25519PrivateKey.generate)
    enc: X25519PrivateKey = field(default_factory=X25519PrivateKey.generate)

    def __post_init__(self) -> None:
        self.primary = pgp.parse_public_key(key_body(pgp.ED25519, self.sign.public_key().public_bytes_raw(), self.created))
        self.sub = pgp.parse_public_key(key_body(pgp.X25519, self.enc.public_key().public_bytes_raw(), self.created))
        self.fpr = self.primary.fingerprint

    def signature(self, kind: int, data: bytes, subs: bytes = b"") -> bytes:
        hashed = sub(2, int(time.time()).to_bytes(4, "big")) + sub(33, b"\x06" + bytes.fromhex(self.fpr)) + subs
        part = bytes([6, kind, pgp.ED25519, 8]) + len(hashed).to_bytes(4, "big") + hashed
        salt = os.urandom(16)
        h = hashes.Hash(hashes.SHA256())
        h.update(salt + data + part + b"\x06\xff" + len(part).to_bytes(4, "big"))
        digest = h.finalize()
        return packet(2, part + bytes(4) + digest[:2] + b"\x10" + salt + self.sign.sign(digest))

    def packets(self) -> bytes:
        end = sub(9, self.ends.to_bytes(4, "big")) if self.ends else b""
        base = self.primary.hashed_form()
        out = packet(6, self.primary.body) + self.signature(0x1F, base, sub(27, b"\x03") + end + self.extra)
        if self.uid is not None:
            u = self.uid.encode()
            out += packet(13, u) + self.signature(0x13, base + b"\xb4" + len(u).to_bytes(4, "big") + u, sub(27, b"\x03"))
        return out + packet(14, self.sub.body) + self.signature(0x18, base + self.sub.hashed_form(), sub(27, b"\x0c") + end)

    def public(self) -> str:
        return armor("PUBLIC KEY BLOCK", self.packets())

    def prove(self, text: str) -> str:
        return armor("SIGNATURE", self.signature(0, text.encode()))


def pgp_message(recipients: int = 1, size: int = 400) -> str:
    """Random bytes in the packet layout of an encrypted message (the server can check no more than that)."""
    keys = b"".join(packet(1, b"\x06" + os.urandom(108)) for _ in range(recipients))
    return armor("MESSAGE", keys + packet(18, b"\x02" + os.urandom(size)))


class Phone:
    """One member's device talking to the API."""

    def __init__(self, client, user, key: PgpKey | protocol.Device | None = None) -> None:
        self.client, self.user, self.key = client, user, key or PgpKey()
        self.suite = "openpgp" if isinstance(self.key, PgpKey) else protocol.SUITE
        self.id = ""

    @property
    def fpr(self) -> str:
        return self.key.fpr if isinstance(self.key, PgpKey) else service.bundle_fingerprint(self.key.bundle())

    def post(self, path: str, body: dict):
        return self.client.post(URL + path, json=body, headers=auth(self.user))

    def prove(self, purpose: str, *parts: str) -> dict:
        c = self.post("/devices/challenge", {"purpose": purpose})
        assert c.status_code == 200, c.text
        text = service.statement(purpose, self.user.id, *parts, c.json()["nonce"])
        proof = self.key.prove(text) if isinstance(self.key, PgpKey) else self.key.sign(text.encode())
        return {"challenge_id": c.json()["challenge_id"], "proof": proof}

    def try_register(self, **over):
        key = {"openpgp_key": self.key.public()} if isinstance(self.key, PgpKey) else {"bundle": self.key.bundle()}
        r = self.post("/devices", {"suite": self.suite, **key, **self.prove("register", self.suite, self.fpr), **over})
        if r.status_code == 200:
            self.id = r.json()["device_id"]
            if isinstance(self.key, protocol.Device):
                self.key.device_id = self.id
        return r

    def register(self, **over) -> Phone:
        r = self.try_register(**over)
        assert r.status_code == 200, r.text
        return self

    def approve(self, other: Phone):
        return self.post("/devices/approve", {"device_id": other.id, "approver_device_id": self.id,
                                              **self.prove("approve", self.id, self.fpr, other.id, other.fpr)})

    def body(self, to: list[Phone], conv: str = "conv-abcdefgh", msg: str | None = None, **over) -> dict:
        return {"mode": "openpgp", "header": {"v": 2, "suite": "openpgp", "conv": conv, "msg": msg or os.urandom(11).hex()},
                "ciphertext": pgp_message(len(to)), "sender_device_id": self.id,
                "deliveries": [{"device_id": p.id} for p in to], **over}

    def send(self, to: list[Phone], conv: str = "conv-abcdefgh", msg: str | None = None, **over):
        return self.post("/messages", self.body(to, conv, msg, **over))

    def fetch(self, **over):
        return self.post("/inbox/fetch", {"device_id": self.id, **over})

    def items(self) -> list[dict]:
        r = self.fetch()
        assert r.status_code == 200, r.text
        return r.json()["items"]

    def keys_of(self, *users, **over) -> dict:
        r = self.post("/bundles/query", {"user_ids": [u.id for u in users], **over})
        assert r.status_code == 200, r.text
        return r.json()

    def me(self) -> list[dict]:
        return self.client.get(URL + "/devices/me", headers=auth(self.user)).json()["devices"]


def code(r) -> str:
    detail = r.json()["detail"]
    return detail["code"] if isinstance(detail, dict) else str(detail)
