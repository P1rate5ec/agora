"""Key and message checks against real output of openpgp.js and GnuPG (openpgp-samples.json, throwaway keys)."""
import json
import random
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from agora.modules.securemsg import pgp
from agora.modules.securemsg.pgpkeys import KeyRefused, check_message, check_public_key, verify_detached

from .helpers import PgpKey, armor, packet, pgp_message, sub

S = json.loads((Path(__file__).parent / "openpgp-samples.json").read_text())
NOW = datetime.now(UTC)
GOOD = [k for k in S["keys"] if not k.startswith("bad_")]


@pytest.mark.parametrize("name", GOOD)
def test_accepts_real_keys(name):
    k = check_public_key(S["keys"][name]["public"], NOW)
    assert k.fingerprint == S["keys"][name]["fpr"] and k.expires is None


def test_a_brought_key_keeps_its_fingerprint_without_its_names():
    k = S["keys"]["reformatted"]
    assert check_public_key(k["public"], NOW).fingerprint == k["original_fpr"]


@pytest.mark.parametrize("name", [n for n in S["proofs"]])
def test_proofs_by_real_programs(name):
    k = check_public_key(S["keys"][name]["public"], NOW)
    text = S["statement"].encode()
    assert verify_detached(k, S["proofs"][name], text, NOW)
    assert not verify_detached(k, S["proofs"][name], text + b"x", NOW)
    other = "v6_second" if name != "v6_second" else "v4_p256"
    assert not verify_detached(check_public_key(S["keys"][other]["public"], NOW), S["proofs"][name], text, NOW)


@pytest.mark.parametrize(("name", "code"), [
    ("bad_email", "key_has_identity"), ("bad_rsa2048", "weak_key"), ("bad_expired", "key_expired"),
    ("bad_expired_v4", "key_expired"), ("bad_revoked", "bad_key")])
def test_refuses_unusable_or_named_keys(name, code):
    with pytest.raises(KeyRefused) as e:
        check_public_key(S["keys"][name]["public"], NOW)
    assert e.value.code == code


def _code(key: PgpKey | str) -> str:
    with pytest.raises(KeyRefused) as e:
        check_public_key(key if isinstance(key, str) else key.public(), NOW)
    return e.value.code


def test_the_neutral_name_is_the_only_one():
    assert check_public_key(PgpKey(uid="Agora member").public(), NOW)
    for uid in ("Ada Example", "Agora member <ada@example.org>", "agora member", ""):
        assert _code(PgpKey(uid=uid)) == "key_has_identity"


def test_notes_links_and_comments_are_refused():
    assert _code(PgpKey(extra=sub(26, b"https://example.org/ada"))) == "key_has_identity"
    note = b"\x80\0\0\0\0\x10\0\x03name@example.org" + b"Ada"
    assert _code(PgpKey(extra=sub(20, note))) == "key_has_identity"
    assert _code(PgpKey(extra=sub(28, b"ada@example.org"))) == "key_has_identity"
    commented = PgpKey().public().replace("\n\n", "\nComment: Ada\n\n", 1)
    assert _code(commented) == "bad_key"


def test_third_party_signatures_photos_and_extra_keys_are_refused():
    key, friend = PgpKey(uid="Agora member"), PgpKey()
    uid = packet(13, b"Agora member")
    data = key.primary.hashed_form() + b"\xb4" + (12).to_bytes(4, "big") + b"Agora member"
    signed = key.packets().replace(uid, uid + friend.signature(0x10, data), 1)
    assert _code(armor("PUBLIC KEY BLOCK", signed)) == "bad_key"
    assert _code(armor("PUBLIC KEY BLOCK", key.packets() + packet(17, b"photo"))) == "key_has_identity"
    assert _code(armor("PUBLIC KEY BLOCK", key.packets() + friend.packets())) == "bad_key"


def test_a_key_whose_parts_were_swapped_is_refused():
    a, b = PgpKey(), PgpKey()
    mixed = a.packets().replace(packet(14, a.sub.body), packet(14, b.sub.body))
    assert _code(armor("PUBLIC KEY BLOCK", mixed)) == "bad_key"


def test_end_dates():
    assert _code(PgpKey(ends=3 * 86400)) == "key_expired"
    k = PgpKey(ends=30 * 86400)
    assert check_public_key(k.public(), NOW).expires == k.created + 30 * 86400
    future = PgpKey(created=int((NOW + timedelta(days=30)).timestamp()))
    assert _code(future) == "bad_key"


@pytest.mark.parametrize("junk", ["", "x", "not a key", armor("PUBLIC KEY BLOCK", b""), armor("PUBLIC KEY BLOCK", b"\xff" * 40),
                                  armor("MESSAGE", b"abc"), ("-----BEGIN PGP PUBLIC KEY BLOCK-----\n\nnot a key at all\n"
                                                            "-----END PGP PUBLIC KEY BLOCK-----")])
def test_junk_is_refused(junk):
    assert _code(junk) == "bad_key"


def test_damaged_input_never_crashes_the_reader():
    rng = random.Random(7)
    raw = pgp.dearmor(S["keys"]["v4_curve25519legacy"]["public"], "PUBLIC KEY BLOCK")
    msg = pgp.dearmor(S["messages"]["two_recipients"], "MESSAGE")
    for _ in range(600):
        b = bytearray(raw)
        for _ in range(rng.randint(1, 4)):
            b[rng.randrange(len(b))] = rng.randrange(256)
        cut = bytes(b[:rng.randint(1, len(b))]) if rng.random() < 0.3 else bytes(b)
        with pytest.raises(KeyRefused):
            check_public_key(armor("PUBLIC KEY BLOCK", cut), NOW)
        m = bytearray(msg)
        m[rng.randrange(300)] ^= 1 << rng.randrange(8)
        try:
            check_message(armor("MESSAGE", bytes(m)), 100)
        except pgp.PgpError:
            pass


def test_real_messages_and_what_is_not_one():
    assert {n: check_message(m, 100) for n, m in S["messages"].items()} == {
        "two_recipients": 2, "long": 1, "v4_recipient": 2}
    assert check_message(pgp_message(3), 100) == 3
    literal = packet(11, b"b\0\0\0\0\0hello plaintext")
    pkesk, data = packet(1, b"\x06" + bytes(108)), packet(18, b"\x02" + bytes(400))
    for bad in (S["password_message"], armor("MESSAGE", literal), armor("MESSAGE", pkesk), armor("MESSAGE", data),
                armor("MESSAGE", pkesk + data + literal), armor("MESSAGE", pkesk + literal), pgp_message(4)[:-40]):
        with pytest.raises(pgp.PgpError):
            check_message(bad, 100)
    with pytest.raises(pgp.PgpError):
        check_message(pgp_message(5), 3)
