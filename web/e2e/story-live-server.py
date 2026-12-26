"""The real API for `story.live.mjs`, with scripted stand-ins for the two outside services the story features need
(the language model and the literature search). Never for deployment: it refuses any database whose name does not
start with "walk" and any environment but dev.

    cd services && PYTHONPATH=$PWD .venv/bin/python ../web/e2e/story-live-server.py --port 8115

Control routes, used only by the walk (no /v1 prefix):
    POST /walk/seed            wipes the walk's own rows, creates the people and groups, returns their ids
    POST /walk/mode {...}      search: on | none | down | off;  llm: on | down
    POST /walk/daily           the worker's daily Folklore job, run exactly as the worker runs it
    POST /walk/minute          a minute passes for the model gateway's per-minute limit
    POST /walk/age {days}      moves the Folklore votes into the past
    GET  /walk/posts           what the feed holds;  GET /walk/llm  what the model was asked
"""
from __future__ import annotations

import argparse
import json
import re
from datetime import timedelta
from typing import Any

import uvicorn
from fastapi import Body, FastAPI, HTTPException
from sqlalchemy import delete, select, update
from sqlalchemy.engine import make_url

from agora.core import bridge, groups, llm, release
from agora.core.config import get_settings
from agora.core.db import session_factory
from agora.core.ids import utcnow
from agora.core.models import JobRun, User

MODE = {"search": "on", "llm": "on"}

WORKS = [
    {"id": "W9000000001", "doi": "https://doi.org/10.5555/walk.percolation", "year": 2011, "field": "Physics and Astronomy",
     "title": "Percolation thresholds in sparse random networks with correlated bonds",
     "abstract": "We show how a few links hold a sparse network together and when removing them breaks it apart.",
     "authors": [{"name": "First Author", "corresponding": False},
                 {"name": "R. Example", "orcid": "https://orcid.org/0000-0002-1825-0097",
                  "openalex_id": "https://openalex.org/A5000000001", "corresponding": True}]},
    {"id": "W9000000002", "doi": None, "year": 1998, "field": "Mathematics",
     "title": "Algebraic connectivity and the removal of bridging vertices",
     "abstract": "A spectral measure of how quickly a graph falls apart when single vertices are taken out.",
     "authors": [{"name": "S. Sample", "openalex_id": "https://openalex.org/A5000000002", "corresponding": False}]},
    {"id": "W9000000003", "doi": "10.5555/walk.own", "year": 2020, "field": "Environmental Science",
     "title": "Fungal networks under drought (the member's own field: must never be suggested)", "abstract": "", "authors": []},
]
PROBLEMS = [
    {"problem": "Predicting when a network of soil fungi stops carrying water as links dry out", "method": "network analysis"},
    {"problem": "Finding the few connections whose loss splits a community", "method": "removal experiments"},
]


class Search:
    """The literature search, as good or bad as the walk wants it."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    @property
    def offline(self) -> bool:
        return MODE["search"] == "off"

    def search(self, query: str, exclude_fields: list[str], limit: int = 10) -> list[dict[str, Any]]:
        self.calls.append(query)
        if MODE["search"] == "down":
            raise RuntimeError("scripted outage")
        return [] if MODE["search"] == "none" else WORKS[:limit]


def _model(system: str, messages: list[dict[str, str]]) -> str:
    if MODE["llm"] == "down":
        raise RuntimeError("scripted outage")
    text = messages[-1]["content"]
    if "extract research problems" in system:
        return json.dumps({"problems": PROBLEMS})
    if "field-independent search queries" in system:
        return json.dumps({"rewrites": [
            {"n": 1, "queries": ["loss of connectivity when edges are removed from a sparse graph"]},
            {"n": 2, "queries": ["vertices whose removal disconnects a graph"]}]})
    if "solved the same underlying problem" in system:
        why = "What you call {}, they call {}. They know the point at which the whole falls apart."
        return json.dumps({"picks": [
            {"n": 1, "id": "W0000000000", "your_term": "x", "their_term": "y", "explanation": "An invented paper."},
            {"n": 1, "id": "W9000000001", "your_term": "drying out", "their_term": "bond percolation",
             "explanation": why.format("drying out", "removing edges")},
            {"n": 2, "id": "W9000000002", "your_term": "key connection", "their_term": "cut vertex",
             "explanation": why.format("a key connection", "a cut vertex")}]})
    if "true story behind a research paper" in system:
        out = []
        for ref, day, who, label in re.findall(r"^(T\d+) \| (\S+) \| (.*?) \| (.*)$", text, re.M):
            subject = who if who != "-" else "The group"
            out.append({"text": f"{subject} added to the record: {label[:200].rstrip('.')}.", "refs": [ref]})
        out.append({"text": "In 1887 the group won a prize.", "refs": ["T1"]})
        out.append({"text": "Everyone was thrilled.", "refs": []})
        return "Here is the story:\n" + json.dumps(out)
    return "[scripted model]"


def _session():
    return session_factory()()


def _wipe(db) -> None:
    from agora.modules.agents.models import AgentSettings
    from agora.modules.folklore.models import FolkloreReport, Review, Statement
    from agora.modules.integrations.models import IntegrationWork
    from agora.modules.makingof.models import MakingofOptIn, MakingofStory
    from agora.modules.moderation.models import RateEvent
    from agora.modules.profile.models import Profile
    from agora.modules.rosetta.models import RosettaConsent, RosettaFeedback, RosettaReport

    for table in (FolkloreReport, Review, Statement, IntegrationWork, MakingofOptIn, MakingofStory, RateEvent, Profile,
                  RosettaConsent, RosettaFeedback, RosettaReport, AgentSettings):
        db.execute(delete(table))
    db.execute(update(User).values(status="deactivated"))


def _seed(db) -> dict[str, Any]:
    from agora.modules.feed import deadends
    from agora.modules.integrations.models import IntegrationWork
    from agora.modules.ledger import api as ledger
    from agora.modules.matching import api as matching
    from agora.modules.profile.models import Profile
    from agora.modules.publishing import manuscripts

    _wipe(db)
    ids: dict[str, Any] = {}

    def person(key: str, name: str, **profile: Any) -> str:
        n = len(ids) + 1
        u = User(display_name=name, email=f"{key}-{utcnow().timestamp()}@example.org", zulip_user_id=f"z-{key}",
                 mastodon_account_id=f"ma-{key}", adult_confirmed=True, age_checked=True, orcid=f"0000-0002-0000-{n:04d}")
        db.add(u)
        db.flush()
        db.add(Profile(user_id=u.id, display_name=name, visibility={"display_name": "public", "fields": "public", "topics": "public"},
                       onboarding={"current": "links", "skipped": [], "finished_at": utcnow().isoformat()}, **profile))
        db.flush()
        ids[key] = u.id
        return u.id

    ada = person("ada", "Ada Quill", fields=["Environmental Science"], methods=["Network analysis"], topics=["soil fungi"],
                 bio="I study how fungal networks in soil respond to drought.",
                 open_questions=["When does a fungal network stop carrying water?"])
    bea = person("bea", "Bea Marsh", fields=["Environmental Science"], topics=["drought"], bio="Field ecologist.")
    cy = person("cy", "Cy Rowan", fields=["Environmental Science"], topics=["soil"], bio="Soil chemist.")
    person("lee", "Lee Vance", fields=["Mathematics"], topics=["graph theory"], bio="I study graphs.")
    person("newcomer", "Noor Finch")
    person("outsider", "Olu Stone", fields=["History"], bio="Historian.")
    person("staff", "Sam Ward")

    # Folklore: a writer and eight insiders, each with one verified work. Six and seven wrote theirs together.
    for i in range(9):
        key = "writer" if i == 0 else f"in{i}"
        uid = person(key, f"{'Wren Insider' if i == 0 else 'Insider ' + 'ABCDEFGH'[i - 1]}")
        shared = "10.5555/walk.shared" if i in (6, 7) else f"10.5555/walk.grid{i}"
        db.add(IntegrationWork(user_id=uid, source="orcid", external_id=f"walk-{i}", doi=shared, year=2020 + i % 5,
                               title=f"Grid preparation for cryo-electron tomography, part {i}",
                               topics=[{"name": "Cryo-electron tomography", "field": "Structural Biology"}],
                               coauthor_keys=[], unverified=False))

    g = groups.create_group(db, "Drought Lab", ada, [bea, cy], ai_policy="read")
    solo = groups.create_group(db, "Empty Room", ada, [])
    ms_id = None
    if release.is_running("publishing"):  # both are off when one feature is walked alone (scripts/feature_alone.sh)
        ms = manuscripts.create(db, ada, g.id, "Fungal networks fail suddenly under drought", abstract="",
                                content="# Fungal networks\n\nFirst draft.")
        manuscripts.add_version(db, ms.id, bea, "# Fungal networks\n\nSecond draft with field data.", "Field data added")
        ms_id = ms.id
    if release.is_running("ledger"):
        today, subject = utcnow().date(), (ms.ledger_subject_id or ms.id) if ms_id else "soil-cores"
        ledger.log_contribution(db, g.id, subject, ada, "idea", "Suggested that the network fails all at once", on=today - timedelta(days=90))
        ledger.log_contribution(db, g.id, subject, bea, "data", "Collected 40 soil cores from three plots", on=today - timedelta(days=60))
    dead = deadends.create(db, bea, "Dye tracing did not work in clay", "The dye bound to the clay.", [], "private")
    for n in range(55):  # a busy board: the member's own dead end is far from the newest
        deadends.create(db, ids["outsider"], f"Public dead end {n}", "Nothing happened.", [], "public")
    matching.refresh_fingerprint(db, ids["lee"])  # what a saved profile does
    ids |= {"group": g.id, "empty_group": solo.id, "manuscript": ms_id, "dead_end": dead.id}
    db.commit()
    return ids


def build() -> FastAPI:
    s = get_settings()
    name = make_url(s.database_url).database or ""
    if s.env != "dev" or not name.startswith("walk"):
        raise SystemExit(f"refusing to run: needs AGORA_ENV=dev and a database named walk*, not {name!r}")
    from agora.main import create_app
    from agora.modules.rosetta import search

    app = create_app()
    client = Search()
    search.set_client(client)
    model = llm.FakeLLM(responder=_model)
    llm.set_llm(model)

    @app.post("/walk/seed")
    def seed() -> dict[str, Any]:
        MODE.update(search="on", llm="on")
        with _session() as db:
            return _seed(db)

    @app.post("/walk/mode")
    def mode(body: dict[str, str] = Body()) -> dict[str, str]:
        if set(body) - set(MODE):
            raise HTTPException(400, "unknown mode")
        MODE.update(body)
        return MODE

    @app.post("/walk/daily")
    def daily() -> dict[str, Any]:
        from agora import worker

        with _session() as db:  # due again
            db.execute(delete(JobRun).where(JobRun.name == "folklore.run_maintenance"))
            db.commit()
        return {"ran": str(worker.run_pass(utcnow(), selection=worker.Selection.build(["folklore.run_maintenance"], [])))}

    @app.post("/walk/minute")
    def minute() -> dict[str, bool]:
        """A minute goes by for the model gateway, which allows each member six calls a minute."""
        from agora.modules.agents.models import Usage

        with _session() as db:
            for u in db.scalars(select(Usage)):
                u.created_at = u.created_at - timedelta(minutes=1)
            db.commit()
        return {"ok": True}

    @app.post("/walk/age")
    def age(body: dict[str, int] = Body()) -> dict[str, int]:
        from agora.modules.folklore.models import Review

        with _session() as db:
            for r in db.scalars(select(Review).where(Review.voted_at.is_not(None))):
                r.voted_at = r.voted_at - timedelta(days=body["days"])
            db.commit()
        return body

    @app.get("/walk/posts")
    def posts() -> list[dict[str, Any]]:
        return bridge.get_social_bridge().statuses  # type: ignore[attr-defined]

    @app.get("/walk/llm")
    def asked() -> dict[str, Any]:
        return {"model": len(model.calls), "searches": client.calls,
                "text": "\n".join(m["content"] for c in model.calls for m in c["messages"])}

    return app


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--port", type=int, default=8115)
    uvicorn.run(build(), host="127.0.0.1", port=ap.parse_args().port, log_level="warning")
