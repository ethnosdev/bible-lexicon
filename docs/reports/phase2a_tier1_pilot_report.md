# Phase 2A Tier 1 Pilot Report

* **Date:** 2026-12-01
* **Design Specification:** [phase2a_clean_room_lexicon_upgrade.md](../designs/phase2a_clean_room_lexicon_upgrade.md)
* **Related Note:** [strongs_numbers.md](../notes/strongs_numbers.md)

---

## 1. Executive Summary

Phase 2A rebuilt the Biblical Lexicon pipeline from primary ancient texts (the Hebrew/Aramaic Westminster Leningrad Codex and the Greek Nestle 1904 New Testament) and re-ran the full **Tier 1 pilot** covering every word in **Jonah** and **Philippians** (**696** orthographic words across both testaments).

Every Tier 1 word is drafted, verified, and published into the **Public Domain (`CC0 1.0`)**:
* **696 / 696** Tier 1 words completed (`0` pending, `0` failed, `0` flagged for review).
* **753 distinct dictionary entries** published (`310` Hebrew, `443` Greek) after splitting **44** cases where unrelated words share the same spelling.
* **Zero license leakage:** Third-party `CC BY 4.0` linguistic tags remain locked inside internal-only database tables used strictly to pick representative verses and verify verb-stem coverage. Staged exports pass an automated allowlist and pattern audit gate before replacing live deliverables.

---

## 2. Structural Defects Resolved in Phase 2A

1. **Removing third-party license leaks:**
   * *Before:* Published files copied Hebrew part-of-speech labels directly from `macula-hebrew` (`CC BY 4.0`), exposing three non-standard internal tags (`om`, `cj`, `subs`) in public `CC0` exports.
   * *Now:* All `macula-hebrew` tags live in an isolated internal table (`token_macula_internal`) that [05_publish.py](../../scripts/05_publish.py) never reads. Part-of-speech (`pos`) and proper-noun flags (`is_proper_noun`) are derived empirically from primary texts, and staged exports pass the pre-replace CC0 Audit Gate before `os.replace()`.
2. **Recovering missing Hebrew verb stems:**
   * *Before:* Uniform verse spacing missed rarer verb stems, causing **7 major verbs** (`הָיָה`, `עָשָׂה`, `בּוֹא`, `שׁוּב`, `לָקַח`, `יָדַע`, `נָשָׂא`) to fail automated verification in Phase 1.
   * *Now:* A flat round-robin sampler in [02_export.py](../../scripts/02_export.py) reserves up to 3 verses per attested grammatical form and verb stem (expanding up to 60 verses for multi-stratum words), then sorts the selected verses back into canonical Bible order so internal grouping tags never reach the prompt.
3. **Separating unrelated homographs:**
   * *Before:* Unrelated words sharing the exact same spelling were merged into a single entry.
   * *Now:* Unrelated homographs split into separate numbered entries (`אֵת I`, `אֵת II`, `אֵת III`) sharing `orthographic_occurrences`, while multiple senses or verb stems of the same word remain together in one entry.
4. **Fixing verse text rendering and Greek accent normalization:**
   * *Before:* Missing spacing data broke Hebrew words apart mid-word, mixed Hebrew/Aramaic verses were truncated, Greek punctuation clung to surface tokens, and Greek Extended oxia accents mismatched Unicode NFC lookups.
   * *Now:* Hebrew inter-word spaces, `maqqef`, `paseq`, and mixed-language verses (`GEN 31:47`) render intact; Greek punctuation separates cleanly while keeping elision apostrophes (`ὑπ’`); and Unicode NFC folding aligns Greek lemmas across primary texts, imports, and benchmarks.
5. **Enforcing packet-only evidence and archival:**
   * *Before:* Citations were checked against the whole database rather than the exported batch packet, raw LLM responses were deleted on import, and single-occurrence proper names received overconfidence flags.
   * *Now:* [03_import.py](../../scripts/03_import.py) validates citations strictly against `batch_samples` for that batch and archives raw payloads under `inbox/archive/` (`307` files archived across Tier 1), while [06_verify.py](../../scripts/06_verify.py) exempts proper nouns from single-occurrence flags and separates sampler omissions from model omissions.

---

## 3. Phase 1 vs. Phase 2A Comparison (Tier 1 Pilot)

| Metric | Phase 1 Baseline | Phase 2A Pilot | Outcome |
| :--- | :---: | :---: | :--- |
| **Orthographic Words Covered** | 696 | 696 | Full Tier 1 coverage |
| **Published Lexeme Entries** | 696 | 753 | +57 entries from homograph splits |
| **Words Split into Homographs** | 0 | 44 | Unrelated meanings separated |
| **Hard Verification Failures** | 7 | **0** | **100% pass rate (`753 / 753`)** |
| **Part-of-Speech Updates** | — | 49 | Replaced internal tags with empirical POS |
| **Proper Nouns Tagged** | — | 40 | Explicit `is_proper_noun` separation |
| **Hidden Benchmark Alignment** | 683 / 696 (98.1%) | 736 / 753 (97.7%) | +53 aligned lexemes |

Across confidence tiers in the published Tier 1 dataset, **699** entries are `high` confidence, **35** are `medium`, and **19** are `low` (all non-high entries include written `uncertainty_note` explanations).

---

## 4. Notable Linguistic Outcomes

### Homograph Splits
* **`אֵת` (`7.1`–`7.3`):** Split into the definite direct object marker (`ptcl`), preposition *"with / beside"* (`prep`), and iron cutting tool *"plowshare / mattock"* (`noun`).
* **`חָלַל` (`454.1`–`454.3`):** Split into three distinct verbs—*"profane / begin"*, *"pierce / fatally wound"*, and *"play a wind instrument (flute)"*.
* **`עָנָה` (`177.1`–`177.3`):** Split into *"answer / reply"*, *"afflict / humble"*, and *"sing / shout responsively"*.
* **`אֵל` (`265.1`–`265.2`):** Separated *"God / deity / power"* (`noun`) from the plural demonstrative pronoun *"these"* (`pron`).
* **`יוֹנָה` (`1052.1`–`1052.2`):** Separated the common noun *"dove / pigeon"* from the proper noun *"Jonah"*.

### Previously Missed Verb Stems Recovered
All 7 verbs that failed Phase 1 now document their attested stems cleanly:
* **`הָיָה` (`20.1`):** Captures passive/resultative **Niphal** alongside Qal.
* **`עָשָׂה` (`25.1`–`25.2`):** Captures **Niphal** and **Pual** passive forms alongside Qal, and separates the rare homograph meaning *"squeeze / press"*.
* **`בּוֹא` (`28.1`):** Captures causative passive **Hophal** alongside Qal and Hiphil.
* **`שׁוּב` (`63.1`):** Captures transitive **Polel** alongside Qal, Hiphil, and Hophal.
* **`לָקַח` (`68.1`):** Captures **Niphal, Pual, Qal passive, Hophal, and Hithpael** alongside Qal.
* **`יָדַע` (`69.1`):** Captures **Niphal, Piel, Pual, Hiphil, Hophal, Poel, and Hithpael** alongside Qal.
* **`נָשָׂא` (`110.1`):** Captures **Niphal, Piel, Hiphil, and Hithpael** alongside Qal.

---

## 5. Advisory Verification Warnings

With **0** hard failures remaining, four non-blocking advisory categories are recorded in [verification_report.json](../../exports/verification_report.json) for future human review:
* **`same_pos_homograph_split` (29):** Two or more homographs of the same spelling share the same part of speech (for example `חָלַל` having three `verb` entries, or `בֵּן` splitting *"son"* and *"Ben"* as `noun` entries).
* **`single_occ_marked_medium` (20):** Single-occurrence words marked `medium` confidence rather than `low` (such as `αὐτάρκης` *"content"*), flagged for optional human confirmation.
* **`proper_noun_mismatch` (14):** Disagreements between empirical proper-noun classification and internal source markers (such as prefixes `הַ`, `לְ`, `בְּ` inheriting `proper` markers in source annotations, or group titles like `Φαρισαῖος`).
* **`benchmark_gloss_divergent` (13):** Clean-room wording did not overlap token-for-token with the brief internal gloss (such as `יהוה`, `כִּי`, `עִם`).

---

## 6. Artifacts & Remaining Scope

* **Published CC0 Deliverables:** [lexicon.json](../../exports/lexicon.json) and [lexicon.jsonl](../../exports/lexicon.jsonl)
* **Verification & Comparison Outputs:** [verification_report.json](../../exports/verification_report.json) and [diff_phase1_phase2a.py](../../tools/diff_phase1_phase2a.py)
* **Verification Suite:** [test_pipeline.py](../../tests/test_pipeline.py) (`6` tests passing)
* **Remaining Queued Corpus:** **13,345** orthographic lemmas across **Tier 2** (`3,044`), **Tier 3** (`3,630`), and **Tier 4** (`6,671`) out of **14,041** total lemmas (`5.0%` complete).
* **Deferred Phases:** Static review site (`site/`) updates, Greek Septuagint (`Swete LXX`) integration (`Phase 2B`), and all-occurrence sense tagging (`Stage 2`) remain out of Phase 2A scope.
