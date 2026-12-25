"""One list of career stages for the API, the web, the mobile app and badges."""
import re
from pathlib import Path

import pytest
from sqlalchemy import text

from agora.modules.profile import api, stages
from tests.conftest import auth

ROOT = Path(__file__).resolve().parents[3]
BADGES = {"phd": "PhD student", "postdoc": "Postdoc", "faculty": "Faculty"}


def badges_for(client, make_user, db, stage):
    u = make_user("Real Name")
    assert client.patch("/v1/profile/me", headers=auth(u), json={"career_stage": stage, "fields": ["Physics"]}).status_code == 200
    body = {"pen_name": "Pen" + u.id[-10:], "show_badges": ["career", "industry"]}
    assert client.put("/v1/profile/persona", headers=auth(u), json=body).status_code == 200
    client.post(f"/v1/profile/persona/{u.id}/verify-career", headers=auth(make_user("Mod"), "moderator"))
    db.expire_all()
    return api.persona_for(db, u.id)["badges"]


@pytest.mark.parametrize("stage", list(stages.STAGES))
def test_every_stage_saves_and_badges(client, make_user, db, stage):
    got = badges_for(client, make_user, db, stage)
    if stage in BADGES:
        assert got == [f"{BADGES[stage]}, physics"]
    elif stage == "industry":
        assert got == ["Industry, physics", "Works in industry"] or got == ["Works in industry"]
    else:
        assert got == []


@pytest.mark.parametrize(("old", "new"), [("phd_student", "phd"), ("PhD student", "phd"), ("professor", "faculty")])
def test_old_values_are_mapped(client, make_user, db, old, new):
    u = make_user()
    r = client.patch("/v1/profile/me", headers=auth(u), json={"career_stage": old})
    assert r.json()["career_stage"] == new
    # a row written before the mapping existed reads the new value too
    db.execute(text("UPDATE profile_profiles SET career_stage = :v WHERE user_id = :u"), {"v": old, "u": u.id})
    db.commit()
    assert api.get_profile(db, u.id)["career_stage"] == new


def test_taxonomy_serves_the_same_list(client, make_user):
    r = client.get("/v1/profile/taxonomy?kind=career_stages&limit=100", headers=auth(make_user()))
    assert sorted(r.json()["items"]) == sorted(stages.STAGES)


def test_web_and_mobile_use_the_same_stages():
    web = (ROOT / "web/src/lib/careerStages.ts").read_text()
    listed = re.findall(r'"([a-z]+)"', web.split("CAREER_STAGES", 1)[1].split("]", 1)[0])
    assert listed == list(stages.STAGES)
    for lang in ("en", "fr"):
        messages = (ROOT / f"web/src/lib/i18n/{lang}.ts").read_text()
        assert all(f'"ob.career.{s}"' in messages for s in stages.STAGES), lang
    dart = (ROOT / "mobile/lib/agora/screens/onboarding.dart").read_text()
    mobile = re.findall(r"'([a-z]+)':", dart.split("const careerStages", 1)[1].split("};", 1)[0])
    assert mobile and set(mobile) <= set(stages.STAGES)


def test_labels():
    assert stages.label("phd_student") == "PhD" and stages.label("") == "" and stages.label("lab_manager") == "Lab manager"
