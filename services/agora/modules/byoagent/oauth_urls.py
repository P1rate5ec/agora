"""URLs, discovery documents and the error type of Agora's sign-in for AI apps (split out of oauth.py)."""
from __future__ import annotations

import os
from urllib.parse import urlparse

from agora.core.config import get_settings

from . import service

EXTRA_SCOPES = ("offline_access",)  # accepted and ignored: refresh tokens are always issued
# Algorithms accepted for signed client assertions (client_auth.py): public-key signatures only.
ASSERTION_ALGS = ("RS256", "RS384", "RS512", "PS256", "PS384", "PS512", "ES256", "ES384", "ES512", "EdDSA")
AUTH_METHODS = ("none", "private_key_jwt")


class OAuthError(Exception):
    def __init__(self, error: str, description: str = "", status: int = 400) -> None:
        super().__init__(description or error)
        self.error, self.description, self.status = error, description, status
        self.redirect = ""


def base_url() -> str:
    return get_settings().public_base_url.rstrip("/")


def mcp_url() -> str:
    return os.environ.get("AGORA_MCP_PUBLIC_URL", "").rstrip("/") or f"{base_url()}/v1/byoagent/mcp"


def issuer() -> str:
    return os.environ.get("AGORA_OAUTH_ISSUER", "").rstrip("/") or f"{base_url()}/v1/byoagent/oauth"


def resource_metadata_url() -> str:
    return f"{base_url()}/v1/byoagent/oauth/protected-resource"


def web_url() -> str:
    """Where the consent screen lives. AGORA_WEB_URL wins; else api.<domain> becomes app.<domain> (infra/caddy layout)."""
    env = os.environ.get("AGORA_WEB_URL", "").rstrip("/")
    if env:
        return env
    u = urlparse(base_url())
    if u.hostname and u.hostname.startswith("api."):
        return f"{u.scheme}://app.{u.hostname[4:]}" + (f":{u.port}" if u.port else "")
    return "http://localhost:3000"


def link(path: str) -> str:
    """A page in the web app, as a link a member can open from their AI app."""
    return web_url() + path


def accepted_resources() -> set[str]:
    return {mcp_url(), f"{base_url()}/v1/byoagent/mcp"}


def assertion_audiences() -> list[str]:
    """What a client assertion may be addressed to: this server's issuer or its token endpoint (RFC 7523 section 3)."""
    long = f"{base_url()}/v1/byoagent/oauth"
    return sorted({issuer(), f"{issuer()}/token", long, f"{long}/token"})


def challenge(scopes: tuple[str, ...] | list[str], error: str = "", description: str = "") -> str:
    """A `WWW-Authenticate: Bearer` value that lets an MCP client find Agora's sign-in (RFC 9728, RFC 6750)."""
    out = f'Bearer resource_metadata="{resource_metadata_url()}", scope="{" ".join(scopes)}"'
    if error:
        out += f', error="{error}"'
    if description:
        out += f', error_description="{description}"'
    return out


def protected_resource_metadata() -> dict:
    return {"resource": mcp_url(), "authorization_servers": [issuer()], "scopes_supported": list(service.DEFAULT_SCOPES),
            "bearer_methods_supported": ["header"], "resource_name": "Agora",
            "resource_documentation": f"{web_url()}/connect-ai"}


def server_metadata() -> dict:
    iss = issuer()
    return {"issuer": iss, "authorization_endpoint": f"{iss}/authorize", "token_endpoint": f"{iss}/token",
            "registration_endpoint": f"{iss}/register", "revocation_endpoint": f"{iss}/revoke",
            "response_types_supported": ["code"], "response_modes_supported": ["query"],
            "grant_types_supported": ["authorization_code", "refresh_token"],
            "code_challenge_methods_supported": ["S256"], "token_endpoint_auth_methods_supported": list(AUTH_METHODS),
            "token_endpoint_auth_signing_alg_values_supported": list(ASSERTION_ALGS),
            "revocation_endpoint_auth_methods_supported": ["none"],
            "scopes_supported": list(service.SCOPES) + list(EXTRA_SCOPES),
            "client_id_metadata_document_supported": True, "authorization_response_iss_parameter_supported": True,
            "service_documentation": f"{web_url()}/connect-ai"}
