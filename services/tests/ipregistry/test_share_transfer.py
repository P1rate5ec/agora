"""ipregistry.api.record_transfer with `share_bps`: a deal moves exactly the signed part, once, and shares stay whole."""
import pytest

from agora.modules.ipregistry import api

SHA = "b" * 64


def _title(db, *owners):
    t = api.create_title(db, owners[0][0].id, "dataset", "Cores", SHA,
                         owners=[{"user_id": u.id, "name": "", "share_bps": bps} for u, bps in owners])
    for u, _ in owners[1:]:
        api.cosign_title(db, t["id"], u.id)
    return t["id"]


def _shares(db, tid):
    out = {o["user_id"]: o["share_bps"] for o in api.get_title(db, tid)["owners"]}
    assert sum(out.values()) == 10_000
    return out


def test_exactly_the_signed_part_moves_once_per_deal(db, make_user):
    seller, other, buyer = make_user(), make_user(), make_user()
    tid = _title(db, (seller, 6_000), (other, 4_000))
    first = api.record_transfer(db, tid, seller.id, buyer.id, "deal1", None, share_bps=2_500)
    assert first["share_bps"] == 2_500
    assert _shares(db, tid) == {seller.id: 3_500, other.id: 4_000, buyer.id: 2_500}
    again = api.record_transfer(db, tid, seller.id, buyer.id, "deal1", None, share_bps=2_500)
    assert again["event_id"] == first["event_id"] and _shares(db, tid)[buyer.id] == 2_500
    api.record_transfer(db, tid, seller.id, buyer.id, "deal2", None, share_bps=3_500)  # the rest: the seller is gone
    assert _shares(db, tid) == {other.id: 4_000, buyer.id: 6_000}


@pytest.mark.parametrize("bad", [0, -1, 6_001, 10_000, True, 12.5, "500"])
def test_a_share_nobody_holds_moves_nothing(db, make_user, bad):
    seller, other, buyer = make_user(), make_user(), make_user()
    tid = _title(db, (seller, 6_000), (other, 4_000))
    with pytest.raises(ValueError):
        api.record_transfer(db, tid, seller.id, buyer.id, "deal1", None, share_bps=bad)
    assert _shares(db, tid) == {seller.id: 6_000, other.id: 4_000}
    assert not api.get_title(db, tid)["transfers"]


def test_a_share_of_a_plain_record_cannot_change_hands(db, make_user):
    a, b = make_user(), make_user()
    rec = api.register(db, a.id, "dataset", "R", SHA, "CC-BY-4.0", None)
    with pytest.raises(ValueError):
        api.record_transfer(db, rec["id"], a.id, b.id, "deal1", None, share_bps=100)
