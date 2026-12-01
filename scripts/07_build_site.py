#!/usr/bin/env python3
"""Generate pure CC0 1.0 JSON/JS bundles for the public site in site/data/."""

import argparse
import json
import sqlite3
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

try:
    from lexicon_common import (
        BASE_DIR,
        connect_db,
        format_display_lemma,
        render_verse,
    )
except ImportError:
    from scripts.lexicon_common import (
        BASE_DIR,
        connect_db,
        format_display_lemma,
        render_verse,
    )

DB_PATH = BASE_DIR / "lexicon.db"
SITE_DATA_DIR = BASE_DIR / "site" / "data"

DRAFTED_STATUSES = ("drafted", "needs_review", "verified")
LEGACY_BUNDLES = ("tier1_entries.json", "tier1_entries.js")


def sample_list(items: list, max_items: int) -> list:
    if len(items) <= max_items:
        return items
    step = len(items) / max_items
    return [items[int(i * step)] for i in range(max_items)]


def write_dual_bundle(site_data_dir: Path, name: str, payload: object, pretty: bool = False) -> None:
    """Write both .json (HTTP fetch) and .js (file:// fallback without CORS)."""
    json_text = json.dumps(payload, indent=2 if pretty else None, ensure_ascii=False)
    json_path = site_data_dir / f"{name}.json"
    js_path = site_data_dir / f"{name}.js"
    json_path.write_text(json_text + "\n", encoding="utf-8")
    js_path.write_text(
        f"window.__LEXICON_DATA__ = window.__LEXICON_DATA__ || {{}};\n"
        f"window.__LEXICON_DATA__[{json.dumps(name)}] = {json_text};\n",
        encoding="utf-8",
    )


def build_site_data(db_path: Path = DB_PATH, site_data_dir: Path = SITE_DATA_DIR) -> dict:
    """Generate overview, entries, and all_lemmas bundles strictly from Zone A tables."""
    site_data_dir.mkdir(parents=True, exist_ok=True)
    for stale in LEGACY_BUNDLES:
        stale_path = site_data_dir / stale
        if stale_path.exists():
            stale_path.unlink()

    conn = connect_db(db_path)
    now = datetime.now(timezone.utc).isoformat()
    try:
        # 1. Corpus stats & tier progress (strictly Zone A)
        lang_stats = [
            {"lang": r[0], "tokens": r[1], "books": r[2], "lemmas": r[3]}
            for r in conn.execute(
                "SELECT lang, COUNT(*), COUNT(DISTINCT book), COUNT(DISTINCT lemma) FROM tokens GROUP BY lang ORDER BY lang"
            ).fetchall()
        ]
        tier_status = [
            {"tier": r[0], "status": r[1], "count": r[2]}
            for r in conn.execute(
                "SELECT priority_tier, status, COUNT(*) FROM lemmas GROUP BY priority_tier, status ORDER BY priority_tier, status"
            ).fetchall()
        ]

        # 2. All drafted lexeme entries (ordered deterministically)
        placeholders = ",".join("?" for _ in DRAFTED_STATUSES)
        entry_rows = conn.execute(
            f"""
            SELECT
                l.lemma_id, e.homograph_index, e.lexeme_id,
                l.lang, l.lemma, l.orthographic_occurrences, l.priority_tier, l.status,
                e.pos, e.is_proper_noun, e.entry_json
            FROM lexicon_entries e
            JOIN lemmas l ON l.lemma_id = e.lemma_id
            WHERE l.status IN ({placeholders})
            ORDER BY l.lemma_id ASC, e.homograph_index ASC
            """,
            DRAFTED_STATUSES,
        ).fetchall()

        homograph_counts = Counter(row[0] for row in entry_rows)

        # Preload pilot books (JON / PHP) for drafted Tier 1 lemmas
        pilot_books_map: dict[tuple[str, str], list[str]] = {}
        for lang, lemma, bk in conn.execute(
            """
            SELECT DISTINCT t.lang, t.lemma, t.book
            FROM tokens t
            JOIN lemmas l ON l.lang = t.lang AND l.lemma = t.lemma
            WHERE l.priority_tier = 1 AND t.book IN ('JON', 'PHP')
            ORDER BY t.book
            """
        ):
            pilot_books_map.setdefault((lang, lemma), []).append(bk)

        # Preload sibling metadata for split homographs
        siblings_by_lemma: dict[int, list[dict]] = {}
        for row in entry_rows:
            lid, h_idx, lexeme_id, _, db_lemma, _, _, _, db_pos, db_proper, _ = row
            h_count = homograph_counts[lid]
            if h_count > 1:
                siblings_by_lemma.setdefault(lid, []).append({
                    "lexeme_id": lexeme_id,
                    "display_lemma": format_display_lemma(db_lemma, h_idx, h_count),
                    "pos": db_pos,
                    "is_proper_noun": bool(db_proper),
                })

        # Cache rendered verse tokens by (corpus, ref) to avoid repeated queries across siblings
        verse_cache: dict[tuple[str, str], list[tuple[str, str, str, str, str]]] = {}

        def get_verse_rows(corpus: str, ref: str) -> list[tuple[str, str, str, str, str]]:
            key = (corpus, ref)
            if key not in verse_cache:
                verse_cache[key] = conn.execute(
                    """
                    SELECT before_text, surface, after_text, lemma, lang
                    FROM tokens
                    WHERE corpus = ? AND ref = ?
                    ORDER BY token_seq ASC
                    """,
                    (corpus, ref),
                ).fetchall()
            return verse_cache[key]

        entries_out: list[dict] = []
        conf_counts: Counter[str] = Counter()
        lang_drafted_counts: Counter[str] = Counter()

        for row in entry_rows:
            (
                lemma_id, h_idx, lexeme_id, lang, db_lemma,
                orth_occ, tier, status, db_pos, db_proper, entry_json,
            ) = row
            entry = json.loads(entry_json)
            h_count = homograph_counts[lemma_id]
            is_split = h_count > 1
            out_h_idx = h_idx if is_split else 1
            display_lemma = format_display_lemma(db_lemma, out_h_idx, h_count)
            conf = str(entry.get("confidence", "medium")).lower()
            conf_counts[conf] += 1
            lang_drafted_counts[lang] += 1

            cited_refs: list[str] = []
            seen_refs: set[str] = set()
            for s in entry.get("senses", []):
                for ref in s.get("cited_refs", []):
                    if ref not in seen_refs:
                        seen_refs.add(ref)
                        cited_refs.append(ref)

            if len(cited_refs) < 6:
                all_occ_refs = [
                    r[0]
                    for r in conn.execute(
                        "SELECT DISTINCT ref FROM tokens WHERE lang = ? AND lemma = ? ORDER BY token_seq",
                        (lang, db_lemma),
                    ).fetchall()
                ]
                for ref in sample_list(all_occ_refs, 6):
                    if ref not in seen_refs:
                        seen_refs.add(ref)
                        cited_refs.append(ref)

            corpus = "nestle1904" if lang == "greek" else "wlc"
            verses = {
                ref: render_verse(get_verse_rows(corpus, ref), db_lemma, lang)
                for ref in cited_refs
            }

            entries_out.append({
                "lexeme_id": lexeme_id,
                "lemma_id": lemma_id,
                "lemma": db_lemma,
                "display_lemma": display_lemma,
                "homograph_index": out_h_idx,
                "is_homograph_split": is_split,
                "homograph_count": h_count,
                "siblings": siblings_by_lemma.get(lemma_id, []),
                "lang": lang,
                "transliteration": entry.get("transliteration", ""),
                "pos": db_pos,
                "is_proper_noun": bool(db_proper),
                "orthographic_occurrences": orth_occ,
                "lexeme_occurrences": None if is_split else orth_occ,
                "priority_tier": tier,
                "pilot_books": pilot_books_map.get((lang, db_lemma), []),
                "confidence": conf,
                "core_meaning_summary": entry.get("core_meaning_summary", ""),
                "senses": entry.get("senses", []),
                "collocations_and_notes": entry.get("collocations_and_notes"),
                "uncertainty_note": entry.get("uncertainty_note"),
                "verses": verses,
            })

        write_dual_bundle(site_data_dir, "entries", entries_out, pretty=False)

        total_completed_lemmas = len({e["lemma_id"] for e in entries_out})
        split_lemmas_count = sum(1 for c in homograph_counts.values() if c > 1)
        overview = {
            "schema_version": "2.0",
            "license": "CC0-1.0",
            "generated_at": now,
            "corpus": {
                "total_tokens": sum(x["tokens"] for x in lang_stats),
                "total_lemmas": sum(x["lemmas"] for x in lang_stats),
                "by_language": lang_stats,
            },
            "progress": {
                "completed_lemmas": total_completed_lemmas,
                "drafted_lexemes": len(entries_out),
                "split_lemmas": split_lemmas_count,
                "confidence_counts": dict(conf_counts),
                "not_high_confidence_count": conf_counts["medium"] + conf_counts["low"],
                "lang_drafted_counts": dict(lang_drafted_counts),
            },
            "tier_status": tier_status,
        }
        write_dual_bundle(site_data_dir, "overview", overview, pretty=True)

        # 3. Full Corpus Index (all 14,041 lemmas with rendered primary-text samples for pending entries)
        all_lemmas = conn.execute(
            """
            SELECT lemma_id, lang, lemma, orthographic_occurrences, priority_tier, status
            FROM lemmas
            ORDER BY priority_tier ASC, orthographic_occurrences DESC, lemma_id ASC
            """
        ).fetchall()

        sample_refs_map: dict[tuple[str, str], list[str]] = {}
        needed_refs: set[tuple[str, str]] = set()
        for lang, lemma, ref in conn.execute(
            """
            SELECT lang, lemma, ref
            FROM (
                SELECT lang, lemma, ref,
                       ROW_NUMBER() OVER (PARTITION BY lang, lemma ORDER BY MIN(token_seq)) AS rn
                FROM tokens
                GROUP BY lang, lemma, ref
            )
            WHERE rn <= 2
            """
        ):
            corpus = "nestle1904" if lang == "greek" else "wlc"
            sample_refs_map.setdefault((lang, lemma), []).append(ref)
            needed_refs.add((corpus, ref))

        bulk_verse_map: dict[tuple[str, str], list[tuple[str, str, str, str, str]]] = {}
        for corpus, ref, before_text, surface, after_text, lemma, lang in conn.execute(
            """
            SELECT corpus, ref, before_text, surface, after_text, lemma, lang
            FROM tokens
            ORDER BY token_seq ASC
            """
        ):
            key = (corpus, ref)
            if key in needed_refs:
                bulk_verse_map.setdefault(key, []).append((before_text, surface, after_text, lemma, lang))

        drafted_by_lemma: dict[int, list[dict]] = {}
        for e in entries_out:
            drafted_by_lemma.setdefault(e["lemma_id"], []).append(e)

        full_index: list[dict] = []
        for lid, lang, lemma, cnt, tier, status in all_lemmas:
            corpus = "nestle1904" if lang == "greek" else "wlc"
            linked = drafted_by_lemma.get(lid, [])
            rec: dict = {
                "id": lid,
                "lang": lang,
                "lemma": lemma,
                "cnt": cnt,
                "tier": tier,
                "state": "generated" if linked else "queued",
            }
            if linked:
                rec["lexeme_ids"] = [x["lexeme_id"] for x in linked]
                rec["pos"] = ", ".join(dict.fromkeys(x["pos"] for x in linked if x["pos"]))
                rec["tr"] = linked[0]["transliteration"]
                rec["sum"] = (
                    linked[0]["core_meaning_summary"]
                    if len(linked) == 1
                    else " | ".join(f"{x['display_lemma']}: {x['core_meaning_summary']}" for x in linked)
                )
                confs = {x["confidence"] for x in linked}
                rec["conf"] = "low" if "low" in confs else ("medium" if "medium" in confs else "high")
            else:
                rec["pos"] = ""
                rec["samples"] = [
                    {
                        "ref": ref,
                        "text": render_verse(bulk_verse_map.get((corpus, ref), []), lemma, lang),
                    }
                    for ref in sample_refs_map.get((lang, lemma), [])
                ]
            full_index.append(rec)

        write_dual_bundle(site_data_dir, "all_lemmas", full_index, pretty=False)
        return overview
    finally:
        conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Build public CC0 1.0 JSON/JS bundles in site/data/.")
    parser.add_argument("--db", type=Path, default=DB_PATH, help="SQLite database path")
    parser.add_argument("--site-data-dir", type=Path, default=SITE_DATA_DIR, help="Output site data directory")
    args = parser.parse_args()

    try:
        overview = build_site_data(db_path=args.db, site_data_dir=args.site_data_dir)
    except RuntimeError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        sys.exit(1)

    for fname in ("overview.json", "entries.json", "all_lemmas.json"):
        p = args.site_data_dir / fname
        size_mb = p.stat().st_size / (1024 * 1024)
        print(f"[SITE DATA] {fname}: {size_mb:.2f} MB")
    prog = overview["progress"]
    print(
        f"[DONE] Generated site bundles: {prog['drafted_lexemes']:,} lexemes "
        f"({prog['completed_lemmas']:,} lemmas, {prog['split_lemmas']:,} split, "
        f"{prog['not_high_confidence_count']:,} not-high confidence)."
    )


if __name__ == "__main__":
    main()
