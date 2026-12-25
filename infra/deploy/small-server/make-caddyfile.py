#!/usr/bin/env python3
"""Write Caddyfile.small from the shared infra/caddy/Caddyfile.

Direct (default): the shared file without the ACME e-mail line (optional for Let's Encrypt), as on the test server.
--tunnel: for a server reached only through a Cloudflare tunnel. Cloudflare ends HTTPS and the tunnel hands every request to Caddy over plain HTTP, so this copy:
- serves every site on http:// only and never asks for a certificate (auto_https off);
- tells each backend the visitor's scheme is https (header_up X-Forwarded-Proto https), so the sign-in service
  sets secure cookies and builds https links. Without it a browser drops the sign-in cookies and sign-in loops.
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
proxy = re.compile(r"^(\s*)reverse_proxy\s+(.+?)\s*(\{)?\s*$")
global_done = False
for line in lines:
    if not global_done and line.strip() == "{":
        res += [line, "\tauto_https off"]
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
        ind, target, brace = m.group(1), m.group(2), m.group(3)
        res.append(f"{ind}reverse_proxy {target} {{")
        res.append(f"{ind}\theader_up X-Forwarded-Proto https")
        if not brace:
            res.append(f"{ind}}}")
        continue
    res.append(line)
if not global_done:
    sys.exit("no global options block found")
open(out, "w", encoding="utf-8").write("\n".join(res) + "\n")
print(f"wrote {out}")
