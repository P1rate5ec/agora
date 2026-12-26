"""The record that a member accepted the Terms and the Privacy policy: which version, and when (README "Terms record").

`CURRENT` names the text a person is shown: the "updated" dates of the two pages (web/src/content/legal/terms.ts and
privacy.ts). Change it whenever either date changes (web test `legal-version.test.ts` fails otherwise); every member is
then asked once more, by a notice that blocks nothing. The wording itself lives on the web and is the lawyer's.
Clients send back the version they were given by the API, so what is recorded is what was current when they agreed.
"""
from __future__ import annotations

import os
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agora.core.config import get_settings
from agora.core.ids import utcnow

from .models import AccountTermsAcceptance

CURRENT = "terms-2026-12-12_privacy-2026-12-25"
REQUIRED_DETAIL = "Accept the Terms and the Privacy policy to continue."
CHANGED_DETAIL = "The Terms or the Privacy policy changed. Reload, read them again and accept the new version."


class TermsError(Exception):
    def __init__(self, code: str, detail: str) -> None:
        super().__init__(code)
        self.code, self.detail = code, detail


def required() -> bool:
    """Must a new member accept before they are admitted? Always in production. In dev and test only with
    AGORA_TERMS_REQUIRED=1 (scripted walks sign up without a screen). A test server (AGORA_TEST_DEPLOYMENT=1) may turn
    it off with AGORA_TERMS_REQUIRED=0; a real one cannot."""
    raw = os.environ.get("AGORA_TERMS_REQUIRED", "").strip().lower()
    production = get_settings().is_production
    if not raw or (production and os.environ.get("AGORA_TEST_DEPLOYMENT", "").strip() != "1"):
        return production
    return raw not in ("0", "false", "no", "off")


def accepted(db: Session, user_id: str, version: str = CURRENT) -> bool:
    return db.scalar(select(AccountTermsAcceptance.id).where(
        AccountTermsAcceptance.user_id == user_id, AccountTermsAcceptance.version == version)) is not None


def check(db: Session, user_id: str, version: str | None) -> None:
    """At sign-up: refuse a stale version always, and a missing one where acceptance is required."""
    if version:
        if version != CURRENT:
            raise TermsError("terms_changed", CHANGED_DETAIL)
    elif required() and not accepted(db, user_id):
        raise TermsError("terms_required", REQUIRED_DETAIL)


def accept(db: Session, user_id: str, version: str, now: datetime | None = None) -> None:
    """Record it. Accepting again changes nothing: the first time stands."""
    if version != CURRENT:
        raise TermsError("terms_changed", CHANGED_DETAIL)
    if accepted(db, user_id):
        return
    try:
        with db.begin_nested():
            db.add(AccountTermsAcceptance(user_id=user_id, version=version, accepted_at=now or utcnow()))
            db.flush()
    except IntegrityError:
        pass  # a second tab was faster


def _iso(dt: datetime) -> str:
    return (dt if dt.tzinfo else dt.replace(tzinfo=UTC)).isoformat()


def history(db: Session, user_id: str) -> list[dict[str, str]]:
    rows = db.scalars(select(AccountTermsAcceptance).where(AccountTermsAcceptance.user_id == user_id)
                      .order_by(AccountTermsAcceptance.accepted_at))
    return [{"version": r.version, "accepted_at": _iso(r.accepted_at)} for r in rows]


def status(db: Session, user_id: str) -> dict[str, Any]:
    past = history(db, user_id)
    now = next((h for h in past if h["version"] == CURRENT), None)
    return {"version": CURRENT, "accepted_at": now["accepted_at"] if now else None, "needs_acceptance": now is None,
            "accepted_before": bool(past), "required": required()}


def forget(db: Session, user_id: str) -> None:
    db.execute(delete(AccountTermsAcceptance).where(AccountTermsAcceptance.user_id == user_id))
    db.flush()
