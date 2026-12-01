# Tier 2 Continuation & Parallel Batch Workflow

This note documents how to resume lexicon drafting in **Tier 2** (`3,044` common lemmas with `10+` occurrences) after completing Tier 1 (`696 / 696` lemmas), using either a single sequential loop or **2–4 parallel subagents**.

---

## Starting State

* **Completed:** Tier 1 (`696` lemmas / `753` lexemes drafted, `0` hard flags)
* **Queued Next:** Tier 2 (`3,044` lemmas), Tier 3 (`3,630` lemmas), Tier 4 (`6,671` lemmas)
* **New Watchpoint in Tier 2:** Tier 2 introduces **Biblical Aramaic** vocabulary (`Ezra`, `Daniel`), where `scripts/06_verify.py` verifies Aramaic stems (`peal`, `peil`, `pael`, `haphel`, `aphel`, `shaphel`, `hithpeel`, `hithpaal`, `hishtaphel`, `ittaphal`) using plain-English labels in `grammatical_frame` and `collocations_and_notes`.

---

## Option A: Single-Worker Sequential Mode

Best for interactive turns or avoiding quota spikes:

```bash
python3 scripts/02_export.py --tier 2
# Draft inbox/response.json strictly following GEMINI.md and batches/current_batch.md
python3 scripts/03_import.py
python3 scripts/06_verify.py --tier 2 --apply-flags
```

If an active batch is interrupted, running `python3 scripts/02_export.py --tier 2` automatically resumes the single active `exported` batch from `batch_samples`.

---

## Option B: Parallel Subagent Mode (2–4 Concurrent Workers)

Uses a **Coordinator-Export → Parallel-Draft → Sequential-Import** pattern so subagents never share files or contend on SQLite writes while thinking:

1. **Coordinator pre-exports `N` disjoint batches (`2–4` recommended):**
   ```bash
   python3 scripts/02_export.py --tier 2 --new --out batches/w1.md
   python3 scripts/02_export.py --tier 2 --new --out batches/w2.md
   python3 scripts/02_export.py --tier 2 --new --out batches/w3.md
   ```
   Each command claims a disjoint set of pending lemmas under its own 8-character `batch_id` (printed as `[EXPORTED] Batch <id> ...`).

2. **Launch `N` clean-room subagents in parallel:**
   Give each subagent **only**:
   * Its assigned input file (`batches/wK.md`)
   * Its assigned output file (`inbox/wK.json`)
   * [GEMINI.md](../../GEMINI.md) rules (`--Do NOT call 02_export.py, 03_import.py, or 06_verify.py inside parallel workers`)

3. **Coordinator imports each completed worker sequentially:**
   ```bash
   python3 scripts/03_import.py --inbox inbox/w1.json --batch-id <id_1>
   python3 scripts/03_import.py --inbox inbox/w2.json --batch-id <id_2>
   python3 scripts/03_import.py --inbox inbox/w3.json --batch-id <id_3>
   ```
   Passing `--batch-id` scopes omission checking strictly to that worker's batch so other active batches do not cause false warnings or exit errors, and rejects any accidental cross-batch `lemma_id` mismatch.

4. **Coordinator runs verification after the wave:**
   ```bash
   python3 scripts/06_verify.py --tier 2 --apply-flags
   python3 scripts/04_status.py
   ```
   If any lemma lands in `needs_review`, resolve active batches first (or use `--new --lemma-id <ID>`) to re-export and fix it cleanly.

---

## Recovery After Interruption or Rate Limits

1. Inspect active batches and ages:
   ```bash
   python3 scripts/04_status.py
   ```
2. Rewrite an unfinished batch packet by its exact `batch_id`:
   ```bash
   python3 scripts/02_export.py --batch-id <id> --out batches/w1.md
   ```
3. Once ready to import, pass the matching `--batch-id <id>`:
   ```bash
   python3 scripts/03_import.py --inbox inbox/w1.json --batch-id <id>
   ```

---

## Milestone Publishing Checkpoint

Whenever you want to publish Tier 2 progress to `exports/` and the public website (`site/`):

```bash
python3 scripts/06_verify.py --tier 0 --apply-flags --strict
python3 scripts/05_publish.py
python3 scripts/07_build_site.py
python3 -m unittest -v tests/test_pipeline.py
```
