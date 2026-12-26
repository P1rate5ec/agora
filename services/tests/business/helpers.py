from datetime import timedelta

from agora.core.ids import utcnow
from tests.conftest import auth

BRIEF = {"category": "beta_testing", "title": "Test our protein tool",
         "body": "We need structural biologists to try a folding pipeline for two weeks.", "fields": ["Biology"]}
MESSAGE = "Would you try our folding pipeline for a week?"


def make_org(client, owner, kind="startup", name="Fold Labs", **extra):
    r = client.post("/v1/business/orgs", json={"name": name, "kind": kind, **extra}, headers=auth(owner))
    assert r.status_code == 201, r.text
    return r.json()


def set_plan(client, admin, slug, plan, cycle=None):
    r = client.post(f"/v1/business/admin/orgs/{slug}/plan", json={"plan": plan, "cycle": cycle},
                    headers=auth(admin, "admin"))
    assert r.status_code == 200, r.text
    return r.json()


def opt_in(client, user, cats=("beta_testing",)):
    r = client.put("/v1/business/me/optin", json={"categories": list(cats)}, headers=auth(user))
    assert r.status_code == 200, r.text


def post_brief(client, user, slug="fold-labs", **extra):
    r = client.post(f"/v1/business/orgs/{slug}/briefs", json={**BRIEF, **extra}, headers=auth(user))
    assert r.status_code == 201, r.text
    return r.json()["id"]


def intro(client, sender, slug="fold-labs", message=MESSAGE, category="beta_testing", **target):
    return client.post(f"/v1/business/orgs/{slug}/intros",
                       json={"category": category, "message": message, **target}, headers=auth(sender))


def join_by_link(client, owner, teammate, role="member", slug="fold-labs"):
    r = client.post(f"/v1/business/orgs/{slug}/invite-links", json={"role": role}, headers=auth(owner))
    assert r.status_code == 201, r.text
    r2 = client.post("/v1/business/invites/redeem", json={"code": r.json()["code"]}, headers=auth(teammate))
    assert r2.status_code == 200, r2.text
    return r.json()["seat_id"]


def later(days):
    return utcnow() + timedelta(days=days)
