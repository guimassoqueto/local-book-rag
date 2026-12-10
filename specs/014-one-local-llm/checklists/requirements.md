# Specification Quality Checklist: Removing gemma4 and the qwen LLMs

**Purpose**: Validate specification completeness and quality before proceeding to planning
**Created**: 2026-12-10
**Feature**: [spec.md](../spec.md)

## Content Quality

- [x] No implementation details (languages, frameworks, APIs)
- [x] Focused on user value and business needs
- [x] Written for non-technical stakeholders
- [x] All mandatory sections completed

## Requirement Completeness

- [x] No [NEEDS CLARIFICATION] markers remain
- [x] Requirements are testable and unambiguous
- [x] Success criteria are measurable
- [x] Success criteria are technology-agnostic (no implementation details)
- [x] All acceptance scenarios are defined
- [x] Edge cases are identified
- [x] Scope is clearly bounded
- [x] Dependencies and assumptions identified

## Feature Readiness

- [x] All functional requirements have clear acceptance criteria
- [x] User scenarios cover primary flows
- [x] Feature meets measurable outcomes defined in Success Criteria
- [x] No implementation details leak into specification

## Notes

- Items marked incomplete require spec updates before `/speckit-clarify` or `/speckit-plan`
- Iteration 1, 2026-12-10: three markers remain:
  - FR-006: the reply check's integration proof and its known cases;
  - FR-013: the ensemble benchmark, which can't form a panel with one local LLM;
  - FR-016: the runs in `docs/benchmark-results.md` that compared the removed models.

  Until they are answered, those three requirements have no settled acceptance criterion, and
  neither have FR-014's and FR-015's parts that follow FR-013 and FR-016, nor SC-001's exception
  for `docs/benchmark-results.md`.
- Iteration 2, 2026-12-10: the owner answered Q1: A, Q2: B, Q3: B, recorded in the spec's
  Clarifications.
  - FR-006 removes the reply check's integration proof and its known cases.
  - FR-013 removes the benchmark's ensemble variants. An experiment that sets `ensemble` is
    refused as an unknown field, since a variant forbids unknown fields.
  - FR-016 deletes the seven sections whole, and rewords the rest, so the document names none of
    the removed models.

  FR-014, FR-015, SC-001 and SC-005 follow, and US3 gained the ensemble refusal. All items pass.
- Checked against the code after the answers:
  - `report.py` has no ensemble-specific code;
  - only an experiment with an ensemble variant writes `shared`;
  - no metric is an ensemble's own;
  - every live link to `specs/002-gemma4-default-llm` is in something that is deleted.

  So FR-013's "what doesn't move" and SC-001's one exception hold.
- Names in the spec are the application's own surfaces: models, configuration keys, commands,
  files and experiments, as in `specs/006-remove-chapter-quiz`. The owner's input names the files
  and lines where the models appear. SC-003 names the project's own test and check commands, as
  earlier specs do.
- Checked against the code while writing:
  - a local model without a profile stops the app at startup, naming it
    (`llm_profiles has no entry for llm.model '…'`);
  - a benchmark variant without a profile is refused while the run's environment is described,
    before any result folder, workspace or model call;
  - an ensemble panel needs two or more distinct local models;
  - `benchmark-report` renders a result from its own file, without the current configuration;
  - `config/models.yaml` has named `gpt-oss:20b` as `llm.model` since its first commit.
