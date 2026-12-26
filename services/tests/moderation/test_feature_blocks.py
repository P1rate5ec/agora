"""Blocks in features outside the launch core that had no test of it (the core is in test_reach_matrix.py)."""
from __future__ import annotations

import pytest

from agora.modules.surveys.models import Survey, SurveyComment
from tests.conftest import auth


def _block(client, who, whom):
    assert client.post(f"/v1/moderation/blocks/{whom.id}", headers=auth(who)).status_code == 201


@pytest.mark.parametrize("blocker", ["reader", "writer"])
def test_a_blocked_persons_survey_comment_is_not_shown(client, db, make_user, blocker):
    owner, reader, writer = (make_user() for _ in range(3))
    s = Survey(owner_id=owner.id, title="Sleep", status="live", audience="agora", salt="s", review_status="approved")
    db.add(s)
    db.flush()
    db.add(SurveyComment(survey_id=s.id, author_id=writer.id, text="Nice study"))
    db.commit()
    url = f"/v1/surveys/{s.id}/comments"
    owner_sees = client.get(url, headers=auth(owner))
    assert owner_sees.status_code == 200 and "Nice study" in owner_sees.text
    pair = (owner, writer) if blocker == "reader" else (writer, owner)
    _block(client, *pair)
    assert "Nice study" not in client.get(url, headers=auth(owner)).text
    assert client.post(url, json={"text": "Hello again"}, headers=auth(writer)).status_code in (403, 404)


def test_a_blocked_person_cannot_be_named_in_a_human_hand_record(db, make_user):
    from agora.core.groups import add_member, create_group
    from agora.modules.humanhand import access

    a, b = make_user(), make_user()
    g = create_group(db, "Lab", a.id)
    add_member(db, g.id, b.id)
    db.flush()
    assert access.may_name(db, a.id, b.id, g.id)
    from agora.modules.moderation import service

    service.block(db, b.id, a.id)
    assert not access.may_name(db, a.id, b.id, g.id)
