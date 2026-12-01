#!/usr/bin/env python3
"""Publish strictly CC0 1.0 lexicon exports via staged pre-replace audit gate."""

import argparse
import json
import os
import sqlite3
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

try:
    from lexicon_common import (
        BASE_DIR,
        FORBIDDEN_LEXICON_RE,
        POS_ENUM,
        STRONGS_CODE_RE,
        connect_db,
        format_display_lemma,
    )
except ImportError:
    from scripts.lexicon_common import (
        BASE_DIR,
        FORBIDDEN_LEXICON_RE,
        POS_ENUM,
        STRONGS_CODE_RE,
        connect_db,
        format_display_lemma,
    )

DB_PATH = BASE_DIR / "lexicon.db"
EXPORTS_DIR = BASE_DIR / "exports"

EXPORTABLE_STATUSES = ("drafted", "needs_review", "verified")

ALLOWED_ENVELOPE_KEYS = {
    "schema_version",
    "license",
    "generated_at",
    "total_lexemes",
    "total_orthographic_lemmas",
    "status_counts",
    "lang_counts",
    "entries",
}

ALLOWED_ENTRY_KEYS = {
    "lexeme_id",
    "lemma_id",
    "lemma",
    "display_lemma",
    "homograph_index",
    "is_homograph_split",
    "homograph_count",
    "lang",
    "transliteration",
    "pos",
    "is_proper_noun",
    "orthographic_occurrences",
    "lexeme_occurrences",
    "priority_tier",
    "status",
    "core_meaning_summary",
    "senses",
    "collocations_and_notes",
    "confidence",
    "uncertainty_note",
}

ALLOWED_SENSE_KEYS = {
    "sense_id",
    "glosses",
    "definition",
    "grammatical_frame",
    "cited_refs",
    "semantic_domain",
}


class CC0AuditError(RuntimeError):
    """Raised when staged CC0 exports fail allowlist or license-isolation checks."""


def build_export_records(conn: sqlite3.Connection, statuses: tuple[str, ...]) -> list[dict]:
    """Query strictly Zone A tables ordered deterministically by lemma_id, homograph_index."""
    placeholders = ",".join("?" for _ in statuses)
    rows = conn.execute(
        f"""
        SELECT
            l.lemma_id,
            e.homograph_index,
            e.lexeme_id,
            l.lang,
            l.lemma,
            l.orthographic_occurrences,
            l.priority_tier,
            l.status,
            e.pos,
            e.is_proper_noun,
            e.entry_json
        FROM lexicon_entries e
        JOIN lemmas l ON l.lemma_id = e.lemma_id
        WHERE l.status IN ({placeholders})
        ORDER BY l.lemma_id ASC, e.homograph_index ASC
        """,
        statuses,
    ).fetchall()

    homograph_counts = Counter(row[0] for row in rows)
    records: list[dict] = []

    for (
        lemma_id,
        homograph_index,
        lexeme_id,
        lang,
        db_lemma,
        orthographic_occurrences,
        tier,
        status,
        db_pos,
        db_proper,
        entry_json,
    ) in rows:
        entry = json.loads(entry_json)
        h_count = homograph_counts[lemma_id]
        is_split = h_count > 1
        out_homograph_index = homograph_index if is_split else 1
        display_lemma = format_display_lemma(db_lemma, out_homograph_index, h_count)

        clean_senses = []
        for s in entry.get("senses", []):
            clean_senses.append({
                "sense_id": s.get("sense_id"),
                "glosses": s.get("glosses", []),
                "definition": s.get("definition", ""),
                "grammatical_frame": s.get("grammatical_frame", ""),
                "cited_refs": s.get("cited_refs", []),
                "semantic_domain": s.get("semantic_domain", ""),
            })

        records.append({
            "lexeme_id": lexeme_id,
            "lemma_id": lemma_id,
            "lemma": db_lemma,
            "display_lemma": display_lemma,
            "homograph_index": out_homograph_index,
            "is_homograph_split": is_split,
            "homograph_count": h_count,
            "lang": lang,
            "transliteration": entry.get("transliteration", ""),
            "pos": db_pos,
            "is_proper_noun": bool(db_proper),
            "orthographic_occurrences": orthographic_occurrences,
            "lexeme_occurrences": None if is_split else orthographic_occurrences,
            "priority_tier": tier,
            "status": status,
            "core_meaning_summary": entry.get("core_meaning_summary", ""),
            "senses": clean_senses,
            "collocations_and_notes": entry.get("collocations_and_notes", ""),
            "confidence": entry.get("confidence", "medium"),
            "uncertainty_note": entry.get("uncertainty_note"),
        })
    return records


def _audit_record(record: dict, context: str) -> None:
    if set(record.keys()) != ALLOWED_ENTRY_KEYS:
        extra = set(record.keys()) - ALLOWED_ENTRY_KEYS
        missing = ALLOWED_ENTRY_KEYS - set(record.keys())
        raise CC0AuditError(f"{context}: key mismatch extra={sorted(extra)} missing={sorted(missing)}")

    if record["pos"] not in POS_ENUM:
        raise CC0AuditError(f"{context}: invalid/external pos={record['pos']!r}")
    if not isinstance(record["is_proper_noun"], bool):
        raise CC0AuditError(f"{context}: is_proper_noun must be boolean, got {record['is_proper_noun']!r}")

    senses = record["senses"]
    if not isinstance(senses, list) or not senses:
        raise CC0AuditError(f"{context}: senses must be a non-empty list")
    for idx, sense in enumerate(senses, start=1):
        if not isinstance(sense, dict) or set(sense.keys()) != ALLOWED_SENSE_KEYS:
            raise CC0AuditError(f"{context} sense #{idx}: unexpected keys {sorted(sense.keys()) if isinstance(sense, dict) else type(sense)}")

    serialized = json.dumps(record, ensure_ascii=False)
    forbid_match = FORBIDDEN_LEXICON_RE.search(serialized)
    if forbid_match:
        raise CC0AuditError(f"{context}: forbidden lexicon attribution {forbid_match.group(0)!r}")
    strongs_match = STRONGS_CODE_RE.search(serialized)
    if strongs_match:
        raise CC0AuditError(f"{context}: forbidden Strong's/strongnumberx code {strongs_match.group(0)!r}")


def audit_staged_exports(json_tmp: Path, jsonl_tmp: Path) -> None:
    """Validate staged .tmp JSON and JSONL files prior to os.replace()."""
    payload = json.loads(json_tmp.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or set(payload.keys()) != ALLOWED_ENVELOPE_KEYS:
        raise CC0AuditError("Envelope keys do not match ALLOWED_ENVELOPE_KEYS")
    if payload["schema_version"] != "2.0" or payload["license"] != "CC0-1.0":
        raise CC0AuditError(f"Invalid envelope version/license: {payload.get('schema_version')!r} / {payload.get('license')!r}")

    entries = payload["entries"]
    if not isinstance(entries, list):
        raise CC0AuditError("Envelope 'entries' must be a list")

    jsonl_entries = [
        json.loads(line)
        for line in jsonl_tmp.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]

    if len(entries) != len(jsonl_entries):
        raise CC0AuditError(f"JSON/JSONL count mismatch: json={len(entries)} jsonl={len(jsonl_entries)}")

    json_ids = [r.get("lexeme_id") for r in entries]
    jsonl_ids = [r.get("lexeme_id") for r in jsonl_entries]
    if json_ids != jsonl_ids:
        raise CC0AuditError("JSON/JSONL lexeme_id ordering mismatch")

    for rec in entries:
        _audit_record(rec, f"lexicon.json lexeme_id={rec.get('lexeme_id')}")
    for rec in jsonl_entries:
        _audit_record(rec, f"lexicon.jsonl lexeme_id={rec.get('lexeme_id')}")


def run_publish(
    db_path: Path = DB_PATH,
    exports_dir: Path = EXPORTS_DIR,
    verified_only: bool = False,
) -> tuple[int, int, dict, dict]:
    """Build staged exports, run pre-replace CC0 Audit Gate, and replace live files."""
    statuses = ("verified",) if verified_only else EXPORTABLE_STATUSES
    exports_dir.mkdir(parents=True, exist_ok=True)

    conn = connect_db(db_path)
    try:
        records = build_export_records(conn, statuses)
    finally:
        conn.close()

    distinct_lemmas = len({r["lemma_id"] for r in records})
    status_counts = dict(Counter(r["status"] for r in records))
    lang_counts = dict(Counter(r["lang"] for r in records))
    now = datetime.now(timezone.utc).isoformat()

    json_path = exports_dir / "lexicon.json"
    jsonl_path = exports_dir / "lexicon.jsonl"
    json_tmp = exports_dir / "lexicon.json.tmp"
    jsonl_tmp = exports_dir / "lexicon.jsonl.tmp"

    payload = {
        "schema_version": "2.0",
        "license": "CC0-1.0",
        "generated_at": now,
        "total_lexemes": len(records),
        "total_orthographic_lemmas": distinct_lemmas,
        "status_counts": status_counts,
        "lang_counts": lang_counts,
        "entries": records,
    }

    try:
        json_tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        with jsonl_tmp.open("w", encoding="utf-8") as f:
            for rec in records:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")

        audit_staged_exports(json_tmp, jsonl_tmp)
        os.replace(json_tmp, json_path)
        os.replace(jsonl_tmp, jsonl_path)
    except Exception:
        for tmp_file in (json_tmp, jsonl_tmp):
            if tmp_file.exists():
                tmp_file.unlink()
        raise

    return len(records), distinct_lemmas, lang_counts, status_counts


def main() -> None:
    parser = argparse.ArgumentParser(description="Publish audited CC0 1.0 lexicon exports.")
    parser.add_argument("--db", type=Path, default=DB_PATH, help="SQLite database path")
    parser.add_argument("--exports-dir", type=Path, default=EXPORTS_DIR, help="Output exports directory")
    parser.add_argument(
        "--verified-only",
        action="store_true",
        help="Export only entries with status='verified' (default includes drafted and needs_review).",
    )
    args = parser.parse_args()

    try:
        lexeme_cnt, lemma_cnt, lang_counts, status_counts = run_publish(
            db_path=args.db,
            exports_dir=args.exports_dir,
            verified_only=args.verified_only,
        )
    except Exception as exc:
        print(f"[ERROR] CC0 publish failed (existing exports preserved): {exc}", file=sys.stderr)
        sys.exit(1)

    print(
        f"[PUBLISHED] {lexeme_cnt:,} lexemes ({lemma_cnt:,} orthographic lemmas) "
        f"-> {args.exports_dir / 'lexicon.json'}, {args.exports_dir / 'lexicon.jsonl'}"
    )
    print(f"            Languages: {lang_counts} | Statuses: {status_counts}")


if __name__ == "__main__":
    main()
