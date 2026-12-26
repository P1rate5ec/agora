"""What each main screen of the app asks the API for (kept next to the load tools so every tool measures the same thing).

`SCREENS`: screen -> list of (method, path). Placeholders: {me}, {other} (another member), {group} (a group of mine),
{question}, {ids} (20 member ids, comma separated), {word} (a search word). `SHELL` is what the frame around every screen
asks on each move; `BOOT` what a full page load adds."""
from __future__ import annotations

SHELL = ["/v1/notifications/unread-count", "/v1/chat/unread"]
BOOT = ["/v1/account/me", "/v1/features", "/v1/notifications/controls", "/v1/profile/onboarding"]

SCREENS: dict[str, list[str]] = {
    "boot": BOOT,
    "shell": SHELL,
    "home": ["/v1/feed/preferences", "/v1/feed/home?limit=20", "/v1/feed/suggestions", "/v1/avatars/batch?ids={ids}",
             "/v1/reputation/flair?ids={ids}"],
    "for_you": ["/v1/feed/for-you?limit=20"],
    "discover": ["/v1/matching/suggestions?limit=10", "/v1/matching/collision/current", "/v1/matching/saved",
                 "/v1/matching/colleagues", "/v1/matching/answers"],
    "requests": ["/v1/requests/incoming", "/v1/requests/outgoing", "/v1/requests/connections?detail=true",
                 "/v1/requests/interviews"],
    "groups": ["/v1/groups", "/v1/groups/explore", "/v1/groups/memberships/mine", "/v1/groups/{group}",
               "/v1/groups/{group}/members"],
    "chats": ["/v1/chat/status", "/v1/chat/conversations"],
    "questions": ["/v1/questions?limit=20", "/v1/questions?scope=home&limit=20", "/v1/questions/communities",
                  "/v1/questions/{question}"],
    "search": ["/v1/search?q={word}", "/v1/search?q={word}&type=people"],
    "notifications": ["/v1/notifications?limit=30"],
    "profile": ["/v1/profile/me", "/v1/profile/{other}", "/v1/feed/users/{other}/posts", "/v1/reputation/user/{other}",
                "/v1/avatars/user/{other}", "/v1/integrations/works"],
    "settings": ["/v1/profile/me", "/v1/notifications/preferences", "/v1/account/privacy", "/v1/security/overview",
                 "/v1/moderation/blocks", "/v1/moderation/contact-prefs", "/v1/reputation/settings"],
}
# How often members open each screen, for the load test (share of screen openings).
WEIGHTS = {"home": 24, "for_you": 12, "discover": 14, "requests": 7, "groups": 8, "chats": 12, "questions": 10, "search": 4,
           "notifications": 5, "profile": 7, "settings": 2}
