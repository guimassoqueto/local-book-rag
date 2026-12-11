# Specification Quality Checklist: Save answers and summaries to an Obsidian vault

**Purpose**: Validate specification completeness and quality before proceeding to planning
**Created**: 2026-12-11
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

- First pass, 2026-12-11: three requirements worded "Nothing MUST" or "Neither MUST" (FR-002,
  FR-008, FR-028) were ambiguous, and FR-014's last rule left out answers that cite nothing
  without abstaining. All four were reworded. A book removed between the answer and the save was
  an edge case with no requirement, and FR-026 now covers it. Second pass: every item passes.
- The spec names the product's own interface: `OBSIDIAN_VAULT`, the tabs' buttons, the `ask` and
  `summarize` commands, `doctor`, and Obsidian's properties and links. That is what the owner sees
  and uses, as in the earlier specs, not an implementation choice. It names no language, framework,
  library or file format beyond Markdown.
- How a note is written whole (the bead says a temporary file and a rename), how the mount is made
  optional in Compose, and how the startup check reaches the folder are left to the plan.
- The owner settled the four choices that had no clear default before the spec was written: the
  vault is a host folder (constitution 3.3.0), saved by a button, not automatically, replaced by
  chapter and type, and answers filed by their citations. The spec makes three other choices,
  each with its reason in Assumptions or the requirements, which the owner can change:
  - every chapter's folder and note is created at a book's first save (FR-010);
  - the save isn't offered through the tabs' HTTP API (FR-029);
  - a summary replaces the earlier one of its type whatever its language.
- Owner's clarifications, 2026-12-11 (spec, Clarifications). A vault path that doesn't exist or
  can't be written to stops the stack, and only an unset, empty or blank setting means no vault,
  with no "Save to vault" shown. Without a vault, every Chat answer gets "Download the answer", a
  single model's included. FR-001, FR-004, FR-005, FR-030, SC-007, the stories' scenarios and an
  edge case changed to match. Validation passed again.
