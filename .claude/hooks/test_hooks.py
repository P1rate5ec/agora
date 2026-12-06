#!/usr/bin/env python3.11
"""Tests for the team's guards and runner. Run: python3.11 .claude/hooks/test_hooks.py

A green suite does not prove a guard works inside Claude Code; after installing, also try one
blocked edit and one `git push` in a session and watch them get refused or prompted.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

HOOKS = Path(__file__).resolve().parent
TEMPLATE = HOOKS.parent.parent


def run(script: str, args: list[str], root: Path, stdin: str = "") -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(root)}
    return subprocess.run(
        [sys.executable, "-I", str(HOOKS / script), *args],
        input=stdin,
        text=True,
        capture_output=True,
        env=env,
        cwd=root,
        timeout=30,
        check=False,
    )


def decision(proc: subprocess.CompletedProcess[str]) -> str | None:
    if not proc.stdout.strip():
        return None
    return str(json.loads(proc.stdout)["hookSpecificOutput"]["permissionDecision"])


class ProjectCase(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp()).resolve()
        shutil.copytree(TEMPLATE / ".agent_team", self.root / ".agent_team")
        (self.root / "tests").mkdir()
        (self.root / "tests" / "test_a.py").write_text("assert True\n")
        (self.root / "src").mkdir()

    def tearDown(self) -> None:
        shutil.rmtree(self.root)

    def state(self, *args: str) -> subprocess.CompletedProcess[str]:
        return run("team_state.py", list(args), self.root)

    def edit(self, role: str, path: str) -> str | None:
        event = json.dumps({"tool_name": "Write", "tool_input": {"file_path": path}})
        return decision(run("guard_paths.py", ["--role", role], self.root, event))


class GuardPathsTest(ProjectCase):
    def test_implementer_may_write_source(self) -> None:
        self.assertIsNone(self.edit("implementer", str(self.root / "src" / "app.py")))

    def test_frozen_test_is_denied_to_everyone(self) -> None:
        self.assertEqual(self.state("init", "--baseline", "abc").returncode, 0)
        self.assertEqual(self.state("freeze", "--glob", "tests/**").returncode, 0)
        for role in ("implementer", "test-author"):
            self.assertEqual(self.edit(role, "tests/test_a.py"), "deny")

    def test_new_test_file_is_allowed_after_freeze(self) -> None:
        self.state("init", "--baseline", "abc")
        self.state("freeze", "--glob", "tests/**")
        self.assertIsNone(self.edit("implementer", "tests/test_new.py"))

    def test_runner_state_is_denied(self) -> None:
        for f in ("state.json", "features.json", "protected.json", "policy.json"):
            self.assertEqual(self.edit("implementer", f".agent_team/{f}"), "deny")

    def test_role_scope(self) -> None:
        self.assertEqual(self.edit("verifier", "src/app.py"), "deny")
        self.assertIsNone(self.edit("verifier", ".agent_team/verdicts/F-001.json"))
        self.assertEqual(self.edit("test-author", "src/app.py"), "deny")
        self.assertEqual(self.edit("scout", "src/app.py"), "deny")

    def test_unknown_role_missing_policy_and_outside_path_fail_closed(self) -> None:
        self.assertEqual(self.edit("intruder", "src/app.py"), "deny")
        self.assertEqual(self.edit("implementer", str(self.root.parent / "elsewhere.py")), "deny")
        (self.root / ".agent_team" / "policy.json").unlink()
        self.assertEqual(self.edit("implementer", "src/app.py"), "deny")

    def test_worktree_prefix_is_stripped(self) -> None:
        self.state("init", "--baseline", "abc")
        self.state("freeze", "--glob", "tests/**")
        self.assertEqual(self.edit("implementer", ".claude/worktrees/w1/tests/test_a.py"), "deny")
        self.assertIsNone(self.edit("implementer", ".claude/worktrees/w1/src/app.py"))

    def test_handoffs_are_per_role_and_case_does_not_matter(self) -> None:
        self.assertIsNone(self.edit("implementer", ".agent_team/handoffs/F-001-implementer.md"))
        self.assertEqual(self.edit("implementer", ".agent_team/handoffs/F-001-verifier.md"), "deny")
        self.assertEqual(self.edit("implementer", ".agent_team/heldout/e2e.spec.ts"), "deny")
        self.assertEqual(self.edit("implementer", "docs/plan/p.md"), "deny")
        self.assertEqual(self.edit("implementer", ".Agent_Team/State.json"), "deny")

    def test_git_internals_are_denied(self) -> None:
        self.assertEqual(self.edit("implementer", ".git/hooks/pre-commit"), "deny")
        self.assertEqual(self.edit("implementer", ".claude/worktrees/w1/.git"), "deny")

    def test_crash_denies(self) -> None:
        event = json.dumps({"tool_name": "Write", "tool_input": {"file_path": "src/a\u0000b.py"}})
        self.assertEqual(decision(run("guard_paths.py", ["--role", "implementer"], self.root, event)), "deny")
        self.assertEqual(decision(run("guard_paths.py", ["--role", "implementer"], self.root, "not json")), "deny")
        self.assertEqual(decision(run("guard_bash.py", [], self.root, "not json")), "deny")

    def test_scribe_external_allow(self) -> None:
        log = str(Path("~/Documents/wiki/knowledge/log.md").expanduser())
        self.assertIsNone(self.edit("scribe", log))
        self.assertEqual(self.edit("scribe", str(Path("~/Documents/wiki/daily/x.md").expanduser())), "deny")


class GuardBashTest(ProjectCase):
    def bash(self, command: str, role: str | None = None) -> str | None:
        args = ["--role", role] if role else []
        event = json.dumps({"tool_name": "Bash", "tool_input": {"command": command}})
        return decision(run("guard_bash.py", args, self.root, event))

    def test_human_gates_ask(self) -> None:
        for cmd in (
            "git push origin main",
            "gh pr merge 3",
            "npm publish",
            "fly deploy",
            "supabase db push",
            "git -C . push",
            "git -C /x push origin",
            "npm run deploy",
            "make deploy",
            "gh pr create",
            "gh api -X PUT repos/o/r/pulls/1/merge",
            "npx prisma migrate deploy",
            "git --no-pager push",
            "gh api --method=PUT x",
            "psql postgres://u@h/db",
        ):
            self.assertEqual(self.bash(cmd), "ask", cmd)

    def test_destructive_denied(self) -> None:
        for cmd in (
            "git add .",
            "git add -A",
            "git reset --hard HEAD~1",
            "git push --force",
            "rm -rf ~",
            "rm -rf ~/",
            "rm -rf $HOME/",
            "rm -r -f /",
        ):
            self.assertEqual(self.bash(cmd), "deny", cmd)

    def test_ordinary_commands_pass(self) -> None:
        for cmd in ("ls -la", "git add src/app.py", "npm test", "git commit -m 'F-001: add'"):
            self.assertIsNone(self.bash(cmd), cmd)

    def test_specialists_cannot_change_runner_state(self) -> None:
        self.assertEqual(
            self.bash("python3.11 .claude/hooks/team_state.py accept F-001 --verdict v.json", "implementer"), "deny"
        )
        self.assertIsNone(self.bash("python3.11 .claude/hooks/team_state.py status", "implementer"))
        self.assertIsNone(self.bash("python3.11 .claude/hooks/team_state.py check-oracle --tree w", "verifier"))
        self.assertIsNone(self.bash("python3.11 .claude/hooks/team_state.py accept F-001 --verdict v.json"))
        chained = "python3.11 .claude/hooks/team_state.py status && python3.11 .claude/hooks/team_state.py accept F-1"
        self.assertEqual(self.bash(chained, "implementer"), "deny")

    def test_specialists_cannot_rewrite_runner_files_or_frozen_tests(self) -> None:
        run("team_state.py", ["init", "--baseline", "abc"], self.root)
        run("team_state.py", ["freeze", "--glob", "tests/**"], self.root)
        flip = "python3 -c \"open('.agent_team/features.json','w').write('{}')\""
        self.assertEqual(self.bash(flip, "implementer"), "deny")
        self.assertEqual(self.bash("echo pass > tests/test_a.py", "implementer"), "deny")
        self.assertIsNone(self.bash("cat .agent_team/features.json", "verifier"))
        for cmd in (
            "python3.11 -m pytest tests/test_a.py",
            "pytest tests/test_a.py 2>&1 | tail -5",
            "pytest tests/test_a.py > /tmp/out.txt",
        ):
            self.assertIsNone(self.bash(cmd, "verifier"), cmd)
            self.assertIsNone(self.bash(cmd, "implementer"), cmd)
        for cmd in (
            "cd tests && echo x > test_a.py",
            "echo x > ./tests//test_a.py",
            "git checkout HEAD~1 -- tests/test_a.py",
            "ln -sf ../src/v.json .agent_team/verdicts/F-1.json",
        ):
            self.assertEqual(self.bash(cmd, "implementer"), "deny", cmd)
        self.assertEqual(self.bash("echo {} > .agent_team/verdicts/../state.json", "verifier"), "deny")
        self.assertIsNone(self.bash("cat > .agent_team/verdicts/F-001.json <<EOF", "verifier"))


def git(root: Path, *args: str) -> str:
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@t",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@t",
    }
    out = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, env=env, check=True, timeout=30)
    return out.stdout.strip()


class RunnerTest(ProjectCase):
    def setUp(self) -> None:
        super().setUp()
        git(self.root, "init", "-q")
        git(self.root, "add", "tests/test_a.py")
        git(self.root, "commit", "-q", "-m", "tests")
        self.head = git(self.root, "rev-parse", "HEAD")
        self.state("init")
        feats = {
            "version": 1,
            "features": [
                {
                    "id": "F-001",
                    "title": "t",
                    "criteria": [{"id": "C1", "text": "x", "check": "true"}, {"text": "y", "check": "true"}],
                    "passes": False,
                },
                {"id": "F-002", "title": "u", "criteria": [{"text": "z", "check": "true"}], "passes": False},
            ],
        }
        (self.root / "f.json").write_text(json.dumps(feats))
        self.assertEqual(self.state("load-features", "f.json").returncode, 0)
        self.state("freeze", "--glob", "tests/**")
        self.state("confirm", "F-001")

    def verdict(self, **over: Any) -> Path:
        v: dict[str, Any] = {
            "unit": "F-001",
            "verdict": "PASS",
            "implementer": "implementer",
            "verifier": "verifier",
            "commit": self.head,
            "checks": [
                {"criterion": "C1", "command": "true", "exit_code": 0},
                {"criterion": "y", "command": "true", "exit_code": 0},
            ],
            "held_out": {"command": "true", "exit_code": 0},
        }
        v.update(over)
        path = self.root / ".agent_team" / "verdicts" / "F-001.json"
        path.write_text(json.dumps(v))
        return path

    def accept(self, path: Path | None = None) -> subprocess.CompletedProcess[str]:
        return self.state("accept", "F-001", "--verdict", str(path or self.verdict()), "--tree", str(self.root))

    def feature(self) -> dict[str, Any]:
        data = json.loads((self.root / ".agent_team" / "features.json").read_text())
        return dict(data["features"][0])

    def fail_try(self, unit: str, err: str) -> int:
        return self.state("iter", unit, "--result", "fail", "--first-error", err).returncode

    def test_load_features_rejects_preset_fields(self) -> None:
        for extra in ({"passes": True}, {"passes": False, "verifier_confirmed": "2026-01-01"}):
            bad = {"version": 1, "features": [{"id": "F-9", "criteria": [{"text": "x", "check": "y"}], **extra}]}
            (self.root / "bad.json").write_text(json.dumps(bad))
            self.assertEqual(self.state("load-features", "bad.json", "--replace").returncode, 1, extra)

    def test_same_failure_three_times_blocks(self) -> None:
        self.assertEqual([self.fail_try("F-001", "E1") for _ in range(3)], [0, 0, 3])
        self.assertEqual(self.state("iter", "F-001", "--result", "pass").returncode, 3)

    def test_try_budget_blocks_failed_tries(self) -> None:
        self.assertEqual([self.fail_try("F-001", f"E{i}") for i in range(5)], [0, 0, 0, 0, 3])

    def test_try_budget_counts_passing_tries_too(self) -> None:
        codes = [self.state("iter", "F-001", "--result", "pass").returncode for _ in range(6)]
        self.assertEqual(codes, [0, 0, 0, 0, 0, 3])

    def test_no_progress_rule(self) -> None:
        codes = [self.fail_try("F-001", f"A{i}") for i in range(4)] + [
            self.fail_try("F-002", f"B{i}") for i in range(4)
        ]
        self.assertEqual(codes, [0] * 8)
        state = json.loads((self.root / ".agent_team" / "state.json").read_text())
        state["budget"]["max_dispatches_without_accept"] = 8
        (self.root / ".agent_team" / "state.json").write_text(json.dumps(state))
        proc = self.state("iter", "F-002", "--result", "pass")
        self.assertEqual(proc.returncode, 3)
        self.assertIn("no progress", proc.stdout)

    def test_failed_try_needs_first_error(self) -> None:
        self.assertEqual(self.state("iter", "F-001", "--result", "fail").returncode, 1)

    def test_accept_valid_verdict(self) -> None:
        proc = self.accept()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIs(self.feature()["passes"], True)
        self.assertEqual(self.state("check-oracle").returncode, 0)

    def test_accept_refusals(self) -> None:
        one = [{"criterion": "C1", "command": "true", "exit_code": 0}]
        ok = {"criterion": "C1", "command": "true", "exit_code": 0}
        bad: list[dict[str, Any]] = [
            {"verifier": "implementer"},
            {"verdict": "FAIL"},
            {"checks": []},
            {"held_out": None},
            {"checks": [ok, {"criterion": "y", "command": "t", "exit_code": 1}]},
            {"checks": [ok, {"criterion": "y", "command": "t", "exit_code": False}]},
            {"checks": [ok, {"criterion": "y", "command": "t", "exit_code": 0.0}]},
            {"checks": one},
            {"unit": "F-002"},
            {"commit": "0" * 40},
        ]
        for over in bad:
            self.assertEqual(self.accept(self.verdict(**over)).returncode, 1, over)
        self.assertIs(self.feature()["passes"], False)

    def test_accept_needs_verdict_in_place_tree_and_confirmation(self) -> None:
        elsewhere = self.root / "src" / "v.json"
        elsewhere.write_text(self.verdict().read_text())
        self.assertEqual(self.accept(elsewhere).returncode, 1)
        no_tree = self.state("accept", "F-001", "--verdict", str(self.verdict()))
        self.assertNotEqual(no_tree.returncode, 0)
        v2 = dict(
            json.loads(self.verdict().read_text()),
            unit="F-002",
            checks=[{"criterion": "z", "command": "true", "exit_code": 0}],
        )
        (self.root / ".agent_team" / "verdicts" / "F-002.json").write_text(json.dumps(v2))
        proc = self.state(
            "accept", "F-002", "--verdict", str(self.root / ".agent_team/verdicts/F-002.json"), "--tree", str(self.root)
        )
        self.assertEqual(proc.returncode, 1)
        self.assertIn("confirmed", proc.stderr)

    def test_symlinked_verdict_is_refused(self) -> None:
        real = self.root / "src" / "v.json"
        real.write_text(self.verdict().read_text())
        link = self.root / ".agent_team" / "verdicts" / "F-001.json"
        link.unlink()
        link.symlink_to(real)
        self.assertEqual(self.accept(link).returncode, 1)

    def test_blocked_unit_needs_a_gate_to_accept(self) -> None:
        for i in range(5):
            self.fail_try("F-001", f"E{i}")
        self.assertEqual(self.accept().returncode, 1)
        self.state("gate", "unblock-F-001", "--quote", "accept it")
        self.assertEqual(self.accept().returncode, 0)

    def test_reopen_sends_feature_back(self) -> None:
        self.assertEqual(self.accept().returncode, 0)
        self.assertEqual(self.state("iter", "F-001", "--result", "pass").returncode, 3)
        self.assertEqual(self.state("reopen", "F-001", "--reason", "review: missing auth check").returncode, 0)
        self.assertIs(self.feature()["passes"], False)
        self.assertEqual(self.state("iter", "F-001", "--result", "pass").returncode, 0)

    def test_confirm_only_before_first_try(self) -> None:
        self.state("iter", "F-002", "--result", "pass")
        self.assertEqual(self.state("confirm", "F-002").returncode, 1)

    def test_bad_ids_and_duplicate_criteria_are_refused(self) -> None:
        bad_id = {"id": "../../src/v", "criteria": [{"text": "x", "check": "y"}], "passes": False}
        dup = {"id": "F-9", "criteria": [{"text": "x", "check": "y"}, {"text": "x", "check": "z"}], "passes": False}
        for feat in (bad_id, dup):
            (self.root / "bad.json").write_text(json.dumps({"version": 1, "features": [feat]}))
            self.assertEqual(self.state("load-features", "bad.json", "--replace").returncode, 1, feat)

    def test_plain_freeze_cannot_launder_a_tampered_list(self) -> None:
        (self.root / ".agent_team" / "protected.json").write_text(json.dumps({"version": 1, "files": {}}))
        (self.root / "tests" / "test_b.py").write_text("x\n")
        self.assertEqual(self.state("freeze", "--glob", "tests/test_b.py").returncode, 1)
        self.assertEqual(self.state("check-oracle").returncode, 1)

    def test_heldout_checks_are_hashed(self) -> None:
        held = self.root / ".agent_team" / "heldout"
        held.mkdir()
        (held / "e2e.spec.ts").write_text("test\n")
        self.state("gate", "refreeze", "--quote", "add held-out")
        self.assertEqual(self.state("freeze", "--glob", "tests/**", "--replace").returncode, 0)
        self.assertEqual(self.state("check-oracle").returncode, 0)
        (held / "e2e.spec.ts").write_text("weakened\n")
        self.assertEqual(self.state("check-oracle").returncode, 1)

    def test_changed_oracle_blocks_accept(self) -> None:
        (self.root / "tests" / "test_a.py").write_text("pass\n")
        self.assertEqual(self.state("check-oracle").returncode, 1)
        self.assertEqual(self.accept().returncode, 1)

    def test_tampered_protected_list_and_flipped_passes_are_seen(self) -> None:
        prot = self.root / ".agent_team" / "protected.json"
        prot.write_text(json.dumps({"version": 1, "files": {}}))
        self.assertEqual(self.state("check-oracle").returncode, 1)
        self.state("gate", "refreeze", "--quote", "yes")
        self.state("freeze", "--glob", "tests/**", "--replace")
        feats = json.loads((self.root / ".agent_team" / "features.json").read_text())
        feats["features"][1]["passes"] = True
        (self.root / ".agent_team" / "features.json").write_text(json.dumps(feats))
        proc = self.state("check-oracle")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("F-002", proc.stderr)

    def test_oracle_checked_in_worktree(self) -> None:
        tree = self.root / "wt"
        (tree / "tests").mkdir(parents=True)
        (tree / "tests" / "test_a.py").write_text("special-cased\n")
        self.assertEqual(self.state("check-oracle").returncode, 0)
        self.assertEqual(self.state("check-oracle", "--tree", str(tree)).returncode, 1)

    def test_refreeze_needs_a_fresh_gate_each_time(self) -> None:
        self.assertEqual(self.state("freeze", "--glob", "tests/**", "--replace").returncode, 1)
        self.state("gate", "refreeze", "--quote", "yes, that test was wrong")
        self.assertEqual(self.state("freeze", "--glob", "tests/**", "--replace").returncode, 0)
        self.assertEqual(self.state("freeze", "--glob", "tests/**", "--replace").returncode, 1)

    def test_review_round_cap_with_free_form_ids(self) -> None:
        self.assertEqual([self.state("review", "SPEC").returncode for _ in range(4)], [0, 0, 0, 3])
        self.assertEqual(self.state("review", "F-001").returncode, 0)

    def test_gate_needs_quote_and_status_reports(self) -> None:
        self.assertEqual(self.state("gate", "push", "--quote", "  ").returncode, 1)
        self.state("gate", "push", "--quote", "go ahead and push")
        status = json.loads(self.state("status", "--json").stdout)
        self.assertEqual(status["gates"], ["push"])
        self.assertEqual(status["oracle"], "intact")


if __name__ == "__main__":
    unittest.main()
