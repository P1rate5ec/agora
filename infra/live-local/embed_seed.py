"""Harness only (scripts/live_embed.sh pipes it into the API container): three members, a group with its chat channel and
two direct chats on the real chat engine. argv: "ada=<sign-in id>" and so on. Prints {name: chat id, "group": channel id}."""
import json
import sys

from agora.main import load_modules

load_modules()
from agora.core import db as core_db  # noqa: E402
from agora.core import models as m  # noqa: E402
from agora.core.bridge import get_chat_bridge  # noqa: E402
from agora.modules.account import api as account  # noqa: E402
from agora.modules.account import terms  # noqa: E402
from agora.modules.profile.schemas import ProfileIn  # noqa: E402
from agora.modules.profile.service import apply as save_profile  # noqa: E402
from agora.modules.requests.models import Connection  # noqa: E402

NAMES = {"ada": "Ada Lovelace", "bea": "Bea Okafor", "lin": "Lin Haoran"}
GROUP = "Bayesian Methods Reading Group"
PROFILE = ProfileIn(display_name="-", bio="Works on statistical methods.", fields=["Statistics"], methods=["Bayesian inference"],
                    topics=["hierarchical models"], career_stage="postdoc", goals=["collaborator"], languages=["English"],
                    timezone="UTC", open_questions=["Which priors travel well?"], availability="Tuesdays")
subs = dict(a.split("=", 1) for a in sys.argv[1:])
chat = get_chat_bridge()
with core_db.session_factory()() as db:
    for who, name in NAMES.items():
        db.add(m.User(id=f"u_{who}", keycloak_sub=subs[who], email=f"embed-{who}@agora-test.example", display_name=name,
                      age_checked=True, adult_confirmed=True))
    db.flush()
    for who, name in NAMES.items():
        account.provision_user(db, f"u_{who}")
        save_profile(db, f"u_{who}", PROFILE.model_copy(update={"display_name": name}))  # past onboarding
        terms.accept(db, f"u_{who}", terms.CURRENT)
    db.commit()
    db.expire_all()
    ids = {who: db.get(m.User, f"u_{who}").zulip_user_id for who in NAMES}
    channel = chat.create_private_channel(GROUP, list(ids.values()), description="Weekly reading.")
    db.add(m.Group(id="g_bayes", name=GROUP, description="Weekly reading.", zulip_channel_id=channel, created_by="u_ada"))
    db.flush()
    for who in NAMES:
        db.add(m.GroupMember(group_id="g_bayes", user_id=f"u_{who}", role="admin" if who == "ada" else "member"))
    db.add_all(Connection(user_a="u_ada", user_b=f"u_{o}") for o in ("bea", "lin"))
    db.commit()
chat.send_channel_message(channel, "week 5", "Chapter 5 notes are up; who wants to lead Thursday?")
chat.send_channel_message(channel, "week 5", "We meet at 16:00 UTC. More here: [Agora page](https://app.agora.test/discover)")
for other in ("bea", "lin"):
    chat.open_dm([ids["ada"], ids[other]], f"You are now connected. Say hello, this is your intro chat with {NAMES[other]}.")
print(json.dumps({**ids, "group": channel}))
