"""The shell that runs on the group's server: parsed with bash, and the parts that need no disk or network are run."""
from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest
import yaml

from agora.modules.workspaces.templates import render_cloud_init, templates_dir

SCRIPTS = sorted((templates_dir() / "scripts").glob("*.sh"))
pytestmark = pytest.mark.skipif(not (shutil.which("bash") and shutil.which("jq")), reason="needs bash and jq")


def render(**kw) -> dict:
    args = {"workspace_id": "abcdef1234567890", "template": "mix", "hostname": "ws-x.example.org",
            "recipients": ["age1x"], "upload_rules": []} | kw
    return {f["path"]: f["content"] for f in yaml.safe_load(render_cloud_init(**args))["write_files"]}


@pytest.mark.parametrize("path", SCRIPTS, ids=lambda p: p.stem)
def test_scripts_parse(path):
    subprocess.run(["bash", "-n", str(path)], check=True)


def test_firewall_choice_reaches_the_server_only_when_it_differs():
    assert "/etc/agora/agent-policy.json" not in render()
    conf = json.loads(render(agent_firewall="off")["/etc/agora/agent-policy.json"])
    assert conf["wall_e"] == "off" and conf["workspace"] == "rented"


def test_nextcloud_gets_the_address_it_is_served_on():
    mesh = {"login_server": "https://hs.example.org", "node_name": "ws-x"}
    for kw, scheme in (({}, "https"), ({"access": "mesh", "mesh": mesh}, "http")):
        env = yaml.safe_load(render(**kw)["/opt/agora/docker-compose.yml"])["services"]["nextcloud"]["environment"]
        assert env["OVERWRITEPROTOCOL"] == scheme and "files.ws-x.example.org" in env["NEXTCLOUD_TRUSTED_DOMAINS"]


def _setup_copy(tmp_path: Path, encrypted: bool) -> Path:
    """agora-setup with every path moved into tmp_path."""
    text = (templates_dir() / "scripts" / "agora-setup.sh").read_text()
    for p in ("/var/lib/agora", "/srv/keys", "/srv/workspace", "/run/agora", "/etc/agora"):
        (tmp_path / p[1:]).mkdir(parents=True, exist_ok=True)
        text = text.replace(p, str(tmp_path / p[1:]))
    (tmp_path / "etc/agora/workspace.json").write_text(json.dumps({"data_volume_gb": 1, "encrypted_volume": encrypted}))
    script = tmp_path / "setup.sh"
    script.write_text(text)
    return script


def _tools(tmp_path: Path, **bodies: str) -> dict:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    for name, body in ({"shred": 'rm -f "$2"'} | bodies).items():  # a Mac has no shred
        f = bin_dir / name
        f.write_text(f"#!/usr/bin/env bash\necho {name} \"$@\" >> {tmp_path}/calls\n{body}\n")
        f.chmod(f.stat().st_mode | stat.S_IXUSR)
    return {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}"}


def test_running_setup_again_never_formats_an_existing_volume(tmp_path):
    script = _setup_copy(tmp_path, encrypted=True)
    env = _tools(tmp_path, cryptsetup="", fallocate="", **{"mkfs.ext4": ""}, mount="", chattr="")
    (tmp_path / "var/lib/agora/data.img").write_text("the group's data")
    r = subprocess.run(["bash", str(script)], env=env, capture_output=True, text=True, check=False)
    assert r.returncode == 1 and "Nothing was changed" in r.stderr and not (tmp_path / "calls").exists()
    (tmp_path / "var/lib/agora/setup-done").touch()
    assert subprocess.run(["bash", str(script)], env=env, capture_output=True, check=False).returncode == 0
    assert not (tmp_path / "calls").exists()


def test_group_managed_disk_is_not_put_in_an_encrypted_file(tmp_path):
    script = _setup_copy(tmp_path, encrypted=False)
    env = _tools(tmp_path, cryptsetup="", fallocate="", age='while [ "$1" != -o ]; do shift; done; cp "$3" "$2"')
    subprocess.run(["bash", str(script)], env=env, check=True)
    assert "cryptsetup" not in (tmp_path / "calls").read_text()
    bundle = (tmp_path / "srv/keys/bundle.age").read_text()
    assert "luks_passphrase" not in bundle and "NEXTCLOUD_ADMIN_PASSWORD=" in bundle


def test_the_disk_passphrase_is_the_one_an_admin_can_type(tmp_path):
    """cryptsetup reads the whole key file: a line break at its end would make `agora-unlock` fail for ever."""
    script = _setup_copy(tmp_path, encrypted=True)
    keep = f'for a in "$@"; do [ -f "$a" ] && case "$a" in *luks.pass) cp "$a" {tmp_path}/keyfile;; esac; done; true'
    env = _tools(tmp_path, cryptsetup=keep, fallocate="", **{"mkfs.ext4": ""}, mount="", chattr="",
                 age='while [ "$1" != -o ]; do shift; done; cp "$3" "$2"')
    subprocess.run(["bash", str(script)], env=env, check=True)
    line = next(x for x in (tmp_path / "srv/keys/bundle.age").read_text().splitlines() if x.startswith("luks_"))
    assert (tmp_path / "keyfile").read_text() == line.removeprefix("luks_passphrase=")


def test_upload_hook_leaves_its_own_result_alone(tmp_path):
    f = tmp_path / "incoming" / "a.txt"
    f.parent.mkdir()
    f.write_text("mail me: ada@example.org\n")
    rules = tmp_path / "rules.json"
    rules.write_text(json.dumps({"rules": ["redact_personal_data", "strip_metadata"]}))
    env = _tools(tmp_path, mat2="") | {"AGORA_RULES_FILE": str(rules), "AGORA_WORKSPACE_ROOT": str(tmp_path)}
    hook = templates_dir() / "scripts" / "agora-upload-hook.sh"
    subprocess.run(["bash", str(hook), "--stdin"], input=f"{f}\n" * 4, text=True, env=env, check=True)
    assert f.read_text() == "mail me: [email redacted]\n" and [p.name for p in f.parent.iterdir()] == ["a.txt"]
    assert (tmp_path / "calls").read_text().count("mat2") == 1  # not once per event it caused itself


def test_a_file_that_could_not_be_scanned_is_held_back(tmp_path):
    inbox = tmp_path / "incoming"
    inbox.mkdir()
    (inbox / "x").write_text("1")
    rules = tmp_path / "rules.json"
    rules.write_text(json.dumps({"rules": ["malware_scan"]}))
    env = _tools(tmp_path, clamdscan="exit 2", logger="") | {"AGORA_RULES_FILE": str(rules),
                                                            "AGORA_WORKSPACE_ROOT": str(tmp_path)}
    hook = templates_dir() / "scripts" / "agora-upload-hook.sh"
    subprocess.run(["bash", str(hook), "--stdin"], input=f"{inbox / 'x'}\n", text=True, env=env, check=True)
    assert (tmp_path / ".quarantine" / "x").exists() and "could not be scanned" in (tmp_path / "calls").read_text()
    (inbox / "x").write_text("2")  # a second file of that name does not replace the first
    subprocess.run(["bash", str(hook), "--stdin"], input=f"{inbox / 'x'}\n", text=True, env=env, check=True)
    assert [p.read_text() for p in sorted((tmp_path / ".quarantine").iterdir())] == ["1", "2"]


@pytest.mark.parametrize("content", ["", "ssh-rsa AAA\n", "age1" + "q" * 58 + "\nsomething else\n"])
def test_rekey_refuses_a_wrong_key_list(tmp_path, content):
    f = tmp_path / "r.txt"
    f.write_text(content)
    r = subprocess.run(["bash", str(templates_dir() / "scripts" / "agora-rekey.sh"), str(f)], capture_output=True,
                       text=True, check=False)
    assert r.returncode == 1 and "age" in r.stderr
