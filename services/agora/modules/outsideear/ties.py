"""Arm's length: detectable ties between two people, and the people a requester wants kept out.

Every rule errs towards "tied": skipping a good adviser costs little, offering the wrong one can cost a career.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from agora.core.models import GroupMember, User

PUBLIC_EMAIL = {"gmail.com", "googlemail.com", "outlook.com", "hotmail.com", "yahoo.com", "icloud.com", "proton.me",
                "protonmail.com", "live.com", "aol.com", "gmx.com", "example.org", "example.com"}


TITLES = {"dr", "prof", "professor", "doctor", "mr", "mrs", "ms", "mx", "miss", "sir", "dame", "phd", "md", "msc", "bsc",
          "ma", "ba", "jr", "sr", "herr", "frau", "mme", "docteur", "professeur", "the", "my", "and", "our", "pi"}


def name_tokens(text: str) -> set[str]:
    """Words of a name without case, accents, punctuation, titles or single initials."""
    plain = unicodedata.normalize("NFKD", text or "")
    plain = "".join(c for c in plain if not unicodedata.combining(c)).casefold()
    return {t for t in re.findall(r"\w+", plain) if t not in TITLES and (len(t) > 1 or not t.isascii())}


def same_name(named: set[str], person: set[str]) -> bool:
    """A named party fits a member's name when either one's words are all in the other's ("Boss", "Boss Jane")."""
    return bool(named and person) and (named <= person or person <= named)


def email_domain(user: User | None) -> str:
    e = (user.email or "") if user else ""
    return e.rsplit("@", 1)[-1].lower() if "@" in e else ""


def institution_domain(user: User | None) -> str:
    d = email_domain(user)
    return "" if d in PUBLIC_EMAIL else d


def _same_org(a: str, b: str) -> bool:
    """dept.uni.edu and uni.edu count as the same institution."""
    if not a or not b:
        return False
    return a == b or a.endswith("." + b) or b.endswith("." + a)


class TieInfo:
    def __init__(self, db: Session):
        self.db = db
        self._cache: dict[str, dict[str, Any]] = {}

    def info(self, uid: str) -> dict[str, Any]:
        if uid in self._cache:
            return self._cache[uid]
        db = self.db
        user = db.get(User, uid)
        # Past memberships count too: a former lab is still a tie.
        groups = set(db.execute(select(GroupMember.group_id).where(GroupMember.user_id == uid)).scalars())
        keys: set[str] = set()
        dois: set[str] = set()
        # Independence is the point of this feature: both sources are core modules reading Agora's own tables, so a
        # failure here is an error, never "no ties found" (it used to be swallowed).
        from agora.modules.integrations import api as integ
        from agora.modules.requests import api as req_api

        for w in integ.works_for(db, uid):
            keys.update(k.lower().replace("https://orcid.org/", "") for k in (w.get("coauthor_keys") or []))
            if w.get("doi"):
                dois.add(w["doi"])
        conns = set(req_api.connections_of(db, uid)) | set(req_api.pending_with(db, uid))
        out = {"groups": groups, "keys": keys, "dois": dois, "conns": conns,
               "orcid": (user.orcid or "").lower() if user else "", "domain": institution_domain(user)}
        self._cache[uid] = out
        return out

    def tied(self, a: str, b: str) -> bool:
        if a == b:
            return True
        x, y = self.info(a), self.info(b)
        return bool(
            x["groups"] & y["groups"]
            or b in x["conns"] or a in y["conns"]
            or x["dois"] & y["dois"]
            or (x["orcid"] and x["orcid"] in y["keys"]) or (y["orcid"] and y["orcid"] in x["keys"])
            or _same_org(x["domain"], y["domain"])
        )


class Named:
    """The people and places a requester wants kept out, resolved for matching. Nothing here is ever shown."""

    def __init__(self) -> None:
        self.users: set[str] = set()
        self.domains: set[str] = set()
        self.names: list[set[str]] = []
        self.situation: set[str] = set()


MAX_NAMESAKES = 50


def _users_named(db: Session, text: str, tokens: set[str]) -> set[str]:
    """Members whose name fits. A very common name (over 50 fits) keeps only the exact ones."""
    words = tokens | {w for w in re.findall(r"\w+", text.casefold()) if len(w) > 1 and w not in TITLES}
    name = func.lower(User.display_name)
    rows = db.execute(select(User.id, User.display_name).where(
        User.is_agent.is_(False), or_(*[name.contains(w, autoescape=True) for w in sorted(words)]))).all()
    fits = {uid: name_tokens(n) for uid, n in rows if same_name(tokens, name_tokens(n))}
    if len(fits) > MAX_NAMESAKES:
        fits = dict([(u, t) for u, t in fits.items() if t == tokens][:MAX_NAMESAKES])
    return set(fits)


def resolve_named(db: Session, parties: list[str], people: list[str] | None = None, situation: str = "") -> Named:
    """`parties`: free text (names, emails, ORCID iDs, institution web domains). `people`: member ids picked by name.
    `situation`: the question itself, so an adviser named in it is never offered it."""
    out = Named()
    out.users.update(people or [])
    out.situation = name_tokens(situation)
    for raw in parties:
        p = raw.strip()
        if not p:
            continue
        low = re.sub(r"^https?://(www\.)?(orcid\.org/)?", "", p.lower()).strip("/")
        if "@" in low:
            out.users.update(db.execute(select(User.id).where(func.lower(User.email) == low)).scalars())
            d = low.rsplit("@", 1)[-1]
            if d and d not in PUBLIC_EMAIL:
                out.domains.add(d)
        elif re.fullmatch(r"\d{4}-\d{4}-\d{4}-\d{3}[\dx]", low):
            out.users.update(db.execute(select(User.id).where(func.lower(User.orcid) == low)).scalars())
        elif re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}(/.*)?", low):
            out.domains.add(low.split("/", 1)[0].removeprefix("www."))
        else:
            tokens = name_tokens(p)
            if tokens:
                out.names.append(tokens)
                out.users.update(_users_named(db, p, tokens))
    return out


def excluded(db: Session, ties: TieInfo, adviser_id: str, requester_id: str, named: Named) -> bool:
    if ties.tied(adviser_id, requester_id):
        return True
    adviser = db.get(User, adviser_id)
    mine = name_tokens(adviser.display_name if adviser else "")
    if any(same_name(n, mine) for n in named.names):
        return True
    if len(mine) > 1 and mine <= named.situation:
        return True
    dom = ties.info(adviser_id)["domain"]
    if any(_same_org(dom, d) for d in named.domains):
        return True
    return any(ties.tied(adviser_id, u) for u in named.users)
