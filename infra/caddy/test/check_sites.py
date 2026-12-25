#!/usr/bin/env python3
"""Reads `caddy adapt` output (JSON on stdin; DOMAIN=example.test) and checks the public sites: every host is served,
the bare domain and www lead to the app host for good, and every site has the shared security headers and the filtered
access log. Run by scripts/ci_local.sh compose."""
from __future__ import annotations

import json
import sys
from typing import Any

D = "example.test"
SUBS = ("app", "api", "id", "chat", "social", "meet", "media")
HOSTS = {D, f"www.{D}", *(f"{s}.{D}" for s in SUBS)}
# "Connect your AI": public path on the api host -> the api route it must be rewritten to.
AI_PATHS = {
    "/mcp": "/v1/byoagent/mcp",
    "/.well-known/oauth-protected-resource*": "/v1/byoagent/oauth/protected-resource",
    "/.well-known/oauth-authorization-server*": "/v1/byoagent/oauth/metadata",
    r"^/\.well-known/agents/([A-Za-z0-9_-]+)/agent-card\.json$":
        "/v1/byoagent/a2a/{http.regexp.agent.1}/agent-card.json",
    "/authorize": "/v1/byoagent/oauth/authorize?{http.request.uri.query}",
    "/token": "/v1/byoagent/oauth/token",
    "/register": "/v1/byoagent/oauth/register",
    "/revoke": "/v1/byoagent/oauth/revoke",
}
HEADERS = {"Strict-Transport-Security", "X-Content-Type-Options", "Referrer-Policy"}


def walk(node: Any):
    if isinstance(node, dict):
        yield node
        node = list(node.values())
    if isinstance(node, list):
        for x in node:
            yield from walk(x)


def rewrites(site: dict[str, Any]) -> dict[str, str]:
    """path (or path pattern) -> rewritten address, for every route of a site that rewrites."""
    out: dict[str, str] = {}
    for r in walk(site):
        paths = [p for m in r.get("match", []) if isinstance(m, dict)
                 for p in (*m.get("path", []), *filter(None, [m.get("path_regexp", {}).get("pattern")]))]
        uris = [h["uri"] for h in walk(r.get("handle", [])) if h.get("handler") == "rewrite" and "uri" in h]
        if len(uris) == 1:
            out.update(dict.fromkeys(paths, uris[0]))
    return out


def main() -> int:
    cfg = json.load(sys.stdin)
    problems: list[str] = []
    seen: set[str] = set()
    filtered = {n for n, lg in cfg.get("logging", {}).get("logs", {}).items()
                if lg.get("encoder", {}).get("format") == "filter"
                and lg["encoder"].get("fields", {}).get("request>remote_ip", {}).get("filter") == "delete"}
    for srv in cfg["apps"]["http"]["servers"].values():
        loggers = srv.get("logs", {}).get("logger_names", {})
        for route in srv["routes"]:
            hosts = {h for m in route.get("match", []) for h in m.get("host", [])}
            seen |= hosts
            set_headers = {h for n in walk(route) if n.get("handler") == "headers"
                           for h in n.get("response", {}).get("set", {})}
            for h in sorted(hosts):
                if missing := HEADERS - set_headers:
                    problems.append(f"{h}: missing headers {sorted(missing)}")
                names = loggers.get(h, [])
                names = [names] if isinstance(names, str) else names
                if not names or not set(names) <= filtered:
                    problems.append(f"{h}: no filtered access log")
            if f"api.{D}" in hosts:
                got = rewrites(route)
                problems += [f"api: {p} goes to {got.get(p)}, expected {to}" for p, to in AI_PATHS.items()
                             if got.get(p) != to]
            if hosts & {D, f"www.{D}"}:
                to = [(n.get("status_code"), n.get("headers", {}).get("Location")) for n in walk(route)
                      if n.get("handler") == "static_response"]
                if to != [(301, [f"https://app.{D}{{http.request.uri}}"])]:
                    problems.append(f"{sorted(hosts)}: expected one permanent redirect to the app, got {to}")
    if seen != HOSTS:
        problems.append(f"hosts served: {sorted(seen)}, expected {sorted(HOSTS)}")
    print("\n".join(problems) or "caddy sites ok")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
