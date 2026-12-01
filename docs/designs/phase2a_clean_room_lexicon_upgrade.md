# Phase 2A Design Document: Stage 1 Clean-Room Lexicon Upgrade

* **Author:** Project Maintainer & EGM Design Review
* **Date:** 2026-11-30
* **Status:** Resolved (Ready for Implementation)

---

## The Problem

The Tier 1 pilot covered 696 lemmas occurring in Jonah and Philippians (out of 14,042 biblical lemmas across 607,255 tokens), with 689 of 696 entries passing initial automated citation and rule checks. Inspecting the generated entries, SQLite schema, and raw source files revealed six structural defects that must be corrected before scaling to the remaining 13,346 lemmas in Tiers 2–4 (less frequent vocabulary bands across the rest of the Bible):

1. **CC BY 4.0 license leak in CC0 exports:** `exports/lexicon.json` and `exports/lexicon.jsonl` currently publish a `"pos"` field copied from `lemmas.pos`. For Hebrew and Aramaic, `scripts/01_ingest.py` populates `lemmas.pos` from Clear-Bible `macula-hebrew`'s `class` column, which is licensed under **CC BY 4.0**. Storing primary texts and CC BY 4.0 annotations in the same `tokens` and `lemmas` tables breaks the CC0 1.0 guarantee on public exports.
2. **Incomplete verb-stem coverage from uniform sampling:** Selecting 25–40 evenly spaced verses caused all 7 hard verification failures in Tier 1. High-frequency Hebrew verbs (`הָיָה`, `עָשָׂה`, `בּוֹא`, `שׁוּב`, `לָקַח`, `יָדַע`, `נָשָׂא`) missed attested verb stems—such as Niphal, Hophal, Pual, Polel, and Piel—even when those stems occur 10 to 99 times in the corpus.
3. **Conflated homographs and multi-POS entries:** Keying entries 1-to-1 on `(lang, lemma)` merges unrelated words into single dictionary entries: `אֵת` merges 10,941 direct object markers, 924 prepositions ("with"), and 5 nouns ("plowshare"); `אֵל` merges "God" (241) and "these" (9); `עָנָה` merges distinct verbs meaning "answer", "afflict", "sing", and "be occupied". Across the corpus, 383 lemmas span multiple parts of speech.
4. **Text rendering and source-parsing defects:**
   * Discarding `macula-hebrew`'s `after` whitespace and maqqef column inserts spaces inside Hebrew words (`וַ יֹּאמְרוּ֩`, `אֱלֹהֵי הֶ֑ם`).
   * Single-language verse queries truncate mixed Hebrew/Aramaic verses such as `GEN 31:47` and `JER 10:11`.
   * Multi-occurrence verses print duplicate lines inside evidence packets (`2TI 3:11`).
   * Greek `surface` strings retain punctuation, hyphenated Greek morphology tags (`PRT-N`, `ADV-I`, `COND-K`) fall through unmapped, and `Nestle1904` Greek Extended oxia accents (`βίβλος`, `τίς`) fail to match Unicode Normalization Form C (NFC) tonos (`βίβλος`, `τίς`).
5. **Citation enforcement and verification blind spots:** `scripts/03_import.py` checks `cited_refs` against the whole `tokens` table rather than the exported batch packet (allowing unshown memory-recalled verses), replaces `batch_id` with `"RESUMED"` on crash recovery, deletes raw LLM responses after import, exits `0` on errors, and flags single-occurrence proper nouns as overconfident hapax (single-occurrence) entries. `scripts/06_verify.py` omits Aramaic verb stems, matches stem names via substrings, and cannot tell whether a missed stem was omitted by the sampler or overlooked by the LLM.
6. **High weekly interactive turn counts:** Packing only 1 lemma per batch whenever `total_count > 50` required hundreds of separate manual `02_export.py` → interactive LLM → `03_import.py` turns for Tier 1 alone.

---

## Overview

Phase 2A upgrades the zero-dependency Python 3 standard-library pipeline (`scripts/01_ingest.py` through `scripts/06_verify.py`, `GEMINI.md`, and a shared `scripts/lexicon_common.py` module) while keeping the interactive weekly-credit Stage 1 workflow. External CC BY 4.0 annotations from `macula-hebrew` remain isolated in an internal-only database table for sampling and verification; they are never shown to the LLM and never read by `scripts/05_publish.py`.

Because no external applications consume Phase 1 intermediate files, the Phase 1 database and exports are archived before rebuilding `lexicon.db` from source files. Downstream export databases, per-token tagging, and review web UI updates are excluded so Phase 2A focuses solely on CC0 export purity, homograph separation, sampling recall, and verification accuracy—confirmed on a Tier 1 (Jonah and Philippians) pilot re-run.

---

## Goals

* **Verifiable CC0 1.0 purity in exports:** Move all `macula-hebrew` CC BY 4.0 fields into a separate internal table, remove `lemmas.pos`, derive public `pos` and `is_proper_noun` values empirically from primary texts, and enforce a pre-publish CC0 Audit Gate on staged output files before replacing `exports/lexicon.json` and `exports/lexicon.jsonl`.
* **Flat 1-to-N empirical homograph records:** Split multi-homograph spellings into separate single-lexeme export records keyed by deterministic `lexeme_id`, recording `orthographic_occurrences` on every record and `lexeme_occurrences` (`null` when split) so future Septuagint and token-tagging phases attach without schema rewrites.
* **High-recall clean-room sampling and verse-budget packing:** Use flat round-robin sampling over internal `macula-hebrew` part-of-speech, stem, and disambiguated `strongnumberx` strata (excluding pronouns) and Greek primary morphology so attested strata appear in `batches/current_batch.md`, re-sorted canonically to hide grouping signals, while packing up to 100 verses and 20 lemmas per batch.
* **Controlled lexical conventions:** Enforce a closed 20-category `semantic_domain` list, provide compact Society of Biblical Literature (SBL) Academic transliteration rules with non-blocking lint warnings, and exempt empirically tagged proper nouns from single-occurrence hapax flags (cross-checked internally).
* **Packet-scoped validation and fault isolation:** Preserve Hebrew spacing, maqqef, paseq, and mixed-language verses intact; clean Greek surface tokens while preserving elision apostrophes; enforce packet-only `cited_refs` with NFC normalization; archive raw LLM responses; centralize `drafted <-> needs_review` status control in `scripts/06_verify.py`; and separate sampler omissions from LLM omissions.
* **Validated Tier 1 pilot re-run:** Re-run Jonah and Philippians interactively after archiving Phase 1 and verify zero missing major verb stems, accurate homograph splits (`אֵת`, `אֵל`, `עָנָה`), zero false proper-noun hapax flags, and zero CC BY 4.0 leakage.

---

## Non-Goals

* **`site/` Tier 1 review web UI updates (`scripts/07_build_site.py`, `site/index.html`, `site/app.js`, `site/styles.css`, `site/data/*`):** Dropped from Phase 2A scope. Existing `site/` files and scripts remain untouched as a Phase 1 snapshot until a dedicated web UI pass is scheduled.
* **`exports/lexicon_public.db` (SQLite distribution):** Deferred until Phase 2B (Septuagint) and Stage 2 (all-occurrence token tagging) finalize the public schema.
* **`attested_forms` export field:** Deferred to avoid exposing `macula-hebrew` CC BY 4.0 morpheme boundaries, Masoretic cantillation variants, and unattributed surface forms on split homographs.
* **Septuagint (`Swete LXX`, Henry Barclay Swete's Greek Old Testament) prep and versification:** Decoupled into Phase 2B.
* **Stage 2 all-occurrence sense tagging (`08_tag_senses.py`, `token_senses`, `sense_occurrences.jsonl`):** Deferred to a future project.
* **Paid automated LLM API runner (`09_run_pipeline.py`):** Excluded; the pipeline remains a zero-dependency interactive loop using weekly LLM chat credits.
* **In-place SQLite schema migration of Phase 1 `lexicon.db`:** Replaced by archiving Phase 1 outputs and rebuilding `lexicon.db` cleanly.

---

## Technical Plan

### 1. System Architecture & Data Flow

The pipeline runs exclusively on the Python 3 standard library and one local SQLite database (`lexicon.db`, `PRAGMA user_version = 2`), enforcing **table-level isolation** between Core Pipeline Tables (Zone A) and Internal-Only Tables (Zone B) that `scripts/05_publish.py` never queries. `tokens` stores primary-text WLC (Westminster Leningrad Codex) and Nestle 1904 verse sequences (including WLC/MACULA morpheme boundaries internally) and is never exported; `lemmas` and `lexicon_entries` form the CC0 1.0 export source because exported lemmas, `orthographic_occurrences`, empirically assigned `pos`, and `is_proper_noun` derive solely from primary texts and LLM analysis. Read-only `scripts/04_status.py` is omitted from the data-flow diagram below for clarity.

```mermaid
flowchart TD
    Raw["raw_data/<br/>Nestle 1904 (PD/CC0) · WLC/MACULA TSV · Dodson (CC0)"] --> Ingest["01_ingest.py"]
    Common["scripts/lexicon_common.py<br/>DB pragmas · enums · verse renderer · NFC normalizers"] -.-> Ingest
    Common -.-> Export
    Common -.-> Import
    Common -.-> Verify
    Common -.-> Publish

    subgraph DB ["lexicon.db (SQLite WAL, user_version = 2)"]
        subgraph ZoneA ["Zone A: Core Pipeline Tables (Public Export Source: Lemmas + Entries)"]
            Tokens["tokens (internal corpus verses, primary lemma, greek_morph_cc0)"]
            Lemmas["lemmas (lemma_id, lang, lemma, orthographic_occurrences, status)"]
            Entries["lexicon_entries ((lemma_id, homograph_index), lexeme_id, empirical pos, entry_json, provenance)"]
        end
        subgraph ZoneB ["Zone B: Internal-Only Tables (Never Read by 05_publish.py)"]
            Macula["token_macula_internal (macula_class, stem, proper_type, strongnumberx)"]
            Bench["benchmark_hidden (deduplicated & indexed)"]
            Samples["batch_samples (batch_id, lemma_id, ref)"]
            Verif["verification_reports ((lemma_id, homograph_index))"]
        end
    end

    Ingest --> Tokens
    Ingest --> Lemmas
    Ingest --> Macula
    Ingest --> Bench

    Tokens --> Export["02_export.py"]
    Lemmas --> Export
    Macula --> Export
    Export --> Samples
    Export --> Packet["batches/current_batch.md<br/>(Canonical token_seq order, no MACULA tags)"]

    Rules["GEMINI.md (PROMPT_VERSION = 2.0)"] --> LLM["Interactive LLM Session"]
    Packet --> LLM
    LLM --> Inbox["inbox/response.json"]

    Inbox --> Import["03_import.py"]
    Lemmas --> Import
    Samples --> Import
    Import --> Archive["inbox/archive/"]
    Import --> Entries

    Entries --> Verify["06_verify.py"]
    Lemmas --> Verify
    Tokens --> Verify
    Samples --> Verify
    Macula --> Verify
    Bench --> Verify
    Verify --> Verif
    Verify --> Report["exports/verification_report.json"]

    Entries --> Publish["05_publish.py + Pre-Replace CC0 Audit Gate"]
    Lemmas --> Publish
    Publish --> Exports["exports/lexicon.json & lexicon.jsonl (CC0 1.0)"]
```

### 2. Shared Core Module (`scripts/lexicon_common.py`)

A single Python 3 standard-library module keeps SQLite pragmas, shared vocabularies, Unicode folding, Greek morphology mapping, verse rendering, and clean-room validation regular expressions synchronized across `scripts/01_ingest.py` through `scripts/06_verify.py`:

* **`SCHEMA_VERSION = 2`, `PROMPT_VERSION = "2.0"`, and `connect_db(db_path, expected_version=2)`:** Opens SQLite with `PRAGMA foreign_keys = ON`, `PRAGMA journal_mode = WAL`, and `PRAGMA busy_timeout = 5000`. When `expected_version` is not `None`, verifies `PRAGMA user_version == expected_version` before executing queries so Phase 1 databases fail fast. `01_ingest.py` passes `expected_version=None` when creating a fresh database.
* **Controlled Vocabularies:**
  * `POS_ENUM`: closed 12-value empirical part-of-speech list (`noun`, `verb`, `adj`, `adv`, `pron`, `prep`, `conj`, `ptcl`, `art`, `num`, `interj`, `foreign`).
  * `SEMANTIC_DOMAINS`: closed 20-category, slash-free list (`Being & Existence`, `Motion & Travel`, `Speech & Communication`, `Cognition & Perception`, `Emotion & Attitude`, `Kinship & Social`, `Authority & Governance`, `Law & Justice`, `Conflict & Violence`, `Ritual & Worship`, `Supernatural & Divine`, `Life & Body`, `Nature & Environment`, `Material & Artifacts`, `Space & Location`, `Time & Sequence`, `Quantity & Degree`, `Value & Ethics`, `Possession & Exchange`, `Grammatical & Function`).
* **Homograph Helpers (`ROMAN_NUMERALS`, `make_lexeme_id`, `format_display_lemma`):** Builds deterministic string identifiers (`"{lemma_id}.{homograph_index}"`) and display headings (`lemma` when unsplit; `f"{lemma} {roman}"` using `ROMAN_NUMERALS` 1–10 with a programmatic Roman-numeral converter above 10 when split).
* **`nestle_pos_from_morph(morph_tag)`:** Lives centrally in `scripts/lexicon_common.py` for sampler stratification in `scripts/02_export.py`, matching `"A-NUI"` before base-prefix parsing (`t.split("-")[0]`) and mapping `"INJ"` to `"interj"` so hyphenated Nestle tags (`PRT-N`, `ADV-I`, `COND-K`) align with `POS_ENUM`.
* **`render_verse(token_rows, target_lemma, target_lang)`:** Consumes ordered `(before_text, surface, after_text, lemma, lang)` tuples, wraps matching `(lang, lemma)` `surface` tokens in `【...】` while keeping `before_text` and `after_text` outside brackets, inserts spaces around WLC paseq (`׀`) and after mid-verse Masoretic paragraph markers (`ס`, `פ`) idempotently, and returns `.strip()`.
* **Normalization & Shared Audit Patterns:** `normalize_lemma_nfc(text)` applies `unicodedata.normalize("NFC", text.strip())` (folding Greek Extended oxia to NFC tonos). Exports `FORBIDDEN_LEXICON_RE` (expanded to block `MACULA`, `OSHB`, `SDBH`, and `Dodson` alongside copyrighted lexicons), `STRONGS_CODE_RE` (`\b[GH]\d{3,5}[a-z]?\b`), and `ROOT_FALLACY_RE`.

### 3. Database Schema (`lexicon.db`, `PRAGMA user_version = 2`)

#### Zone A — Core Pipeline Tables

```sql
CREATE TABLE tokens (
    token_seq       INTEGER PRIMARY KEY AUTOINCREMENT,
    corpus          TEXT NOT NULL,            -- 'wlc' | 'nestle1904'
    lang            TEXT NOT NULL,            -- 'hebrew' | 'aramaic' | 'greek'
    book            TEXT NOT NULL,            -- 3-letter canonical code ('JON', 'PHP', etc.)
    chapter         INTEGER NOT NULL,
    verse           INTEGER NOT NULL,
    ref             TEXT NOT NULL,            -- 'JON 1:1'
    before_text     TEXT NOT NULL DEFAULT '', -- leading brackets/dashes (e.g. '—', '(', '[[')
    surface         TEXT NOT NULL,            -- clean surface form (punctuation stripped; elision kept)
    after_text      TEXT NOT NULL DEFAULT '', -- trailing space/maqqef/punctuation
    lemma           TEXT NOT NULL,            -- NFC-normalized canonical lemma
    greek_morph_cc0 TEXT                      -- CC0 Nestle 1904 morph tag; NULL for OT
);
CREATE INDEX idx_tokens_lang_lemma ON tokens(lang, lemma);
CREATE INDEX idx_tokens_corpus_ref ON tokens(corpus, ref);

CREATE TABLE lemmas (
    lemma_id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    lang                     TEXT NOT NULL,
    lemma                    TEXT NOT NULL,
    orthographic_occurrences INTEGER NOT NULL,
    priority_tier            INTEGER NOT NULL, -- 1..4
    status                   TEXT NOT NULL DEFAULT 'pending', -- pending|exported|drafted|needs_review|verified
    batch_id                 TEXT,
    updated_at               TEXT,
    UNIQUE(lang, lemma)
);
-- Note: lemmas.pos is removed so MACULA 'class' cannot leak into exports.

CREATE TABLE lexicon_entries (
    lemma_id        INTEGER NOT NULL REFERENCES lemmas(lemma_id),
    homograph_index INTEGER NOT NULL DEFAULT 1,
    lexeme_id       TEXT NOT NULL UNIQUE,     -- deterministic "{lemma_id}.{homograph_index}"
    pos             TEXT NOT NULL,            -- empirically assigned from POS_ENUM
    is_proper_noun  INTEGER NOT NULL DEFAULT 0,
    entry_json      TEXT NOT NULL,            -- single source of truth for display_lemma, transliteration, senses, confidence
    batch_id        TEXT NOT NULL,
    model_name      TEXT,                     -- optional internal metadata (--model or NULL)
    prompt_version  TEXT,                     -- static PROMPT_VERSION ('2.0')
    created_at      TEXT NOT NULL,
    PRIMARY KEY (lemma_id, homograph_index)
);
```

#### Zone B — Internal-Only Tables

```sql
CREATE TABLE token_macula_internal (
    token_seq     INTEGER PRIMARY KEY REFERENCES tokens(token_seq) ON DELETE CASCADE,
    macula_class  TEXT NOT NULL DEFAULT '',
    macula_pos    TEXT NOT NULL DEFAULT '',
    stem          TEXT NOT NULL DEFAULT '',
    proper_type   TEXT NOT NULL DEFAULT '',
    strongnumberx TEXT NOT NULL DEFAULT ''
);

CREATE TABLE benchmark_hidden (
    lang          TEXT NOT NULL,
    lemma         TEXT NOT NULL,
    hidden_gloss  TEXT NOT NULL DEFAULT '',
    hidden_domain TEXT NOT NULL DEFAULT '',
    UNIQUE(lang, lemma, hidden_gloss, hidden_domain)
);
CREATE INDEX idx_benchmark_lang_lemma ON benchmark_hidden(lang, lemma);

CREATE TABLE batch_samples (
    batch_id      TEXT NOT NULL,
    lemma_id      INTEGER NOT NULL REFERENCES lemmas(lemma_id),
    ref           TEXT NOT NULL,
    PRIMARY KEY (batch_id, lemma_id, ref)
);

CREATE TABLE verification_reports (
    lemma_id                       INTEGER NOT NULL,
    homograph_index                INTEGER NOT NULL,
    lexeme_id                      TEXT NOT NULL,
    passed                         INTEGER NOT NULL,
    flag_count                     INTEGER NOT NULL,
    warning_count                  INTEGER NOT NULL,
    flags_json                     TEXT NOT NULL,
    warnings_json                  TEXT NOT NULL,
    benchmark_score                REAL,
    benchmark_status               TEXT NOT NULL,
    missing_stems_json             TEXT NOT NULL,
    missing_stems_not_sampled_json TEXT NOT NULL,
    checked_at                     TEXT NOT NULL,
    PRIMARY KEY (lemma_id, homograph_index),
    FOREIGN KEY (lemma_id, homograph_index)
        REFERENCES lexicon_entries(lemma_id, homograph_index) ON DELETE CASCADE
);
```

### 4. Clean Ingestion & Source Normalization (`scripts/01_ingest.py`)

Before running ingestion, the operator checkpoints any active Phase 1 WAL journal (`PRAGMA wal_checkpoint(TRUNCATE)`), archives the Phase 1 database, exports, and snapshot data under `backups/phase1_tier1_baseline/`, and removes `lexicon.db`, `lexicon.db-wal`, and `lexicon.db-shm`. `scripts/01_ingest.py` removes `--backfill`, connects via `connect_db(db_path, expected_version=None)` (refusing to overwrite an existing database file), creates all Zone A and Zone B tables, ingests primary texts, builds the queue, and sets `PRAGMA user_version = 2` only after full ingestion commits:

* **WLC / MACULA TSV Ingestion (`corpus = 'wlc'`):**
  * Fixes `pick_col()` so candidate column values whose stripped text is empty (such as empty `"gloss"` rows) fall back to later candidates (`"english"`), and reads `after` without stripping leading spaces so `' '` inter-word boundaries, `'־'`, `'׃'`, `'׀'`, `'׃ס'`, `'׃פ'`, `'ס'`, and `'פ'` survive intact.
  * Tracks and logs dropped syncopated (elided prefix-merged, `text == ""`) definite-article rows.
  * Inserts WLC tokens row-by-row (or with pre-assigned `token_seq` IDs) rather than bare `executemany()` so each token's exact `token_seq` populates `token_macula_internal`.
  * Normalizes `lemma` and `benchmark_hidden.lemma` with `normalize_lemma_nfc()`, cleans dot-concatenated interlinear noise in `macula-hebrew` glosses (replacing `.` with `" "`, removing `[`, `]`, and `(et)` bracket tags, collapsing whitespace), and inserts into `benchmark_hidden` via `INSERT OR IGNORE`.
* **Nestle 1904 CSV Ingestion (`corpus = 'nestle1904'`):**
  * Separates leading non-Greek punctuation (`—`, `(`, `[`, `[[`) into `before_text` and trailing punctuation (`,`, `.`, `;`, `:`, `·`, `·`, `;`, `!`, `?`, `)`, `]`, `—`—preserving U+2019 `’`, U+02BC `ʼ`, and ASCII `'` elision apostrophes on `surface`) into `after_text` followed by `" "` inter-word spacing (or `" "` alone when no trailing punctuation exists).
  * Stores `form_morph` (falling back to `func_morph` if blank) in `tokens.greek_morph_cc0`; removes obsolete `compute_main_pos()` and `pos_counts` calculations.
  * Extracts base Greek Strong's IDs before `&TVM` (`Tense-Voice-Mood`) suffixes (`1080&5656` → `1080`, restricted to `<= 5624`), applies `normalize_lemma_nfc()` to both `tokens.lemma` and Dodson (public-domain Greek lexicon) `benchmark_hidden.lemma`, and inserts via `INSERT OR IGNORE`.
* **Deterministic Queue:** Populates `lemmas` ordered by `cnt DESC, lang ASC, lemma ASC` so `lemma_id` values are reproducible on identical source files, computing `priority_tier` (`1` for Jonah/Philippians lemmas, `2–4` by frequency bands).

### 5. Flat Round-Robin Stratified Sampling & Verse-Budget Packing (`scripts/02_export.py`)

* **Crash-Safe Resume & Export Guards:**
  * If rows with `status = 'exported'` already exist, `02_export.py` reuses their persisted `lemmas.batch_id` (eliminating the `"RESUMED"` placeholder) and reconstructs `batches/current_batch.md` directly from saved `batch_samples` rows.
  * Targeted `--lemma-id <ID>` re-export fails fast if any other batch is currently `'exported'`, and refuses `'verified'` lemmas (human-signed-off entries) unless `--force` is passed.
* **Flat Round-Robin Stratified Sampler:**
  1. Queries all occurrences for a candidate lemma using `tokens LEFT JOIN token_macula_internal ON token_macula_internal.token_seq = tokens.token_seq` so all 137,779 Greek tokens (which have no Zone B MACULA rows) remain eligible.
  2. Assigns each token a flat stratum key **before** `ref` deduplication:
     * **Hebrew/Aramaic:** `(macula_class, '' if macula_class == 'pron' else strongnumberx, stem)`, disabling `strongnumberx` (Clear-Bible disambiguated Strong's code) on pronouns so forms like `הוּא` do not explode into 15+ person/number strata, while preserving verb stems on participial forms tagged `class = 'noun'` (`macula_pos == 'verb' OR stem != ''`).
     * **Greek:** `(nestle_pos_from_morph(greek_morph_cc0),)`.
  3. Runs a flat round-robin pass over all strata: Pass 1 selects 1 evenly spaced verse (ordered by `token_seq`) per distinct stratum; Passes 2 and 3 select a 2nd and 3rd evenly spaced verse per stratum up to the verse budget; remaining capacity fills evenly across all candidate `ref`s by `token_seq`. Base target is `25` verses (`orthographic_occurrences <= 50`) or `40` verses (`> 50`), expanding up to **`60` verses** when a lemma spans multiple strata.
  4. Deduplicates `ref`s, sorts the final selected `ref` list by `MIN(token_seq)` so stratum grouping never leaks into `batches/current_batch.md`, and persists `(batch_id, lemma_id, ref)` rows in `batch_samples`.
* **Verse-Budget Packing & Indexed Rendering:**
  * Packs pending lemmas within a **single** tier (`AND priority_tier = ?`, plus optional `--tier`), ordered by `priority_tier ASC, orthographic_occurrences ASC, lemma_id ASC`, using `MAX_BATCH_VERSES = 100` (default `--max-verses`) and `MAX_BATCH_LEMMAS = 20` (default `--max-lemmas`), isolating a single lemma into its own batch when its sample exceeds `55` verses. Keeps Masoretic cantillation intact in primary text; operators are advised to start a fresh interactive LLM session every 5–8 batches.
  * Renders every verse with `WHERE corpus = ? AND ref = ? ORDER BY token_seq` (`'wlc'` for Hebrew/Aramaic so mixed verses like `GEN 31:47` stay intact; `'nestle1904'` for Greek), keeping all queries on `idx_tokens_corpus_ref` via `render_verse()`, and collapses repeated Greek tokens in the same verse into one line displaying distinct `greek_morph_cc0` tags (e.g., `[N-NSM; N-GSM]`).

### 6. LLM Wire Contract (`GEMINI.md`) & Atomic Import (`scripts/03_import.py`)

#### `GEMINI.md` Prompt Contract (<1,200 tokens)

* States `PROMPT_VERSION = "2.0"` rules in compact form: closed `POS_ENUM`, closed 20-category `SEMANTIC_DOMAINS`, packet-only `cited_refs`, proper-noun classification (`is_proper_noun`), requiring non-null `uncertainty_note` whenever `confidence` is `"low"` **or** `"medium"`, and an SBL Academic transliteration table (`ʾ` U+02BE, `ʿ` U+02BF, no `begadkefat` spirant diacritics—the six stop/fricative consonant alternations).
* Defines concrete homograph splitting criteria with paired examples (`אֵת` and `עָנָה` = split into separate siblings; `אָבַד` Qal/Piel stems and `דָּבָר` polysemy = keep in one record) and specifies the sibling JSON array wire schema (`homograph_index`: `null` when unsplit; contiguous `1..N` integers when split).

  ```json
  [
    {
      "lemma_id": 5408,
      "homograph_index": 1,
      "lemma": "אֵת",
      "lang": "hebrew",
      "pos": "ptcl",
      "is_proper_noun": false,
      "transliteration": "ʾēt",
      "core_meaning_summary": "...",
      "senses": [
        {
          "sense_id": "1a",
          "glosses": ["[definite direct object marker]"],
          "definition": "...",
          "grammatical_frame": "...",
          "cited_refs": ["JON 1:1"],
          "semantic_domain": "Grammatical & Function"
        }
      ],
      "collocations_and_notes": "...",
      "confidence": "high",
      "uncertainty_note": null
    }
  ]
  ```

#### `scripts/03_import.py` Atomic Validation & Status Rules

* Resolves active `{batch_id}` from the single `'exported'` batch (fallback `"unknown"`), exits non-zero if `inbox/response.json` is missing, and archives raw `inbox/response.json` to `inbox/archive/{batch_id}_{ts}.json` before JSON parsing.
* Records optional `--model` (nullable if omitted) and static `PROMPT_VERSION` (`"2.0"`), parses the JSON array, groups objects by `lemma_id`, and executes each `lemma_id` group inside its own SQLite `SAVEPOINT`:
  1. Verifies `lemma_id` exists, rejects `lemmas.batch_id IS NULL`, and refuses `status = 'verified'` unless `--force` is passed.
  2. Verifies `normalize_lemma_nfc(item["lemma"]) == normalize_lemma_nfc(db_lemma)` and `item["lang"] == db_lang` (persisting canonical `db_lemma`).
  3. Validates contiguous `homograph_index` (`type(idx) is int` for each split `1..N` with `N >= 2`; `null` or `[1]` when unsplit), computes deterministic `lexeme_id`, derives `display_lemma` via `format_display_lemma()`, enforces `pos in POS_ENUM`, `isinstance(is_proper_noun, bool)`, `confidence in {"high", "medium", "low"}`, normalizes `"null"`/`""` `uncertainty_note` values to JSON `null`, and checks non-empty `senses` (each requiring `sense_id`, `glosses`, `definition`, `grammatical_frame`, non-empty `cited_refs`, and `semantic_domain in SEMANTIC_DOMAINS`, printing the valid domain list on rejection).
  4. Enforces non-empty `cited_refs` strictly matching saved `batch_samples` refs for `(lemmas.batch_id, lemma_id)`.
  5. Deletes prior rows in `lexicon_entries` for `lemma_id` (cascading to stale `verification_reports`), inserts all `N` rows with `entry_json` and provenance, and sets `lemmas.status = 'drafted'` (deferring all `'needs_review'` evaluation solely to `06_verify.py`).
* On any group validation error (including missing required keys), rolls back only that `lemma_id` `SAVEPOINT` and resets `lemmas.status = 'pending'` **only** if its status prior to import was `'exported'` (never downgrading `'verified'`, `'drafted'`, or `'needs_review'`).
* Any active-batch `'exported'` lemmas omitted from `inbox/response.json` remain in `status = 'exported'` with a `[WARN]` message for crash-safe replay; retains `inbox/response.json` and exits non-zero whenever parsing fails or `rejected > 0 or omitted > 0`.

### 7. Two-Level Verification (`scripts/06_verify.py`) & CC0 Publishing (`scripts/05_publish.py`)

#### `scripts/06_verify.py` (Entry + Orthographic Group)

* Removes obsolete `init_verification_table()`, shares clean-room regular expressions from `scripts/lexicon_common.py`, supports `--tier <1..4>`, `--apply-flags`, and `--strict` (exiting non-zero if hard flags exist or `total_checked == 0`), and writes an internal quality summary to `exports/verification_report.json` (explicitly excluded from CC0 lexicon deliverables).
* **Entry-level checks (per `lexeme_id`):** Schema completeness, `pos in POS_ENUM`, `semantic_domain in SEMANTIC_DOMAINS`, non-empty packet citations against `batch_samples` (`(lexicon_entries.batch_id, lemma_id)`), soft Hebrew/Aramaic SBL lint warnings (ASCII `'`/`sh`/`kh`, missing `ʾ`/`ʿ` when `א`/`ע` is in `lemma`), clean-room and root-fallacy regular expressions, proper-noun hapax exemption (`is_proper_noun == 1` exempts `single_occ_marked_high`/`medium`, hard-flags `is_proper_noun == 1 and pos == 'verb'`), and `benchmark_hidden` overlap.
* **Orthographic-group checks (per `lemma_id`):**
  * *Verb-stem attribution & sampler audit:* Aggregates stems across `pos == 'verb'` siblings (scanning `grammatical_frame` and `collocations_and_notes` with `\b...\b` word-boundary regular expressions over expanded Hebrew + 16 Aramaic/rare Hebrew `STEM_ALIASES`: Aramaic `peal`, `peil`, `pael`, `haphel`, `aphel`, `shaphel`, `hithpeel`, `hithpaal`, `hishtaphel`, `ittaphal`; rare Hebrew `poel`, `poal`, `hithpoel`, `pilpel`, `polpal`, `hithpalpel`). Joins `batch_samples.ref` against `tokens LEFT JOIN token_macula_internal` where `(macula_pos = 'verb' OR stem != '')` to label missed stems as `missing_stem_not_sampled` (sampler defect: hard flag when corpus stem count `>= 10`, warning when `2–9`) versus `missing_stem_in_packet` (LLM omission). If tokens show majority internal `macula_class == 'verb'` with zero `pos == 'verb'` siblings, attaches an explicit missing-verb warning to the primary sibling.
  * *Group-level safeguards:* Evaluates `proper_noun_mismatch` once per orthographic group (`proper_type == 'proper'` for WLC; `lemmas.lemma[0].isupper()`, never `surface`, for Greek) so split common/proper words (`יוֹנָה`) do not false-flag; evaluates `benchmark_hidden` overlap at the group level for split homographs (suppressing individual `benchmark_gloss_divergent` warnings when the sibling group aligns); warns when `orthographic_occurrences <= 25` and `< 50%` of packet refs are cited; hard-flags single-occurrence splits; warns on same-POS splits or identical single-occurrence `cited_refs` reused across siblings; and deduplicates group-level flags once per `lemma_id` in `verification_report.json` summary totals.
* **Sole `--apply-flags` Status Controller:** Updates `drafted -> needs_review` when any sibling fails a hard check and restores `needs_review -> drafted` when all siblings pass all hard checks, leaving `'verified'` untouched.

#### `scripts/05_publish.py` (Pre-Replace CC0 1.0 Audit Gate & Export Contract)

* Queries Zone A tables (`lexicon_entries JOIN lemmas`) ordered strictly by `l.lemma_id ASC, e.homograph_index ASC` (retaining `--verified-only`), deriving `display_lemma`, `transliteration`, `senses`, `collocations_and_notes`, `confidence`, and `uncertainty_note` from `entry_json` and omitting all Zone B tables plus `batch_id`, `model_name`, `prompt_version`, and `created_at`.
* **Export Structure:**
  * Envelope (`exports/lexicon.json`): `schema_version` (`"2.0"`), `license` (`"CC0-1.0"`), `generated_at`, `total_lexemes`, `total_orthographic_lemmas`, `status_counts`, `lang_counts`, `entries`.
  * Per-entry fields (`entries[]` and `exports/lexicon.jsonl`): `lexeme_id`, `lemma_id`, `lemma`, `display_lemma`, `homograph_index` (`1` when unsplit), `is_homograph_split`, `homograph_count`, `lang`, `transliteration`, `pos`, `is_proper_noun`, `orthographic_occurrences`, `lexeme_occurrences` (`orthographic_occurrences` when unsplit; JSON `null` when split), `priority_tier`, `status`, `core_meaning_summary`, `senses` (each containing `sense_id`, `glosses`, `definition`, `grammatical_frame`, `cited_refs`, `semantic_domain`), `collocations_and_notes`, `confidence`, and `uncertainty_note`.
* **Pre-Replace Audit Gate:** Writes `exports/lexicon.json.tmp` and `exports/lexicon.jsonl.tmp` first, validates both staged files **before** `os.replace()`, and deletes `.tmp` files while exiting non-zero on any failure: recursive allowlist enforcement on envelope, entry, and `senses[]` keys; `record["pos"] in POS_ENUM`; zero internal provenance or `token_macula_internal` fields; zero forbidden lexicon names (`MACULA`, `OSHB`, `SDBH`, `Dodson`, copyrighted lexicons) or `\b[GH]\d{3,5}[a-z]?\b` codes; and exact JSON/JSONL count and `lexeme_id` ordering parity.

### 8. Progress Dashboard (`scripts/04_status.py`)

* Reports lemma/lexeme progress grouped by `(priority_tier, status)`, total drafted lexemes versus distinct orthographic lemmas (with split counts), entry counts grouped by `(prompt_version, model_name)`, and any active `'exported'` batches with age calculated from `MIN(lemmas.updated_at)` grouped by `batch_id`.

---

## Alternatives Considered

1. **Nested 1-to-1 Homographs Inside `lemma_id`:** Keeping `lexicon_entries` and `exports/` 1-to-1 with a nested `homographs[]` array was rejected because future Phase 2B (`lxx_equivalents`) and Stage 2 (`token_senses`) attach per lexeme rather than per spelling, which would force a breaking public schema change later.
2. **Ingestion-Time Splitting on `macula-hebrew` Columns:** Splitting `lemmas` on `strongnumberx` or `sensenumber` during `01_ingest.py` was rejected because `sensenumber` marks polysemous senses within one verb (`אָבַד`), `strongnumberx` assigns 15+ codes to pronoun `הוּא`, and baking MACULA split IDs into public `lemma_id`s imports CC BY 4.0 boundaries into CC0 outputs.
3. **Shipping `exports/lexicon_public.db` and `attested_forms` in Phase 2A:** Deferred because raw WLC `tokens.surface` exposes CC BY 4.0 morpheme splits (`אַרְצָ֑` separated from `הּ`) and split homographs cannot cleanly partition attested surface forms until Stage 2.
4. **2-Tier Sampling or Plain 4-Digit Strong's Sampling:** Stratifying only on part of speech and morphology misses same-POS homographs (`עָנָה`, `יוֹנָה`), while plain 4-digit 1890 Strong's numbers merge distinct homographs (`חָלַל 2490a/b`, `בָּרָא 1254b`, `אֵל 0410a`). Flat round-robin stratification with `strongnumberx` (excluding pronouns) in `02_export.py` achieves high homograph recall without exposing MACULA tags to the LLM or exports.
5. **Dual-Owned `'needs_review'` Assignment and Heavy Audit Schemas:** Keeping `batch_audit`, `word_idx`, mirrored entry columns, `semantic_subdomain`, and SHA-256 prompt-version hashing alongside duplicate `'needs_review'` logic in `03_import.py` added schema and code complexity with zero consumer benefit, so they were dropped in favor of archive files (`inbox/archive/`), `entry_json` as single source of truth, static `PROMPT_VERSION = "2.0"`, and `06_verify.py` as sole status-flag controller.
6. **Updating `site/` Review UI in Phase 2A:** Updating `07_build_site.py`, `site/index.html`, `site/app.js`, and `site/styles.css` alongside core pipeline hardening was deferred so Phase 2A ships and validates core data integrity first.
7. **In-Place SQLite Migration and `AUTOINCREMENT` `lexeme_id`:** Rebuilding `lexicon.db` cleanly avoids complex SQLite primary-key alteration across zero drafted Tier 2–4 rows, while deterministic `"{lemma_id}.{homograph_index}"` IDs prevent ID churn across re-imports.

---

## Detailed Implementation

Phase 2A executes sequentially across Steps 0–4 below, referencing every created, modified, or regenerated repository path once without duplicating schema definitions from Technical Plan §§2–7.

### Step 0 — Baseline Archive & Git Hygiene

1. [`.gitignore`](../../.gitignore) (`Modified`)
   * Add `backups/` and `inbox/archive/` so local Phase 1 snapshots and archived raw LLM response payloads remain untracked.

2. `backups/phase1_tier1_baseline/` (`Created` locally, git-ignored)
   * Run `PRAGMA wal_checkpoint(TRUNCATE)` on Phase 1 `lexicon.db`, copy Phase 1 `lexicon.db`, `exports/lexicon.json`, `exports/lexicon.jsonl`, `exports/verification_report.json`, and `site/data/*` into `backups/phase1_tier1_baseline/`, and remove `lexicon.db`, `lexicon.db-wal`, and `lexicon.db-shm` before ingestion.

### Step 1 — Shared Core Module & Source Ingestion

3. `scripts/lexicon_common.py` (`Created`)
   * Export `SCHEMA_VERSION = 2`, `PROMPT_VERSION = "2.0"`, and `connect_db(db_path, expected_version=2)` enforcing `WAL`, `foreign_keys = ON`, `busy_timeout = 5000`, and `user_version` checks when `expected_version` is provided.
   * Export `POS_ENUM`, `SEMANTIC_DOMAINS`, `ROMAN_NUMERALS`, `make_lexeme_id()`, `format_display_lemma()` (supporting indexes `> 10`), `nestle_pos_from_morph()`, `render_verse()` (preserving idempotent paseq/paragraph spacing), `normalize_lemma_nfc()`, `FORBIDDEN_LEXICON_RE`, `STRONGS_CODE_RE`, and `ROOT_FALLACY_RE`.

4. [`scripts/01_ingest.py`](../../scripts/01_ingest.py) (`Modified`)
   * Accept configurable DB/source path arguments for test isolation, connect via `connect_db(..., expected_version=None)` (refusing to overwrite an existing DB), remove `--backfill`, remove `compute_main_pos()`/`pos_counts`, build Zone A and Zone B tables, stamp `PRAGMA user_version = 2` only after commit, and exit non-zero on missing inputs.
   * **WLC / MACULA TSV:** Fix `pick_col()` to skip stripped empty values (`"gloss"` falling back to `"english"`); preserve exact `after` strings; log dropped syncopated definite articles (`text == ""`); insert `tokens` with explicit `token_seq` linkage into `token_macula_internal`; clean MACULA glosses (`.` to `" "`, strip `[`, `]`, `(et)` noise); and NFC-normalize `benchmark_hidden.lemma` (`INSERT OR IGNORE`).
   * **Nestle 1904 CSV:** Split leading (`—`, `(`, `[`, `[[`) into `before_text` and trailing punctuation (excluding `'`, `ʼ`, `’` elision) plus inter-word `" "` into `after_text`; store `form_morph` (fallback `func_morph`) in `tokens.greek_morph_cc0`; strip `&TVM` suffixes (`<= 5624`) for Dodson `benchmark_hidden` rows with `normalize_lemma_nfc()`; and sort `build_lemma_queue()` by `cnt DESC, lang ASC, lemma ASC`.

### Step 2 — Stratified Export, Prompt Rules, Atomic Import & Status

5. [`scripts/02_export.py`](../../scripts/02_export.py) (`Modified`)
   * Support injectable DB/batch paths; restore active `'exported'` batches using persisted `lemmas.batch_id` and `batch_samples`; add `--lemma-id <ID>` (failing if another batch is `'exported'` or target is `'verified'` without `--force`) and `--tier`.
   * Run the flat round-robin stratified sampler over `tokens LEFT JOIN token_macula_internal` using `(macula_class, '' if macula_class == 'pron' else strongnumberx, stem)` for OT and `(nestle_pos_from_morph(greek_morph_cc0),)` for NT (caps `25`/`40`, expanding to `60` for multi-stratum lemmas), sorting final refs by `MIN(token_seq)` and saving `(batch_id, lemma_id, ref)` to `batch_samples`.
   * Clamp batches to single `priority_tier`, pack up to `--max-verses` (`100`) and `--max-lemmas` (`20`) with solo batches above `55` verses, query verses via `WHERE corpus = ? AND ref = ? ORDER BY token_seq`, and render multi-occurrence Greek verses with combined `greek_morph_cc0` tags.

6. [`GEMINI.md`](../../GEMINI.md) (`Modified`)
   * Embed `PROMPT_VERSION = "2.0"` rules under 1,200 tokens: closed `POS_ENUM`, closed 20 `SEMANTIC_DOMAINS`, compact SBL Academic table, proper-noun rules, requiring non-null `uncertainty_note` for both `"low"` and `"medium"` confidence, homograph split vs. polysemy examples, flat sibling array JSON contract (`homograph_index: null` when unsplit; contiguous `1..N` when split), and packet-only citation requirement.

7. [`scripts/03_import.py`](../../scripts/03_import.py) (`Modified`)
   * Support injectable paths, `--model` (optional), and `--force`; exit non-zero on missing `inbox/response.json`; resolve `{batch_id}` from active `'exported'` batch (fallback `"unknown"`) and archive payload to `inbox/archive/{batch_id}_{ts}.json` before parsing.
   * Validate each `lemma_id` group atomically in a `SAVEPOINT`: check `lemmas.batch_id IS NOT NULL`, `'verified'` guard, NFC `lemma`/`lang` parity, strict integer/boolean/enum types, `"null"`/`""` normalization for `uncertainty_note`, `SEMANTIC_DOMAINS` membership, and packet-only `cited_refs` against `batch_samples`; delete/re-insert `lexicon_entries` and set `lemmas.status = 'drafted'`.
   * Roll back failed groups and revert `lemmas.status = 'pending'` **only** when prior status was `'exported'`; keep omitted lemmas `'exported'` with `[WARN]`; delete `inbox/response.json` only when zero lemmas are rejected or omitted; exit non-zero otherwise.

8. [`scripts/04_status.py`](../../scripts/04_status.py) (`Modified`)
   * Connect via `connect_db()`; display `(priority_tier, status)` counts, drafted lexeme vs. orthographic lemma totals (with split count), `(prompt_version, model_name)` breakdowns, and active `'exported'` batch IDs with age from `MIN(lemmas.updated_at)`.

### Step 3 — Verification & CC0 Publishing

9. [`scripts/06_verify.py`](../../scripts/06_verify.py) (`Modified`)
   * Support injectable paths, remove `init_verification_table()`, import shared regular expressions from `scripts/lexicon_common.py`, and support `--tier`, `--apply-flags`, and `--strict` (`total_checked == 0` guard).
   * Execute entry-level checks (`lexeme_id`), Hebrew/Aramaic SBL lint warnings, expanded 16-alias Aramaic/rare Hebrew `\b...\b` stem verification across `pos == 'verb'` siblings (`grammatical_frame` + `collocations_and_notes`), `batch_samples` sampler-vs-model stem attribution (`missing_stem_not_sampled` hard flag at `>= 10` corpus stem occurrences, warning at `2–9`), orthographic-group `proper_noun_mismatch` (`proper_type == 'proper'` / `lemmas.lemma[0].isupper()`), group-level `benchmark_hidden` evaluation on splits, union citation coverage check, homograph QA, deduplicated group counts in `exports/verification_report.json`, and sole bidirectional `drafted <-> needs_review` reconciliation under `--apply-flags`.

10. [`scripts/05_publish.py`](../../scripts/05_publish.py) (`Modified`)
    * Query strictly Zone A (`lexicon_entries JOIN lemmas ORDER BY l.lemma_id ASC, e.homograph_index ASC`), support `--verified-only` and injectable paths, write staged `.tmp` files for v2 CC0 `exports/lexicon.json` and `exports/lexicon.jsonl`, execute the Pre-Replace CC0 Audit Gate on staged `.tmp` files before `os.replace()`, and remove `.tmp` files on failure while exiting non-zero.

### Step 4 — Verification Tests, Comparison Tool, Docs & Pilot Re-Run

11. `tests/test_pipeline.py` (`Created`)
    * Add a zero-dependency `unittest` suite using temporary directories (leaving live workspace files untouched) covering: `connect_db()` `user_version` fast-fail; ingestion (`pick_col()` fallback, syncopated article logging, `GEN 1:1`, `GEN 1:2` maqqef, paseq spacing, `GEN 31:47` mixed Aramaic, `MAT 3:6` `ὑπ’` elision punctuation, `form_morph`/`func_morph` fallback, hyphenated Greek POS, `&TVM` stripping, Zone A/B isolation); sampler & batching (`הוּא` pronoun bound, `אֵת`/`עָנָה`/`חָלַל` strata, `token_seq` sort, `MAX_BATCH_VERSES = 100` / `MAX_BATCH_LEMMAS = 20` / solo `> 55`, tier clamping, active-batch & `verified` `--lemma-id` guards, resume replay); atomic import (NFC oxia/tonos tolerance, shrinking 3→2 cascade, `SEMANTIC_DOMAINS` rejection preserving `'verified'`/`'drafted'`, omitted lemma retention, `batch_id IS NULL` rejection); `06_verify.py` (Aramaic word-boundary stems, verb-sibling attribution, sampler-vs-model split, `proper_noun_mismatch` group logic, deduplicated `verification_report.json` counts, `total_checked == 0` `--strict`); and `05_publish.py` pre-replace `.tmp` leak-gate failures.

12. `tools/diff_phase1_phase2a.py` (`Created`)
    * One-time read-only comparison script (`--old-export`, `--old-report`, `--new-export`, `--new-report`, `--out-json`) joining Phase 1 and Phase 2A Tier 1 outputs on `(lang, normalize_lemma_nfc(lemma))` (grouping 1-to-N splits and mapping `total_count` to `orthographic_occurrences`) to summarize stem-coverage, homograph-split, proper-noun, and benchmark shifts.

13. [`README.md`](../../README.md) (`Modified`)
    * Update architecture summary, Tier 1 count (`696`), `scripts/lexicon_common.py` role, updated batch-packing limits (`100` verses / `20` lemmas, replacing old `4` / `15` notes), full CLI flag reference (`--tier`, `--lemma-id`, `--force`, `--max-verses`, `--max-lemmas`, `--model`, `--apply-flags`, `--strict`, `--verified-only`), v2 CC0 schema contract, and table-level Zone A/B isolation notes.

14. `exports/lexicon.json`, `exports/lexicon.jsonl`, and `exports/verification_report.json` (`Regenerated`)
    * Archive Phase 1 baseline, pass `tests/test_pipeline.py`, run `scripts/01_ingest.py`, complete the interactive Tier 1 re-run (`02_export.py` → LLM → `03_import.py`), pass `scripts/06_verify.py --tier 1 --apply-flags --strict`, pass `scripts/05_publish.py`'s pre-replace CC0 Audit Gate, and inspect `tools/diff_phase1_phase2a.py`.
