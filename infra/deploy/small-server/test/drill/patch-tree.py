"""patch-tree.py <repo> [ca] [real]: the small server's overlay with the stand-ins (engine/) instead of the chat and feed engines.
With "ca", also the base images server-drill.sh makes (DRILL_CA) instead of the pinned ones.
With "real", the real chat and feed engines stay."""
import re
import sys
from pathlib import Path

root = Path(sys.argv[1])


def edit(path: Path, pattern: str, new: str) -> None:
    text, n = re.subn(pattern, lambda m: m.expand(new), path.read_text(), flags=re.MULTILINE)
    assert n == 1, f"{path}: {pattern} found {n} times"
    path.write_text(text)


if "ca" in sys.argv[2:]:
    for folder, arg, kind in (("services", "PYTHON_IMAGE", "python"), ("web", "NODE_IMAGE", "node")):
        edit(root / folder / "Dockerfile", rf"^ARG {arg}=(.+)$", rf"# drill: {kind} from \1\nARG {arg}=agora-test/{kind}:1")

overlay = root / "infra/deploy/small-server/compose.small.yml"
if "real" in sys.argv[2:]:
    # On a real server the public names resolve and carry a public certificate; here Agora finds them at the stand-in tunnel.
    names = ", ".join(f'"agora-{h}.drill.test:host-gateway"' for h in ("app", "api", "id", "chat", "social", "media"))
    bundle = "/etc/ssl/certs/ca-certificates.crt"
    text = overlay.read_text()
    for old, new in (("volumes: [agora-keys:/app/.cache]", f"extra_hosts: [{names}]\n    volumes: [agora-keys:/app/.cache, {bundle}:/drill-ca.crt:ro]"),
                     ('      AGORA_DB_POOL_SIZE: ', '      SSL_CERT_FILE: /drill-ca.crt\n      AGORA_DB_POOL_SIZE: ')):
        assert text.count(old) == 2, old
        text = text.replace(old, new)
    overlay.write_text(text)
    sys.exit()
compose = (root / "infra/docker-compose.yml").read_text()
postgres, redis = (re.search(rf"image: ({name}@sha256:[0-9a-f]{{64}})", compose)[1] for name in ("postgres:16-alpine", "redis:7-alpine"))
ENGINE = 'image: agora-test/engine:1\n    pull_policy: never\n    command: !override ["python", "/engine.py"]'
IDLE = f'image: {redis}\n    command: !override ["sleep", "infinity"]'
stand_ins = {"zulip": ENGINE + "\n    ulimits: !reset {}", "mastodon-web": ENGINE, "mastodon-streaming": ENGINE, "mastodon-sidekiq": ENGINE,
             "zulip-db": f"image: {postgres}", "zulip-memcached": IDLE, "zulip-rabbitmq": IDLE, "zulip-redis": IDLE}
for service, lines in stand_ins.items():
    edit(overlay, rf"^  {service}:$", f"  {service}:\n    {lines}")
