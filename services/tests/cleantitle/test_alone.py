"""The source check with only the registry it reads."""
from tests.alone import only
from tests.cleantitle import test_cleantitle as flow


def test_the_check_works_with_the_registry_alone(db, make_user):
    with only("cleantitle", "ipregistry"):
        flow.test_clean_warnings_and_externals(db, make_user)
        flow.test_cycle_safe_and_depth_limited(db, make_user)
        flow.test_expired_and_field(db, make_user)
