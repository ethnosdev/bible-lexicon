# Documentation Index & Organization Guide

Documentation under `docs/` is organized by purpose using lowercase `snake_case.md` filenames and relative Markdown links:

| Directory | Purpose | Naming Convention | Examples |
| :--- | :--- | :--- | :--- |
| `docs/designs/` | Technical specifications, database schemas, and implementation plans | `<phase>_<topic>.md` | [phase2a_clean_room_lexicon_upgrade.md](designs/phase2a_clean_room_lexicon_upgrade.md) |
| `docs/reports/` | Plain-English milestone reports, pilot summaries, and baseline comparisons | `<phase>_<milestone>_report.md` | [phase2a_tier1_pilot_report.md](reports/phase2a_tier1_pilot_report.md) |
| `docs/notes/` | Evergreen architectural background, linguistic conventions, and lessons learned | `<topic>.md` | [strongs_numbers.md](notes/strongs_numbers.md) |

## Rules for Future Agents & Contributors

1. **Keep `docs/` clean at the top level:** Place new documents inside `designs/`, `reports/`, or `notes/` rather than adding standalone files directly in `docs/` or the repository root.
2. **Use lowercase `snake_case` filenames:** Match existing conventions (e.g., `phase2b_lxx_integration.md`, `phase2a_tier2_report.md`, `lxx_versification.md`).
3. **Update this index:** Add a row to the Document Index below whenever creating or archiving a durable doc.
4. **Separate temporary workflow scratch files:** Brainstorms, draft reviews, or raw response archives belong in git-ignored scratch/archive paths—not committed under `docs/`.

---

## Document Index

| Document | Category | Status | Summary |
| :--- | :--- | :--- | :--- |
| [phase2a_clean_room_lexicon_upgrade.md](designs/phase2a_clean_room_lexicon_upgrade.md) | Design | Implemented (Tier 1 complete) | Zone A/B license isolation, flat `lexeme_id` homographs, round-robin sampling, atomic import, two-level QA, and pre-replace CC0 Audit Gate |
| [phase2a_tier1_pilot_report.md](reports/phase2a_tier1_pilot_report.md) | Report | Complete | Plain-English Tier 1 pilot report (`696` lemmas / `753` lexemes, `44` homograph splits, `0` hard failures) |
| [strongs_numbers.md](notes/strongs_numbers.md) | Note | Reference | Why Strong's numbers conflict with critical editions and clean-room `lexeme_id` design |
| [tier2_parallel_workflow.md](notes/tier2_parallel_workflow.md) | Note | Active Runbook | Sequential and 2–4 worker parallel batching (`--new`, `--batch-id`) for Tier 2 continuation |
