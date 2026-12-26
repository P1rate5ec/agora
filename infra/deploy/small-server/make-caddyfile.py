#!/usr/bin/env python3
"""Write Caddyfile.small from the shared infra/caddy/Caddyfile.

Direct (default): the shared file without the ACME e-mail line (optional for Let's Encrypt), as on the test server.
--tunnel: for a server reached only through a Cloudflare tunnel. Cloudflare ends HTTPS and the tunnel hands every request to Caddy over plain HTTP, so this copy:
- serves every site on http:// only and never asks for a certificate (auto_https off);
- takes the visitor's address from Cloudflare's CF-Connecting-IP header, and only on a connection from the tunnel's
  own end (AGORA_TUNNEL_PEER, one address; compose.tunnel.yml). Anybody else, for example another container, counts as
  the address it connects from, whatever headers it sends. Without this every member would share one address, and with
  it one sign-in budget;
- tells each backend exactly that: one address in X-Forwarded-For (never a list a visitor started), scheme https (so
  the sign-in service sets secure cookies and builds https links) and the host name asked for. All three are set
  outright, because Caddy passes on what a trusted peer sends in them, and the tunnel forwards the visitor's own copy.
Everything else (security headers, the operator-only rule for the sign-in admin pages, logs) stays as it is.
--prefixed: names are <prefix><service>.<DOMAIN> (AGORA_HOST_PREFIX, e.g. agora-app.example.com with DOMAIN example.com),
  so the site for the bare DOMAIN and www.DOMAIN (a redirect to the web app) is left out: that zone is not Agora's.
Usage: make-caddyfile.py <infra/caddy/Caddyfile> <output> [--tunnel] [--prefixed]
"""
import re
import sys

src, out = sys.argv[1], sys.argv[2]
tunnel = "--tunnel" in sys.argv[3:]
lines = open(src, encoding="utf-8").read().splitlines()
if "--prefixed" in sys.argv[3:]:
    bare = [i for i, ln in enumerate(lines) if ln.strip().startswith("{$DOMAIN}") and ln.rstrip().endswith("{")]
    if len(bare) != 1:
        sys.exit("expected one site block for the bare {$DOMAIN}")
    end = next(j for j in range(bare[0] + 1, len(lines)) if lines[j] == "}")
    lines = lines[:bare[0]] + lines[end + 1:]
if not tunnel:
    keep = [ln for ln in lines if not ln.strip().startswith("email {$ACME_EMAIL}")]
    open(out, "w", encoding="utf-8").write("\n".join(keep) + "\n")
    print(f"wrote {out} (direct)")
    sys.exit(0)
res: list[str] = []
name = r"(?:\{\$AGORA_HOST_PREFIX\})?[a-z.]*\{\$DOMAIN\}"
site = re.compile(rf"^({name}(?:,\s*{name})*)\s*\{{\s*$")
# forward_auth is a reverse_proxy too: its request needs the same headers.
proxy = re.compile(r"^(\s*)(reverse_proxy|forward_auth)\s+(.+?)\s*(\{)?\s*$")
HEADERS = ("X-Forwarded-For {client_ip}", "X-Forwarded-Proto https", "X-Forwarded-Host {hostport}")
global_done = False
for line in lines:
    if not global_done and line.strip() == "{":
        res += [line, "\tauto_https off", "\tservers {", "\t\ttrusted_proxies static {$AGORA_TUNNEL_PEER:127.0.0.1}",
                "\t\tclient_ip_headers CF-Connecting-IP", "\t}"]
        global_done = True
        continue
    if global_done and line.strip().startswith("email {$ACME_EMAIL}"):
        continue
    m = site.match(line)
    if m:
        names = [n.strip() for n in m.group(1).split(",")]
        res.append(", ".join("http://" + n for n in names) + " {")
        continue
    m = proxy.match(line)
    if m:
        ind, kind, target, brace = m.groups()
        res.append(f"{ind}{kind} {target} {{")
        res += [f"{ind}\theader_up {h}" for h in HEADERS]
        if not brace:
            res.append(f"{ind}}}")
        continue
    res.append(line)
if not global_done:
    sys.exit("no global options block found")
open(out, "w", encoding="utf-8").write("\n".join(res) + "\n")
print(f"wrote {out}")
