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


def test_a_legacy_anonymous_ban_keeps_its_place_when_the_same_person_is_banned_by_name(client, db, make_user):
    from agora.modules.questions.models import QuestionPost

    owner, _ = live(client, make_user)
    secret, other, asker = make_user("Secret"), make_user("Other"), make_user("Asker")
    legacy = QuestionCommunityBan(slug="kelp-lab", user_id=secret.id, reason="old", banned_by=owner.id,
                                  from_anonymous=True)
    db.add(legacy)
    db.commit()

    def lst():
        return client.get(f"{C}/kelp-lab/bans", headers=auth(owner)).json()["items"]

    assert [(b["ban_id"], b["display_name"]) for b in lst()] == [(legacy.id, "Anonymous member")]
    q = ask(client, asker, title="Best light level for kelp juveniles?", community="kelp-lab")
    n_other = answer(client, other, q["id"], body="Other named answer here")["post_id"]
    assert _ban(client, owner, n_other).status_code == 201
    assert len(lst()) == 2
    p = QuestionPost(question_id=q["id"], author_id=secret.id, kind="answer", body="old named", anonymous=False)
    db.add(p)
    db.commit()
    r = _ban(client, owner, p.id)
    assert r.status_code == 201
    names = [b["display_name"] for b in lst()]
    assert len(names) == 3 and "Anonymous member" in names  # grows by exactly one, as for anyone else
    # lifting the new ban leaves the legacy one in force
    assert client.delete(f"{C}/kelp-lab/bans/{r.json()['ban_id']}", headers=auth(owner)).status_code == 204
    db.expire_all()
    assert db.get(QuestionCommunityBan, legacy.id) is not None
    assert len(lst()) == 2


def test_the_backfill_migration_chains_after_the_single_head():
    import importlib.util
    import pathlib

    path = pathlib.Path(__file__).parents[2] / "migrations/versions/e7c3a9d5b1f2_questions_backfill_ban_handles.py"
    spec = importlib.util.spec_from_file_location("mig_e7c3", path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.down_revision == "b8d2f0a4c3e5" and callable(mod.upgrade) and callable(mod.downgrade)
