#!/usr/bin/env python3
"""End-to-end unit tests for speckit.refine deterministic scripts (stdlib only)."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

EXT_ROOT = Path(__file__).resolve().parent.parent
RESOLVE_SCRIPT = EXT_ROOT / "scripts" / "resolve_config.py"
WORKSPACE_SCRIPT = EXT_ROOT / "scripts" / "workspace.py"
GUARDRAILS_SCRIPT = EXT_ROOT / "scripts" / "guardrails.py"
PLAN_TEMPLATE = EXT_ROOT / "templates" / "refine-plan.md"
HAS_GIT = shutil.which("git") is not None


def run_script(script: Path, *args: str, cwd: Path | None = None) -> tuple[int, dict]:
    proc = subprocess.run(
        [sys.executable, str(script), *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )
    try:
        payload = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise AssertionError(
            f"Script {script.name} did not emit valid JSON.\n"
            f"returncode={proc.returncode}\nstdout={proc.stdout}\nstderr={proc.stderr}"
        ) from exc
    return proc.returncode, payload


class TestResolveConfig(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.user_cfg = self.root / "user-refine.yml"
        self.project_cfg = self.root / "project-refine.yml"

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_builtin_profiles(self) -> None:
        cases = {
            "quick": ("implementation-only", 0, 1),
            "standard": ("both", 2, 2),
            "careful": ("both", 4, 4),
        }
        for profile, (exp_rev, exp_plan, exp_impl) in cases.items():
            with self.subTest(profile=profile):
                code, out = run_script(
                    RESOLVE_SCRIPT,
                    "--default-profile",
                    profile,
                    "--user-config",
                    str(self.user_cfg),
                    "--project-config",
                    str(self.project_cfg),
                    "--args=Fix empty state message",
                )
                self.assertEqual(code, 0)
                self.assertTrue(out["ok"])
                cfg = out["config"]
                self.assertEqual(cfg["profile"], profile)
                self.assertEqual(cfg["reviews"], exp_rev)
                self.assertEqual(cfg["effective_max_plan_review"], exp_plan)
                self.assertEqual(cfg["effective_max_implementation_review"], exp_impl)
                self.assertEqual(out["task_description"], "Fix empty state message")

    def test_four_layer_precedence(self) -> None:
        self.user_cfg.write_text(
            "defaults:\n"
            "  subagents: parallel\n"
            "  max_plan_review: 3\n"
            "  artifacts_retention: cleanup\n",
            encoding="utf-8",
        )
        self.project_cfg.write_text(
            "defaults:\n"
            "  max_plan_review: 1\n"
            "  auto_approve: true\n",
            encoding="utf-8",
        )

        code, out = run_script(
            RESOLVE_SCRIPT,
            "--default-profile",
            "standard",
            "--user-config",
            str(self.user_cfg),
            "--project-config",
            str(self.project_cfg),
            "--args=--subagents-serial --max-plan-review=5 Trim trailing spaces in email field",
        )
        self.assertEqual(code, 0)
        cfg = out["config"]
        self.assertEqual(cfg["artifacts_retention"], "cleanup")
        self.assertTrue(cfg["auto_approve"])
        self.assertEqual(cfg["subagents"], "serial")
        self.assertEqual(cfg["effective_max_plan_review"], 5)
        self.assertEqual(out["task_description"], "Trim trailing spaces in email field")

    def test_typo_tolerance_and_max_review_propagation(self) -> None:
        code, out = run_script(
            RESOLVE_SCRIPT,
            "--default-profile",
            "standard",
            "--user-config",
            str(self.user_cfg),
            "--project-config",
            str(self.project_cfg),
            "--args=--subagents-pararel --max-review 3 --max-plan-review:1 Align icon padding",
        )
        self.assertEqual(code, 0)
        cfg = out["config"]
        self.assertEqual(cfg["subagents"], "parallel")
        self.assertEqual(cfg["effective_max_plan_review"], 1)
        self.assertEqual(cfg["effective_max_implementation_review"], 3)
        self.assertEqual(out["task_description"], "Align icon padding")

    def test_only_plan_disables_impl_review_with_warning(self) -> None:
        code, out = run_script(
            RESOLVE_SCRIPT,
            "--default-profile",
            "standard",
            "--user-config",
            str(self.user_cfg),
            "--project-config",
            str(self.project_cfg),
            "--args=--only-plan Update tooltip wording",
        )
        self.assertEqual(code, 0)
        self.assertEqual(out["config"]["only_plan"], True)
        self.assertEqual(out["config"]["effective_max_implementation_review"], 0)
        self.assertTrue(any("only-plan" in w for w in out["warnings"]))

    def test_conflicting_flags_fail_fast(self) -> None:
        bad_invocations = [
            "--no-reviews --plan-review-only Fix copy",
            "--subagents-serial --subagents-parallel Fix copy",
            "--profile:unknown Fix copy",
            "--max-review -1 Fix copy",
        ]
        for raw_args in bad_invocations:
            with self.subTest(raw_args=raw_args):
                code, out = run_script(
                    RESOLVE_SCRIPT,
                    "--default-profile",
                    "standard",
                    "--user-config",
                    str(self.user_cfg),
                    "--project-config",
                    str(self.project_cfg),
                    f"--args={raw_args}",
                )
                self.assertEqual(code, 2)
                self.assertFalse(out["ok"])
                self.assertIn("error", out)


class TestWorkspaceAndGuardrails(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)

        (self.repo / "src").mkdir()
        (self.repo / "src" / "app.py").write_text("print('hello')\n", encoding="utf-8")
        (self.repo / "src" / "dirty.py").write_text("x = 1\n", encoding="utf-8")

        self.feature_dir = self.repo / "specs" / "001-login"
        self.feature_dir.mkdir(parents=True)
        (self.feature_dir / "spec.md").write_text(
            "# Login Specification\n\nThe form trims leading and trailing spaces.\n",
            encoding="utf-8",
        )
        (self.feature_dir / "plan.md").write_text("# Plan\n\nUses standard validator.\n", encoding="utf-8")
        (self.feature_dir / "tasks.md").write_text("# Tasks\n\n- [x] Implement login form\n", encoding="utf-8")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _git(self, *args: str) -> None:
        subprocess.run(["git", *args], cwd=self.repo, check=True, capture_output=True, text=True)

    def test_workspace_init_and_status_lifecycle(self) -> None:
        code, init_out = run_script(
            WORKSPACE_SCRIPT,
            "init",
            "--repo-root",
            str(self.repo),
            "--template",
            str(PLAN_TEMPLATE),
            "--slug",
            "Trim Email Input!",
            "--feature-dir",
            "specs/001-login",
            "--profile",
            "careful",
        )
        self.assertEqual(code, 0)
        self.assertTrue(init_out["ok"])

        plan_path = self.repo / init_out["plan_path"]
        self.assertTrue(plan_path.exists())
        self.assertTrue((self.repo / init_out["workspace_dir"] / "baseline.json").exists())
        self.assertIn('profile: "careful"', plan_path.read_text(encoding="utf-8"))

        code, status_out = run_script(
            WORKSPACE_SCRIPT,
            "set-status",
            "--plan",
            str(plan_path),
            "--status",
            "approved",
            "--approved-by",
            "user",
            "--bump-plan-iter",
        )
        self.assertEqual(code, 0)
        self.assertTrue(status_out["ok"])
        updated = plan_path.read_text(encoding="utf-8")
        self.assertIn("status: approved", updated)
        self.assertIn("approved_by: user", updated)
        self.assertIn("plan_review_iter: 1", updated)

    def test_verify_checked_validation(self) -> None:
        plan_path = self.repo / "plan.md"
        plan_path.write_text(
            "- [x] **[CODE-1]** Done\n"
            "- [ ] **[TEST-1]** Missing test\n"
            "- [-] **[DOC-1]** Missing skip reason\n",
            encoding="utf-8",
        )
        code, out = run_script(WORKSPACE_SCRIPT, "verify-checked", "--plan", str(plan_path))
        self.assertEqual(code, 1)
        self.assertFalse(out["ok"])
        self.assertEqual(out["unchecked_count"], 2)

        plan_path.write_text(
            "- [x] **[CODE-1]** Done\n"
            "- [X] **[TEST-1]** Executed\n"
            "- [-] **[DOC-1]** SKIPPED: Internal validation only\n",
            encoding="utf-8",
        )
        code, out = run_script(WORKSPACE_SCRIPT, "verify-checked", "--plan", str(plan_path))
        self.assertEqual(code, 0)
        self.assertTrue(out["ok"])
        self.assertEqual(out["checked"], 2)
        self.assertEqual(out["skipped"], 1)

    def test_stagnation_detection(self) -> None:
        reviews = self.repo / "reviews"
        reviews.mkdir()
        (reviews / "plan-iter-1-unified.md").write_text(
            "VERDICT: CHANGES_REQUESTED\n"
            "### Blockers\n"
            "- [BLOCKER] [ID: missing-test] `plan.md` — Specify exact test command.\n",
            encoding="utf-8",
        )
        (reviews / "plan-iter-2-unified.md").write_text(
            "VERDICT: CHANGES_REQUESTED\n"
            "### Blockers\n"
            "- [BLOCKER] [ID: test-cmd-2] `plan.md` — Specify exact test command.\n",
            encoding="utf-8",
        )
        code, out = run_script(
            WORKSPACE_SCRIPT,
            "check-stagnation",
            "--reviews-dir",
            str(reviews),
            "--stage",
            "plan",
            "--current-iter",
            "2",
        )
        self.assertEqual(code, 0)
        self.assertTrue(out["stagnated"])

        (reviews / "plan-iter-2-unified.md").write_text(
            "VERDICT: CHANGES_REQUESTED\n"
            "### Blockers\n"
            "- [BLOCKER] [ID: ssot-tense] `spec.md` — Use present tense.\n",
            encoding="utf-8",
        )
        code, out = run_script(
            WORKSPACE_SCRIPT,
            "check-stagnation",
            "--reviews-dir",
            str(reviews),
            "--stage",
            "plan",
            "--current-iter",
            "2",
        )
        self.assertEqual(code, 0)
        self.assertFalse(out["stagnated"])

    def test_ssot_guardrail(self) -> None:
        code, out = run_script(
            GUARDRAILS_SCRIPT,
            "check-ssot",
            "--feature-dir",
            str(self.feature_dir),
        )
        self.assertEqual(code, 0)
        self.assertTrue(out["ok"])

        with (self.feature_dir / "spec.md").open("a", encoding="utf-8") as fh:
            fh.write("\n## Patch Notes\n- Fixed whitespace issue.\n")

        code, out = run_script(
            GUARDRAILS_SCRIPT,
            "check-ssot",
            "--feature-dir",
            str(self.feature_dir),
        )
        self.assertEqual(code, 1)
        self.assertFalse(out["ok"])
        self.assertEqual(len(out["violations"]), 1)

    def test_plan_only_guardrail_graceful_without_git(self) -> None:
        _, init_out = run_script(
            WORKSPACE_SCRIPT,
            "init",
            "--repo-root",
            str(self.repo),
            "--template",
            str(PLAN_TEMPLATE),
            "--slug",
            "no-git-test",
            "--feature-dir",
            "specs/001-login",
        )
        workspace_dir = self.repo / init_out["workspace_dir"]
        code, out = run_script(
            GUARDRAILS_SCRIPT,
            "check-plan-only",
            "--repo-root",
            str(self.repo),
            "--workspace",
            str(workspace_dir),
        )
        self.assertEqual(code, 0)
        self.assertTrue(out["ok"])

    @unittest.skipUnless(HAS_GIT, "git binary not available in test environment")
    def test_plan_only_guardrail_respects_preexisting_dirty_files(self) -> None:
        self._git("init")
        self._git("config", "user.email", "test@example.com")
        self._git("config", "user.name", "Test User")
        self._git("add", ".")
        self._git("commit", "-m", "initial commit")

        (self.repo / "src" / "dirty.py").write_text("x = 2\n", encoding="utf-8")

        _, init_out = run_script(
            WORKSPACE_SCRIPT,
            "init",
            "--repo-root",
            str(self.repo),
            "--template",
            str(PLAN_TEMPLATE),
            "--slug",
            "guardrail-test",
            "--feature-dir",
            "specs/001-login",
        )
        workspace_dir = self.repo / init_out["workspace_dir"]

        plan_path = self.repo / init_out["plan_path"]
        plan_path.write_text(plan_path.read_text(encoding="utf-8") + "\n<!-- draft -->\n", encoding="utf-8")
        code, out = run_script(
            GUARDRAILS_SCRIPT,
            "check-plan-only",
            "--repo-root",
            str(self.repo),
            "--workspace",
            str(workspace_dir),
        )
        self.assertEqual(code, 0, msg=f"Unexpected violations: {out}")
        self.assertTrue(out["ok"])

        (self.repo / "src" / "app.py").write_text("print('changed early')\n", encoding="utf-8")
        code, out = run_script(
            GUARDRAILS_SCRIPT,
            "check-plan-only",
            "--repo-root",
            str(self.repo),
            "--workspace",
            str(workspace_dir),
        )
        self.assertEqual(code, 1)
        self.assertFalse(out["ok"])
        self.assertEqual(out["violations"][0]["file"], "src/app.py")

        self._git("checkout", "--", "src/app.py")
        (self.repo / "src" / "dirty.py").write_text("x = 3\n", encoding="utf-8")
        code, out = run_script(
            GUARDRAILS_SCRIPT,
            "check-plan-only",
            "--repo-root",
            str(self.repo),
            "--workspace",
            str(workspace_dir),
        )
        self.assertEqual(code, 1)
        self.assertFalse(out["ok"])
        self.assertEqual(out["violations"][0]["file"], "src/dirty.py")


if __name__ == "__main__":
    unittest.main()
