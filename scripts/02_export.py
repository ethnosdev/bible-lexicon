#!/usr/bin/env python3
"""Export clean-room stratified evidence batches to batches/current_batch.md."""

import argparse
import sqlite3
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

try:
    from lexicon_common import (
        BASE_DIR,
        connect_db,
        nestle_pos_from_morph,
        normalize_lemma_nfc,
        render_verse,
    )
except ImportError:
    from scripts.lexicon_common import (
        BASE_DIR,
        connect_db,
        nestle_pos_from_morph,
        normalize_lemma_nfc,
        render_verse,
    )

DB_PATH = BASE_DIR / "lexicon.db"
BATCH_FILE = BASE_DIR / "batches" / "current_batch.md"

MAX_BATCH_VERSES = 100
MAX_BATCH_LEMMAS = 20
SOLO_LEMMA_THRESHOLD = 55


def _spaced_three(refs: list[str]) -> list[str]:
    """Return up to 3 evenly spaced distinct refs (first, middle, last)."""
    n = len(refs)
    if n <= 3:
        return list(refs)
    indices = [0, n // 2, n - 1]
    return [refs[i] for i in indices]


def select_stratified_refs(
    conn: sqlite3.Connection,
    lang: str,
    lemma: str,
    orthographic_occurrences: int,
) -> tuple[list[str], int]:
    """Select clean-room verses using flat round-robin stratification, sorted by MIN(token_seq)."""
    rows = conn.execute(
        """
        SELECT
            t.token_seq,
            t.ref,
            COALESCE(t.greek_morph_cc0, '') AS greek_morph,
            COALESCE(m.macula_class, '') AS m_class,
            COALESCE(m.stem, '') AS m_stem,
            COALESCE(m.strongnumberx, '') AS m_strong
        FROM tokens t
        LEFT JOIN token_macula_internal m ON m.token_seq = t.token_seq
        WHERE t.lang = ? AND t.lemma = ?
        ORDER BY t.token_seq ASC
        """,
        (lang, lemma),
    ).fetchall()

    if not rows:
        return [], 0

    ref_min_seq: dict[str, int] = {}
    stratum_refs_seen: dict[tuple[str, ...], set[str]] = {}
    stratum_refs: dict[tuple[str, ...], list[str]] = {}

    for token_seq, ref, greek_morph, m_class, m_stem, m_strong in rows:
        if ref not in ref_min_seq:
            ref_min_seq[ref] = token_seq
        if lang == "greek":
            stratum = (nestle_pos_from_morph(greek_morph),)
        else:
            strong_key = "" if m_class == "pron" else m_strong
            stratum = (m_class, strong_key, m_stem)

        seen_in_stratum = stratum_refs_seen.setdefault(stratum, set())
        if ref not in seen_in_stratum:
            seen_in_stratum.add(ref)
            stratum_refs.setdefault(stratum, []).append(ref)

    all_refs_ordered = [r for r, _ in sorted(ref_min_seq.items(), key=lambda kv: kv[1])]
    distinct_count = len(all_refs_ordered)

    base_cap = 40 if orthographic_occurrences > 50 else 25
    target_cap = 60 if len(stratum_refs) > 1 else base_cap
    target_cap = min(target_cap, distinct_count)

    selected_set: set[str] = set()
    sorted_strata = sorted(stratum_refs.keys())
    stratum_spaced = {s: _spaced_three(stratum_refs[s]) for s in sorted_strata}

    # Flat round-robin passes: 1st, 2nd, and 3rd verse per distinct stratum
    for round_idx in range(3):
        if len(selected_set) >= target_cap:
            break
        for stratum in sorted_strata:
            if len(selected_set) >= target_cap:
                break
            picks = stratum_spaced[stratum]
            chosen = picks[round_idx] if round_idx < len(picks) else None
            if chosen and chosen not in selected_set:
                selected_set.add(chosen)
            elif round_idx == 0:
                # Guarantee each stratum gets at least one unpicked verse if its primary slot collided
                for fallback in stratum_refs[stratum]:
                    if fallback not in selected_set:
                        selected_set.add(fallback)
                        break

    # Positional fill across remaining canonical verses
    if len(selected_set) < target_cap:
        remaining_needed = target_cap - len(selected_set)
        unpicked = [r for r in all_refs_ordered if r not in selected_set]
        if len(unpicked) <= remaining_needed:
            selected_set.update(unpicked)
        else:
            step = len(unpicked) / remaining_needed
            for i in range(remaining_needed):
                selected_set.add(unpicked[int(i * step)])

    ordered_final = sorted(selected_set, key=lambda r: ref_min_seq[r])
    return ordered_final, distinct_count


def format_verse_line(
    conn: sqlite3.Connection,
    ref: str,
    target_lemma: str,
    target_lang: str,
) -> str:
    """Render a canonical verse cleanly using idx_tokens_corpus_ref."""
    corpus = "nestle1904" if target_lang == "greek" else "wlc"
    rows = conn.execute(
        """
        SELECT before_text, surface, after_text, lemma, lang, greek_morph_cc0
        FROM tokens
        WHERE corpus = ? AND ref = ?
        ORDER BY token_seq ASC
        """,
        (corpus, ref),
    ).fetchall()

    verse_text = render_verse(
        [(b, s, a, lem, lg) for b, s, a, lem, lg, _ in rows],
        target_lemma=target_lemma,
        target_lang=target_lang,
    )
    morph_str = ""
    if target_lang == "greek":
        target_nfc = normalize_lemma_nfc(target_lemma)
        morphs = list(
            dict.fromkeys(
                m
                for _, _, _, lem, lg, m in rows
                if lg == target_lang and normalize_lemma_nfc(lem) == target_nfc and m
            )
        )
        if morphs:
            morph_str = f" [{'; '.join(morphs)}]"
    return f"- **{ref}**{morph_str}: {verse_text}"


def _fetch_distinct_ref_count(conn: sqlite3.Connection, lang: str, lemma: str) -> int:
    return conn.execute(
        "SELECT COUNT(DISTINCT ref) FROM tokens WHERE lang = ? AND lemma = ?",
        (lang, lemma),
    ).fetchone()[0]


def run_export(
    db_path: Path = DB_PATH,
    batch_file: Path = BATCH_FILE,
    max_verses: int = MAX_BATCH_VERSES,
    max_lemmas: int = MAX_BATCH_LEMMAS,
    lemma_id: Optional[int] = None,
    tier: Optional[int] = None,
    force: bool = False,
    new_batch: bool = False,
    resume_batch_id: Optional[str] = None,
) -> tuple[Optional[str], int]:
    """Export next pending batch (or resume an active exported batch) to batch_file."""
    if new_batch and resume_batch_id:
        raise RuntimeError("Cannot combine --new and --batch-id.")
    if lemma_id is not None and resume_batch_id:
        raise RuntimeError("Cannot combine --lemma-id and --batch-id.")

    conn = connect_db(db_path)
    now = datetime.now(timezone.utc).isoformat()
    try:
        in_flight: list[tuple] = []
        if resume_batch_id:
            in_flight = conn.execute(
                """
                SELECT lemma_id, lang, lemma, orthographic_occurrences, priority_tier, batch_id
                FROM lemmas
                WHERE status = 'exported' AND batch_id = ?
                ORDER BY lemma_id ASC
                """,
                (resume_batch_id,),
            ).fetchall()
            if not in_flight:
                raise RuntimeError(f"No exported lemmas found for batch_id={resume_batch_id!r}.")
        elif not new_batch:
            in_flight = conn.execute(
                """
                SELECT lemma_id, lang, lemma, orthographic_occurrences, priority_tier, batch_id
                FROM lemmas
                WHERE status = 'exported'
                ORDER BY lemma_id ASC
                """
            ).fetchall()

        selected_packets: list[tuple[int, str, str, int, int, list[str], int]] = []

        if in_flight:
            if lemma_id is not None:
                raise RuntimeError(
                    "Another batch is currently in status='exported'. Import it or pass --new before using --lemma-id."
                )
            active_batch_ids = sorted({r[5] for r in in_flight if r[5]})
            if len(active_batch_ids) != 1:
                raise RuntimeError(
                    f"Multiple active exported batches found ({active_batch_ids}). "
                    "Pass --batch-id <ID> to resume one or --new to export another."
                )
            batch_id = active_batch_ids[0]

            for lid, lang, lemma, occ_cnt, ptier, _ in in_flight:
                corpus = "nestle1904" if lang == "greek" else "wlc"
                saved_refs = [
                    r[0]
                    for r in conn.execute(
                        """
                        SELECT bs.ref
                        FROM batch_samples bs
                        JOIN tokens t ON t.corpus = ? AND t.ref = bs.ref
                        WHERE bs.batch_id = ? AND bs.lemma_id = ?
                        GROUP BY bs.ref
                        ORDER BY MIN(t.token_seq) ASC
                        """,
                        (corpus, batch_id, lid),
                    ).fetchall()
                ]
                distinct_cnt = _fetch_distinct_ref_count(conn, lang, lemma)
                selected_packets.append((lid, lang, lemma, occ_cnt, ptier, saved_refs, distinct_cnt))

        elif lemma_id is not None:
            row = conn.execute(
                """
                SELECT lemma_id, lang, lemma, orthographic_occurrences, priority_tier, status
                FROM lemmas
                WHERE lemma_id = ?
                """,
                (lemma_id,),
            ).fetchone()
            if not row:
                raise RuntimeError(f"Unknown lemma_id={lemma_id}")
            lid, lang, lemma, occ_cnt, ptier, status = row
            if status == "exported":
                raise RuntimeError(
                    f"lemma_id={lemma_id} ({lemma}) is currently status='exported' in another active batch."
                )
            if status == "verified" and not force:
                raise RuntimeError(
                    f"lemma_id={lemma_id} ({lemma}) has status='verified'. Pass --force to re-export."
                )
            batch_id = uuid.uuid4().hex[:8]
            refs, distinct_cnt = select_stratified_refs(conn, lang, lemma, occ_cnt)
            selected_packets.append((lid, lang, lemma, occ_cnt, ptier, refs, distinct_cnt))

        else:
            tier_clause = "AND priority_tier = ?" if tier is not None else ""
            params: list = [tier] if tier is not None else []
            first = conn.execute(
                f"""
                SELECT lemma_id, lang, lemma, orthographic_occurrences, priority_tier
                FROM lemmas
                WHERE status = 'pending' {tier_clause}
                ORDER BY priority_tier ASC, orthographic_occurrences ASC, lemma_id ASC
                LIMIT 1
                """,
                params,
            ).fetchone()

            if not first:
                return None, 0

            target_tier = first[4]
            candidates = conn.execute(
                """
                SELECT lemma_id, lang, lemma, orthographic_occurrences, priority_tier
                FROM lemmas
                WHERE status = 'pending' AND priority_tier = ?
                ORDER BY orthographic_occurrences ASC, lemma_id ASC
                """,
                (target_tier,),
            ).fetchall()

            batch_id = uuid.uuid4().hex[:8]
            total_verses = 0
            for lid, lang, lemma, occ_cnt, ptier in candidates:
                refs, distinct_cnt = select_stratified_refs(conn, lang, lemma, occ_cnt)
                verse_cnt = len(refs)
                if not selected_packets:
                    selected_packets.append((lid, lang, lemma, occ_cnt, ptier, refs, distinct_cnt))
                    total_verses += verse_cnt
                    if verse_cnt > SOLO_LEMMA_THRESHOLD or len(selected_packets) >= max_lemmas:
                        break
                else:
                    if verse_cnt > SOLO_LEMMA_THRESHOLD:
                        break
                    if total_verses + verse_cnt > max_verses:
                        break
                    selected_packets.append((lid, lang, lemma, occ_cnt, ptier, refs, distinct_cnt))
                    total_verses += verse_cnt
                    if len(selected_packets) >= max_lemmas:
                        break

        if not in_flight:
            sample_rows = []
            lemma_updates = []
            for lid, _, _, _, _, refs, _ in selected_packets:
                lemma_updates.append((batch_id, now, lid))
                for ref in refs:
                    sample_rows.append((batch_id, lid, ref))
            conn.executemany(
                "INSERT OR REPLACE INTO batch_samples (batch_id, lemma_id, ref) VALUES (?, ?, ?)",
                sample_rows,
            )
            conn.executemany(
                "UPDATE lemmas SET status = 'exported', batch_id = ?, updated_at = ? WHERE lemma_id = ?",
                lemma_updates,
            )
            conn.commit()

        lines = [
            f"# Empirical Lexicon Batch `{batch_id}` ({len(selected_packets)} lemma(s))",
            "",
            "Analyze ONLY the primary-text sentences below. Target words are marked with `【...】`.",
            "Write ONLY a valid JSON array to `inbox/response.json` following `GEMINI.md`.",
            "",
            "## Evidence Packets",
            "",
        ]
        for lid, lang, lemma, occ_cnt, _, refs, distinct_cnt in selected_packets:
            lines.append(
                f"### `lemma_id`: {lid} | `{lemma}` ({lang}, total occurrences: {occ_cnt})"
            )
            if distinct_cnt > len(refs):
                lines.append(
                    f"*(Stratified sample of {len(refs)} of {distinct_cnt} distinct verse occurrences)*"
                )
            for ref in refs:
                lines.append(format_verse_line(conn, ref, lemma, lang))
            lines.append("")

        batch_file.parent.mkdir(parents=True, exist_ok=True)
        batch_file.write_text("\n".join(lines), encoding="utf-8")
        return batch_id, len(selected_packets)
    finally:
        conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Export stratified batch evidence packet to Markdown.")
    parser.add_argument("--db", type=Path, default=DB_PATH, help="SQLite database path")
    parser.add_argument("--out", type=Path, default=BATCH_FILE, help="Output batch Markdown path")
    parser.add_argument("--max-verses", type=int, default=MAX_BATCH_VERSES, help="Max verses per packed batch")
    parser.add_argument("--max-lemmas", type=int, default=MAX_BATCH_LEMMAS, help="Max lemmas per packed batch")
    parser.add_argument("--lemma-id", type=int, default=None, help="Re-export a specific lemma_id")
    parser.add_argument("--tier", type=int, choices=[1, 2, 3, 4], default=None, help="Restrict queue to a priority tier")
    parser.add_argument("--force", action="store_true", help="Allow --lemma-id export for status='verified'")
    parser.add_argument("--new", action="store_true", help="Export a new batch even if other batches are active (parallel workers)")
    parser.add_argument("--batch-id", type=str, default=None, help="Resume and rewrite a specific active exported batch_id")
    args = parser.parse_args()

    try:
        batch_id, count = run_export(
            db_path=args.db,
            batch_file=args.out,
            max_verses=args.max_verses,
            max_lemmas=args.max_lemmas,
            lemma_id=args.lemma_id,
            tier=args.tier,
            force=args.force,
            new_batch=args.new,
            resume_batch_id=args.batch_id,
        )
    except RuntimeError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        sys.exit(1)

    if batch_id is None:
        print("[ALL DONE] No pending lemmas left in requested scope.")
    else:
        print(f"[EXPORTED] Batch {batch_id} ({count} lemma(s)) -> {args.out}")


if __name__ == "__main__":
    main()
