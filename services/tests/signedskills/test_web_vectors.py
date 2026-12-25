"""The bytes the web signs are the bytes the server checks: web/src/lib/signedskills/__tests__/vectors.json is read by this
test and by the web's canonical.test.ts. Write it anew with `python -m tests.signedskills.test_web_vectors` in services/."""
from __future__ import annotations

import base64
import json
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from agora.modules.signedskills import crypto

FILE = Path(__file__).resolve().parents[3] / "web/src/lib/signedskills/__tests__/vectors.json"
CONTENT = {"name": "Übersicht \u007f \"x\"", "description": "line\nbreak\ttab \\ / \b\f\r", "changes": "", "instructions": "数据 😀 \u2028 é",
           "tools": [{"b": 1, "a": None, "\U0001f600": True, "\uffee": False, "A": [0, -5, 9007199254740991]}],
           "tests": [{"name": "t", "input": "q", "expect": {"contains": ["é"], "max_chars": 10}}], "version": 3, "skill_id": "s1"}


def vectors() -> dict:
    key = Ed25519PrivateKey.from_private_bytes(bytes(range(32)))
    pub = crypto.b64(key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw))
    sha = crypto.sha256_hex(CONTENT)
    st = crypto.statement("author", skill_id="s1", name=CONTENT["name"], version=3, author_id="u1", signer_id="u1", sha256=sha)
    proof = crypto.key_proof_message("u1", pub)
    return {"content": CONTENT, "canonical": crypto.canonical(CONTENT).decode(), "sha256": sha, "public_key": pub, "key_id": crypto.key_id(pub),
            "statement": st, "message_b64": crypto.b64(crypto.signature_message(st)), "signature": crypto.b64(key.sign(crypto.signature_message(st))),
            "key_proof_message_b64": crypto.b64(proof), "revocations_domain": crypto.REVOCATIONS_DOMAIN.decode()}


def test_vectors_shared_with_the_web():
    v = json.loads(FILE.read_text())
    assert v == vectors()
    assert crypto.verify_bytes(v["public_key"], v["signature"], base64.b64decode(v["message_b64"]))


if __name__ == "__main__":
    FILE.write_text(json.dumps(vectors(), indent=1) + "\n")
