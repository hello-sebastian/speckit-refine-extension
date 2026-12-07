# Review Output Contract

Every reviewer (whether running as an isolated subagent or sequential persona pass) MUST produce output adhering strictly to this contract. Save each review to:

`<WORKSPACE_DIR>/reviews/<stage>-iter-<N>-<role>.md`

Where:
- `<stage>` is `plan` or `impl`
- `<N>` is the 1-based iteration integer (`1`, `2`, ...)
- `<role>` is `unified`, `architect`, `qa`, or `ssot`

## Mandatory Output Format

```markdown
VERDICT: APPROVED | CHANGES_REQUESTED | ESCALATE_TO_FULL_SDD
ROLE: <unified | architect | qa | ssot>
STAGE: <plan | impl>
ITERATION: <N>

### Blockers
- [BLOCKER] [ID: <short-kebab-id>] `<file-or-section>` — <Concrete defect and exact remediation required.>

### Warnings
- [WARN] [ID: <short-kebab-id>] `<file-or-section>` — <Minor observation or non-blocking improvement.>

### Notes
<Brief 1-3 sentence rationale justifying the verdict.>
```

## Strict Rules

1. **Verdict Semantics:**
   - `APPROVED`: Zero `[BLOCKER]` items. Warnings alone MUST NOT prevent approval.
   - `CHANGES_REQUESTED`: One or more `[BLOCKER]` items exist, and the change remains within leaf-level refinement scope.
   - `ESCALATE_TO_FULL_SDD`: The proposed plan or implementation violates leaf-level boundaries (alters core domain logic, breaks backward compatibility, modifies public API/DB/data contracts, spans cross-cutting architecture, or introduces a net-new feature). MUST include at least one `[BLOCKER]` explaining the boundary breach.
2. **Empty Sections:** If there are no Blockers or Warnings, write `- None` under that heading. Never omit the headings.
3. **Line Format for Blockers:** Every blocker MUST start on its own line with `- [BLOCKER] [ID: <short-kebab-id>]` so deterministic stagnation checks can compare blockers across iterations.
4. **Evidence-Based Only:** Cite exact file paths, symbol names, line numbers, test commands, or spec sections. Do not invent hypothetical bugs without verifying the codebase.
5. **No Code Edits by Reviewers:** Reviewers are strictly read-only. Never modify repository files or `plan.md`.
