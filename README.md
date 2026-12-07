# SpecKit Refine

A disciplined post-implementation SpecKit extension for **leaf-level refinements** — small UI tweaks, validation fixes, copy adjustments, local edge cases, and minor UX polish — without the overhead of spinning up a full feature specification, while preserving **Single Source of Truth (SSOT)** discipline.

## When to Use `speckit.refine` vs Full SpecKit SDD

| Criterion | `speckit.refine` | Full SpecKit (`/speckit-specify` -> `implement`) |
| --- | --- | --- |
| **Feature State** | Already implemented in the repository | Net-new feature or unimplemented capability |
| **Blast Radius** | Leaf-level (local component, validation, helper, copy, styling) | Core domain logic, public APIs, DB schemas, cross-module contracts |
| **Backward Compatibility** | Preserved | May evolve contracts or data models |
| **Artifacts** | Isolated temporary plan in `.specify/refines/` + present-tense updates to existing SSOT docs | New feature directory under `specs/` |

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

## Commands & Profiles

The extension exposes four command entry points sharing one orchestration engine (`core/engine.md`):

| Command | Default Profile | Reviewers | Plan Reviews | Impl Reviews | Best For |
| --- | --- | --- | :---: | :---: | --- |
| `/speckit-refine-quick` | `quick` | `unified` (1) | `0` | `1` | Copy tweaks, styling fixes, trivial edge cases |
| `/speckit-refine` *(alias)* / `/speckit-refine-standard` | `standard` | `unified` (1) | `2` | `2` | Everyday post-implementation bugfixes & refinements |
| `/speckit-refine-careful` | `careful` | `architect`, `qa`, `ssot` (3) | `4` | `4` | Sensitive flows, complex validation, high-assurance polish |

---

## Configuration Hierarchy

Settings are resolved deterministically by `scripts/resolve_config.py` in ascending order of precedence (later layers override earlier ones):

1. **Built-in profile defaults** (`quick`, `standard`, `careful`)
2. **User global config** (`~/.specify/refine.yml`)
3. **Project config** (`.specify/refine.yml`)
4. **Inline flags in `$ARGUMENTS`**

### CLI Flags Reference

Flags can be placed anywhere in `$ARGUMENTS` (with or without leading `--`). All non-flag tokens are preserved as the refinement description.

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

> Conflicting flags (such as combining `--no-reviews` with `--plan-review-only`, or `--subagents-serial` with `--subagents-parallel`) fail immediately in State 0 before any workspace is created.

### Examples

```text
# Everyday refinement using standard profile
/speckit-refine Trim leading and trailing whitespace in the login email input

# Generate and review a plan only, without touching repository code
/speckit-refine --only-plan Align empty-state padding on the billing table

# Careful profile with parallel specialist reviewers on a fast cloud model
/speckit-refine-careful --subagents-parallel Fix race condition in search input debounce

# Fast autonomous polish with auto-approve
/speckit-refine-quick --auto-approve Change submit button label from "Send" to "Save"

# Local LLM setup: serial subagents and capped review budget
/speckit-refine-careful --subagents-serial --max-review 2 Validate ISO date format in filter bar
```

---

## Workflow State Machine

```text
[State 0] resolve_config.py (4-layer config + flag validation)
    |
[State 1] Read-Only Discovery & Scope Gate --(OUT_OF_SCOPE)--> Escalate to /speckit-specify
    | (IN_SCOPE)
[State 2] Hook: before_refine_plan + workspace.py init (git baseline + gitignore)
    |
[State 3] Draft Plan Artifact (.specify/refines/<date>-<slug>/plan.md)
    |     + guardrails.py check-plan-only
    v
[State 4] Plan Review Loop (unified OR architect/qa/ssot)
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
    |     Execute [CODE-*], [TEST-*], [SPEC-*] (present tense), [DOC-*]
    |     + workspace.py verify-checked
    |     + guardrails.py check-ssot
    v
[State 7] Implementation Review Loop (inspects diff, Execution Log, SSOT)
    |     |-- ESCALATE_TO_FULL_SDD --> STOP & Escalate
    |     |-- Stagnation / Max Iter --> Human Decision Gate
    |     +-- APPROVED
    v
[State 8] Finalize status, Hook: after_refine_implement, retention (keep | cleanup)
```

---

## Deterministic Guardrails

The orchestration engine enforces four script-backed invariants so LLM judgment is never the sole safety net:

1. **Pre-Flight Flag Validation (`scripts/resolve_config.py`):** Rejects conflicting flags and invalid numbers before execution starts.
2. **Plan-Artifact-Only Isolation (`scripts/guardrails.py check-plan-only`):** Snapshots pre-existing dirty files in `baseline.json` and verifies that no repository file outside `.specify/refines/` was created or modified prior to approval.
3. **Checklist Completion (`scripts/workspace.py verify-checked`):** Fails if any `[CODE-*]`, `[TEST-*]`, `[SPEC-*]`, or `[DOC-*]` item remains unchecked (`[ ]`) or skipped without an explicit `SKIPPED: <reason>`.
4. **SSOT Purity & Stagnation Detection (`scripts/guardrails.py check-ssot`, `scripts/workspace.py check-stagnation`):** Blocks changelog/patch-note sections in `spec.md`/`plan.md`/`tasks.md` and halts review loops when identical `[BLOCKER]` items persist across two consecutive iterations.

---

## Lifecycle Hooks

Projects can attach custom SpecKit hooks in `.specify/extensions.yml`:

- `before_refine_plan` — runs after Scope Gate passes, before plan drafting.
- `after_refine_plan` — runs after plan drafting/review completes, before the approval gate.
- `before_refine_implement` — runs right after approval, before code edits begin.
- `after_refine_implement` — runs after implementation, tests, SSOT checks, and review finish.

---

## Running Extension Tests

Verify all deterministic scripts from the extension root:

```bash
python3 -m unittest discover -s tests -v
```
