"""patch-tree.py <repo> [ca]: the small server's overlay with the engine stand-in instead of the two engines. With "ca", also
the base images server-drill.sh makes (DRILL_CA) instead of the pinned ones."""
import re
import sys

if "ca" in sys.argv[2:]:
    for path, arg, kind in (("services", "PYTHON_IMAGE", "python"), ("web", "NODE_IMAGE", "node")):
        f = f"{sys.argv[1]}/{path}/Dockerfile"
        text, n = re.subn(rf"(?m)^ARG {arg}=(.+)$", rf"# drill: {kind} from \1\nARG {arg}=agora-test/{kind}:1", open(f).read())
        assert n == 1, f
        open(f, "w").write(text)
p = sys.argv[1] + "/infra/deploy/small-server/compose.small.yml"; s = open(p).read()
for svc in ("zulip", "mastodon-web", "mastodon-streaming", "mastodon-sidekiq"):
    s, n = re.subn(rf"(?m)^  {svc}:\n", f"  {svc}:\n    image: agora-test/engine:1\n    pull_policy: never\n    command: !override [\"python\", \"/engine.py\"]\n", s); assert n == 1
for svc in ("zulip-db", "zulip-memcached", "zulip-rabbitmq", "zulip-redis"):
    img = {"zulip-db": "postgres:16-alpine@sha256:f2f98726820d0342055351c6e9d36e705f5bfffb3dd53ff556325114b08afb6d"}.get(svc, "redis:7-alpine@sha256:7f7d30b7fdd09467bac58198a1f166dd69789d348d4fe859cccb20e0cf287fbe")
    extra = "" if svc == "zulip-db" else '    command: !override ["sleep", "infinity"]\n'
    s, n = re.subn(rf"(?m)^  {svc}:\n", f"  {svc}:\n    image: {img}\n{extra}", s); assert n == 1
open(p, "w").write(s)
