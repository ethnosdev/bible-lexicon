#!/usr/bin/env python3
"""Display lexicon drafting progress, homograph splits, provenance counts, and active batch age."""

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

try:
    from lexicon_common import BASE_DIR, connect_db
except ImportError:
    from scripts.lexicon_common import BASE_DIR, connect_db

DB_PATH = BASE_DIR / "lexicon.db"


def _format_age(iso_ts: str, now: datetime) -> str:
    try:
        dt = datetime.fromisoformat(iso_ts)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        secs = max(0, int((now - dt).total_seconds()))
        hours, rem = divmod(secs, 3600)
        mins, _ = divmod(rem, 60)
        if hours >= 24:
            days, rem_h = divmod(hours, 24)
            return f"{days}d {rem_h}h"
        return f"{hours}h {mins}m"
    except Exception:
        return "unknown"


def format_status_report(db_path: Path = DB_PATH) -> str:
    """Build formatted status summary from lexicon.db."""
    conn = connect_db(db_path)
    try:
        lines = ["", "=== BIBLE LEXICON PROGRESS ==="]
        rows = conn.execute(
            """
            SELECT priority_tier, status, COUNT(*)
            FROM lemmas
            GROUP BY priority_tier, status
            ORDER BY priority_tier, status
            """
        ).fetchall()
        tier_names = {
            1: "Tier 1 (Pilot: Jonah+Phil)",
            2: "Tier 2 (10+ occ)",
            3: "Tier 3 (3-9 occ)",
            4: "Tier 4 (1-2 occ)",
        }
        for tier, status, cnt in rows:
            lines.append(f"  {str(tier_names.get(tier, tier)):28s} | {status:12s} | {cnt:,}")

        total_lemmas = conn.execute("SELECT COUNT(*) FROM lemmas").fetchone()[0]
        done_lemmas = conn.execute(
            "SELECT COUNT(*) FROM lemmas WHERE status IN ('drafted', 'needs_review', 'verified')"
        ).fetchone()[0]
        total_lexemes = conn.execute("SELECT COUNT(*) FROM lexicon_entries").fetchone()[0]
        split_lemmas = conn.execute(
            """
            SELECT COUNT(*) FROM (
                SELECT lemma_id FROM lexicon_entries GROUP BY lemma_id HAVING COUNT(*) > 1
            )
            """
        ).fetchone()[0]
        pct = (done_lemmas / total_lemmas * 100) if total_lemmas else 0.0
        lines.append("")
        lines.append(f"Orthographic Lemmas Complete: {done_lemmas:,} / {total_lemmas:,} ({pct:.1f}%)")
        lines.append(f"Drafted Lexemes:              {total_lexemes:,} (across {done_lemmas:,} lemmas; {split_lemmas:,} split)")

        prov_rows = conn.execute(
            """
            SELECT COALESCE(prompt_version, '(none)'), COALESCE(model_name, '(unspecified)'), COUNT(*)
            FROM lexicon_entries
            GROUP BY prompt_version, model_name
            ORDER BY COUNT(*) DESC, prompt_version ASC, model_name ASC
            """
        ).fetchall()
        if prov_rows:
            lines.append("")
            lines.append("Entries by Provenance:")
            for pver, mname, cnt in prov_rows:
                lines.append(f"  prompt={pver:8s} | model={mname:20s} | {cnt:,} lexeme(s)")

        active_batches = conn.execute(
            """
            SELECT COALESCE(batch_id, '(null)'), COUNT(*), MIN(updated_at)
            FROM lemmas
            WHERE status = 'exported'
            GROUP BY batch_id
            ORDER BY MIN(updated_at) ASC
            """
        ).fetchall()
        if active_batches:
            now = datetime.now(timezone.utc)
            lines.append("")
            lines.append("Active Exported Batches:")
            for bid, cnt, min_ts in active_batches:
                age = _format_age(min_ts or "", now)
                lines.append(f"  batch={bid:10s} | {cnt:3d} lemma(s) | age={age} (since {min_ts})")

        lines.append("")
        return "\n".join(lines)
    finally:
        conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Show progress for lexicon.db.")
    parser.add_argument("--db", type=Path, default=DB_PATH, help="SQLite database path")
    args = parser.parse_args()
    try:
        print(format_status_report(args.db))
    except RuntimeError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
