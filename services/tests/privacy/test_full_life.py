"""One member uses Agora feature after feature through its real routes, downloads their data, deletes their account.
Then the whole database, the chat and feed engines, the queues and the notifications are searched for what is left."""
from __future__ import annotations

import json

import pytest

from agora.core import release, sideeffects
from agora.core.models import User
from agora.modules.account import datamap
from tests.conftest import auth

from .sweep import traces

NAME, EMAIL = "Quenby Zephyrine Ott", "quenby.ott@example.org"
WORD = "zqmine"  # in every text the member writes
CARD = {"access_terms": "ask", "modality": "imaging", "size_bucket": "small"}


class Life:
    def __init__(self, client, db, make_user) -> None:
        self.client, self.db = client, db
        self.me = make_user(NAME, email=EMAIL, keycloak_sub="kc-quenby")
        self.pal, self.third = make_user("Pat Pal", keycloak_sub="kc-pal"), make_user("Thea Third", keycloak_sub="kc-third")
        self.uid = self.me.id

    def do(self, method: str, path: str, body: dict | None = None, who: User | None = None):
        r = self.client.request(method, f"/v1{path}", json=body, headers=auth(who or self.me))
        assert r.status_code < 300, f"{method} {path}: {r.status_code} {r.text[:300]}"
        return r.json() if r.content else None

    # ---- the features -------------------------------------------------------------------------------------------
    def profile(self) -> None:
        for step, data in (("basics", {"display_name": NAME, "bio": f"I study corals {WORD}", "languages": ["English"]}),
                           ("research", {"fields": ["Biology"], "methods": ["microscopy"], "topics": [f"corals {WORD}"]}),
                           ("open", {"open_questions": [f"Why do corals glow {WORD}?"]})):
            self.do("PUT", "/profile/onboarding", {"step": step, "data": data})
        self.do("PUT", "/profile/persona", {"enabled": True, "pen_name": "Quiet Coral"})
        self.do("PUT", "/avatars/me/mode", {"mode": "builder"})

    def people(self) -> None:
        self.do("POST", "/requests", {"to_user_id": self.pal.id, "note": f"Hello {WORD}"})
        got = self.do("GET", "/requests/incoming", who=self.pal)
        rows = got if isinstance(got, list) else got.get("items", got.get("requests", []))
        talk = self.do("POST", f"/requests/{rows[0]['id']}/accept", who=self.pal)["interview"]
        self.do("POST", f"/requests/interviews/{talk['id']}/rate", {"good_fit": True, "note": f"kind {WORD}"})
        self.do("POST", f"/requests/connections/{self.pal.id}/follow")
        self.do("POST", "/assists", {"receiver_id": self.pal.id, "text": f"Thank you for the slides {WORD}"})

    def groups(self) -> str:
        gid = self.do("POST", "/groups", {"name": "Reef lab", "member_ids": [self.pal.id], "ai_policy": "post"})["id"]
        self.do("POST", f"/groups/{gid}/links", {})
        self.do("POST", f"/groups/{gid}/invites", {"user_id": self.third.id})
        return gid

    def questions(self) -> None:
        q = self.do("POST", "/questions", {"title": f"Why do corals glow at night {WORD}?", "body": f"Details {WORD}"})
        q = q.get("question", q)
        self.do("POST", f"/questions/{q['id']}/posts", {"body": "Because of fluorescent proteins in the tissue.", "kind": "answer"},
                who=self.pal)
        theirs = self.do("POST", "/questions", {"title": "How deep can corals live in the sea?", "body": "Curious."}, who=self.pal)
        theirs = theirs.get("question", theirs)
        self.do("POST", f"/questions/{theirs['id']}/posts", {"body": f"Down to 6000 metres {WORD}", "kind": "answer"})
        self.do("PUT", f"/questions/{theirs['id']}/vote", {"value": 1})
        self.do("PUT", f"/questions/{theirs['id']}/save", {"on": True})
        hidden = self.do("POST", "/questions", {"title": f"Is my supervisor right about this {WORD}?", "body": "", "anonymous": True})
        assert hidden

    def feed(self) -> None:
        self.do("POST", "/feed/posts", {"text": f"A new reef map {WORD}"})
        self.do("POST", "/feed/dead-ends", {"title": f"Dye did not hold {WORD}", "body": f"Tried twice {WORD}"})

    def safety(self) -> None:
        self.do("POST", f"/moderation/mutes/{self.third.id}")
        self.do("POST", "/moderation/muted-words", {"phrase": f"spoiler {WORD}"})
        self.do("POST", "/moderation/reports", {"kind": "user", "target_id": self.third.id, "reason": "spam",
                                                "details": f"Sends ads {WORD}", "target_user_id": self.third.id})
        self.do("POST", "/moderation/reports", {"kind": "user", "target_id": self.uid, "reason": "spam", "details": "Odd.",
                                                "target_user_id": self.uid}, who=self.third)
        self.do("POST", "/support/tickets", {"subject": f"Help {WORD}", "body": f"It broke {WORD}", "category": "bug"})
        self.do("POST", "/support/feedback", {"rating": 5, "text": f"Lovely {WORD}"})

    def ai(self, gid: str) -> None:
        self.do("PUT", "/agents/settings", {"ai_opt_in": True})
        self.do("POST", "/agents/personal/brief", {"period": "day"})
        self.do("POST", f"/agents/groups/{gid}/assistant", {"enabled": True})
        self.do("POST", f"/agents/groups/{gid}/ask", {"text": f"What is a polyp {WORD}?"})
        agent = self.do("POST", "/byoagent/agents", {"name": f"My helper {WORD}", "description": f"Reads {WORD}"})
        assert agent

    def later_features(self, gid: str) -> None:
        self.do("POST", "/missingpiece/requests", {"title": f"Need a reef sampler {WORD}", "description": f"For May {WORD}",
                                                   "skills": ["diving"]})
        self.do("POST", f"/datafinder/groups/{gid}/cards", {**CARD, "conditions": f"Ask first {WORD}"})
        self.do("POST", "/datafinder/search", {"text": f"reef images {WORD}"}, who=self.me)
        self.do("POST", "/tickles", {"group_id": gid, "title": f"Reef of glass {WORD}", "premise": f"What if {WORD}"})
        self.do("POST", "/favorloops/items", {"kind": "offer", "title": f"I can dive {WORD}", "description": f"Weekends {WORD}"})
        self.do("POST", "/ledger/contributions", {"group_id": gid, "kind": "data", "subject_id": "reef-1",
                                                  "description": f"Counted fish {WORD}"})
        p = self.do("POST", f"/governance/groups/{gid}/proposals", {"action": "custom", "payload": {}, "title": "Buy a boat"})
        self.do("POST", f"/governance/proposals/{p['id']}/vote", {"choice": "yes"})


FEATURES_AT_LAUNCH = ("profile", "people", "questions", "feed", "safety")


@pytest.fixture
def every_module(monkeypatch):
    monkeypatch.setenv("AGORA_FEATURES_ENABLED", "all")
    monkeypatch.setenv("AGORA_PAYMENTS_ACTIVATED", "1")
    release.reload()
    yield
    release.reload()


def _allowed() -> set[tuple[str, str]]:
    """(table, column) the data map says stays, with its reason."""
    out = set()
    for table, d in datamap.tables().items():
        out |= {(table, c) for c, how in d["people"].items() if how["on_delete"].startswith("keep")}
        out |= {(table, c) for c, how in d["text"].items() if how.startswith("keep")}
    return out


def test_a_whole_life_leaves_only_what_the_data_map_says(client, db, make_user, chat, social, every_module):
    from agora.modules.security import keycloak

    admin = keycloak.FakeKeycloakAdmin(seed=False)
    keycloak.set_admin(admin)
    try:
        life = Life(client, db, make_user)
        for name in FEATURES_AT_LAUNCH:
            getattr(life, name)()
        gid = life.groups()
        life.ai(gid)
        life.later_features(gid)
        zulip, feed = life.me.zulip_user_id, life.me.mastodon_account_id

        export = life.do("POST", "/account/export")
        text = json.dumps(export, ensure_ascii=False)
        assert export["errors"] == {} and NAME in text and EMAIL in text
        missing = [w for w in ("I study corals", "Hello", "kind", "Thank you for the slides", "Why do corals glow at night",
                               "Down to 6000 metres", "Is my supervisor right", "Dye did not hold", "Sends ads", "It broke",
                               "Lovely", "Need a reef sampler", "I can dive", "Counted fish", "Buy a boat", "Quiet Coral")
                   if w not in text]
        assert not missing, f"not in the export: {missing}"

        r = client.request("DELETE", "/v1/account/me", params={"now": True}, headers=auth(life.me))
        assert r.status_code < 300, r.text
        db.expire_all()
        sideeffects.drain(db)
        db.commit()

        assert chat.called("deactivate_user") and "Deleted user" in str(chat.called("update_profile")[-1])
        assert ((feed,), {}) in social.called("delete_account") and "kc-quenby" in admin.deleted
        assert zulip
        left = {(t.table, t.column, t.needle, t.value[:80]) for t in traces(db, [life.uid, NAME, "Quenby", EMAIL, WORD, "Quiet Coral"])}
        surprises = sorted(x for x in left if (x[0], x[1]) not in _allowed())
        assert not surprises, "still in the database:\n" + "\n".join(map(str, surprises))
        assert client.get("/v1/account/me", headers=auth(life.me)).status_code in (401, 403)
    finally:
        keycloak.set_admin(None)
