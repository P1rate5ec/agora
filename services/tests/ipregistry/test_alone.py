"""The registry with every other switchable module off. A group title used to be refused with 403 while the rulebooks of
groups were off, although it has no need of one."""
import hashlib

from agora.core.groups import create_group
from agora.modules.ipregistry import api
from tests.alone import only
from tests.ipregistry import test_titles as flow

H = hashlib.sha256(b"weights").hexdigest()


def test_a_group_title_without_owners_works_without_rulebooks(db, make_user):
    a, b = make_user("A"), make_user("B")
    g = create_group(db, "Lab", a.id, [b.id])
    with only("ipregistry"):
        t = api.create_title(db, a.id, "model", "M", H, None, group_id=g.id)
        assert sum(o["share_bps"] for o in api.get_title(db, t["id"], a.id)["owners"]) == 10_000


def test_titles_disputes_and_transfers_work_alone(db, make_user):
    a, buyer = make_user(), make_user()
    with only("ipregistry"):
        flow.test_shares_must_sum_exactly(db, make_user)
        flow.test_dispute_uses_governance(db, make_user)
        t = api.create_title(db, a.id, "dataset", "D", flow.D)
        terms = api.attach_terms(db, t["id"], a.id, "commercial-field", field_of_use="oncology")
        assert terms["version"] == 1 and terms["seal_id"] is None  # no time stamp, everything else counts
        api.record_transfer(db, t["id"], a.id, buyer.id, "deal1", terms["id"])
        assert api.get_title(db, t["id"])["owners"][0]["user_id"] == buyer.id
