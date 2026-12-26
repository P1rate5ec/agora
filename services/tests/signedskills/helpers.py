from __future__ import annotations

import base64
from typing import Any

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from agora.modules.signedskills import crypto
from tests.conftest import auth

URL = "/v1/signedskills"
PKG: dict[str, Any] = {
    "name": "Lit review", "description": "summarise carefully", "instructions": "Always cite sources.", "tools": [],
    "tests": [{"name": "t1", "input": "summarise X", "expect": {"contains": ["cite"]}}]}


class Signer:
    """A member's key, held by the member only."""

    def __init__(self) -> None:
        self.k = Ed25519PrivateKey.generate()
        self.pub = base64.b64encode(self.k.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)).decode()

    def raw(self, message: bytes) -> str:
        return base64.b64encode(self.k.sign(message)).decode()

    def key_body(self, user_id: str) -> dict[str, str]:
        return {"public_key": self.pub, "proof": self.raw(crypto.key_proof_message(user_id, self.pub))}

    def sign(self, version: dict[str, Any], role: str = "author", signer_id: str = "") -> str:
        """Signs what the version shows (name, number, author, hash), not bytes the server hands over."""
        st = crypto.statement(role, skill_id=version["skill_id"], name=version["name"], version=version["version"],
                              author_id=version["author"]["id"], signer_id=signer_id or version["author"]["id"],
                              sha256=version["sha256"])
        return self.raw(crypto.signature_message(st))


def register(client, user, signer: Signer | None = None) -> Signer:
    s = signer or Signer()
    r = client.put(f"{URL}/keys/me", json=s.key_body(user.id), headers=auth(user))
    assert r.status_code == 200, r.text
    return s


def draft(client, author, pkg: dict[str, Any] = PKG, skill_id: str | None = None) -> dict[str, Any]:
    r = client.post(f"{URL}/skills", json={**pkg, "skill_id": skill_id}, headers=auth(author))
    assert r.status_code == 201, r.text
    return r.json()


def sign_and_test(client, author, signer: Signer, v: dict[str, Any]) -> dict[str, Any]:
    r = client.post(f"{URL}/versions/{v['version_id']}/sign", json={"signature": signer.sign(v)}, headers=auth(author))
    assert r.status_code == 200, r.text
    r = client.post(f"{URL}/versions/{v['version_id']}/test", headers=auth(author))
    assert r.status_code == 200, r.text
    return r.json()


def publish(client, author, pkg: dict[str, Any] = PKG, signer: Signer | None = None, skill_id: str | None = None):
    s = signer or register(client, author)
    return s, sign_and_test(client, author, s, draft(client, author, pkg, skill_id))


def install(client, user, version_id: str, kind: str, target_id: str):
    return client.post(f"{URL}/versions/{version_id}/install", json={"target_kind": kind, "target_id": target_id}, headers=auth(user))
