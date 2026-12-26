"""python -m agora.ops.feature: what it finds, that it finds it in the code, and that it changes nothing."""
from __future__ import annotations

import json
from datetime import timedelta

import pytest

from agora.core import release, release_resume, sideeffects
from agora.core.ids import utcnow
from agora.core.models import JobRun
from agora.ops import feature, feature_facts, feature_state
from tests.release.test_off_exhaustive import OFF


@pytest.fixture(autouse=True)
def _up_to_date(launch, monkeypatch):
    monkeypatch.setattr(feature_state, "migration_problem", lambda db: "")  # the test database is made without Alembic
    return launch


def run(capsys, *args: str) -> tuple[int, str]:
    code = feature.main(list(args))
    return code, capsys.readouterr().out


def test_a_plain_module_is_ready_for_staff(capsys):
    code, out = run(capsys, "preflight", "favorloops", "--channel", "labs")
    assert code == 0 and out.startswith("favorloops on labs: READY")
    assert "favorloops.find_loops (every day)" in out and "staff only" in out
    assert release.channel("favorloops") == "off"  # looking changes nothing


def test_requirements_must_be_on_the_same_channel_or_wider(launch, capsys):
    launch.setenv("AGORA_SEAL_SERVER_KEY", "x")
    code, out = run(capsys, "preflight", "vault")
    assert code == 1 and "needs seal on labs or wider first (it is off)" in out
    launch.setenv("AGORA_FEATURE_SEAL", "labs")
    assert run(capsys, "preflight", "vault")[0] == 0
    code, out = run(capsys, "preflight", "vault", "--channel", "ga")
    assert code == 1 and "needs seal on ga or wider first (it is labs)" in out


def test_own_switch_missing_key_money_and_stand_ins_block(launch, capsys):
    launch.setenv("AGORA_ALLOW_FAKE_PROVIDERS", "ftlabs,llm")  # accepted at start; still not for members
    assert "AGORA_FLAG_RULEBOOKS=1" in run(capsys, "preflight", "rulebooks")[1]
    assert "AGORA_SEAL_SERVER_KEY is not set" in run(capsys, "preflight", "seal")[1]
    assert "AGORA_OUTSIDEEAR_KEY" in run(capsys, "preflight", "outsideear")[1]  # found by the server's own start check
    assert "money feature" in run(capsys, "preflight", "escrow")[1]
    assert run(capsys, "preflight", "ftlabs", "--channel", "labs")[0] == 0
    code, out = run(capsys, "preflight", "ftlabs", "--channel", "beta")
    assert code == 1 and "ftlabs is a stand-in" in out
    launch.setenv("AGORA_JITSI_APP_SECRET", "s")
    assert run(capsys, "preflight", "overmyshoulder")[0] == 0
    launch.setenv("AGORA_VIDEO_CALLS", "0")
    assert "no video service" in run(capsys, "preflight", "overmyshoulder")[1]


def test_no_secret_is_printed(launch, capsys):
    launch.setenv("AGORA_SEAL_SERVER_KEY", "topsecretvalue")
    for cmd in ("preflight", "plan", "settings", "needs"):
        assert "topsecretvalue" not in run(capsys, cmd, "vault")[1]


def test_what_waits_is_counted(launch, capsys, db, make_user):
    from agora.modules.notifications.models import NotificationItem

    old = utcnow() - timedelta(days=90)
    db.add(JobRun(name=release_resume.PREFIX + "bots", last_status="off", last_finished_at=old))
    for i, kind in enumerate(("bots.post", "bots.post", "bots.provision", "bots.retire")):
        sideeffects.enqueue(db, kind, {}, key=f"k{i}")
    db.query(sideeffects.SideEffect).update({"created_at": old})
    db.add(NotificationItem(user_id=make_user().id, kind="bots.failing", title="x", body="", data={}))
    db.commit()
    out = run(capsys, "preflight", "bots")[1]
    assert "dropped: 2 x bots.post" in out and "goes out at once: 1 x bots.provision\n" in out  # retire: runs while it is off
    assert f"off since {old:%Y-%m-%d}" in out and "1 old unread notifications" in out
    db.expire_all()
    assert {r.status for r in db.query(sideeffects.SideEffect)} == {"pending"}  # read-only


def test_waiting_money_blocks(launch, capsys, db):
    launch.setenv("AGORA_PAYMENTS_ACTIVATED", "1")
    sideeffects.enqueue(db, "escrow.card_payout", {}, key="p")
    db.commit()
    code, out = run(capsys, "preflight", "escrow")
    assert code == 1 and "1 money actions wait" in out


def test_a_database_behind_the_code_blocks(monkeypatch, capsys):
    monkeypatch.undo()
    monkeypatch.setenv("AGORA_FEATURES_ENABLED", "launch")
    code, out = run(capsys, "preflight", "favorloops")
    assert code == 1 and "run the migrations first" in out


def test_plan_lists_dependencies_first_and_rollback_what_goes_with_it(launch, capsys):
    out = run(capsys, "plan", "ifwevanish", "--channel", "labs")[1]
    order = [out.index(x) for x in ("AGORA_SEAL_SERVER_KEY=", "AGORA_FEATURE_SEAL=labs", "AGORA_FEATURE_VAULT=labs",
                                    "AGORA_FLAG_IFWEVANISH=1", "AGORA_FEATURE_IFWEVANISH=labs")]
    assert order == sorted(order)
    launch.setenv("AGORA_FEATURES_ENABLED", "seal=ga,vault=ga")
    out = run(capsys, "rollback", "seal")[1]
    assert "AGORA_FEATURE_SEAL=off" in out and "go off with it: vault" in out
    assert "bots.purge" in run(capsys, "rollback", "bots")[1]


def test_following_the_plan_really_switches_it_on(launch, capsys):
    """For every module: the printed lines, put into the environment, are enough for the registry and for preflight."""
    launch.setenv("AGORA_PAYMENTS_ACTIVATED", "1")
    for module in OFF:
        with pytest.MonkeyPatch.context() as mp:
            for line in feature.settings_for(module, "labs"):
                name, _, value = line.partition("=")
                mp.setenv(name, "k" * 32 if value.startswith("<") else value)
            assert release.channel(module) == "labs", module
            rep = feature.preflight(module, "labs")
            assert [b for b in rep.blocks if "refuse to start" not in b] == [], module


def test_list_covers_every_switchable_module(capsys):
    code, out = run(capsys, "list")
    assert code == 0 and {line.split()[0] for line in out.splitlines()[1:]} == set(OFF)


def test_wrong_names_and_core_modules_are_refused(capsys):
    assert run(capsys, "preflight", "nosuch")[0] == 2 and run(capsys, "plan", "profile")[0] == 2


def test_needs_and_settings_are_what_feature_sh_reads(launch, capsys):
    assert run(capsys, "needs", "vault")[1].split() == ["channel", "off", "key", "AGORA_SEAL_SERVER_KEY", "seal"]
    assert "switch AGORA_FLAG_RULEBOOKS" in run(capsys, "needs", "rulebooks")[1]
    a = run(capsys, "settings", "vault")[1]
    launch.setenv("AGORA_SEAL_SERVER_KEY", "other")
    b = run(capsys, "settings", "vault")[1]
    assert a != b and "AGORA_SEAL_SERVER_KEY=unset" in a


def test_json(capsys):
    assert json.loads(run(capsys, "preflight", "favorloops", "--json")[1])["ready"] is True


# ---- facts come from the code ---------------------------------------------------------------------------------------
def test_facts_from_the_code():
    assert "seal" in feature_facts.uses("vault") and "vault" in feature_facts.uses("grantshelf")
    assert feature_facts.uses_ai("houseexam") and not feature_facts.uses_ai("assists")
    assert "chat.message" in feature_facts.handlers("bots") and "user.deleted" not in feature_facts.handlers("bots")
    assert "favorloops.expired" in feature_facts.notification_kinds("favorloops")


def test_every_requirement_is_really_used():
    for m in OFF:
        needs = set(release.manifest_entry(m).get("requires", ()))
        assert needs <= feature_facts.uses(m), (m, needs - feature_facts.uses(m))


def test_a_key_the_module_refuses_to_work_without_is_in_the_manifest():
    """AGORA_<...>_KEY / _SEED variables a switchable module reads itself: checked at start (modulekeys), named in the
    manifest's `env`, or known to be optional."""
    from agora.core.modulekeys import MODULE_KEYS

    optional = {
        "AGORA_HUMANHAND_SIGNING_KEY",  # else derived from AGORA_SECRETS_KEY, the same everywhere
        "AGORA_PASSPORT_HMAC_KEY",  # the older kind of passport key
        "AGORA_SEAL_SERVER_KEY_VERSION", "AGORA_SEAL_SERVER_KEYS_OLD",
        "AGORA_WORKSPACES_VULTR_API_KEY", "AGORA_WORKSPACE_S3_ACCESS_KEY", "AGORA_WORKSPACE_S3_SECRET_KEY",  # providers
        "AGORA_NEUTRALGROUND_JOB_SIGNING_KEY", "AGORA_NEUTRALGROUND_JOB_VERIFY_KEY",  # Settings.problems()
        "AGORA_SKILL_PUBLIC_KEYS", "AGORA_PASSPORT_PREVIOUS_KEYS",  # after a key change
        "AGORA_INTEGRATIONS_OPENALEX_API_KEY",  # a higher quota
        "AGORA_HEADSCALE_API_KEY",  # one of three network providers; servers are refused without it when it is chosen
    }
    for m in OFF:
        read = {s for s in feature_facts._strings(m) if s.startswith("AGORA_") and s.isupper()
                and s.endswith(("_KEY", "_KEYS", "_SEED", "_KEYS_OLD", "_KEY_VERSION"))}
        known = set(release.manifest_entry(m).get("env", {})) | {MODULE_KEYS[m][0]} if m in MODULE_KEYS else set(release.manifest_entry(m).get("env", {}))
        assert read - known - optional == set(), m
