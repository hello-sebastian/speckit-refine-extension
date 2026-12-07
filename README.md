# SpecKit Refine (v0.3.0)

A disciplined post-implementation SpecKit extension for **leaf-level refinements** — small UI tweaks, validation fixes, copy adjustments, local edge cases, and minor UX polish — without the overhead of spinning up a full feature specification, while preserving **Single Source of Truth (SSOT)** discipline.

## When to Use `speckit.refine` vs Full SpecKit SDD

| Criterion | `speckit.refine` | Full SpecKit (`/speckit-specify` -> `implement`) |
| --- | --- | --- |
| **Feature State** | Already implemented in the repository | Net-new feature or unimplemented capability |
| **Blast Radius** | Leaf-level (local component, validation, helper, copy, styling) | Core domain logic, public APIs, DB schemas, cross-module contracts |
| **Backward Compatibility** | Preserved | May evolve contracts or data models |
| **Artifacts** | Isolated temporary plan in `.specify/refines/` (Impact Manifest + Phased Tasks) + present-tense SSOT updates | New feature directory under `specs/` |

If a refinement request breaches leaf-level boundaries during discovery or review, the engine stops immediately and escalates to `/speckit-specify`.

---

## Requirements & Installation

- **SpecKit** `>= 0.1.0`
- **Python** `>= 3.11` (standard library only — zero external packages required)
- **Git** (optional, strongly recommended for deterministic `Plan-Artifact-Only` isolation checks)

### Installing the Extension

Place this extension directory in your SpecKit extensions path, then optionally copy the configuration template:

```bash
cp templates/refine.yml.example .specify/refine.yml
```

For user-wide defaults across all repositories (for example, forcing serial subagent execution when running local LLMs):

```bash
mkdir -p ~/.specify
cp templates/refine.yml.example ~/.specify/refine.yml
```

---

## Commands, Profiles & Stage-Specific Reviewers

All four commands share one orchestration engine (`core/engine.md`) and invoke **stage-specific** reviewers backed by shared invariants in `core/review-principles.md` and `core/review-contract.md`:

| Command | Default Profile | Plan Reviewers (`State 4`) | Code Reviewers (`State 7`) | Plan / Impl Iter | Best For |
| --- | --- | --- | --- | :---: | --- |
| `/speckit-refine-quick` | `quick` | *(skipped)* | `code-unified` (1) | `0 / 1` | Copy tweaks, styling fixes, trivial edge cases |
| `/speckit-refine` / `/speckit-refine-standard` | `standard` | `plan-unified` (1) | `code-unified` (1) | `2 / 2` | Everyday post-implementation bugfixes & refinements |
| `/speckit-refine-careful` | `careful` | `plan-architect`, `plan-qa`, `plan-ssot` (3) | `code-architect`, `code-qa`, `code-ssot` (3) | `4 / 4` | Sensitive flows, complex validation, high-assurance polish |

### Why Separate `plan-*` and `code-*` Roles?

- **`plan-*` roles** audit pre-implementation rigor: root-cause diagnosis, unambiguous Target State, project context fit, atomic single-purpose tasks (no "task bags"), dependency phases, executable test strategy, and SSOT readiness.
- **`code-*` roles** audit post-implementation execution: 1:1 `[T-NNN]` task fidelity, optimal coding/design patterns, DRY/duplication, defects (from typos to structural bugs), optimization, raw test proof in `Execution Log`, and zero code-to-spec drift.
- **`plan-unified` & `code-unified`** cover all competencies of their three corresponding specialists in a concise rubric for `quick` and `standard` profiles.

---

## Plan Architecture (Internal SSOT)

Each temporary plan in `.specify/refines/<date>-<slug>/plan.md` separates **impact visibility** from **execution tracking**:

1. **Scope Check & User Constraints** — confirms `IN_SCOPE` and captures explicit user constraints/exclusions from `$ARGUMENTS` (e.g., *"do not change button color"*).
2. **Diagnosis, Target State, Context and Research** — verified root cause, testable Target State, affected touch-points, and repo patterns to reuse.
3. **Code Impact Manifest** — concise file list & rationale (no checkboxes).
4. **Test Impact Manifest** — test files & exact runnable test command (no checkboxes).
5. **SpecKit SSOT Impact Manifest** — present-tense updates to `spec.md`, `plan.md`, `tasks.md` (no checkboxes).
6. **User Documentation Impact Manifest** — affected `README.md`/`docs/` or `Unaffected: <reason>` (no checkboxes).
7. **Ordered Execution Tasks** — the **single source of truth for execution checkboxes** (`tasks.md` style), grouped into Phases (`### Phase 1: ...`, `### Phase 2: ...`) with checkpoints, unique `[T-001..T-NNN]` IDs, optional `[P]` parallel markers, and `[CODE]`/`[TEST]`/`[SPEC]`/`[DOC]` category tags.

---

## Configuration Hierarchy & Flags

Settings are resolved deterministically by `scripts/resolve_config.py` in ascending order of precedence:

1. **Built-in profile defaults** (`quick`, `standard`, `careful`)
2. **User global config** (`~/.specify/refine.yml`)
3. **Project config** (`.specify/refine.yml`)
4. **Inline flags in `$ARGUMENTS`**

All non-flag text in `$ARGUMENTS` — including custom constraints or exclusions — is preserved verbatim in `task_description`.

| Flag | Effect |
| --- | --- |
| `quick` / `standard` / `careful` / `--profile:<name>` | Switch active profile |
| `--only-plan` | Stop after drafting, reviewing, and summarizing the plan (zero code edits) |
| `--auto-approve` | Skip manual plan approval gate when `IN_SCOPE` and plan review passes |
| `--no-reviews` | Disable both plan and implementation review loops |
| `--plan-review-only` | Run plan review loop; skip implementation review |
| `--implementation-review-only` | Skip plan review; run implementation review |
| `--max-review <N>` | Override max review iterations for both stages |
| `--max-plan-review <N>` | Override max iterations for plan review only |
| `--max-implementation-review <N>` | Override max iterations for implementation review only |
| `--subagents-serial` / `--subagents-parallel` | Control whether specialist reviewers run sequentially or concurrently |
| `--artifacts-keep` / `--artifacts-cleanup` | Keep (gitignored) or delete `.specify/refines/<date>-<slug>/` on completion |

### Examples

```text
# Everyday refinement with an explicit user constraint
/speckit-refine Adjust submit button padding to 12px, do not change button color

# Plan only, zero code edits
/speckit-refine --only-plan Align empty-state padding on the billing table

# Careful profile with parallel stage-specific specialists (plan-* then code-*)
/speckit-refine-careful --subagents-parallel Fix race condition in search input debounce

# Fast autonomous polish
/speckit-refine-quick --auto-approve Change submit button label from "Send" to "Save"
```

---

## Workflow State Machine

```text
[State 0] resolve_config.py (4-layer config + flag validation + user constraints)
    |
[State 1] Read-Only Discovery & Scope Gate --(OUT_OF_SCOPE)--> Escalate to /speckit-specify
    | (IN_SCOPE)
[State 2] Hook: before_refine_plan + workspace.py init (git baseline + gitignore)
    |
[State 3] Draft 7-Section Plan (Impact Manifest + Section 7 Phased Ordered Tasks [T-NNN])
    |     + guardrails.py check-plan-only
    v
[State 4] Plan Review Loop (plan-unified OR plan-architect / plan-qa / plan-ssot)
    |     |-- ESCALATE_TO_FULL_SDD --> STOP & Escalate
    |     |-- Stagnation / Max Iter --> Human Decision Gate
    |     +-- APPROVED
    |     + Hook: after_refine_plan
    v
[State 5] Plan Gate
    |     |-- --only-plan --> STOP (return plan path)
    |     |-- --auto-approve --> Continue automatically
    |     +-- Default --> Wait for User Approval
    v
[State 6] Hook: before_refine_implement
    |     Execute Section 7 Phased Tasks [T-001..T-NNN] ([CODE], [TEST], [SPEC], [DOC])
    |     + workspace.py verify-checked (checkboxes, SKIPPED reasons, unique [T-NNN] IDs)
    |     + guardrails.py check-ssot
    v
[State 7] Implementation Review Loop (code-unified OR code-architect / code-qa / code-ssot)
    |     |-- ESCALATE_TO_FULL_SDD --> STOP & Escalate
    |     |-- Stagnation / Max Iter --> Human Decision Gate
    |     +-- APPROVED
    v
[State 8] Finalize status, Hook: after_refine_implement, retention (keep | cleanup)
```

---

## Deterministic Guardrails

1. **Pre-Flight Flag Validation (`scripts/resolve_config.py`):** Rejects conflicting flags and invalid numbers before execution starts, while preserving custom user comments.
2. **Plan-Artifact-Only Isolation (`scripts/guardrails.py check-plan-only`):** Snapshots pre-existing dirty files in `baseline.json` and verifies no repository file outside `.specify/refines/` was touched before approval.
3. **Ordered Task & Checklist Integrity (`scripts/workspace.py verify-checked`):** Fails if any task remains unchecked (`[ ]`), lacks a `SKIPPED: <reason>`, duplicates a `[T-NNN]` ID, or if no executable tasks exist.
4. **SSOT Purity & Stagnation Detection (`scripts/guardrails.py check-ssot`, `scripts/workspace.py check-stagnation`):** Blocks changelog/patch-note sections in SSOT docs and halts review loops when identical `[BLOCKER]` items persist across two consecutive iterations.

---

## Running Extension Tests

```bash
python3 -m unittest discover -s tests -v
```
