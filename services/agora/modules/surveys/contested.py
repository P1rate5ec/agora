"""The card payment of a survey is contested at the bank (a chargeback): the survey waits until the bank has answered.

- opened: a live survey is paused, an ad in review stays in review, and the owner is told what happens in plain words.
- won: it goes on by itself, unless members' reports had paused it as well.
- lost: the bank gave the money back, so the survey ends. The answers so far stay with it, and nothing is refunded again.
Staff see it in the list of paused surveys. Telling the same thing twice changes nothing."""
from __future__ import annotations

from sqlalchemy.orm import Session

from agora.core.ids import utcnow
from agora.core.notify import notify

from .models import Survey
from .service import settle

OPEN_STATES = ("live", "paused", "in_review")


def on_dispute(db: Session, survey_id: str, wallet_id: str, state: str) -> None:
    from .taking import too_many_reports

    s = db.get(Survey, survey_id, with_for_update=True, populate_existing=True)
    if s is None or not s.paid or s.payer_wallet_id != wallet_id:
        return  # deleted, refunded already, or paid another way: this payment did not buy the survey
    settle(db, s)
    if s.status not in OPEN_STATES or s.payment_hold == state:
        return
    if state == "open":
        s.payment_hold = "open"
        if s.status == "live":
            s.status = "paused"
        _tell(db, s, "surveys.payment_contested", "Your survey is paused: its payment is being contested",
              "The bank of the card that paid is checking the payment. Nobody can answer in the meantime. If the bank "
              "keeps the payment, the survey goes on by itself; its end date stays the same. If you did not ask your bank "
              "for this, contact them.")
    elif state == "won" and s.payment_hold:
        s.payment_hold = ""
        if s.status == "paused" and not too_many_reports(s):
            s.status = "live"
        _tell(db, s, "surveys.payment_kept", "The payment for your survey stands",
              "The bank kept the payment." + (" Your survey is open again." if s.status == "live" else ""))
    elif state == "lost":
        s.payment_hold = "lost"
        s.status, s.closes_at = "closed", utcnow()
        s.review_status = "none" if s.review_status == "pending" else s.review_status
        _tell(db, s, "surveys.payment_lost", "Your survey has ended: the bank gave its payment back",
              "The answers so far are kept. To ask again, copy the survey and publish the copy.")
    db.flush()


def _tell(db: Session, s: Survey, kind: str, title: str, body: str) -> None:
    notify(db, s.owner_id, kind, title, f"{s.title}: {body}"[:500], {"survey_id": s.id})
