"""Agreements and contributions with every other switchable module off: signing counts, only the time stamp is missing."""
from agora.core.groups import create_group
from tests.alone import only
from tests.ledger import test_agreements as flow


def test_an_agreement_is_signed_into_force_without_the_seal_module(client, db, make_user):
    a, b, c = make_user("Ada"), make_user("Bo"), make_user("Cy")
    g = create_group(db, "Lab", a.id, [b.id, c.id])
    db.commit()
    with only("ledger"):
        aid = flow._signed(client, (a, b, c, g), sections={"goals": "Finish by May"})
        seen = flow._get(client, b, f"agreements/{aid}")
        assert seen["active_version"] == 1 and seen["versions"][0]["seal_id"] is None
        assert "Finish by May" in flow._get(client, c, f"agreements/{aid}/versions/1/document")["content"]
