"""The default (classic) ranking's goal rule: peer goals fit each other, mentors fit mentees."""

import pytest

from agora.modules.matching import network, ranking


@pytest.mark.parametrize(
    ("a", "b", "fits"),
    [
        (["collaborator"], ["co-author"], True),
        (["co-author"], ["study group"], True),
        (["collaborator"], ["collaborator"], True),
        (["mentor"], ["mentee"], True),
        (["mentor"], ["mentor"], False),
        (["mentee"], ["collaborator"], False),
        ([], ["mentor"], True),
        (["mentee", "co-author"], ["collaborator"], True),
    ],
)
def test_goals_compatible(a, b, fits):
    assert ranking.goals_compatible(a, b) is fits
    assert ranking.goals_compatible(b, a) is fits
    assert network.goals_compatible(a, b) is fits  # both rankers agree
