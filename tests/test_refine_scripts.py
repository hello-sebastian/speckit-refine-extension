#!/usr/bin/env python3
"""End-to-end unit tests for speckit.refine v0.4.0 deterministic scripts and structure (stdlib only)."""

from __future__ import annotations

import json
import re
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


class TestExtensionIntegrity(unittest.TestCase):
    def test_stage_specific_roles_and_core_files_exist(self) -> None:
        expected_files = [
            "extension.yml",
            "README.md",
            "CHANGELOG.md",
            "core/engine.md",
            "core/review-contract.md",
            "core/review-principles.md",
            "roles/plan-architect.md",
            "roles/plan-qa.md",
            "roles/plan-ssot.md",
            "roles/plan-unified.md",
            "roles/plan-ux.md",
            "roles/code-architect.md",
            "roles/code-qa.md",
            "roles/code-ssot.md",
            "roles/code-unified.md",
            "roles/code-ux.md",
            "templates/refine-plan.md",
            "templates/refine.yml.example",
            "commands/speckit.refine.md",
            "commands/speckit.refine.quick.md",
            "commands/speckit.refine.standard.md",
            "commands/speckit.refine.careful.md",
            "commands/speckit.refine.config.md",
            "commands/speckit.refine.resume.md",
        ]
        for rel in expected_files:
            self.assertTrue((EXT_ROOT / rel).is_file(), f"Missing expected extension file: {rel}")

        # Ensure legacy dual-purpose role files were cleanly replaced
        for legacy in [
            "roles/reviewer-architect.md",
            "roles/reviewer-qa.md",
            "roles/reviewer-ssot.md",
            "roles/reviewer-unified.md",
        ]:
            self.assertFalse((EXT_ROOT / legacy).exists(), f"Legacy role file should be removed: {legacy}")

    def test_engine_role_references_match_files(self) -> None:
        engine_text = (EXT_ROOT / "core" / "engine.md").read_text(encoding="utf-8")
        referenced = sorted(set(re.findall(r"roles/[a-z0-9-]+\.md", engine_text)))
        self.assertEqual(
            referenced,
            [
                "roles/code-architect.md",
                "roles/code-qa.md",
                "roles/code-ssot.md",
                "roles/code-unified.md",
                "roles/code-ux.md",
                "roles/plan-architect.md",
                "roles/plan-qa.md",
                "roles/plan-ssot.md",
                "roles/plan-unified.md",
                "roles/plan-ux.md",
            ],
        )
        for rel in referenced:
            self.assertTrue((EXT_ROOT / rel).is_file())

    def test_plan_template_has_impact_manifest_and_phased_tasks(self) -> None:
        tpl = PLAN_TEMPLATE.read_text(encoding="utf-8")
        for heading in [
            "## 1. Scope Check & User Constraints",
            "## 2. Diagnosis, Target State, Context and Research",
            "## 3. Code Impact Manifest",
            "## 4. Test Impact Manifest",
            "## 5. SpecKit SSOT Impact Manifest",
            "## 6. User Documentation Impact Manifest",
            "## 7. Ordered Execution Tasks",
            "### Phase 1:",
            "### Phase 2:",
            "### Phase 3:",
        ]:
            self.assertIn(heading, tpl)

        # Verify no checkboxes appear before Section 7 (internal SSOT rule)
        before_sec7 = tpl.split("## 7. Ordered Execution Tasks", 1)[0]
        self.assertIsNone(re.search(r"^-\s*\[[ xX-]\]", before_sec7, flags=re.M))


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

    def test_preserves_custom_user_constraints_with_flags(self) -> None:
        code, out = run_script(
            RESOLVE_SCRIPT,
            "--default-profile",
            "standard",
            "--user-config",
            str(self.user_cfg),
            "--project-config",
            str(self.project_cfg),
            "--args=--careful --only-plan Adjust submit button padding, do not change button color",
        )
        self.assertEqual(code, 0)
        self.assertTrue(out["ok"])
        self.assertEqual(out["config"]["profile"], "careful")
        self.assertTrue(out["config"]["only_plan"])
        self.assertEqual(
            out["task_description"],
            "Adjust submit button padding, do not change button color",
        )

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

    def test_profile_explicit_blocks_yaml_default_profile(self) -> None:
        self.project_cfg.write_text("defaults:\n  profile: quick\n", encoding="utf-8")
        base = [
            "--default-profile", "careful",
            "--user-config", str(self.user_cfg),
            "--project-config", str(self.project_cfg),
            "--args=Deep review of the payment flow",
        ]
        code, out = run_script(RESOLVE_SCRIPT, *base, "--profile-explicit")
        self.assertEqual(code, 0)
        self.assertEqual(out["config"]["profile"], "careful")

        # Without --profile-explicit, defaults.profile from refine.yml wins (generic entry).
        code, out = run_script(RESOLVE_SCRIPT, *base)
        self.assertEqual(code, 0)
        self.assertEqual(out["config"]["profile"], "quick")

    def test_bare_words_stay_in_task_description(self) -> None:
        cases = [
            "Make a quick fix to serial port with profile=guest",
            "Handle serial:true and subagents:parallel in the parser",
        ]
        for raw in cases:
            with self.subTest(raw=raw):
                code, out = run_script(
                    RESOLVE_SCRIPT,
                    "--default-profile", "standard",
                    "--user-config", str(self.user_cfg),
                    "--project-config", str(self.project_cfg),
                    f"--args={raw}",
                )
                self.assertEqual(code, 0)
                self.assertEqual(out["task_description"], raw)
                self.assertEqual(out["config"]["profile"], "standard")
                self.assertEqual(out["config"]["subagents"], "serial")

    def test_slug_explicit_and_auto_outside_config(self) -> None:
        base = [
            "--default-profile", "standard",
            "--user-config", str(self.user_cfg),
            "--project-config", str(self.project_cfg),
        ]
        code, out = run_script(RESOLVE_SCRIPT, *base, "--args=--slug my-custom-slug Fix the typo")
        self.assertEqual(code, 0)
        self.assertEqual(out["slug"], "my-custom-slug")
        self.assertEqual(out["slug_source"], "explicit")
        self.assertNotIn("slug", out["config"])

        code, out = run_script(RESOLVE_SCRIPT, *base, "--args=Fix the typo in the header")
        self.assertEqual(code, 0)
        self.assertEqual(out["slug_source"], "auto")
        # Auto-slug drops stop words ("fix", "the", "in") -> kebab of content words
        self.assertTrue(re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", out["slug"]))
        self.assertNotIn("the", out["slug"].split("-"))
        self.assertNotIn("fix", out["slug"].split("-"))
        self.assertNotIn("slug", out["config"])

    def test_scalar_list_and_dict_list_parsing(self) -> None:
        self.project_cfg.write_text(
            "defaults:\n  ux_paths:\n    - docs/\n    - README.md\n",
            encoding="utf-8",
        )
        code, out = run_script(
            RESOLVE_SCRIPT,
            "--default-profile", "standard",
            "--user-config", str(self.user_cfg),
            "--project-config", str(self.project_cfg),
            "--args=Polish the empty state",
        )
        self.assertEqual(code, 0)
        self.assertEqual(out["config"]["ux_paths"], ["docs/", "README.md"])

        ext = self.root / "extensions.yml"
        ext.write_text(
            "hooks:\n"
            "  before_refine_plan:\n"
            "    - command: speckit.ticket.create\n"
            "      enabled: true\n"
            "    - command: speckit.log\n"
            "      enabled: false\n",
            encoding="utf-8",
        )
        code, out = run_script(
            RESOLVE_SCRIPT,
            "--resolve-hooks",
            "--extensions-file", str(ext),
            "--event", "before_refine_plan",
        )
        self.assertEqual(code, 0)
        self.assertEqual(out["hooks"], ["/speckit-ticket-create"])

        code, out = run_script(
            RESOLVE_SCRIPT,
            "--resolve-hooks",
            "--extensions-file", str(self.root / "missing.yml"),
            "--event", "before_refine_plan",
        )
        self.assertEqual(code, 0)
        self.assertEqual(out, {"ok": True, "hooks": []})

    def test_inspect_set_validate_cli_flows(self) -> None:
        template = EXT_ROOT / "templates" / "refine.yml.example"
        self.project_cfg.write_text(
            "defaults:\n"
            "  subagents: serial  # keep serial for local LLMs\n"
            "  max_review: 2\n",
            encoding="utf-8",
        )

        code, out = run_script(
            RESOLVE_SCRIPT,
            "--inspect",
            "--user-config", str(self.user_cfg),
            "--project-config", str(self.project_cfg),
        )
        self.assertEqual(code, 0)
        self.assertEqual(out["effective"]["profile"], "standard")
        self.assertIn("profile", out["sources"])

        code, out = run_script(
            RESOLVE_SCRIPT,
            "--set", "subagents=parallel",
            "--scope", "project",
            "--template", str(template),
            "--project-config", str(self.project_cfg),
        )
        self.assertEqual(code, 0)
        self.assertEqual((out["old"], out["new"]), ("serial", "parallel"))
        text = self.project_cfg.read_text(encoding="utf-8")
        self.assertIn("# keep serial for local LLMs", text)
        self.assertIn("parallel", text)

        code, out = run_script(
            RESOLVE_SCRIPT,
            "--set", "ux_paths=docs/",
            "--scope", "project",
            "--template", str(template),
            "--project-config", str(self.project_cfg),
        )
        self.assertEqual(code, 2)
        self.assertIn("List key 'ux_paths' cannot be edited with --set", out["error"])

        good = self.root / "good.yml"
        good.write_text("defaults:\n  subagents: parallel\n", encoding="utf-8")
        code, out = run_script(RESOLVE_SCRIPT, "--validate-file", str(good))
        self.assertEqual(code, 0)
        self.assertTrue(out["ok"])

        bad = self.root / "bad.yml"
        bad.write_text("defalts:\n  subagents: parallel\n", encoding="utf-8")
        code, out = run_script(RESOLVE_SCRIPT, "--validate-file", str(bad))
        self.assertEqual(code, 2)
        self.assertIn("Unknown top-level key", out["error"])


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
        self.assertTrue((self.repo / init_out["tmp_dir"] / "baseline.json").exists())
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

    def test_verify_checked_phased_tasks_and_duplicates(self) -> None:
        plan_path = self.repo / "plan.md"

        # Empty plan should fail
        plan_path.write_text("# Empty plan\n\nNo tasks here.\n", encoding="utf-8")
        code, out = run_script(WORKSPACE_SCRIPT, "verify-checked", "--plan", str(plan_path))
        self.assertEqual(code, 1)
        self.assertFalse(out["ok"])
        self.assertEqual(len(out["structural_errors"]), 1)

        # Unchecked + missing SKIPPED reason + duplicate ID should all be caught
        plan_path.write_text(
            "### Phase 1: Code\n"
            "- [x] **[T-001]** `[CODE]` Done\n"
            "- [ ] **[T-002]** `[TEST]` Missing test\n"
            "### Phase 2: Docs\n"
            "- [x] **[T-001]** `[SPEC]` Duplicate task ID\n"
            "- [-] **[T-003]** `[DOC]` Missing skip reason\n",
            encoding="utf-8",
        )
        code, out = run_script(WORKSPACE_SCRIPT, "verify-checked", "--plan", str(plan_path))
        self.assertEqual(code, 1)
        self.assertFalse(out["ok"])
        self.assertEqual(out["unchecked_count"], 2)
        self.assertEqual(len(out["structural_errors"]), 1)
        self.assertEqual(out["structural_errors"][0]["task_id"], "T-001")

        # Clean phased plan passes
        plan_path.write_text(
            "### Phase 1: Code\n"
            "- [x] **[T-001]** `[CODE]` Done\n"
            "### Phase 2: Verification\n"
            "- [X] **[T-002]** `[TEST]` Executed\n"
            "### Phase 3: SSOT & Docs\n"
            "- [x] **[T-003]** `[SPEC]` Updated spec.md\n"
            "- [-] **[T-004]** `[DOC]` SKIPPED: Internal validation only\n",
            encoding="utf-8",
        )
        code, out = run_script(WORKSPACE_SCRIPT, "verify-checked", "--plan", str(plan_path))
        self.assertEqual(code, 0)
        self.assertTrue(out["ok"])
        self.assertEqual(out["checked"], 3)
        self.assertEqual(out["skipped"], 1)
        self.assertEqual(out["phases"], 3)
        self.assertEqual(out["task_ids_count"], 4)

    def test_stagnation_detection_with_stage_specific_roles(self) -> None:
        reviews = self.repo / "reviews"
        reviews.mkdir()
        (reviews / "plan-iter-1-plan-architect.md").write_text(
            "VERDICT: CHANGES_REQUESTED\n"
            "ROLE: plan-architect\n"
            "STAGE: plan\n"
            "ITERATION: 1\n"
            "### Blockers\n"
            "- [BLOCKER] [ID: task-bag] `[T-001]` — Split combined code and test changes into atomic tasks.\n",
            encoding="utf-8",
        )
        (reviews / "plan-iter-2-plan-architect.md").write_text(
            "VERDICT: CHANGES_REQUESTED\n"
            "ROLE: plan-architect\n"
            "STAGE: plan\n"
            "ITERATION: 2\n"
            "### Blockers\n"
            "- [BLOCKER] [ID: task-bag-2] `[T-001]` — Split combined code and test changes into atomic tasks.\n",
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

        (reviews / "impl-iter-1-code-qa.md").write_text(
            "VERDICT: CHANGES_REQUESTED\n"
            "### Blockers\n"
            "- [BLOCKER] [ID: missing-log] `Execution Log` — Paste raw test output.\n",
            encoding="utf-8",
        )
        (reviews / "impl-iter-2-code-qa.md").write_text(
            "VERDICT: CHANGES_REQUESTED\n"
            "### Blockers\n"
            "- [BLOCKER] [ID: edge-case] `src/app.py` — Handle None input.\n",
            encoding="utf-8",
        )
        code, out = run_script(
            WORKSPACE_SCRIPT,
            "check-stagnation",
            "--reviews-dir",
            str(reviews),
            "--stage",
            "impl",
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
            "--tmp-dir",
            str(self.repo / init_out["tmp_dir"]),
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
            "--tmp-dir",
            str(self.repo / init_out["tmp_dir"]),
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
            "--tmp-dir",
            str(self.repo / init_out["tmp_dir"]),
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
            "--tmp-dir",
            str(self.repo / init_out["tmp_dir"]),
        )
        self.assertEqual(code, 1)
        self.assertFalse(out["ok"])
        self.assertEqual(out["violations"][0]["file"], "src/dirty.py")


    def test_unique_slug_gets_numeric_suffix(self) -> None:
        names = []
        for _ in range(3):
            _, init_out = run_script(
                WORKSPACE_SCRIPT,
                "init",
                "--repo-root", str(self.repo),
                "--template", str(PLAN_TEMPLATE),
                "--slug", "dup-slug",
                "--feature-dir", "specs/001-login",
            )
            names.append(Path(init_out["workspace_dir"]).name)
        suffixes = [name.split("-", 1)[1] for name in names]
        self.assertEqual(suffixes, ["dup-slug", "dup-slug-2", "dup-slug-3"])

    def test_two_layer_layout_posix_paths(self) -> None:
        _, init_out = run_script(
            WORKSPACE_SCRIPT,
            "init",
            "--repo-root", str(self.repo),
            "--template", str(PLAN_TEMPLATE),
            "--slug", "layout-check",
            "--feature-dir", "specs/001-login",
        )
        ws, tmp = init_out["workspace_dir"], init_out["tmp_dir"]
        self.assertTrue(ws.startswith("specs/001-login/refines/"), ws)
        self.assertTrue(tmp.startswith(".specify/refines-tmp/"), tmp)
        for key in ("workspace_dir", "plan_path", "reviews_dir", "tmp_dir"):
            self.assertNotIn("\\", init_out[key])
        self.assertEqual(init_out["reviews_dir"], ws + "/reviews")
        self.assertTrue(init_out["plan_path"].startswith(ws + "/"))
        self.assertTrue((self.repo / tmp / "baseline.json").exists())

        _, hidden_out = run_script(
            WORKSPACE_SCRIPT,
            "init",
            "--repo-root", str(self.repo),
            "--template", str(PLAN_TEMPLATE),
            "--slug", "hidden-check",
            "--feature-dir", "specs/001-login",
            "--artifacts-location", "specify-hidden",
        )
        self.assertTrue(hidden_out["workspace_dir"].startswith(".specify/refines/"))

    def test_validate_review_accepts_all_roles(self) -> None:
        roles = [
            "plan-unified", "plan-architect", "plan-qa", "plan-ssot", "plan-ux",
            "code-unified", "code-architect", "code-qa", "code-ssot", "code-ux",
        ]
        for i, role in enumerate(roles):
            stage = "plan" if role.startswith("plan") else "impl"
            review = self.repo / f"review-{i}.md"
            review.write_text(
                f"VERDICT: APPROVED\nROLE: {role}\nSTAGE: {stage}\nITERATION: 1\n"
                "### Blockers\n\n### Warnings\n\n### Notes\nAll good.\n",
                encoding="utf-8",
            )
            with self.subTest(role=role):
                code, out = run_script(WORKSPACE_SCRIPT, "validate-review", "--file", str(review))
                self.assertEqual(code, 0)
                self.assertTrue(out["ok"])

        bad = self.repo / "bad.md"
        bad.write_text(
            "VERDICT: APPROVED\nROLE: plan-bogus\nSTAGE: plan\nITERATION: 1\n"
            "### Blockers\n- blocker without an id tag here\n### Warnings\n\n### Notes\n",
            encoding="utf-8",
        )
        code, out = run_script(WORKSPACE_SCRIPT, "validate-review", "--file", str(bad))
        self.assertEqual(code, 1)
        self.assertFalse(out["ok"])
        self.assertTrue(any("ROLE" in e for e in out["errors"]))
        self.assertTrue(any("Malformed blocker" in e for e in out["errors"]))

    def test_summarize_reviews_inherits_earlier_approval(self) -> None:
        reviews = self.repo / "reviews"
        reviews.mkdir()
        (reviews / "plan-iter-1-plan-unified.md").write_text(
            "VERDICT: APPROVED\nROLE: plan-unified\nSTAGE: plan\nITERATION: 1\n"
            "### Blockers\n\n### Warnings\n\n### Notes\nPlan is sound.\n",
            encoding="utf-8",
        )
        (reviews / "plan-iter-2-plan-qa.md").write_text(
            "VERDICT: CHANGES_REQUESTED\nROLE: plan-qa\nSTAGE: plan\nITERATION: 2\n"
            "### Blockers\n- [BLOCKER] [ID: missing-test] `[T-002]` — Add a concrete test command.\n"
            "### Warnings\n\n### Notes\n",
            encoding="utf-8",
        )
        code, out = run_script(
            WORKSPACE_SCRIPT, "summarize-reviews",
            "--reviews-dir", str(reviews), "--stage", "plan",
        )
        self.assertEqual(code, 0)
        entries = {(e["iteration"], e["role"]): e for e in out["entries"]}
        self.assertEqual(entries[(2, "plan-qa")]["verdict"], "CHANGES_REQUESTED")
        inherited = entries[(2, "plan-unified")]
        self.assertEqual(inherited["verdict"], "APPROVED (from iter 1)")
        self.assertEqual(inherited["inherited_from"], 1)
        self.assertIn("APPROVED (from iter 1)", out["markdown"])

    def test_stagnation_detects_repeated_id_and_paraphrase(self) -> None:
        reviews = self.repo / "reviews"
        reviews.mkdir()
        # Same blocker ID with reworded text -> ID-based detection
        (reviews / "plan-iter-1-plan-qa.md").write_text(
            "VERDICT: CHANGES_REQUESTED\nROLE: plan-qa\nSTAGE: plan\nITERATION: 1\n"
            "### Blockers\n- [BLOCKER] [ID: missing-test] `[T-002]` — Add a concrete test command.\n"
            "### Warnings\n\n### Notes\n",
            encoding="utf-8",
        )
        (reviews / "plan-iter-2-plan-qa.md").write_text(
            "VERDICT: CHANGES_REQUESTED\nROLE: plan-qa\nSTAGE: plan\nITERATION: 2\n"
            "### Blockers\n- [BLOCKER] [ID: missing-test] `[T-002]` — Please add one runnable test command for the validator.\n"
            "### Warnings\n\n### Notes\n",
            encoding="utf-8",
        )
        code, out = run_script(
            WORKSPACE_SCRIPT, "check-stagnation",
            "--reviews-dir", str(reviews), "--stage", "plan", "--current-iter", "2",
        )
        self.assertEqual(code, 0)
        self.assertTrue(out["stagnated"])
        self.assertIn("missing-test", out["reason"])

        # Different IDs, heavily overlapping wording -> Jaccard >= 0.65
        (reviews / "plan-iter-1-plan-qa.md").write_text(
            "VERDICT: CHANGES_REQUESTED\nROLE: plan-qa\nSTAGE: plan\nITERATION: 1\n"
            "### Blockers\n- [BLOCKER] [ID: alpha] `src/app.py` — Trim trailing spaces in the email field before validation runs.\n"
            "### Warnings\n\n### Notes\n",
            encoding="utf-8",
        )
        (reviews / "plan-iter-2-plan-qa.md").write_text(
            "VERDICT: CHANGES_REQUESTED\nROLE: plan-qa\nSTAGE: plan\nITERATION: 2\n"
            "### Blockers\n- [BLOCKER] [ID: beta] `src/app.py` — Trim trailing spaces in the email field before validation runs today.\n"
            "### Warnings\n\n### Notes\n",
            encoding="utf-8",
        )
        code, out = run_script(
            WORKSPACE_SCRIPT, "check-stagnation",
            "--reviews-dir", str(reviews), "--stage", "plan", "--current-iter", "2",
        )
        self.assertEqual(code, 0)
        self.assertTrue(out["stagnated"])
        self.assertIn("0.65", out["reason"])

    def test_verify_checked_execution_log_gate(self) -> None:
        plan_path = self.repo / "plan.md"
        base = (
            "### Phase 1: Code\n"
            "- [x] **[T-001]** `[CODE]` Done\n"
            "- [X] **[T-002]** `[TEST]` Executed\n"
        )
        plan_path.write_text(base + "## Execution Log\n- **Tests Run:** pending\n", encoding="utf-8")
        code, out = run_script(WORKSPACE_SCRIPT, "verify-checked", "--plan", str(plan_path))
        self.assertEqual(code, 1)
        self.assertFalse(out["ok"])
        self.assertTrue(any("Execution Log" in e["reason"] for e in out["structural_errors"]))

        plan_path.write_text(
            base + "## Execution Log\n- **Tests Run:** python3 -m unittest discover -s tests\n",
            encoding="utf-8",
        )
        code, out = run_script(WORKSPACE_SCRIPT, "verify-checked", "--plan", str(plan_path))
        self.assertEqual(code, 0)
        self.assertTrue(out["ok"])

        # All [TEST] tasks legitimately SKIPPED -> no Execution Log required
        plan_path.write_text(
            "### Phase 1: Code\n"
            "- [x] **[T-001]** `[CODE]` Done\n"
            "- [-] **[T-002]** `[TEST]` SKIPPED: no test harness in repo\n",
            encoding="utf-8",
        )
        code, out = run_script(WORKSPACE_SCRIPT, "verify-checked", "--plan", str(plan_path))
        self.assertEqual(code, 0)
        self.assertTrue(out["ok"])

    def test_resume_info_reports_status_and_next_state(self) -> None:
        _, init_out = run_script(
            WORKSPACE_SCRIPT, "init",
            "--repo-root", str(self.repo),
            "--template", str(PLAN_TEMPLATE),
            "--slug", "resume-check",
            "--feature-dir", "specs/001-login",
        )
        plan_path = self.repo / init_out["plan_path"]
        run_script(
            WORKSPACE_SCRIPT, "set-status",
            "--plan", str(plan_path), "--status", "implementing",
        )
        code, out = run_script(
            WORKSPACE_SCRIPT, "resume-info", "--repo-root", str(self.repo),
        )
        self.assertEqual(code, 0)
        self.assertEqual(out["status"], "implementing")
        self.assertEqual(out["next_state"], "State 6")
        self.assertEqual(Path(out["plan_path"]).name, "plan.md")
        self.assertTrue(out["unchecked_tasks"])

    @unittest.skipUnless(HAS_GIT, "git binary not available in test environment")
    def test_snapshot_and_rollback_preserves_uncommitted_bytes(self) -> None:
        self._git("init")
        self._git("config", "user.email", "test@example.com")
        self._git("config", "user.name", "Test User")
        self._git("add", ".")
        self._git("commit", "-m", "initial commit")

        (self.repo / "src" / "dirty.py").write_text("x = 5\n", encoding="utf-8")
        tmp_rel = ".specify/refines-tmp/rollback-test"
        code, out = run_script(
            WORKSPACE_SCRIPT, "snapshot",
            "--repo-root", str(self.repo),
            "--tmp-dir", tmp_rel,
            "--files", "src/app.py", "src/dirty.py", "src/ghost.py",
        )
        self.assertEqual(code, 0)
        self.assertTrue(out["ok"])
        manifest = json.loads(
            (self.repo / tmp_rel / "rollback-manifest.json").read_text(encoding="utf-8")
        )
        self.assertTrue(manifest["files"]["src/app.py"]["existed"])
        self.assertFalse(manifest["files"]["src/ghost.py"]["existed"])

        # Post-snapshot edits + a file that did not exist at snapshot time
        (self.repo / "src" / "app.py").write_text("print('changed')\n", encoding="utf-8")
        (self.repo / "src" / "ghost.py").write_text("boo\n", encoding="utf-8")

        code, out = run_script(
            WORKSPACE_SCRIPT, "rollback",
            "--repo-root", str(self.repo),
            "--tmp-dir", tmp_rel,
        )
        self.assertEqual(code, 0)
        self.assertIn("src/app.py", out["restored"])
        self.assertIn("src/ghost.py", out["removed"])
        # dirty.py keeps the snapshot bytes, not the git-committed version
        # (rollback must never run `git checkout`).
        self.assertEqual((self.repo / "src" / "dirty.py").read_text(encoding="utf-8"), "x = 5\n")
        self.assertEqual((self.repo / "src" / "app.py").read_text(encoding="utf-8"), "print('hello')\n")
        self.assertFalse((self.repo / "src" / "ghost.py").exists())

    @unittest.skipUnless(HAS_GIT, "git binary not available in test environment")
    def test_check_plan_only_specs_layout_and_untracked_files(self) -> None:
        self._git("init")
        self._git("config", "user.email", "test@example.com")
        self._git("config", "user.name", "Test User")
        self._git("add", ".")
        self._git("commit", "-m", "initial commit")

        _, init_out = run_script(
            WORKSPACE_SCRIPT, "init",
            "--repo-root", str(self.repo),
            "--template", str(PLAN_TEMPLATE),
            "--slug", "specs-layout",
            "--feature-dir", "specs/001-login",
        )
        ws = self.repo / init_out["workspace_dir"]
        tmp = self.repo / init_out["tmp_dir"]

        def check() -> tuple[int, dict]:
            return run_script(
                GUARDRAILS_SCRIPT, "check-plan-only",
                "--repo-root", str(self.repo),
                "--workspace", str(ws),
                "--tmp-dir", str(tmp),
            )

        plan_path = self.repo / init_out["plan_path"]
        plan_path.write_text(plan_path.read_text(encoding="utf-8") + "\n<!-- draft -->\n", encoding="utf-8")
        code, out = check()
        self.assertEqual(code, 0, msg=str(out))

        # New file inside the workspace stays allowed
        (ws / "reviews" / "note.md").write_text("note\n", encoding="utf-8")
        code, out = check()
        self.assertEqual(code, 0, msg=str(out))

        # New untracked file OUTSIDE the workspace is flagged even though its
        # parent directory is untracked (git status -uall expands the directory).
        (self.repo / "specs" / "002-other").mkdir()
        (self.repo / "specs" / "002-other" / "spec.md").write_text("# Other\n", encoding="utf-8")
        code, out = check()
        self.assertEqual(code, 1)
        self.assertIn("specs/002-other/spec.md", [v["file"] for v in out["violations"]])

    @unittest.skipUnless(HAS_GIT, "git binary not available in test environment")
    def test_check_ssot_scans_only_added_lines(self) -> None:
        self._git("init")
        self._git("config", "user.email", "test@example.com")
        self._git("config", "user.name", "Test User")
        (self.feature_dir / "spec.md").write_text(
            "# Login Specification\n\n## Patch Notes\n- Legacy entry from a previous release.\n",
            encoding="utf-8",
        )
        self._git("add", ".")
        self._git("commit", "-m", "spec with legacy changelog")

        # Pre-existing changelog-style content in HEAD must not fail the guard.
        code, out = run_script(
            GUARDRAILS_SCRIPT, "check-ssot", "--feature-dir", str(self.feature_dir),
        )
        self.assertEqual(code, 0)
        self.assertTrue(out["ok"])

        with (self.feature_dir / "spec.md").open("a", encoding="utf-8") as fh:
            fh.write("\nThe validator was previously broken, now it trims spaces.\n")
        code, out = run_script(
            GUARDRAILS_SCRIPT, "check-ssot", "--feature-dir", str(self.feature_dir),
        )
        self.assertEqual(code, 1)
        self.assertFalse(out["ok"])
        self.assertTrue(out["violations"])


if __name__ == "__main__":
    unittest.main()
