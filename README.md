# Speckit Refine Extension

A [Spec Kit](https://github.com/github/spec-kit) extension that adds
`speckit.refine.plan` — a planning-only command for post-implementation
refinements.

It diagnoses a small discrepancy, oversight, or refinement that surfaced
after a SpecKit feature was implemented, runs an architectural safety check,
and produces a detailed Modification Plan (code, tests, SpecKit docs, user
docs). It **never edits files**; implementation happens only after the user
approves the plan. Major changes are rejected with a recommendation to run
the full SpecKit cycle (`/speckit.specify` or `/speckit.clarify` +
`/speckit.plan` + `/speckit.tasks` + `/speckit.implement`) instead.

Project-agnostic: it detects the project layout and feature folder at runtime
(`.specify/feature.json`, `specs/` or `.specify/specs/`).

## Install

From a clone of this repository:

```bash
git clone https://github.com/hello-sebastian/speckit-refine-extension.git
specify extension add --dev speckit-refine-extension/
```

Or from a packaged release archive:

```bash
specify extension add refine --from <archive-url>
```

## Usage

Invoke in your coding agent's chat, not the terminal:

```text
/speckit.refine.plan <description of the problem or refinement>
```

## Hooks

The command checks `.specify/extensions.yml` for `hooks.before_refine` and
`hooks.after_refine` entries and surfaces or executes them accordingly
(mandatory hooks run automatically; optional hooks are offered for
confirmation).

## Naming note

Spec Kit manifests require three-segment command names
(`speckit.{extension-id}.{command}`), so the canonical command name is
`speckit.refine.plan`. Earlier loose distributions of this command used the
two-segment name `speckit.refine`; that form cannot be registered as an
extension command.

## License

MIT — see [LICENSE](LICENSE).