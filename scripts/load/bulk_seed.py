"""Fill a THROWAWAY Postgres with launch-size data in a few minutes, by writing rows directly (scripts/load/seed.py goes
through the API and is too slow for this). Refuses a database that already has members, or one that is not local.

    PYTHONPATH=services AGORA_FEATURES_ENABLED=launch AGORA_DATABASE_URL=postgresql+psycopg://...@127.0.0.1/... \\
      python scripts/load/bulk_seed.py --users 5000 --posts 50000 --questions 10000 --notifications 100000 --groups 500

Fingerprints are built by the real code. Writes the member ids to --out for load.py and measure.py.
"""
from __future__ import annotations

import argparse
import json
import random
import time
from datetime import timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import func, insert, select, text

R = random.Random(11)
TAXONOMY = Path(__file__).resolve().parents[2] / "services/agora/modules/profile/data/taxonomy.json"


def put(db: Any, model: Any, rows: list[dict[str, Any]], size: int = 2000) -> None:
    for i in range(0, len(rows), size):
        db.execute(insert(model), rows[i:i + size])
    db.commit()
    print(f"  {model.__tablename__}: {len(rows)}", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    for name, n in (("users", 5000), ("posts", 50000), ("questions", 10000), ("notifications", 100000), ("groups", 500)):
        ap.add_argument(f"--{name}", type=int, default=n)
    ap.add_argument("--out", default="/tmp/agora-load-users.json")
    a = ap.parse_args()

    from agora.core.config import get_settings
    from agora.core.db import session_factory
    from agora.core.embeddings import signature
    from agora.core.ids import new_id, utcnow
    from agora.core.models import Group, GroupMember, User
    from agora.main import load_modules

    if urlsplit(get_settings().database_url).hostname not in ("127.0.0.1", "localhost"):
        raise SystemExit("bulk_seed only writes to a database on this machine")
    load_modules()
    from agora.modules.avatars.models import AvatarsAvatar
    from agora.modules.chat.models import ReadMarker
    from agora.modules.feed.models import FeedPost
    from agora.modules.feed.vectors import vector_of
    from agora.modules.integrations.models import IntegrationConnection, IntegrationWork
    from agora.modules.matching import fingerprint
    from agora.modules.matching.models import Saved
    from agora.modules.moderation.models import Block
    from agora.modules.notifications.models import NotificationItem
    from agora.modules.profile.models import Profile
    from agora.modules.profile.stages import STAGES
    from agora.modules.questions import ranking
    from agora.modules.questions.models import (
        Question,
        QuestionCommunity,
        QuestionCommunityJoin,
        QuestionFollow,
        QuestionPost,
        QuestionVote,
    )
    from agora.modules.reputation.models import ReputationCredit, ReputationSettings
    from agora.modules.requests.models import Connection, ConnectRequest, pair_key

    tax = json.loads(TAXONOMY.read_text())
    now = utcnow()
    db = session_factory()()
    if db.scalar(select(func.count()).select_from(User)):
        raise SystemExit("this database already has members: use an empty one")
    t0 = time.monotonic()
    ago = lambda days: now - timedelta(seconds=R.random() * days * 86400)
    pick = lambda k, n: R.sample(tax[k], n)
    words = [w for k in ("topics", "methods") for w in tax[k]]
    sentence = lambda: " ".join(R.choice(words).lower() for _ in range(5))

    users = [f"ld_{i:05d}" for i in range(a.users)]
    orcid = {u: f"0000-0001-{i // 10000:04d}-{i % 10000:04d}" for i, u in enumerate(users)}
    put(db, User, [{"id": u, "keycloak_sub": f"kc-{u}", "display_name": f"Load Member {i}", "email": f"{u}@example.org",
                    "orcid": orcid[u], "zulip_user_id": f"z{u}", "mastodon_account_id": f"m{u}", "adult_confirmed": True,
                    "age_checked": True, "created_at": ago(300)} for i, u in enumerate(users)])
    put(db, Profile, [{"user_id": u, "display_name": f"Load Member {i}", "fields": pick("fields", 2),
                       "bio": f"I work on {sentence()} and {sentence()}.", "methods": pick("methods", 3),
                       "topics": pick("topics", 3), "career_stage": R.choice(list(STAGES)),
                       "goals": ["collaborator", "co-author"], "languages": ["English"],
                       "open_questions": [f"How do we make {R.choice(tax['topics']).lower()} reproducible?"]}
                      for i, u in enumerate(users)])
    put(db, IntegrationConnection, [{"user_id": u, "source": "orcid", "account_id": orcid[u], "consent_at": now,
                                     "last_sync": now, "unverified": False} for u in users])
    works = []
    for i, u in enumerate(users):
        lab = i // 12
        for w in range(5):
            others = [orcid[users[(lab * 12 + R.randrange(30)) % a.users]] for _ in range(3)] + [f"a{R.randrange(20000)}"]
            works.append({"user_id": u, "source": "orcid", "external_id": f"w{w}", "title": f"On {sentence()}",
                          "abstract": f"{sentence()}. {sentence()}. {sentence()}.", "year": 2018 + w,
                          "topics": [{"name": R.choice(tax["topics"]), "field": R.choice(tax["fields"])}],
                          "coauthor_keys": [orcid[u], *others], "unverified": False})
    put(db, IntegrationWork, works)
    put(db, AvatarsAvatar, [{"user_id": u} for u in users[::2]])
    put(db, ReputationSettings, [{"user_id": u, "rank_visibility": "public"} for u in users[::2]])
    put(db, ReputationCredit, [{"user_id": R.choice(users), "amount": 5, "source_event": "seed", "source_key": f"seed{i}",
                                "requested": 5, "created_at": ago(200)} for i in range(a.users * 6)])

    groups = [{"id": new_id(), "name": f"{R.choice(tax['topics'])} group {g}", "description": sentence(),
               "zulip_channel_id": f"ch{g}", "created_by": users[g % a.users], "created_at": ago(200)}
              for g in range(a.groups)]
    put(db, Group, groups)
    members: dict[tuple[str, str], str] = {(g["id"], g["created_by"]): "admin" for g in groups}
    for u in users:
        for g in R.sample(groups, 6):
            members.setdefault((g["id"], u), "member")
    put(db, GroupMember, [{"group_id": g, "user_id": u, "role": r, "joined_at": ago(100)} for (g, u), r in members.items()])
    put(db, ReadMarker, [{"user_id": u, "conversation_id": next(x["zulip_channel_id"] for x in groups if x["id"] == g),
                          "message_id": "1040"} for (g, u) in list(members)[:5000]])

    pairs = {tuple(sorted(R.sample(users, 2))) for _ in range(a.users * 10)}
    conn, rest = list(pairs)[:a.users * 8], list(pairs)[a.users * 8:]
    put(db, Connection, [{"user_a": x, "user_b": y, "created_at": ago(100)} for x, y in conn])
    put(db, ConnectRequest, [{"from_user_id": x, "to_user_id": y, "note": f"Hello, {sentence()}", "status": "pending",
                              "pair_key": pair_key(x, y), "created_at": ago(30)} for x, y in rest])
    put(db, Saved, [{"user_id": x, "other_id": y} for x, y in {tuple(R.sample(users, 2)) for _ in range(a.users * 3)}])
    put(db, Block, [{"blocker_id": x, "blocked_id": y}
                              for x, y in {tuple(R.sample(users, 2)) for _ in range(a.users // 5)}])

    texts = [f"Notes on {sentence()}: {sentence()}." for _ in range(3000)]
    vectors, sig = [vector_of(t) for t in texts], signature()
    posts = []
    for i in range(a.posts):
        k, u = R.randrange(len(texts)), R.choice(users)
        posts.append({"status_id": str(10_000_000 + i), "account_id": f"m{u}", "user_id": u, "text": texts[k],
                      "posted_at": now - timedelta(seconds=(a.posts - i) * 60), "embedding": vectors[k], "embed_sig": sig})
    put(db, FeedPost, posts, 1000)

    slugs = [ranking.slug(f) for f in tax["fields"]]
    put(db, QuestionCommunity, [{"slug": s, "name": f, "status": "approved", "fields": [f], "member_count": 100}
                                for s, f in zip(slugs, tax["fields"], strict=True)])
    put(db, QuestionCommunityJoin, [{"slug": s, "user_id": u} for u in users for s in R.sample(slugs, 2)])
    qs = []
    for _ in range(a.questions):
        made, score = ago(300), R.randrange(30)
        qs.append({"id": new_id(), "author_id": R.choice(users), "title": f"How does {sentence()} work?", "body": sentence() * 4,
                   "fields": pick("fields", 1), "tags": [R.choice(tax["topics"]).lower().replace(" ", "-")],
                   "community": R.choice(slugs), "score": score, "ups": score, "hot": ranking.hot(score, made),
                   "answer_count": 3, "created_at": made, "last_activity_at": made})
    put(db, Question, qs)
    put(db, QuestionPost, [{"question_id": q["id"], "author_id": R.choice(users), "body": sentence() * 3,
                            "created_at": q["created_at"]} for q in qs for _ in range(3)])
    put(db, QuestionVote, [{"target_kind": "question", "target_id": q["id"], "user_id": u, "value": 1}
                           for q in qs for u in R.sample(users, 3)])
    put(db, QuestionFollow, [{"question_id": q["id"], "user_id": u} for q in qs for u in R.sample(users, 2)])
    kinds = ("requests.received", "groups.invited", "questions.answered", "matching.new_fit", "feed.reply")
    put(db, NotificationItem, [{"user_id": R.choice(users), "kind": R.choice(kinds), "title": f"News about {R.choice(words)}",
                                "body": sentence(), "data": {"user_id": R.choice(users)}, "created_at": ago(60),
                                "read_at": now if R.random() < 0.8 else None} for _ in range(a.notifications)])
    for i, u in enumerate(users):
        fingerprint.refresh(db, u)
        if i % 200 == 199:
            db.commit()
            db.expunge_all()
    db.commit()
    print(f"  fingerprints: {len(users)}")
    with db.get_bind().connect().execution_options(isolation_level="AUTOCOMMIT") as c:
        c.execute(text("VACUUM ANALYZE"))
    Path(a.out).write_text(json.dumps(users))
    print(f"seeded in {time.monotonic() - t0:.0f} s")


if __name__ == "__main__":
    main()
