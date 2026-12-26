"""Cost classes for rate limits (Kimi H7). Each expensive route belongs to one class; each class has a per-minute
budget per caller, counted on the shared store (agora.core.ratelimit) on top of the ip/anon/user limits.

| class     | default/min | caller key                     | when Redis fails | routes (first match wins)                       |
|-----------|-------------|--------------------------------|------------------|-------------------------------------------------|
| read      | no budget   | -                              | open (in-process)| everything not listed below                     |
| auth      | 60          | client IP, always              | closed (429)     | sign-in-adjacent: waitlist join/confirm/unsub., |
|           |             |                                |                  | age/adult confirmation, reactivate, feed link,  |
|           |             |                                |                  | vault recovery request, invite/link accept,     |
|           |             |                                |                  | agent OAuth register/token                      |
| external  | 60          | member (anonymous: client IP)  | closed           | integrations lookups, claims, connect, sync     |
| search    | 120         | member (anonymous: client IP)  | closed           | GET search, matching suggestions, group explore |
| ai        | 30          | member (anonymous: client IP)  | closed           | agent ask/assistant/brief/drafts/prescreen/rooms|
|           |             |                                |                  | front desk ask, second-opinion and assist posts,|
|           |             |                                |                  | blind spot report, Making Of drafts, exam runs, |
|           |             |                                |                  | cold reader, exit interview, paper summaries,   |
|           |             |                                |                  | desk previews, tally drafts, skill tests, ...   |
| upload    | 30          | member (anonymous: client IP)  | closed           | feed media, avatar photo                        |
| messaging | 120         | member (anonymous: client IP)  | closed           | connect requests, posts/replies, invites, join  |
|           |             |                                |                  | requests, secure messages, questions/answers    |

Per-IP keys group IPv6 addresses by /64. The agent OAuth token route counts `auth` per (hash of client_id, IP).
"member" means the member; an owned AI agent counts for its owner (N agents do not multiply the budget).

Budgets: AGORA_RATE_CLASS_<CLASS>_PER_MINUTE (0 switches a class budget off). The module's own limits (search
60/min, integrations 12/min, ...) still apply and are usually tighter; a class budget caps the class as a whole.
Members are counted by the auth dependency after the token is verified; requests with no plausible credential are
counted by the HTTP middleware per client IP; the `auth` class is always counted per IP in the middleware.
"""
from __future__ import annotations

import os
import re

# name -> (env var, default per minute, fail closed when the shared store is unreachable)
CLASSES: dict[str, tuple[str, int, bool]] = {
    "read": ("", 0, False),
    "auth": ("AGORA_RATE_CLASS_AUTH_PER_MINUTE", 60, True),
    "external": ("AGORA_RATE_CLASS_EXTERNAL_PER_MINUTE", 60, True),
    "search": ("AGORA_RATE_CLASS_SEARCH_PER_MINUTE", 120, True),
    "ai": ("AGORA_RATE_CLASS_AI_PER_MINUTE", 30, True),
    "upload": ("AGORA_RATE_CLASS_UPLOAD_PER_MINUTE", 30, True),
    "messaging": ("AGORA_RATE_CLASS_MESSAGING_PER_MINUTE", 120, True),
}
PER_IP_ALWAYS = frozenset({"auth"})

_ANY = frozenset({"GET", "POST", "PUT", "PATCH", "DELETE"})
_WRITE = frozenset({"POST", "PUT", "PATCH"})
_ROUTES: list[tuple[str, frozenset[str], re.Pattern[str]]] = [
    ("auth", _WRITE, re.compile(
        r"^/v1/(waitlist/(join|confirm|unsubscribe(/one-click)?)|account/(confirm-age|confirm-adult|reactivate|feed/link)"
        r"|vault/recovery/requests|groups/(links|invites)/[^/]+/accept|byoagent/oauth/(register|token))/?$")),
    ("auth", frozenset({"GET"}), re.compile(r"^/v1/account/feed/callback/?$")),
    ("external", _ANY - {"DELETE"}, re.compile(
        r"^/v1/integrations/(identity/(search|claim)|verified-import|[^/]+/(connect|sync))/?$")),
    ("search", frozenset({"GET"}), re.compile(r"^/v1/(search|matching/suggestions|groups/explore)/?$")),
    ("ai", _WRITE, re.compile(
        r"^/v1/(agents/(groups/[^/]+/(ask|assistant)|personal/(brief|drafts)|prescreen|rooms|rooms/[^/]+/run)"
        r"|frontdesk/(desks|public)/[^/]+/ask|secondopinion/escalations|assists"
        r"|rosetta/report/regenerate|makingof/stories(/[^/]+/redraft)?|houseexam/exams/[^/]+/(draft|runs))/?$")),
    ("ai", frozenset({"POST"}), re.compile(  # POST only: PUT on some of these paths saves a member's own text
        r"^/v1/(coldread/submissions/[^/]+/(ai-reader|compare)|frontdesk/desks/[^/]+/(preview|questions/[^/]+/draft)"
        r"|handover/interviews/[^/]+/(answer|skip|draft)|paperrooms(/translate|/[^/]+/regenerate)?|tally/inbox/[^/]+/draft"
        r"|signedskills/versions/[^/]+/test|referee/sessions/[^/]+/approve"
        r"|houseexam/exams/[^/]+/(endpoints/[^/]+/check|runner-results|runs/[^/]+/retry))/?$")),
    ("upload", _WRITE, re.compile(r"^/v1/(feed/media|avatars/me/photo)/?$")),
    ("messaging", frozenset({"POST"}), re.compile(
        r"^/v1/(requests|requests/group-interviews|feed/posts|feed/posts/[^/]+/replies|groups/[^/]+/(invites|join-requests)"
        r"|securemsg/messages|questions|questions/[^/]+/posts)/?$")),
]


def classify(method: str, path: str) -> str | None:
    """The cost class of a request, or None for a cheap ("read") route."""
    m = (method or "").upper()
    for name, methods, rx in _ROUTES:
        if m in methods and rx.match(path or ""):
            return name
    return None


def fails_closed(name: str | None) -> bool:
    return CLASSES.get(name or "read", CLASSES["read"])[2]


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, "") or default)
    except ValueError:
        return default


def class_budgets() -> dict[str, tuple[int, bool]]:
    """{class: (per minute, fail closed)} for every class with a budget."""
    return {name: (_env_int(env, default), closed) for name, (env, default, closed) in CLASSES.items() if env}
