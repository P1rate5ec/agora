"""Block and content checks fail closed when the moderation module cannot be loaded, and a second tap on "buy"
returns the purchase that is already open."""
import builtins

import pytest
from fastapi import HTTPException

from agora.modules.lookthenpay import service


@pytest.fixture
def no_moderation(monkeypatch):
    real = builtins.__import__

    def fake(name, globals=None, locals=None, fromlist=(), level=0):
        if name == "agora.modules.moderation" or (name == "agora.modules" and "moderation" in (fromlist or ())):
            raise ImportError("moderation unavailable (test)")
        return real(name, globals, locals, fromlist, level)

    monkeypatch.setattr(builtins, "__import__", fake)


def _listing(db, seller):
    from agora.modules.lookthenpay.models import LtpListing

    row = LtpListing(seller_id=seller.id, title="Dataset", descriptor={}, assertions=[], artifact_sha256="a" * 64,
                     price_minor=1000, currency="USD")
    db.add(row)
    db.flush()
    return row


def test_purchase_refused_when_the_block_check_cannot_run(db, make_user, no_moderation):
    seller, buyer = make_user(), make_user()
    listing = _listing(db, seller)
    with pytest.raises(HTTPException) as e:
        service.start_purchase(db, listing.id, buyer.id)
    assert e.value.status_code == 503


def test_second_tap_returns_the_open_purchase(db, make_user):
    seller, buyer, other = make_user(), make_user(), make_user()
    listing = _listing(db, seller)
    a = service.start_purchase(db, listing.id, buyer.id)
    b = service.start_purchase(db, listing.id, buyer.id)
    c = service.start_purchase(db, listing.id, other.id)
    assert a.id == b.id and c.id != a.id


def test_vault_share_and_ideamarket_fail_closed(db, make_user, no_moderation):
    from agora.modules.ideamarket import service as im
    from agora.modules.surveys import service as sv
    from agora.modules.vault import service as vault

    a, b = make_user(), make_user()
    assert vault._is_blocked(db, a.id, b.id) is True
    with pytest.raises(HTTPException) as e:
        im.create_idea(db, a.id, "t", "teaser", "full text", ["physics"], None)
    assert e.value.status_code == 503
    with pytest.raises(HTTPException) as e:
        sv._check_text("hello")
    assert e.value.status_code == 503
