# SpecKit Refine — Orchestration Engine

You are executing the **SpecKit Refine** workflow for post-implementation, leaf-level refinements.
Follow every state transition strictly and in order. Never skip deterministic script checks.

Let `<EXT_ROOT>` be the root directory of this extension (the directory containing `extension.yml`, `core/`, `roles/`, `scripts/`, `templates/`).

---

## State 0: Bootstrap & Configuration Resolution

1. Run the configuration resolver script with the command's default profile (`<DEFAULT_PROFILE>`) and raw `$ARGUMENTS` (always use `--args=...` with `=` so leading hyphens in flags are preserved):
   ```bash
   python3 "<EXT_ROOT>/scripts/resolve_config.py"      --default-profile "<DEFAULT_PROFILE>"      --user-config "$HOME/.specify/refine.yml"      --project-config ".specify/refine.yml"      --args="<RAW_ARGUMENTS>"
   ```
2. Parse the JSON output:
   - If `"ok": false`, STOP immediately, report `"error"`, and suggest valid flags.
   - If `"task_description"` is empty, ask the user for the refinement description and wait.
3. Display the resolved configuration in a single status line:
   `> <summary_line>`
   Display any items in `"warnings"` immediately below it.
4. Store the resolved config values in working memory:
   - `profile`, `only_plan`, `auto_approve`, `reviews`, `subagents`, `artifacts_retention`
   - `effective_max_plan_review`, `effective_max_implementation_review`

---

## State 1: Discovery & Scope Gate (Read-Only)

**STRICT RULE: Do NOT create or modify any repository file during State 1.**

1. Locate the target SpecKit feature directory under `specs/` (or `.specify/feature.json` / project feature index) matching the refinement request. Read its `spec.md`, `plan.md`, `tasks.md`, and `.specify/memory/constitution.md` (if present).
2. Inspect the relevant repository source files, tests, and user docs to diagnose the exact root cause and blast radius.
3. Evaluate the **Scope Gate**:
   - **`IN_SCOPE`** only if ALL conditions hold:
     - Target feature is already implemented.
     - Change is leaf-level (local bugfix, edge-case fix, UI/copy/styling polish, validation tweak, local config/UX refinement).
     - Does NOT alter core domain architecture, shared/public API contracts, database schemas/migrations, security/auth boundaries, or backward compatibility.
     - Does NOT introduce a net-new feature requiring full specification.
   - **`OUT_OF_SCOPE`** if ANY condition fails.
4. If **`OUT_OF_SCOPE`**:
   - Do NOT initialize a refine workspace or edit any files.
   - Report the exact boundary violated and recommend running the full SpecKit workflow (`/speckit-specify` -> `/speckit-plan` -> `/speckit-tasks` -> `/speckit-implement`).
   - **STOP.**

---

## State 2: Workspace Initialization & Hook (`before_refine_plan`)

1. If `.specify/extensions.yml` defines enabled hooks under `hooks.before_refine_plan`, process them according to SpecKit hook rules (report YAML parse errors explicitly, skip hooks with non-empty `condition`, replace `.` with `-` in command invocations, e.g. `speckit.git.commit` -> `/speckit-git-commit`, and execute mandatory hooks before continuing).
2. Initialize the isolated workspace and git baseline:
   ```bash
   python3 "<EXT_ROOT>/scripts/workspace.py" init      --repo-root "."      --template "<EXT_ROOT>/templates/refine-plan.md"      --slug "<short-kebab-slug>"      --feature-dir "<FEATURE_DIR>"      --profile "<profile>"
   ```
3. Record `<WORKSPACE_DIR>`, `<PLAN_PATH>`, and `<REVIEWS_DIR>` from the JSON output.

---

## State 3: Drafting the Refinement Plan (Plan-Artifact-Only)

**STRICT RULE: Only `<PLAN_PATH>` may be edited during States 3 and 4.**

1. Populate all 6 sections of `<PLAN_PATH>`:
   - **Section 1 (Scope Check):** Decision `IN_SCOPE`, target feature, concrete rationale.
   - **Section 2 (Diagnosis, Context and Research):** Verified root cause, exact file/symbol touch-points, observed repo patterns and test conventions.
   - **Section 3 (Code Modification Plan):** Atomic checklist items `- [ ] **[CODE-1]** ...`.
   - **Section 4 (Test Modification Plan):** Atomic checklist items `- [ ] **[TEST-1]** ...` including the exact runnable test command.
   - **Section 5 (SpecKit Documentation Update Plan):** Present-tense SSOT updates for `spec.md`, `plan.md`, and `tasks.md` (`- [ ] **[SPEC-N]** ...`, or `- [-] **[SPEC-N]** SKIPPED: <reason>`).
   - **Section 6 (User Documentation Update Plan):** Concrete user doc updates or `- [-] **[DOC-1]** SKIPPED: <reason>`.
2. Run the Plan-Artifact-Only guardrail:
   ```bash
   python3 "<EXT_ROOT>/scripts/guardrails.py" check-plan-only      --repo-root "."      --workspace "<WORKSPACE_DIR>"
   ```
   If `"ok": false`, revert any unauthorized file modifications immediately before proceeding.

---

## State 4: Plan Review Loop

Skip the review loop if `effective_max_plan_review == 0` (still run `after_refine_plan` hook before State 5).

1. Select reviewer roles based on `profile`:
   - `quick` or `standard`: `["unified"]` -> `roles/reviewer-unified.md`
   - `careful`: `["architect", "qa", "ssot"]` -> `roles/reviewer-architect.md`, `roles/reviewer-qa.md`, `roles/reviewer-ssot.md`
2. Set `iter = 1`. While `iter <= effective_max_plan_review`:
   a. Bump iteration counter in frontmatter:
      ```bash
      python3 "<EXT_ROOT>/scripts/workspace.py" set-status         --plan "<PLAN_PATH>" --status "plan_review" --bump-plan-iter
      ```
   b. Run selected reviewer(s) for `STAGE: plan`, `ITERATION: <iter>`:
      - Respect `subagents`:
        - `serial`: invoke one reviewer at a time sequentially.
        - `parallel`: if the runtime supports concurrent subagents, invoke all selected reviewers in parallel; otherwise fall back to serial execution and note it.
      - Each reviewer reads `core/review-contract.md`, its role file, `<PLAN_PATH>`, target SSOT files, and relevant code files (strictly read-only).
      - Save each reviewer's output to `<REVIEWS_DIR>/plan-iter-<iter>-<role>.md`.
   c. Aggregate verdicts across all reviewers in this iteration:
      - **Any `ESCALATE_TO_FULL_SDD`**: Set plan status to `escalated`, present the blocker(s), recommend full SpecKit SDD workflow, and **STOP**.
      - **All `APPROVED`**: Set plan status to `plan_approved` and exit the review loop.
      - **Any `CHANGES_REQUESTED`**:
        1. Run stagnation check:
           ```bash
           python3 "<EXT_ROOT>/scripts/workspace.py" check-stagnation              --reviews-dir "<REVIEWS_DIR>" --stage plan --current-iter <iter>
           ```
        2. If `"stagnated": true` OR `iter == effective_max_plan_review`:
           - Set status to `needs_human_decision`.
           - Present the unresolved `[BLOCKER]` items clearly and ask the user or parent agent whether to: (a) revise with guidance, (b) override and proceed, or (c) escalate to full SDD. **WAIT for input.**
        3. Otherwise, address every `[BLOCKER]` in `<PLAN_PATH>`, re-run `guardrails.py check-plan-only`, increment `iter`, and repeat.
3. Run `hooks.after_refine_plan` if configured in `.specify/extensions.yml`.

---

## State 5: Plan Gate (`only-plan` / Approval Gate)

1. Run `guardrails.py check-plan-only` one final time to guarantee zero code edits occurred before approval.
2. Present a concise summary of `<PLAN_PATH>` (scope, files to edit, tests to run, SSOT/doc updates, and plan review outcome).
3. Branch on configuration:
   - **If `only_plan == true`**:
     - Update status to `plan_completed_only_plan`.
     - Provide the path `<PLAN_PATH>` and **STOP**.
   - **If `auto_approve == true`** AND plan was `IN_SCOPE` AND plan review did not end in `needs_human_decision`/`escalated`:
     - Run:
       ```bash
       python3 "<EXT_ROOT>/scripts/workspace.py" set-status          --plan "<PLAN_PATH>" --status "approved" --approved-by "auto-approve"
       ```
     - Proceed directly to State 6.
   - **Otherwise (default human gate)**:
     - Ask the user to approve `<PLAN_PATH>` (or request edits / abort). **WAIT for explicit approval.**
     - Once approved, run:
       ```bash
       python3 "<EXT_ROOT>/scripts/workspace.py" set-status          --plan "<PLAN_PATH>" --status "approved" --approved-by "user"
       ```

---

## State 6: Implementation & Verification

1. Run `hooks.before_refine_implement` if configured in `.specify/extensions.yml`.
2. Set plan status to `implementing`.
3. Execute `<PLAN_PATH>` sequentially across Sections 3, 4, 5, and 6:
   - **Code (`[CODE-*]`):** Apply each planned edit cleanly. Check off `- [x]` immediately after completion.
   - **Tests (`[TEST-*]`):** Add/update tests, execute the exact test command(s), and paste the concise raw test output (command, exit code, pass/fail summary) into `## Execution Log` under **Tests Run**. Check off `- [x]` only after tests pass.
   - **SpecKit SSOT (`[SPEC-*]`):** Update `spec.md`, `plan.md`, and `tasks.md` in **present tense** as timeless system truth. Never add changelogs, revision history, or patch notes. Check off `- [x]` (or `- [-] ... SKIPPED: <reason>`).
   - **User Docs (`[DOC-*]`):** Update affected user docs or verify `- [-] ... SKIPPED: <reason>`.
   - Log any justified deviations under **Deviations from Plan** in `## Execution Log`.
4. Run mandatory deterministic checks:
   ```bash
   python3 "<EXT_ROOT>/scripts/workspace.py" verify-checked --plan "<PLAN_PATH>"
   python3 "<EXT_ROOT>/scripts/guardrails.py" check-ssot --feature-dir "<FEATURE_DIR>"
   ```
   - Fix any unchecked items or SSOT violations before moving to State 7.

---

## State 7: Implementation Review Loop

Skip this state if `effective_max_implementation_review == 0`.

1. Select reviewer roles based on `profile`:
   - `quick` or `standard`: `["unified"]`
   - `careful`: `["architect", "qa", "ssot"]`
2. Set `iter = 1`. While `iter <= effective_max_implementation_review`:
   a. Bump iteration counter:
      ```bash
      python3 "<EXT_ROOT>/scripts/workspace.py" set-status         --plan "<PLAN_PATH>" --status "impl_review" --bump-impl-iter
      ```
   b. Invoke selected reviewer(s) for `STAGE: impl`, `ITERATION: <iter>` (respecting `subagents: serial | parallel`).
      - Reviewers inspect `<PLAN_PATH>`, `git diff`, `<FEATURE_DIR>/*.md`, and `Execution Log`.
      - Save each output to `<REVIEWS_DIR>/impl-iter-<iter>-<role>.md`.
   c. Aggregate verdicts:
      - **Any `ESCALATE_TO_FULL_SDD`**: Set status to `escalated`, report the architectural breach, and **STOP** for user guidance.
      - **All `APPROVED`**: Exit the loop and proceed to State 8.
      - **Any `CHANGES_REQUESTED`**:
        1. Run stagnation check:
           ```bash
           python3 "<EXT_ROOT>/scripts/workspace.py" check-stagnation              --reviews-dir "<REVIEWS_DIR>" --stage impl --current-iter <iter>
           ```
        2. If `"stagnated": true` OR `iter == effective_max_implementation_review`:
           - Set status to `needs_human_decision`.
           - Report unresolved `[BLOCKER]` items and pause for user or parent-agent decision. **STOP.**
        3. Otherwise, fix every `[BLOCKER]` in code/tests/docs, re-run the test suite (updating `Execution Log`), re-run `verify-checked` and `check-ssot`, increment `iter`, and repeat.

---

## State 8: Finalization, Hooks & Artifact Retention

1. Set plan status to `completed`:
   ```bash
   python3 "<EXT_ROOT>/scripts/workspace.py" set-status      --plan "<PLAN_PATH>" --status "completed"
   ```
2. Run `hooks.after_refine_implement` if configured in `.specify/extensions.yml`.
3. Apply `artifacts_retention`:
   - `keep`: Leave `<WORKSPACE_DIR>` intact (already gitignored under `.specify/refines/`).
   - `cleanup`: Remove `<WORKSPACE_DIR>` after summarizing results.
4. Output a concise final report listing:
   - Modified code, test, SSOT, and user documentation files
   - Test command executed and pass status
   - Review iterations completed (plan / implementation) and any non-blocking `[WARN]` notes
   - Workspace status (`kept at <WORKSPACE_DIR>` or `cleaned up`)
