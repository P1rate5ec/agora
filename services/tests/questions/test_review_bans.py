"""Review H1 (inert-ban escalation), M1 (legacy bans keep their place in the list)."""
from __future__ import annotations

from sqlalchemy import select

from agora.modules.moderation import api as mod_api
from agora.modules.moderation.models import Report
from agora.modules.questions.models import QuestionCommunityBan
from tests.conftest import auth
from tests.questions.helpers import answer, ask
from tests.questions.test_communities import C, join, live


def _ban(client, owner, pid):
    return client.post(f"{C}/kelp-lab/bans", json={"kind": "post", "target_id": pid, "reason": "x"}, headers=auth(owner))


def test_inert_ban_on_an_admins_anonymous_post_files_a_system_report_never_named_after_the_admin(client, db, make_user):
    owner, _ = live(client, make_user)
    coadmin, asker = make_user("CoAdmin"), make_user("Asker")
    join(client, coadmin)
    client.post(f"{C}/kelp-lab/admins", json={"user_id": coadmin.id}, headers=auth(owner))
    q = ask(client, asker, title="Who leaked the kelp tank results to the press?", community="kelp-lab")
    anon = answer(client, coadmin, q["id"], anonymous=True)["post_id"]
    mine_before = client.get("/v1/moderation/reports/mine", headers=auth(owner)).json()
    export_before = mod_api.export_user_data(db, owner.id)
    assert _ban(client, owner, anon).status_code == 201
    db.expire_all()
    rows = list(db.scalars(select(Report)))
    assert len(rows) == 1
    r = rows[0]
    assert r.reporter_id is None and r.source == "system" and r.target_user_id == coadmin.id
    assert r.target_kind == "question_post" and r.target_id == anon
    # the acting admin's own views are unchanged: nothing tells them the writer is an admin
    assert client.get("/v1/moderation/reports/mine", headers=auth(owner)).json() == mine_before
    assert mod_api.export_user_data(db, owner.id) == export_before
