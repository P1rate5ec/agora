"""What every route of the combined API may answer to whom, read from its declared dependencies, plus the exceptions.

A new route needs nothing here as long as it declares an ordinary gate. A route that works without sign-in, or that
changes something and lets an AI agent call it, is an exception: it must be listed below with the reason, so nobody
opens one by forgetting a dependency."""
from __future__ import annotations

from tests.authz.routes import Route

STAFF = {"require_admin", "require_moderator"}
SIGNED_IN = {"get_principal", "get_principal_allow_banned", "get_agent_principal"}

# Answer without a sign-in. Each checks its own secret, signature or token, or shows only what was made public.
PUBLIC: dict[str, str] = {
    "GET /healthz": "liveness, one word",
    "GET /readyz": "readiness, one word",
    "GET /v1/features": "which features are on; a token adds the caller's cohort",
    "POST /v1/account/keycloak/events": "sign-in engine webhook: HMAC",
    "GET /v1/account/feed/callback": "browser return from the feed engine: single-use state",
    "GET /v1/account/admission": "one word: can someone join now",
    "GET /v1/account/erasures/{erasure_id}": "erasure receipt for a person who has no account any more: status words only",
    "POST /v1/bridge/zulip/events": "chat engine webhook: shared token",
    "POST /v1/bridge/mastodon/events": "feed engine webhook: HMAC",
    "GET /v1/byoagent/scopes": "the list of permissions",
    "GET /v1/byoagent/setup": "the address to paste",
    "GET /v1/byoagent/mcp": "405 by specification",
    "DELETE /v1/byoagent/mcp": "405 by specification",
    "GET /v1/byoagent/a2a/{agent_id}/agent-card.json": "agent discovery document",
    "GET /v1/byoagent/.well-known/oauth-protected-resource/mcp": "OAuth discovery",
    "GET /v1/byoagent/.well-known/oauth-protected-resource": "OAuth discovery",
    "GET /v1/byoagent/oauth/protected-resource": "OAuth discovery",
    "GET /v1/byoagent/oauth/metadata": "OAuth discovery",
    "GET /v1/byoagent/oauth/.well-known/openid-configuration": "OAuth discovery",
    "GET /v1/byoagent/oauth/.well-known/oauth-authorization-server": "OAuth discovery",
    "POST /v1/byoagent/oauth/register": "OAuth client registration (RFC 7591)",
    "GET /v1/byoagent/oauth/authorize": "OAuth: leads to the consent screen, which needs a sign-in",
    "POST /v1/byoagent/oauth/token": "OAuth: code with PKCE, or refresh token",
    "POST /v1/byoagent/oauth/revoke": "OAuth: the token itself",
    "POST /v1/escrow/webhooks/card": "payment provider webhook: signature",
    "POST /v1/payments/webhooks/{provider}": "payment provider webhook: signature",
    "GET /v1/fieldverdict/leaderboard": "public totals",
    "GET /v1/fieldverdict/leaderboard/{field}": "public totals",
    "GET /v1/frontdesk/public/{slug}": "the desk page its owner opened to visitors",
    "POST /v1/frontdesk/public/{slug}/ask": "visitors may ask",
    "GET /v1/frontdesk/public/{slug}/questions/{qid}": "the asker's own question: account or one-time key",
    "POST /v1/frontdesk/public/{slug}/questions/{qid}/check": "the asker's own question: account or one-time key",
    "POST /v1/frontdesk/public/{slug}/questions/{qid}/withdraw": "the asker's own question: account or one-time key",
    "GET /v1/humanhand/verify/key": "public signing key",
    "POST /v1/humanhand/verify": "says only whether a record someone holds is the sealed one",
    "GET /v1/manyhands/terms-template": "fixed text",
    "GET /v1/moderation/policy": "the community rules",
    "GET /v1/notifications/webpush/public-key": "public key",
    "GET /v1/notifications/unsubscribe": "signed link in an e-mail",
    "POST /v1/notifications/unsubscribe": "signed link in an e-mail (RFC 8058)",
    "POST /v1/notifications/mail-events": "mail provider: shared secret",
    "POST /v1/notifications/relay/zulip": "chat engine push relay: shared secret",
    "GET /v1/outsideear/resources": "helplines",
    "GET /v1/outsidetesters/programmes/{pid}/badge": "a programme its owner made public",
    "GET /v1/outsidetesters/programmes/{pid}/disclosures": "findings both sides made public",
    "GET /v1/overmyshoulder/notices": "fixed text",
    "GET /v1/passport/keys": "public signing key",
    "POST /v1/passport/verify": "is this copy real and current",
    "GET /v1/passport/{agent_id}": "an agent's passport is public",
    "GET /v1/publishing/public/papers/{ms_id}": "a posted paper",
    "GET /v1/score/public/{pid}": "a score sheet both sides published",
    "GET /v1/staffaudit/transparency": "counts by month",
    "POST /v1/support/crash": "anonymous page-error count",
    "GET /v1/support/categories": "fixed list",
    "POST /v1/support/contact": "contact form for people who cannot sign in",
    "GET /v1/surveys/pricing": "price list",
    "GET /v1/waitlist/status": "is the list open",
    "POST /v1/waitlist/join": "before any account",
    "POST /v1/waitlist/confirm": "signed link in an e-mail",
    "POST /v1/waitlist/unsubscribe": "signed link in an e-mail",
    "POST /v1/waitlist/unsubscribe/one-click": "signed link in an e-mail (RFC 8058)",
    "POST /v1/waitlist/invites/check": "does this invite code work",
    "GET /v1/workspaces/installs/catalog.json": "tool catalogue without secrets",
    "POST /v1/workspaces/own/{workspace_id}/enrol": "install script: one-time token and key proof",
    "POST /v1/workspaces/own/{workspace_id}/heartbeat": "own server: signature",
}

# Change something with a plain sign-in, so an AI agent with its own account may call them. Only its own settings, taking
# something back, previews, or work the feature gives to agents.
AGENT_MAY_WRITE: dict[str, str] = {
    "POST /v1/agents/groups/{group_id}/ask": "group AI, under the group's AI setting",
    "POST /v1/assists/{assist_id}/check": "asks for the check again; decides nothing",
    "DELETE /v1/avatars/me/photo": "own picture",
    "POST /v1/business/me/stop-all": "own choice to receive nothing",
    "POST /v1/cleantitle/check": "calculation, stores nothing",
    "POST /v1/coopmodel/coops/{coop_id}/revenue/preview": "calculation, stores nothing",
    "POST /v1/escrow/deals": "a draft deal; people sign it",
    "POST /v1/escrow/deals/{deal_id}/check-funding": "reads the chain again; moves nothing",
    "POST /v1/favorloops/items": "a draft item; its owner decides",
    "DELETE /v1/favorloops/items/{item_id}": "own item",
    "POST /v1/feed/for-you": "ranking of the caller's own feed; stores nothing about others",
    "POST /v1/ftlabs/estimate": "calculation, stores nothing",
    "POST /v1/ftlabs/engagements/{eid}/cards": "progress card by an agent on the team",
    "POST /v1/groups/{group_id}/leave": "leaving is always possible",
    "POST /v1/houseexam/exams/{exam_id}/items": "a draft question; people review it",
    "POST /v1/houseexam/exams/{exam_id}/draft": "draft questions; people review them",
    "POST /v1/moderation/blocks/{user_id}": "protecting oneself",
    "DELETE /v1/moderation/blocks/{user_id}": "own block",
    "POST /v1/moderation/reports": "anyone may report",
    "POST /v1/neutralground/sessions/{session_id}/manifest": "a proposal; both groups' people sign",
    "DELETE /v1/neutralground/sessions/{session_id}/manifest/{item_id}": "own proposal",
    "POST /v1/neutralground/sessions/{session_id}/exports": "a request; both groups' people sign",
    "POST /v1/neutralground/sessions/{session_id}/inputs": "a file named in the signed list",
    "POST /v1/notifications/read-all": "own notices",
    "POST /v1/notifications/{item_id}/read": "own notices",
    "PUT /v1/notifications/preferences": "own settings",
    "POST /v1/notifications/pause": "own settings",
    "DELETE /v1/notifications/pause": "own settings",
    "POST /v1/notifications/mail-retry": "own address, a few times a day",
    "POST /v1/notifications/test": "a test notice to oneself",
    "POST /v1/notifications/webpush/subscriptions": "own device",
    "DELETE /v1/notifications/webpush/subscriptions": "own device",
    "POST /v1/notifications/devices": "own device",
    "DELETE /v1/notifications/devices": "own device",
    "POST /v1/paperrooms/translate": "explains a text the caller sent",
    "POST /v1/paperrooms/{room_id}/leave": "leaving is always possible",
    "POST /v1/payments/groups/{group_id}/plans/preview": "calculation, stores nothing",
    "POST /v1/profile/onboarding/preview": "calculation, stores nothing",
    "POST /v1/referee/screen": "checks the wording of questions, stores nothing",
    "POST /v1/rulebooks/groups/{group_id}/preview": "calculation, stores nothing",
    "POST /v1/seal/hash": "own fingerprint",
    "POST /v1/seal/{seal_id}/verify": "comparison, stores nothing",
    "POST /v1/seal/verify-bundle": "comparison, stores nothing",
    "POST /v1/secondopinion/escalations": "an agent asks a person for help",
    "DELETE /v1/surveys/comments/{comment_id}": "own comment",
    "POST /v1/tally/groups/{group_id}/notes": "a note in the caller's own group",
    "POST /v1/tickles": "a question for the caller's own group",
    "PUT /v1/tickles/proposals/{pid}": "own proposal",
    "POST /v1/tickles/proposals/{pid}/withdraw": "own proposal",
    "POST /v1/tickles/{tickle_id}/proposals": "a proposal; people decide",
    "POST /v1/vault/proofs/check": "comparison, stores nothing",
    "POST /v1/vault/shares/{share_id}/revoke": "taking one's own share back",
}
# Need a sign-in that is an outside AI agent's token, never a member's.
AGENT_ONLY = {"get_agent_principal"}


def gate(r: Route) -> str:
    """public | agent_token | admin | moderator | adult | member_human | human | banned_ok | signed_in"""
    d = r.deps
    if d & AGENT_ONLY:
        return "agent_token"
    if not d & SIGNED_IN:
        return "public"
    for dep, name in (("require_admin", "admin"), ("require_moderator", "moderator"), ("require_adult_human", "adult"),
                      ("require_member_human", "member_human"), ("require_human", "human"),
                      ("get_principal_allow_banned", "banned_ok")):
        if dep in d:
            return name
    return "signed_in"


HUMAN_GATES = {"admin", "moderator", "adult", "member_human", "human"}
