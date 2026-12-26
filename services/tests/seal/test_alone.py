"""Seals with every other switchable module off."""
from tests.alone import only
from tests.seal import test_member as member
from tests.seal import test_seal as flow

lab = member.lab


def test_sealing_opening_and_proofs_work_alone(client, db, make_user, lab):
    with only("seal"):
        flow.test_proof_bundle_verifies_offline(db, make_user)
        db.commit()  # the chain has one writer at a time until its transaction ends; the API below is the next writer
        member.test_two_of_three_opens_once_and_only_for_the_named(client, db, lab)
