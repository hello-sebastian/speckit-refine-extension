---
slug: "{{SLUG}}"
created_at: "{{CREATED_AT}}"
feature_dir: "{{FEATURE_DIR}}"
profile: "{{PROFILE}}"
status: drafting
plan_review_iter: 0
impl_review_iter: 0
approved_by: null
---

# Refinement Plan: {{SLUG}}

## 1. Scope Check

- **Decision:** `IN_SCOPE`
- **Target Feature:** `{{FEATURE_DIR}}`
- **Rationale:** <!-- Explain why this change is a leaf-level post-implementation refinement and does not alter core modules, domain logic, backward compatibility, or data contracts. -->

## 2. Diagnosis, Context and Research

- **Root Cause:** <!-- Exact cause of the issue or discrepancy. -->
- **Affected Touch-Points:** <!-- Exact files, components, functions, and documentation sections. -->
- **Repository Patterns & Conventions:** <!-- Local patterns, helpers, styling rules, and test conventions observed in the codebase. -->

## 3. Code Modification Plan

- [ ] **[CODE-1]** `path/to/file` — <!-- Exact structural and behavioral change. -->

## 4. Test Modification Plan

- [ ] **[TEST-1]** `path/to/test_file` — <!-- Update existing test or add new test case covering the refinement and edge cases. -->
- [ ] **[TEST-2]** Run test suite (`<exact test command>`) and record raw verification output in the Execution Log.

## 5. SpecKit Documentation Update Plan (SSOT)

- [ ] **[SPEC-1]** `{{FEATURE_DIR}}/spec.md` (`<Section Name>`) — <!-- Present-tense update describing intended behavior as if present from the start. No changelog/patch notes. -->
- [ ] **[SPEC-2]** `{{FEATURE_DIR}}/plan.md` (`<Section Name>`) — <!-- Present-tense update if component details changed, or mark `- [-] **[SPEC-2]** SKIPPED: <reason>` if unaffected. -->
- [ ] **[SPEC-3]** `{{FEATURE_DIR}}/tasks.md` (`<Section Name>`) — <!-- Add and check off refinement task entry in present tense. -->

## 6. User Documentation Update Plan

- [ ] **[DOC-1]** `README.md` / `docs/...` — <!-- Update user-facing documentation, or mark `- [-] **[DOC-1]** SKIPPED: <reason>` if no user-facing docs are affected. -->

## Execution Log

- **Tests Run:** _Pending_
- **Deviations from Plan:** _None_
- **Review & Escalation Notes:** _None_
