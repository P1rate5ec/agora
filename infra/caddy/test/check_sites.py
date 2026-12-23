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
HEADERS = {"Strict-Transport-Security", "X-Content-Type-Options", "Referrer-Policy"}


def walk(node: Any):
    if isinstance(node, dict):
        yield node
        node = list(node.values())
    if isinstance(node, list):
        for x in node:
            yield from walk(x)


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
