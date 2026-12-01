#!/usr/bin/env python3
"""Atomically validate and import LLM lexicon entries from inbox/response.json."""

import argparse
import json
import re
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

try:
    from lexicon_common import (
        BASE_DIR,
        POS_ENUM,
        PROMPT_VERSION,
        SEMANTIC_DOMAINS,
        connect_db,
        format_display_lemma,
        make_lexeme_id,
        normalize_lemma_nfc,
    )
except ImportError:
    from scripts.lexicon_common import (
        BASE_DIR,
        POS_ENUM,
        PROMPT_VERSION,
        SEMANTIC_DOMAINS,
        connect_db,
        format_display_lemma,
        make_lexeme_id,
        normalize_lemma_nfc,
    )

DB_PATH = BASE_DIR / "lexicon.db"
INBOX_FILE = BASE_DIR / "inbox" / "response.json"
ARCHIVE_DIR = BASE_DIR / "inbox" / "archive"

REQUIRED_ENTRY_KEYS = {
    "lemma_id",
    "homograph_index",
    "lemma",
    "lang",
    "pos",
    "is_proper_noun",
    "transliteration",
    "core_meaning_summary",
    "senses",
    "collocations_and_notes",
    "confidence",
    "uncertainty_note",
}

REQUIRED_SENSE_KEYS = {
    "sense_id",
    "glosses",
    "definition",
    "grammatical_frame",
    "cited_refs",
    "semantic_domain",
}

VALID_CONFIDENCE = {"high", "medium", "low"}


def clean_json_text(raw: str) -> str:
    text = raw.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    return text.strip()


def normalize_uncertainty_note(val: Any) -> Optional[str]:
    """Coerce blank strings and literal 'null' to None."""
    if val is None:
        return None
    if isinstance(val, str):
        stripped = val.strip()
        if not stripped or stripped.lower() == "null":
            return None
        return stripped
    return str(val)


def _archive_raw_response(inbox_file: Path, archive_dir: Path, batch_id: str) -> Path:
    archive_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    dest = archive_dir / f"{batch_id}_{ts}.json"
    counter = 1
    while dest.exists():
        dest = archive_dir / f"{batch_id}_{ts}_{counter}.json"
        counter += 1
    shutil.copy2(inbox_file, dest)
    return dest


def _validate_and_normalize_group(
    group_items: list[dict],
    db_lemma: str,
    db_lang: str,
    lid: int,
    valid_packet_refs: set[str],
) -> list[tuple[int, dict]]:
    """Validate all sibling items for a lemma_id and return normalized (homograph_index, entry) pairs."""
    for item in group_items:
        missing = REQUIRED_ENTRY_KEYS - set(item.keys())
        if missing:
            raise ValueError(f"missing required keys: {sorted(missing)}")

    # Validate homograph_index shape across the sibling group
    count = len(group_items)
    if count == 1:
        raw_h = group_items[0]["homograph_index"]
        if raw_h is not None and (type(raw_h) is not int or raw_h != 1):
            raise ValueError(f"unsplit lemma must have homograph_index null or 1, got {raw_h!r}")
        indexed = [(1, group_items[0])]
    else:
        raw_indices = [item["homograph_index"] for item in group_items]
        if any(type(h) is not int for h in raw_indices):
            raise ValueError(f"split lemma requires integer homograph_index 1..{count}, got {raw_indices!r}")
        if sorted(raw_indices) != list(range(1, count + 1)):
            raise ValueError(f"split homograph_index must be contiguous 1..{count}, got {raw_indices!r}")
        indexed = sorted(((item["homograph_index"], item) for item in group_items), key=lambda pair: pair[0])

    target_nfc = normalize_lemma_nfc(db_lemma)
    normalized_pairs: list[tuple[int, dict]] = []

    for h_idx, item in indexed:
        if normalize_lemma_nfc(str(item["lemma"])) != target_nfc:
            raise ValueError(f"lemma mismatch: expected {db_lemma!r}, got {item['lemma']!r}")
        if item["lang"] != db_lang:
            raise ValueError(f"lang mismatch: expected {db_lang!r}, got {item['lang']!r}")

        pos = item["pos"]
        if pos not in POS_ENUM:
            raise ValueError(f"invalid pos={pos!r}; allowed: {list(POS_ENUM)}")

        is_proper = item["is_proper_noun"]
        if not isinstance(is_proper, bool):
            raise ValueError(f"is_proper_noun must be boolean, got {is_proper!r}")

        conf_raw = item["confidence"]
        if not isinstance(conf_raw, str) or conf_raw.lower() not in VALID_CONFIDENCE:
            raise ValueError(f"invalid confidence={conf_raw!r}")
        conf = conf_raw.lower()

        for text_key in ("transliteration", "core_meaning_summary", "collocations_and_notes"):
            if not isinstance(item[text_key], str):
                raise ValueError(f"{text_key} must be a string")

        senses = item["senses"]
        if not isinstance(senses, list) or len(senses) == 0:
            raise ValueError("senses must be a non-empty list")

        clean_senses = []
        for s_idx, sense in enumerate(senses, start=1):
            if not isinstance(sense, dict):
                raise ValueError(f"sense #{s_idx} must be an object")
            s_missing = REQUIRED_SENSE_KEYS - set(sense.keys())
            if s_missing:
                raise ValueError(f"sense #{s_idx} missing keys: {sorted(s_missing)}")

            dom = sense["semantic_domain"]
            if dom not in SEMANTIC_DOMAINS:
                raise ValueError(
                    f"invalid semantic_domain={dom!r}; valid values: {list(SEMANTIC_DOMAINS)}"
                )

            glosses = sense["glosses"]
            if not isinstance(glosses, list) or len(glosses) == 0:
                raise ValueError(f"sense #{s_idx} glosses must be a non-empty list")

            if not isinstance(sense["definition"], str) or not sense["definition"].strip():
                raise ValueError(f"sense #{s_idx} definition must be a non-empty string")
            if not isinstance(sense["grammatical_frame"], str):
                raise ValueError(f"sense #{s_idx} grammatical_frame must be a string")

            cited_refs = sense["cited_refs"]
            if not isinstance(cited_refs, list) or len(cited_refs) == 0:
                raise ValueError(f"sense #{s_idx} cited_refs must be a non-empty list")
            bad_refs = [ref for ref in cited_refs if ref not in valid_packet_refs]
            if bad_refs:
                raise ValueError(f"sense #{s_idx} cited refs outside exported packet: {bad_refs}")

            clean_senses.append({
                "sense_id": str(sense["sense_id"]),
                "glosses": list(glosses),
                "definition": sense["definition"],
                "grammatical_frame": sense["grammatical_frame"],
                "cited_refs": list(cited_refs),
                "semantic_domain": dom,
            })

        note = normalize_uncertainty_note(item.get("uncertainty_note"))
        lexeme_id = make_lexeme_id(lid, h_idx)
        display_lemma = format_display_lemma(db_lemma, h_idx, count)

        stored_entry = {
            "lemma_id": lid,
            "lexeme_id": lexeme_id,
            "homograph_index": h_idx,
            "lemma": db_lemma,
            "display_lemma": display_lemma,
            "lang": db_lang,
            "pos": pos,
            "is_proper_noun": is_proper,
            "transliteration": item["transliteration"],
            "core_meaning_summary": item["core_meaning_summary"],
            "senses": clean_senses,
            "collocations_and_notes": item["collocations_and_notes"],
            "confidence": conf,
            "uncertainty_note": note,
        }
        normalized_pairs.append((h_idx, stored_entry))

    return normalized_pairs


def run_import(
    db_path: Path = DB_PATH,
    inbox_file: Path = INBOX_FILE,
    archive_dir: Path = ARCHIVE_DIR,
    model_name: Optional[str] = None,
    force: bool = False,
    batch_id: Optional[str] = None,
) -> tuple[int, int, int]:
    """Archive, validate, and atomically import inbox JSON into lexicon.db."""
    if not inbox_file.exists():
        raise FileNotFoundError(f"Missing inbox file: {inbox_file}")

    conn = connect_db(db_path)
    now = datetime.now(timezone.utc).isoformat()
    try:
        if batch_id:
            archive_batch_id = batch_id
        else:
            active_batches = [
                r[0]
                for r in conn.execute(
                    "SELECT DISTINCT batch_id FROM lemmas WHERE status = 'exported' AND batch_id IS NOT NULL ORDER BY batch_id"
                ).fetchall()
            ]
            archive_batch_id = active_batches[0] if len(active_batches) == 1 else "unknown"
        archive_path = _archive_raw_response(inbox_file, archive_dir, archive_batch_id)
        print(f"[ARCHIVE] Saved raw payload -> {archive_path}")

        raw_text = inbox_file.read_text(encoding="utf-8")
        data = json.loads(clean_json_text(raw_text))
        if not isinstance(data, list):
            raise ValueError("Top-level JSON must be a list [...]")

        grouped: dict[int, list[dict]] = {}
        pre_rejected = 0
        for item in data:
            if not isinstance(item, dict):
                print(f"[REJECTED] Entry is not a JSON object: {item!r}")
                pre_rejected += 1
                continue
            lid = item.get("lemma_id")
            if type(lid) is not int:
                print(f"[REJECTED] Entry has non-integer lemma_id={lid!r}")
                pre_rejected += 1
                continue
            grouped.setdefault(lid, []).append(item)

        saved_lemmas = 0
        rejected = pre_rejected

        for sp_num, (lid, group_items) in enumerate(grouped.items(), start=1):
            prior_row = conn.execute(
                """
                SELECT lang, lemma, orthographic_occurrences, status, batch_id
                FROM lemmas
                WHERE lemma_id = ?
                """,
                (lid,),
            ).fetchone()
            if not prior_row:
                print(f"[REJECTED] Unknown lemma_id={lid}")
                rejected += 1
                continue

            db_lang, db_lemma, _, prior_status, db_batch_id = prior_row
            sp_name = f"sp_lemma_{sp_num}"
            conn.execute(f"SAVEPOINT {sp_name}")
            try:
                if db_batch_id is None:
                    raise ValueError(f"lemma_id={lid} has batch_id=NULL; export the word before importing")
                if batch_id is not None and db_batch_id != batch_id:
                    raise ValueError(
                        f"lemma_id={lid} belongs to batch_id={db_batch_id!r}, expected --batch-id {batch_id!r}"
                    )
                if prior_status == "verified" and not force:
                    raise ValueError(f"lemma_id={lid} ({db_lemma}) has status='verified'; pass --force to overwrite")

                valid_packet_refs = {
                    r[0]
                    for r in conn.execute(
                        "SELECT ref FROM batch_samples WHERE batch_id = ? AND lemma_id = ?",
                        (db_batch_id, lid),
                    ).fetchall()
                }
                if not valid_packet_refs:
                    raise ValueError(
                        f"no batch_samples found for lemma_id={lid}, batch_id={db_batch_id!r}"
                    )

                normalized_pairs = _validate_and_normalize_group(
                    group_items=group_items,
                    db_lemma=db_lemma,
                    db_lang=db_lang,
                    lid=lid,
                    valid_packet_refs=valid_packet_refs,
                )

                conn.execute("DELETE FROM lexicon_entries WHERE lemma_id = ?", (lid,))
                for h_idx, stored_entry in normalized_pairs:
                    conn.execute(
                        """
                        INSERT INTO lexicon_entries (
                            lemma_id, homograph_index, lexeme_id, pos, is_proper_noun,
                            entry_json, batch_id, model_name, prompt_version, created_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            lid,
                            h_idx,
                            stored_entry["lexeme_id"],
                            stored_entry["pos"],
                            1 if stored_entry["is_proper_noun"] else 0,
                            json.dumps(stored_entry, ensure_ascii=False),
                            db_batch_id,
                            model_name,
                            PROMPT_VERSION,
                            now,
                        ),
                    )
                conn.execute(
                    "UPDATE lemmas SET status = 'drafted', updated_at = ? WHERE lemma_id = ?",
                    (now, lid),
                )
                conn.execute(f"RELEASE SAVEPOINT {sp_name}")
                saved_lemmas += 1
            except Exception as exc:
                conn.execute(f"ROLLBACK TO SAVEPOINT {sp_name}")
                conn.execute(f"RELEASE SAVEPOINT {sp_name}")
                if prior_status == "exported" and (batch_id is None or db_batch_id == batch_id):
                    conn.execute(
                        "UPDATE lemmas SET status = 'pending', updated_at = ? WHERE lemma_id = ?",
                        (now, lid),
                    )
                print(f"[REJECTED] lemma_id={lid} ({db_lemma}): {exc}")
                rejected += 1

        if batch_id is not None:
            omitted_rows = conn.execute(
                "SELECT lemma_id, lemma FROM lemmas WHERE status = 'exported' AND batch_id = ? ORDER BY lemma_id ASC",
                (batch_id,),
            ).fetchall()
        else:
            omitted_rows = conn.execute(
                "SELECT lemma_id, lemma FROM lemmas WHERE status = 'exported' ORDER BY lemma_id ASC"
            ).fetchall()
        for omitted_id, omitted_lemma in omitted_rows:
            print(
                f"[WARN] Active exported lemma_id={omitted_id} ({omitted_lemma}) omitted from response.json; kept in status='exported'."
            )
        omitted = len(omitted_rows)

        conn.commit()
        if saved_lemmas > 0 and rejected == 0 and omitted == 0:
            inbox_file.unlink()
        return saved_lemmas, rejected, omitted
    finally:
        conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate and import inbox/response.json into lexicon.db.")
    parser.add_argument("--db", type=Path, default=DB_PATH, help="SQLite database path")
    parser.add_argument("--inbox", type=Path, default=INBOX_FILE, help="Input response JSON path")
    parser.add_argument("--archive-dir", type=Path, default=ARCHIVE_DIR, help="Raw response archive directory")
    parser.add_argument("--model", type=str, default=None, help="Optional LLM model identifier for provenance")
    parser.add_argument("--force", action="store_true", help="Allow overwriting status='verified' lemmas")
    parser.add_argument("--batch-id", type=str, default=None, help="Scope import & omission check to one parallel batch_id")
    args = parser.parse_args()

    try:
        saved, rejected, omitted = run_import(
            db_path=args.db,
            inbox_file=args.inbox,
            archive_dir=args.archive_dir,
            model_name=args.model,
            force=args.force,
            batch_id=args.batch_id,
        )
    except Exception as exc:
        print(f"[ERROR] Import failed: {exc}", file=sys.stderr)
        sys.exit(1)

    print(f"[IMPORT SUMMARY] Saved lemmas: {saved} | Rejected: {rejected} | Omitted: {omitted}")
    if saved == 0 or rejected > 0 or omitted > 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
