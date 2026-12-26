"""Look, then pay with only what it cannot do without: deals, the room that checks, and seals."""
from tests.alone import only
from tests.lookthenpay import test_flow as flow

notes = flow.notes


def test_the_whole_sale_needs_no_other_module(client, db, make_user, tmp_path, notes):
    with only("lookthenpay", "escrow", "neutralground", "seal"):
        flow.test_whole_story(client, db, make_user, tmp_path, notes)
