"""How often invite codes may be tried: per account and per network, on the shared limiter (class "auth": refused
while a configured Redis is unreachable). Keys are the same keyed hashes as the join limits (limits.py)."""
from __future__ import annotations

from typing import Any

from agora.core.ratelimit import shared_limiter

from .config import waitlist_settings
from .limits import keyed, network_prefix


def allow_try(app_state: Any, ip: str | None, user_id: str | None = None) -> bool:
    """Count one try. The network limit is generous (a whole campus may share an address); a code has 100 random
    bits, so the limit is about load and noise, not about guessing."""
    s = waitlist_settings()
    ok = shared_limiter(app_state, "invite_net", s.invite_tries_per_minute_net, "auth").allow(keyed("invite", network_prefix(ip)))
    if user_id:
        ok = shared_limiter(app_state, "invite_user", s.invite_tries_per_minute, "auth").allow(keyed("invite-user", user_id)) and ok
    return ok
