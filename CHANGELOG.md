# Changelog

## [1.0.0] - 2026-12-07

### Added

- Initial release of the `refine` extension for Spec Kit.
- `speckit.refine.plan` command: diagnoses post-implementation discrepancies
  and produces a Modification Plan for user approval (planning-only; never
  edits files). Includes an architectural safety check that rejects major
  changes and recommends the full SpecKit cycle instead.
- Checks `.specify/extensions.yml` for `hooks.before_refine` and
  `hooks.after_refine` entries.