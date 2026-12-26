"""Every staff route leaves a line in the staff access log, or is listed here with the reason it need not."""
from __future__ import annotations

import re

from tests.authz.gates import gate
from tests.authz.routes import all_routes

COUNTS = "counts or states only, nobody's data"
IN_SERVICE = "logged in the module's service, with the reason"
OWN_LOG = "break-glass requests and decisions are their own log"
PUBLIC_TEXT = "public names and descriptions waiting for a look; the decision is logged"
NOT_LOGGED = {
    "GET /v1/bots/review": PUBLIC_TEXT,
    "GET /v1/questions/staff/communities": PUBLIC_TEXT,
    "GET /v1/datafinder/stats": COUNTS,
    "GET /v1/fieldverdict/admin/models": COUNTS,
    "GET /v1/grantshelf/stats": COUNTS,
    "GET /v1/missingpiece/metrics": COUNTS,
    "GET /v1/notifications/mail-health": COUNTS,
    "GET /v1/pilotmatch/metrics": COUNTS,
    "GET /v1/seal/chain/verify": COUNTS,
    "GET /v1/secondopinion/stats": COUNTS,
    "GET /v1/vault/stats": COUNTS,
    "GET /v1/admin/release": COUNTS,
    "GET /v1/admin/health": COUNTS,
    "GET /v1/account/admin/admission": COUNTS,
    "GET /v1/bridge/chat-safety": COUNTS,
    "GET /v1/coldread/staff/outcomes": COUNTS,
    "GET /v1/frontdesk/staff/outcomes": COUNTS,
    "GET /v1/labrefs/admin/outcomes": COUNTS,
    "GET /v1/moderation/freeze": "what the caller may do themselves",
    "GET /v1/nearmiss/admin/stats": COUNTS,
    "GET /v1/paperrooms/admin/outcomes": COUNTS,
    "GET /v1/raceradar/admin/stats": COUNTS,
    "GET /v1/signedskills/key-health": COUNTS,
    "GET /v1/labrefs/admin/threads/{thread_id}": IN_SERVICE,
    "POST /v1/labrefs/admin/threads/{thread_id}/close": IN_SERVICE,
    "POST /v1/labrefs/admin/labs/{lab_id}/hide": IN_SERVICE,
    "POST /v1/outsideear/admin/reports/{report_id}/open": IN_SERVICE,
    "POST /v1/outsideear/admin/reports/{report_id}/resolve": IN_SERVICE,
    "POST /v1/outsideear/admin/reports/{report_id}/identity": IN_SERVICE,
    "GET /v1/staffaudit/health": COUNTS,
    "GET /v1/staffaudit/today": COUNTS,
    "GET /v1/staffaudit/launch": COUNTS,
    "GET /v1/staffaudit/launch/health": COUNTS,
    "GET /v1/staffaudit/safety-checks": COUNTS,
    "GET /v1/staffaudit/outbox/dead": COUNTS,
    "GET /v1/staffaudit/outbox/dead/items": "row ids and ages, no payload and no key",
    "POST /v1/staffaudit/outbox/dead/{item_id}/replay": IN_SERVICE,
    "GET /v1/staffaudit/break-glass": OWN_LOG,
    "POST /v1/staffaudit/break-glass": OWN_LOG,
    "POST /v1/staffaudit/break-glass/{grant_id}/approve": OWN_LOG,
    "POST /v1/staffaudit/break-glass/{grant_id}/deny": OWN_LOG,
    "GET /v1/tripwire/switches": COUNTS,
    "GET /v1/tripwire/honeytokens": "no member's data",
}


def test_staff_routes_write_to_the_staff_log():
    staff = [r for r in all_routes() if gate(r) in ("admin", "moderator")]
    assert len(staff) > 150
    silent = {r.key for r in staff if not re.search(r"\b(record|audited|break_glass|_?audit|_decided|_moderate)\(", r.source)}
    assert silent - set(NOT_LOGGED) == set(), "staff routes that leave no line in the staff access log"
