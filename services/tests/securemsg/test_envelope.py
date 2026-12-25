"""The `agora-pgp/v2` envelope reference against the vectors the web client shares."""
import base64
import hashlib
import json
from pathlib import Path

import pytest

from agora.modules.securemsg import envelope
from agora.modules.securemsg.protocol import E2EError, canonical

HERE = Path(__file__).parent
V = json.loads((HERE / "agora-pgp-v2.json").read_text())
WEB_COPY = HERE.parents[2] / "web/src/lib/securemsg/__fixtures__/agora-pgp-v2.json"


@pytest.mark.parametrize("case", V["valid"], ids=lambda c: c["name"])
def test_encodes_and_decodes_byte_exact(case):
    raw = canonical(case["envelope"])
    if case["canonical"] is not None:
        assert raw.decode() == case["canonical"]
    padded = envelope.encode(case["envelope"])
    assert hashlib.sha256(raw).hexdigest() == case["canonical_sha256"]
    assert (len(padded), hashlib.sha256(padded).hexdigest()) == (case["padded_length"], case["padded_sha256"])
    assert envelope.decode(padded) == case["envelope"]


@pytest.mark.parametrize("case", V["bad_plaintext"], ids=lambda c: c["name"])
def test_refuses_anything_else(case):
    with pytest.raises(E2EError):
        envelope.decode(base64.b64decode(case["base64"]))


@pytest.mark.parametrize("case", V["received"], ids=lambda c: c["name"])
def test_received_checks(case):
    ctx = {**V["received_context"], **case["context"]}
    ctx["seen"] = {tuple(x) for x in ctx["seen"]}
    assert envelope.check_received(case["envelope"], **ctx) == case["expect"]


def test_body_length_is_hidden_within_a_bucket():
    good = V["valid"][0]["envelope"]
    sizes = {len(envelope.encode({**good, "body": "x" * n})) for n in range(1, 300)}
    assert sizes == {1024}


def test_build_sorts_and_refuses_bad_input():
    a, b, c = ({"user": u, "device": f"dev_{u}", "fpr": "A" * 64} for u in ("a", "b", "c"))
    kw = {"conv": "conv-abcdefgh", "msg": "m" * 22, "sender": a, "sent": 1_800_000_000_000}
    env = envelope.build(**kw, to=[c, b], body="hi", group={"title": "", "members": ["c", "b", "a"], "version": 1})
    assert [d["user"] for d in env["to"]] == ["b", "c"] and env["group"]["members"] == ["a", "b", "c"]
    with pytest.raises(E2EError):
        envelope.build(**kw, to=[b], body="x" * (envelope.MAX_BODY_BYTES + 1))
    assert len(envelope.encode(envelope.build(**kw, to=[b], body="\u0001" * 40_000))) == 262144  # JSON escapes grow it


def test_web_client_uses_the_same_vectors():
    if WEB_COPY.exists():
        assert WEB_COPY.read_bytes() == (HERE / "agora-pgp-v2.json").read_bytes()
