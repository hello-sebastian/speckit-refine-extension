# Changelog

## [0.2.0] - 2026-12-07

### Changed

- **Breaking:** Replaced the planning-only `speckit.refine.plan` command with
  profile-based commands sharing one orchestration engine:
  `speckit.refine` (alias for standard), `speckit.refine.quick`,
  `speckit.refine.standard`, and `speckit.refine.careful`.
- **Breaking:** Lifecycle hooks renamed from `hooks.before_refine` /
  `hooks.after_refine` to `before_refine_plan`, `after_refine_plan`,
  `before_refine_implement`, and `after_refine_implement`.

### Added

- Deterministic guardrail scripts (`scripts/resolve_config.py`,
  `scripts/workspace.py`, `scripts/guardrails.py`) with unit tests (`tests/`).
- Isolated plan artifacts in `.specify/refines/<date>-<slug>/` with a
  checkbox workflow (`templates/refine-plan.md`).
- Specialist reviewer roles (`roles/`) and a shared review contract
  (`core/review-contract.md`).
- Orchestration state machine (`core/engine.md`) with scope gate, review
  loops, stagnation detection, and escalation protocol.
- Configuration cascade (`templates/refine.yml.example`) with CLI flags such
  as `--only-plan`, `--auto-approve`, review modes, and iteration limits.

## [0.1.0] - 2026-12-07

### Added

- Initial release of the `refine` extension for Spec Kit.
- `speckit.refine.plan` command: diagnoses post-implementation discrepancies
  and produces a Modification Plan for user approval (planning-only; never
  edits files). Includes an architectural safety check that rejects major
  changes and recommends the full SpecKit cycle instead.
- Checks `.specify/extensions.yml` for `hooks.before_refine` and
  `hooks.after_refine` entries.