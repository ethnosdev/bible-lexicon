#!/usr/bin/env python3
"""Read-only comparison tool comparing Phase 1 baseline against Phase 2A Tier 1 outputs."""

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = ROOT_DIR / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from lexicon_common import normalize_lemma_nfc


def _group_entries_by_lemma(entries: list[dict]) -> dict[tuple[str, str], list[dict]]:
    grouped: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for e in entries:
        key = (str(e.get("lang", "")), normalize_lemma_nfc(str(e.get("lemma", ""))))
        grouped[key].append(e)
    return grouped


def compare_baselines(
    old_export_path: Path,
    old_report_path: Path,
    new_export_path: Path,
    new_report_path: Path,
) -> dict:
    old_export = json.loads(old_export_path.read_text(encoding="utf-8"))
    new_export = json.loads(new_export_path.read_text(encoding="utf-8"))
    old_report = json.loads(old_report_path.read_text(encoding="utf-8"))
    new_report = json.loads(new_report_path.read_text(encoding="utf-8"))

    old_by_key = _group_entries_by_lemma(old_export.get("entries", []))
    new_by_key = _group_entries_by_lemma(new_export.get("entries", []))

    split_lemmas = []
    proper_noun_true = []
    pos_diffs = []
    occ_diffs = []

    for key, new_group in sorted(new_by_key.items()):
        old_group = old_by_key.get(key, [])
        if len(new_group) > 1:
            split_lemmas.append({
                "lang": key[0],
                "lemma": key[1],
                "homograph_count": len(new_group),
                "pos_values": [g.get("pos") for g in new_group],
            })
        if any(g.get("is_proper_noun") for g in new_group):
            proper_noun_true.append(f"{key[0]}:{key[1]}")
        if old_group:
            old_pos = sorted({g.get("pos") for g in old_group})
            new_pos = sorted({g.get("pos") for g in new_group})
            if old_pos != new_pos:
                pos_diffs.append({"lemma": f"{key[0]}:{key[1]}", "old_pos": old_pos, "new_pos": new_pos})
            old_occ = old_group[0].get("total_occurrences")
            new_occ = new_group[0].get("orthographic_occurrences")
            if old_occ != new_occ:
                occ_diffs.append({"lemma": f"{key[0]}:{key[1]}", "old_occ": old_occ, "new_occ": new_occ})

    return {
        "old_total_entries": old_export.get("total_entries", len(old_export.get("entries", []))),
        "new_total_lexemes": new_export.get("total_lexemes", len(new_export.get("entries", []))),
        "new_total_orthographic_lemmas": new_export.get("total_orthographic_lemmas", len(new_by_key)),
        "shared_lemma_keys": len(set(old_by_key.keys()) & set(new_by_key.keys())),
        "new_only_lemma_keys": len(set(new_by_key.keys()) - set(old_by_key.keys())),
        "old_only_lemma_keys": len(set(old_by_key.keys()) - set(new_by_key.keys())),
        "homograph_splits": split_lemmas,
        "proper_noun_count": len(proper_noun_true),
        "pos_changes_count": len(pos_diffs),
        "occurrence_count_shifts": len(occ_diffs),
        "old_verification": {
            "total_checked": old_report.get("total_checked"),
            "passed_hard_checks": old_report.get("passed_hard_checks"),
            "hard_flag_counts": old_report.get("hard_flag_counts"),
            "benchmark_status_counts": old_report.get("benchmark_status_counts"),
        },
        "new_verification": {
            "total_lexemes": new_report.get("total_lexemes"),
            "passed_lexemes": new_report.get("passed_lexemes"),
            "total_lemmas": new_report.get("total_lemmas"),
            "passed_lemmas": new_report.get("passed_lemmas"),
            "hard_flag_counts_dedup": new_report.get("hard_flag_counts_dedup"),
            "benchmark_status_counts": new_report.get("benchmark_status_counts"),
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare Phase 1 baseline against Phase 2A Tier 1 outputs.")
    parser.add_argument(
        "--old-export",
        type=Path,
        default=ROOT_DIR / "backups" / "phase1_tier1_baseline" / "exports" / "lexicon.json",
    )
    parser.add_argument(
        "--old-report",
        type=Path,
        default=ROOT_DIR / "backups" / "phase1_tier1_baseline" / "exports" / "verification_report.json",
    )
    parser.add_argument("--new-export", type=Path, default=ROOT_DIR / "exports" / "lexicon.json")
    parser.add_argument("--new-report", type=Path, default=ROOT_DIR / "exports" / "verification_report.json")
    parser.add_argument("--out-json", type=Path, default=None, help="Optional JSON output report path")
    args = parser.parse_args()

    diff = compare_baselines(args.old_export, args.old_report, args.new_export, args.new_report)
    print("\n=== PHASE 1 vs PHASE 2A COMPARISON ===")
    print(f"Old entries: {diff['old_total_entries']:,}")
    print(f"New lexemes: {diff['new_total_lexemes']:,} ({diff['new_total_orthographic_lemmas']:,} orthographic lemmas)")
    print(f"Homograph splits: {len(diff['homograph_splits']):,}")
    print(f"Proper nouns tagged: {diff['proper_noun_count']:,}")
    print(f"POS shifts (MACULA -> Empirical): {diff['pos_changes_count']:,}")
    print(f"Old verification: {diff['old_verification']}")
    print(f"New verification: {diff['new_verification']}")

    if args.out_json:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(json.dumps(diff, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"Saved JSON diff -> {args.out_json}")


if __name__ == "__main__":
    main()
