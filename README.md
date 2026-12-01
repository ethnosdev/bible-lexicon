# Empirical Public-Domain Biblical Lexicon (Hebrew, Aramaic & Greek)

An open, corpus-driven lexicon covering every Hebrew, Aramaic, and Greek lemma in the Bible—derived empirically from primary ancient texts using AI-assisted distributional analysis and released into the **Public Domain (`CC0 1.0`)**.

---

## Why This Project Exists

Biblical students, translators, and software builders face an awkward gap in lexical resources:
* **Modern scholarly lexicons** (e.g., BDAG, HALOT, DCH) are high quality, but strictly copyrighted and expensive—locking them out of open Bible apps, global translation tools, and public datasets.
* **Classic public-domain lexicons** (e.g., Strong’s, BDB, Thayer’s) are over a century old and frequently rely on outdated 19th-century comparative philology and "root fallacies."

This project takes a different approach: **empirical, clean-room lexicography.** Rather than asking an LLM to recite memorized dictionaries, the pipeline forces the model to act strictly as a primary-text analyst—grouping usages, identifying grammatical frames, surfacing poetic parallels, and flagging genuine uncertainty directly from the ancient sentences themselves.

---

## Core Principles & Guardrails

1. **Public Domain (`CC0 1.0`) by Design:** All scripts, schemas, and generated lexicon entries are dedicated to the public domain with zero attribution hurdles or commercial restrictions.
2. **Clean-Room Empirical Discipline:** The LLM is prohibited from imitating copyrighted lexicons or citing Strong's numbers. Every sense must cite exact verse references from `batches/current_batch.md`.
3. **No Root Fallacy:** Meanings are derived from contextual syntax and usage—not speculative breakdown of compound words or three-letter roots.
4. **Honest Uncertainty:** Single-occurrence non-proper words or unresolved contexts marked `"low"` or `"medium"` confidence must include a non-null `"uncertainty_note"` explaining what remains uncertain.
5. **Physical Table Isolation & Pre-Publish Audit Gate:** `macula-hebrew` CC BY 4.0 annotations (`macula_class`, `macula_pos`, `stem`, `proper_type`, `strongnumberx`) live strictly inside `token_macula_internal` (never read by `scripts/05_publish.py`), public `pos` and `is_proper_noun` are derived empirically from primary texts, and staged exports pass an automated allowlist audit before replacing live deliverables.

---

## Primary Sources & Licensing Hygiene

To keep the final published lexicon cleanly in the Public Domain (`CC0`), third-party `CC BY 4.0` annotations remain isolated in internal database tables:

* **Greek New Testament:** [Nestle 1904](https://github.com/biblicalhumanities/Nestle1904) Greek text (**Public Domain**) with Ulrik Sandborg-Petersen’s morphological analysis (**CC0**). Hidden verification benchmarks pair Nestle Strong's base numbers (`<= 5624`) against the CC0 Dodson Greek Lexicon.
* **Hebrew & Aramaic Old Testament:** Westminster Leningrad Codex (**WLC**, **Public Domain**). Internal sampling and stem verification use [Clear-Bible/macula-hebrew](https://github.com/Clear-Bible/macula-hebrew) TSV annotations isolated in Zone B tables (`token_macula_internal` and `benchmark_hidden`) that are never shown to the LLM and never read by `scripts/05_publish.py`.

---

## How the Pipeline Works

The project uses a zero-dependency Python 3 standard-library pipeline backed by SQLite (`lexicon.db`, `PRAGMA user_version = 2`):

```text
raw_data/                  -> Primary texts (Nestle 1904 CC0 + WLC Public Domain + Dodson CC0)
scripts/
  ├── lexicon_common.py    -> Shared DB pragmas, enums, Roman numerals, verse renderer, NFC/regex helpers
  ├── 01_ingest.py         -> Builds fresh v2 SQLite DB with Zone A/B table isolation ($0)
  ├── 02_export.py         -> Flat round-robin stratified sampling & verse-budget packing ($0)
  ├── 03_import.py         -> Raw archival + per-lemma_id SAVEPOINT validation & import ($0)
  ├── 04_status.py         -> Progress, homograph splits, provenance & active batch age ($0)
  ├── 05_publish.py        -> Publishes CC0 JSON/JSONL (v2.0) after Pre-Replace Audit Gate ($0)
  ├── 06_verify.py         -> Two-level entry & orthographic-group QA + sole status flagger ($0)
  └── 07_build_site.py     -> Builds pure CC0 JSON/JS bundles for the static site ($0)
GEMINI.md                  -> Strict lexicographer rules & JSON schema (PROMPT_VERSION = "2.0")
batches/                   -> Outgoing primary-text evidence packets (batches/current_batch.md)
inbox/                     -> Incoming LLM JSON responses (inbox/response.json) & inbox/archive/
exports/                   -> Published CC0 1.0 deliverables (lexicon.json, lexicon.jsonl) & QA reports
tests/test_pipeline.py     -> Isolated zero-dependency unittest verification suite
tools/diff_phase1_phase2a.py -> Phase 1 vs Phase 2A Tier 1 comparison utility
site/                      -> Public project introduction, Q&A, and CC0 lexicon browser
```

### Priority Tiers & Verse-Budget Packing
* **Tier 1 — Pilot (`696` lemmas):** Every word occurring in **Jonah** (OT) and **Philippians** (NT).
* **Tier 2 — Core Vocabulary (`10+` occurrences)**
* **Tier 3 — Medium Frequency (`3–9` occurrences)**
* **Tier 4 — Rare & *Hapax Legomena* (`1–2` occurrences)**

`scripts/02_export.py` samples up to `25` verses (`<= 50` occurrences), `40` verses (`> 50` occurrences), or `60` verses for multi-stratum lemmas via flat round-robin stratification, then packs same-tier lemmas by verse budget (`--max-verses 100`, `--max-lemmas 20`, isolating lemmas exceeding `55` verses into solo batches).

### Export Schema (`v2.0`, `CC0-1.0`)
Each record in `exports/lexicon.json` and `exports/lexicon.jsonl` represents one empirical lexeme keyed by deterministic `lexeme_id` (`"{lemma_id}.{homograph_index}"`). When an orthographic spelling splits into `N >= 2` unrelated homographs, each sibling gets its own flat record (`is_homograph_split: true`, `homograph_count: N`, `orthographic_occurrences` intact, `lexeme_occurrences: null`). Single unsplit lemmas emit `homograph_index: 1` and `lexeme_occurrences = orthographic_occurrences`. Internal provenance (`model_name`, `prompt_version`, `batch_id`, `created_at`) stays strictly inside `lexicon.db`.

---

## Status & Verification Workflow

Entries in `lexicon.db` move through explicit verification states:
* `pending` — Queued for analysis.
* `exported` — Currently in an active batch (crash-resumed from `batch_samples` using the persisted `batch_id`).
* `drafted` — Passed atomic `03_import.py` validation (or recovered by `06_verify.py --apply-flags` once all hard checks pass).
* `needs_review` — Flagged solely by `06_verify.py --apply-flags` on hard QA checks (e.g., missing major verb stems, uncalibrated hapax confidence, packet citation issues).
* `verified` — Audited by human reviewers (protected unless `--force` is explicitly passed).

---

## Quick Usage

Rebuild a fresh v2 database from `raw_data/` (after backing up and removing any prior `lexicon.db*`):
```bash
python3 scripts/01_ingest.py
```

Check overall progress, homograph split counts, provenance breakdown, and active batch age:
```bash
python3 scripts/04_status.py
```

Export the next stratified batch (`--tier`, `--max-verses`, `--max-lemmas`, `--lemma-id`, `--force`, `--new`, `--batch-id`, `--out`):
```bash
python3 scripts/02_export.py --tier 1
```

Validate and import `inbox/response.json` (`--inbox`, `--batch-id`, `--model` optional, `--force` to update `verified`):
```bash
python3 scripts/03_import.py
```

For continuing Tier 2 with single-worker or 2–4 parallel subagent slots, see [docs/notes/tier2_parallel_workflow.md](docs/notes/tier2_parallel_workflow.md).

Run two-level verification (`--tier 0` for all, `--apply-flags` to update status, `--strict` to exit non-zero on flags):
```bash
python3 scripts/06_verify.py --tier 1 --apply-flags --strict
```

Publish audited CC0 outputs (`exports/lexicon.json` and `exports/lexicon.jsonl`, optional `--verified-only`):
```bash
python3 scripts/05_publish.py
```

Build the public static introduction & lexicon browser bundles and preview locally:
```bash
python3 scripts/07_build_site.py
python3 -m http.server -d site 8000
```

Run the automated test suite or compare Phase 1 vs. Phase 2A baselines:
```bash
python3 -m unittest tests/test_pipeline.py
python3 tools/diff_phase1_phase2a.py
```

---

## License

To the extent possible under law, the authors and contributors waive all copyright and related or neighboring rights to this work under the **CC0 1.0 Universal (Public Domain Dedication)**. See `LICENSE` for details.

## Acknowledgments

* **biblicalhumanities/Nestle1904** for providing the Public Domain Nestle 1904 text and CC0 morphological dataset.
* **The Westminster Leningrad Codex (WLC)** maintainers for preserving and freely sharing the Public Domain Hebrew/Aramaic text.
* **Clear Bible (`macula-hebrew`)** for open-source Hebrew text annotations used strictly in isolated internal tables for clean-room sampling and stem verification.
