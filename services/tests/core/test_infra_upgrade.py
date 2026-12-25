"""Upgrading a server that was set up earlier: gen-secrets.sh adds what is new and changes nothing else, the chat engine's
phone sign-in is on only with a real key, Caddy's address cannot be handed to another container, and members sign in
through the browser flow only."""
from __future__ import annotations

import ipaddress
import json
import re
import shutil
import stat
import subprocess
from pathlib import Path

import pytest
import yaml

INFRA = Path(__file__).resolve().parents[3] / "infra"
COMPOSE = yaml.safe_load((INFRA / "docker-compose.yml").read_text())
EXAMPLE = """# example
DOMAIN=agora.localhost
AGORA_DB_PASSWORD=CHANGE_ME
AGORA_SECRETS_KEY=CHANGE_ME
# explains the key
AGORA_CHAT_JWT_KEY=CHANGE_ME
AGORA_CHAT_PUBLIC_URL=
MIN_AGE=18"""


@pytest.fixture
def infra(tmp_path):
    (tmp_path / "scripts").mkdir()
    (tmp_path / "env").mkdir()
    shutil.copy(INFRA / "scripts" / "gen-secrets.sh", tmp_path / "scripts")
    (tmp_path / ".env.example").write_text(EXAMPLE)
    (tmp_path / "env" / "api.env.example").write_text("API_KEY=CHANGE_ME\nPLAIN=1\n")
    return tmp_path


def _run(infra: Path) -> str:
    r = subprocess.run(["bash", str(infra / "scripts" / "gen-secrets.sh")], check=False, capture_output=True, text=True,
                       cwd="/")
    assert r.returncode == 0, r.stderr
    return r.stdout + r.stderr


def _values(path: Path) -> dict[str, str]:
    return dict(ln.split("=", 1) for ln in path.read_text().splitlines() if "=" in ln and not ln.startswith("#"))


def test_gen_secrets_adds_missing_settings_and_keeps_every_existing_line(infra):
    env = infra / ".env"
    before = "# mine\nDOMAIN=agora.example\nAGORA_DB_PASSWORD=old$pa ss\\n=\nAGORA_SECRETS_KEY=kept\nCUSTOM='a b'\nexport MIN_AGE=13"
    env.write_text(before)  # no newline at the end
    out = _run(infra)
    assert env.read_text().startswith(before + "\n")
    v = _values(env)
    assert re.fullmatch(r"[0-9a-f]{48}", v["AGORA_CHAT_JWT_KEY"]) and v["AGORA_CHAT_PUBLIC_URL"] == ""
    assert "MIN_AGE" not in v  # "export MIN_AGE=13" counts as set
    assert "added to infra/.env: AGORA_CHAT_JWT_KEY" in out
    api = _values(infra / "env" / "api.env")
    assert not [s for s in (*v.values(), *api.values()) if len(s) > 3 and s in out]  # names only, never values
    assert stat.S_IMODE(env.stat().st_mode) == 0o600
    first = env.read_text(), (infra / "env" / "api.env").read_text()
    assert "added" not in _run(infra)
    assert (env.read_text(), (infra / "env" / "api.env").read_text()) == first  # running it again changes nothing
    assert sorted(p.name for p in infra.iterdir()) == [".env", ".env.example", "env", "scripts"]  # no temp files left


def test_gen_secrets_module_keys_have_the_right_shape_and_older_values_are_kept(infra, monkeypatch):
    from agora.core import modulekeys, release

    monkeypatch.setattr(release, "is_running", lambda name: True)
    names = ("AGORA_OUTSIDEEAR_KEY", "AGORA_SKILL_SIGNING_KEY")
    (infra / ".env.example").write_text(EXAMPLE + "".join(f"\n{n}=CHANGE_ME" for n in names))
    _run(infra)
    v = _values(infra / ".env")
    for n in names:
        monkeypatch.setenv(n, v[n])
    assert modulekeys.problems() == []

    (infra / ".env").write_text("DOMAIN=agora.example\n")
    (infra / "env" / "api-transitional.env").write_text("AGORA_OUTSIDEEAR_KEY=older=\nAGORA_SKILL_SIGNING_KEY=\n")
    out = _run(infra)
    again = _values(infra / ".env")
    assert again["AGORA_OUTSIDEEAR_KEY"] == "older=" and "older=" not in out
    assert len(again["AGORA_SKILL_SIGNING_KEY"]) == 44 and again["AGORA_SKILL_SIGNING_KEY"] != v["AGORA_SKILL_SIGNING_KEY"]


def test_gen_secrets_leaves_an_emptied_secret_alone_and_says_so(infra):
    (infra / ".env").write_text("AGORA_CHAT_JWT_KEY=\n")
    out = _run(infra)
    assert _values(infra / ".env")["AGORA_CHAT_JWT_KEY"] == ""
    assert "still empty in infra/.env: AGORA_CHAT_JWT_KEY" in out


def test_gen_secrets_fresh_install_fills_everything(infra):
    _run(infra)
    v = _values(infra / ".env")
    assert v.keys() == {"DOMAIN", "AGORA_DB_PASSWORD", "AGORA_SECRETS_KEY", "AGORA_CHAT_JWT_KEY", "AGORA_CHAT_PUBLIC_URL",
                        "MIN_AGE"}
    assert "CHANGE_ME" not in "".join(v.values()) and v["MIN_AGE"] == "18" and len(v["AGORA_SECRETS_KEY"]) == 44


@pytest.mark.parametrize("secret,on", [(None, False), ("", False), ("short", False), ("k" * 32, True)])
def test_chat_engine_phone_sign_in_needs_a_real_key(secret, on):
    value = COMPOSE["services"]["zulip"]["environment"]["SETTING_JWT_AUTH_KEYS"]
    # docker-zulip writes a value as Python (not as a quoted string) when it is wrapped in (), [] or {} (entrypoint.sh)
    assert value.startswith("(") and value.endswith(")") and "\n" not in value
    got = eval(value, {"get_secret": {"jwt_auth_key": secret}.get, "len": len})  # our own checked-in file
    assert got == ({"": {"key": secret, "algorithms": ["HS256"]}} if on else {})


def _default(expr: str) -> str:
    return re.fullmatch(r"\$\{[A-Z_]+:-([^}]+)\}", expr).group(1)


def test_no_container_can_be_handed_caddys_address():
    (cfg,) = COMPOSE["networks"]["edge"]["ipam"]["config"]
    subnet, dynamic = (ipaddress.ip_network(_default(cfg[k])) for k in ("subnet", "ip_range"))
    caddy = ipaddress.ip_address(_default(COMPOSE["services"]["caddy"]["networks"]["edge"]["ipv4_address"]))
    assert dynamic.subnet_of(subnet) and caddy in subnet and caddy not in dynamic
    users = [n for n, s in COMPOSE["services"].items() if "edge" in (s.get("networks") or [])]
    assert dynamic.num_addresses > 4 * len(users)


def test_members_sign_in_through_the_browser_flow_only():
    realm = json.loads((INFRA / "keycloak" / "agora-realm.json").read_text())
    clients = {c["clientId"]: c for c in realm["clients"]}
    assert "admin-cli" in clients  # left out, the import creates it with the grant on
    assert {k for k, c in clients.items() if c.get("directAccessGrantsEnabled") is not False} == set()
