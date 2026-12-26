"""Object routes that answer other people than the owner on purpose, each with the reason. Everything else must refuse them.

READABLE: route -> (who, why). "all": also somebody the owner blocked (a page of an organisation or a public record, not of the
person); "not_blocked": a member's own page or offer, hidden from people they blocked.
WRITABLE: route -> why; the rows it changes belong to the caller or to a step the caller may take."""
from __future__ import annotations

READABLE: dict[str, tuple[str, str]] = {
    "GET /v1/account/erasures/{erasure_id}": ("all", "receipt of a deletion: the person has no account any more; states only, unguessable id"),
    "GET /v1/business/orgs/{slug}": ("all", "public page of an organisation"),
    "GET /v1/byoagent/a2a/{agent_id}/agent-card.json": ("all", "public card of an AI agent whose owner switched it on: name and address"),
    "GET /v1/byoagent/oauth/requests/{request_id}": ("all", "the consent page, before anybody is bound to the request; unguessable id"),
    "POST /v1/byoagent/oauth/requests/{request_id}/deny": ("all", "saying no on the consent page; unguessable id"),
    "GET /v1/labrefs/labs/{lab_id}": ("all", "page of a lab in the directory"),
    "GET /v1/lookthenpay/listings/{listing_id}": ("not_blocked", "an offer on the market: title and fingerprint, never the file"),
    "POST /v1/lookthenpay/listings/{listing_id}/purchase": ("not_blocked", "buying what is offered"),
    "GET /v1/missingpiece/replications/{cid}": ("not_blocked", "an open call for replications"),
    "GET /v1/outsidetesters/programmes/{pid}": ("not_blocked", "an open call for testers"),
    "GET /v1/outsidetesters/programmes/{pid}/badge": ("all", "the badge a lab shows on its own site"),
    "GET /v1/outsidetesters/programmes/{pid}/disclosures": ("all", "findings published at the end of the agreed time"),
    "GET /v1/proam/profiles/{uid}": ("not_blocked", "a member's page as an amateur or a professional"),
    "GET /v1/proam/requests/{rid}": ("not_blocked", "an open request for help"),
    "GET /v1/profile/{user_id}": ("not_blocked", "a member's profile, field by field as they chose"),
    "GET /v1/publishing/public/papers/{ms_id}": ("all", "public page of a paper that has a DOI"),
    "POST /v1/frontdesk/desks/{desk_id}/ask": ("not_blocked", "the answer names the author of the paper, as the desk's page does"),
    "GET /v1/secondopinion/experts/{user_id}": ("not_blocked", "an expert's page"),
    "GET /v1/signedskills/versions/{version_id}": ("not_blocked", "a published skill"),
}

OWN = "the caller's own list or link; the other person is only named in it"
OFFER = "answering something that is offered to everybody"
WRITABLE: dict[str, str] = {
    "POST /v1/byoagent/oauth/requests/{request_id}/deny": "saying no on the consent page",
    "POST /v1/business/orgs/{slug}/report": "reporting a public page",
    "POST /v1/business/briefs/{brief_id}/hands": OFFER,
    "POST /v1/frontdesk/desks/{desk_id}/ask": OFFER,
    "POST /v1/lookthenpay/listings/{listing_id}/purchase": OFFER,
    "POST /v1/missingpiece/opportunities/{opp_id}/ask": OFFER,
    "POST /v1/groups/{group_id}/join-requests": "asking to join; an admin of the group decides",
    "DELETE /v1/feed/posts/{status_id}/feedback": OWN,
    "POST /v1/feed/follow/{user_id}": OWN,
    "DELETE /v1/feed/follow/{user_id}": OWN,
    "POST /v1/matching/suggestions/{user_id}/save": OWN,
    "POST /v1/matching/suggestions/{user_id}/skip": OWN,
    "DELETE /v1/matching/suggestions/{user_id}/save": OWN,
    "DELETE /v1/matching/suggestions/{user_id}/skip": OWN,
    "POST /v1/moderation/blocks/{user_id}": "blocking somebody also ends what is open between the two",
    "DELETE /v1/moderation/blocks/{user_id}": OWN,
    "POST /v1/moderation/mutes/{user_id}": OWN,
    "DELETE /v1/moderation/mutes/{user_id}": OWN,
    "POST /v1/moderation/restricts/{user_id}": OWN,
    "DELETE /v1/moderation/restricts/{user_id}": OWN,
    "DELETE /v1/moderation/muted-words/{word_id}": OWN,
    "DELETE /v1/requests/connections/{user_id}": OWN,
    "DELETE /v1/vault/keys/{user_id}/verify": OWN,
}
