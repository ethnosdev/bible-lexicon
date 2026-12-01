#!/usr/bin/env python3
"""Two-level deterministic verification for drafted lexicon entries."""

import argparse
import json
import re
import sqlite3
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

try:
    from lexicon_common import (
        BASE_DIR,
        FORBIDDEN_LEXICON_RE,
        POS_ENUM,
        ROOT_FALLACY_RE,
        SEMANTIC_DOMAINS,
        STRONGS_CODE_RE,
        connect_db,
        normalize_lemma_nfc,
    )
except ImportError:
    from scripts.lexicon_common import (
        BASE_DIR,
        FORBIDDEN_LEXICON_RE,
        POS_ENUM,
        ROOT_FALLACY_RE,
        SEMANTIC_DOMAINS,
        STRONGS_CODE_RE,
        connect_db,
        normalize_lemma_nfc,
    )

DB_PATH = BASE_DIR / "lexicon.db"
REPORT_PATH = BASE_DIR / "exports" / "verification_report.json"

STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "been", "being", "by", "do",
    "does", "for", "from", "had", "has", "have", "he", "her", "him", "his",
    "i", "in", "into", "is", "it", "its", "may", "me", "my", "no", "not",
    "of", "on", "one", "or", "our", "out", "she", "so", "some", "such",
    "than", "that", "the", "their", "them", "then", "there", "these", "they",
    "this", "those", "to", "up", "us", "was", "we", "were", "what", "when",
    "which", "who", "whom", "will", "with", "you", "your", "et", "etc",
    "someone", "something", "person", "thing", "state", "act", "action",
}

STEM_ALIASES = {
    # Standard Hebrew stems
    "qal": ("qal", "simple active", "basic active"),
    "niphal": ("niphal", "simple passive", "medio-passive", "reflexive"),
    "piel": ("piel", "intensive active", "intensive"),
    "pual": ("pual", "intensive passive"),
    "hiphil": ("hiphil", "causative active", "causative"),
    "hophal": ("hophal", "causative passive"),
    "hithpael": ("hithpael", "intensive reflexive", "reflexive"),
    "qal passive": ("qal passive", "simple passive"),
    "polel": ("polel", "poel", "intensive active", "intensive"),
    "polal": ("polal", "poal", "intensive passive"),
    "hithpolel": ("hithpolel", "hithpoel", "reflexive"),
    # Aramaic & rare Hebrew stems
    "peal": ("peal", "simple active", "basic active"),
    "peil": ("peil", "simple passive", "passive"),
    "pael": ("pael", "intensive active", "intensive"),
    "haphel": ("haphel", "causative active", "causative"),
    "aphel": ("aphel", "causative active", "causative"),
    "shaphel": ("shaphel", "causative active", "causative"),
    "saphel": ("saphel", "shaphel", "causative active", "causative"),
    "hithpeel": ("hithpeel", "ithpeel", "simple passive", "medio-passive", "reflexive"),
    "ithpeel": ("ithpeel", "hithpeel", "simple passive", "medio-passive", "reflexive"),
    "hithpaal": ("hithpaal", "ithpaal", "intensive reflexive", "reflexive"),
    "ithpaal": ("ithpaal", "hithpaal", "intensive reflexive", "reflexive"),
    "hishtaphel": ("hishtaphel", "causative reflexive", "reflexive"),
    "ittaphal": ("ittaphal", "reflexive", "passive"),
    "poel": ("poel", "polel", "intensive active", "intensive"),
    "poal": ("poal", "polal", "intensive passive"),
    "hithpoel": ("hithpoel", "ithpoel", "hithpolel", "reflexive"),
    "ithpoel": ("ithpoel", "hithpoel", "hithpolel", "reflexive"),
    "pilpel": ("pilpel", "intensive active", "intensive"),
    "polpal": ("polpal", "intensive passive"),
    "hithpalpel": ("hithpalpel", "reflexive", "intensive reflexive"),
    "pulal": ("pulal", "pual", "intensive passive"),
    "palel": ("palel", "intensive active", "intensive"),
    "pealal": ("pealal", "intensive"),
    "nithpael": ("nithpael", "reflexive", "passive"),
    "pilel": ("pilel", "intensive active", "intensive"),
}

_STEM_ALIAS_PATTERNS: dict[str, tuple[re.Pattern, ...]] = {
    stem: tuple(re.compile(rf"\b{re.escape(alias)}\b", re.IGNORECASE) for alias in aliases)
    for stem, aliases in STEM_ALIASES.items()
}
_SBL_ASCII_DIGRAPH_RE = re.compile(r"(?:sh|kh)", re.IGNORECASE)


def stem_word(w: str) -> str:
    w = w.lower().strip()
    for suf in ("ing", "ings", "ed", "es", "ly", "ness", "ment", "tion", "s"):
        if len(w) > len(suf) + 3 and w.endswith(suf):
            w = w[: -len(suf)]
            break
    return w


def tokenize_gloss_words(text: str, include_stopwords: bool = False) -> set[str]:
    if not text:
        return set()
    cleaned = re.sub(r"[().\[\]/,;:\"'`\-]+", " ", text.lower())
    return {
        w
        for w in cleaned.split()
        if (include_stopwords and len(w) >= 1 and w.isalpha())
        or (not include_stopwords and len(w) >= 2 and w not in STOPWORDS)
    }


def words_match(w1: str, w2: str) -> bool:
    if w1 == w2:
        return True
    s1, s2 = stem_word(w1), stem_word(w2)
    if s1 == s2:
        return True
    if len(s1) >= 4 and len(s2) >= 4 and (s1.startswith(s2) or s2.startswith(s1)):
        return True
    return False


def compute_benchmark_alignment(
    lang: str,
    entries: list[dict],
    bench_rows: list[tuple[str, str]],
) -> tuple[Optional[float], str]:
    """Compute gloss overlap against benchmark_hidden rows for one entry or sibling group."""
    if not bench_rows:
        return None, "no_benchmark"

    bench_text = " ".join(
        f"{g or ''} {d or ''}" if lang == "greek" else f"{g or ''}"
        for g, d in bench_rows
    )
    include_sw = False
    bench_words = tokenize_gloss_words(bench_text, include_stopwords=False)
    if not bench_words:
        bench_words = tokenize_gloss_words(bench_text, include_stopwords=True)
        include_sw = True
    if not bench_words:
        return None, "empty_benchmark"

    entry_parts: list[str] = []
    for entry in entries:
        entry_parts.append(str(entry.get("core_meaning_summary", "")))
        for s in entry.get("senses", []):
            entry_parts.extend(str(g) for g in s.get("glosses", []))
            entry_parts.append(str(s.get("definition", "")))
    entry_words = tokenize_gloss_words(" ".join(entry_parts), include_stopwords=include_sw)

    if not entry_words:
        return 0.0, "empty_entry_glosses"

    matched = sum(1 for bw in bench_words if any(words_match(bw, ew) for ew in entry_words))
    score = round(matched / len(bench_words), 3)
    if matched > 0:
        return score, "aligned"
    return 0.0, "divergent"


def _stem_mentioned(stem: str, frame_text: str) -> bool:
    patterns = _STEM_ALIAS_PATTERNS.get(stem)
    if patterns is None:
        return bool(re.search(rf"\b{re.escape(stem)}\b", frame_text, re.IGNORECASE))
    return any(p.search(frame_text) for p in patterns)


def _check_entry_level(
    entry_row: tuple,
    packet_refs: set[str],
    bench_rows: list[tuple[str, str]],
) -> tuple[dict, set[str]]:
    (
        lemma_id, homograph_index, lexeme_id, lang, lemma,
        occ_count, priority_tier, status, db_pos, db_proper, entry_json, batch_id,
    ) = entry_row
    entry = json.loads(entry_json)

    flags: list[str] = []
    warnings: list[str] = []

    translit = str(entry.get("transliteration", "")).strip()
    if not translit:
        flags.append("missing_transliteration")
    if not str(entry.get("core_meaning_summary", "")).strip():
        flags.append("missing_summary")

    entry_pos = entry.get("pos", db_pos)
    if entry_pos not in POS_ENUM:
        flags.append(f"invalid_pos:{entry_pos}")

    is_proper = bool(db_proper)
    if is_proper and entry_pos == "verb":
        flags.append("proper_noun_verb_conflict")

    senses = entry.get("senses", [])
    if not isinstance(senses, list) or not senses:
        flags.append("empty_senses")

    cited_all: set[str] = set()
    if not packet_refs:
        flags.append("missing_batch_samples")

    for idx, s in enumerate(senses):
        if not str(s.get("definition", "")).strip():
            flags.append(f"sense_{idx + 1}_empty_definition")
        if not s.get("glosses"):
            flags.append(f"sense_{idx + 1}_empty_glosses")
        dom = s.get("semantic_domain")
        if dom not in SEMANTIC_DOMAINS:
            flags.append(f"invalid_semantic_domain:{dom}")
        refs = s.get("cited_refs", [])
        if not refs:
            flags.append(f"sense_{idx + 1}_no_cited_refs")
        for ref in refs:
            if packet_refs and ref not in packet_refs:
                flags.append(f"invalid_packet_ref:{ref}")
            else:
                cited_all.add(ref)

    # Confidence and proper-noun hapax exemption
    conf = str(entry.get("confidence", "")).lower()
    unote = entry.get("uncertainty_note")
    if isinstance(unote, str) and unote.strip().lower() == "null":
        flags.append("literal_null_uncertainty_note")
    if conf in {"low", "medium"} and (not unote or not str(unote).strip()):
        flags.append("missing_uncertainty_note_for_non_high_confidence")
    if occ_count == 1 and not is_proper:
        if conf == "high":
            flags.append("single_occ_marked_high")
        elif conf == "medium":
            warnings.append("single_occ_marked_medium")

    # Clean-room and root-fallacy checks
    all_text_fields = [
        str(entry.get("core_meaning_summary", "")),
        str(entry.get("collocations_and_notes") or ""),
        str(unote or ""),
    ]
    for s in senses:
        all_text_fields.extend([
            str(s.get("grammatical_frame", "")),
            str(s.get("definition", "")),
            " ".join(str(g) for g in s.get("glosses", [])),
        ])
    combined_text = "\n".join(all_text_fields)

    if FORBIDDEN_LEXICON_RE.search(combined_text) or STRONGS_CODE_RE.search(combined_text):
        flags.append("clean_room_lexicon_or_strongs_leak")
    if ROOT_FALLACY_RE.search(combined_text):
        warnings.append("possible_etymology_or_root_language")

    # Soft Hebrew/Aramaic SBL transliteration lint
    if lang in {"hebrew", "aramaic"} and translit:
        if any(ch in translit for ch in ("'", "‘", "’")):
            warnings.append("sbl_ascii_aleph_ayin")
        if _SBL_ASCII_DIGRAPH_RE.search(translit):
            warnings.append("sbl_ascii_digraph")
        if ("א" in lemma and "ʾ" not in translit) or ("ע" in lemma and "ʿ" not in translit):
            warnings.append("sbl_missing_glottal")

    bench_score, bench_status = compute_benchmark_alignment(lang, [entry], bench_rows)

    res = {
        "lemma_id": lemma_id,
        "homograph_index": homograph_index,
        "lexeme_id": lexeme_id,
        "lang": lang,
        "lemma": lemma,
        "pos": entry_pos,
        "is_proper_noun": is_proper,
        "orthographic_occurrences": occ_count,
        "prior_status": status,
        "confidence": conf,
        "entry": entry,
        "flags": flags,
        "warnings": warnings,
        "benchmark_score": bench_score,
        "benchmark_status": bench_status,
        "missing_stems": [],
        "missing_stems_not_sampled": [],
    }
    return res, cited_all


def run_verify(
    db_path: Path = DB_PATH,
    report_path: Path = REPORT_PATH,
    tier: int = 1,
    apply_flags: bool = False,
    strict: bool = False,
) -> dict:
    """Verify drafted entries across entry-level and orthographic-group rules."""
    conn = connect_db(db_path)
    now = datetime.now(timezone.utc).isoformat()
    try:
        where_tier = "AND l.priority_tier = ?" if tier > 0 else ""
        params = (tier,) if tier > 0 else ()
        rows = conn.execute(
            f"""
            SELECT
                l.lemma_id, e.homograph_index, e.lexeme_id,
                l.lang, l.lemma, l.orthographic_occurrences, l.priority_tier, l.status,
                e.pos, e.is_proper_noun, e.entry_json, e.batch_id
            FROM lexicon_entries e
            JOIN lemmas l ON l.lemma_id = e.lemma_id
            WHERE l.status IN ('drafted', 'needs_review', 'verified') {where_tier}
            ORDER BY l.lemma_id ASC, e.homograph_index ASC
            """,
            params,
        ).fetchall()

        grouped_rows: dict[int, list[tuple]] = {}
        for row in rows:
            grouped_rows.setdefault(row[0], []).append(row)

        all_results: list[dict] = []
        flag_counts: Counter[str] = Counter()
        warning_counts: Counter[str] = Counter()
        hard_flag_counts_dedup: Counter[str] = Counter()
        warning_counts_dedup: Counter[str] = Counter()
        bench_counts: Counter[str] = Counter()

        marked_needs_review = 0
        recovered_to_drafted = 0
        passed_lemmas = 0

        for lid, siblings in grouped_rows.items():
            lang = siblings[0][3]
            lemma = siblings[0][4]
            occ_count = siblings[0][5]
            prior_status = siblings[0][7]
            batch_id = siblings[0][11]
            corpus = "nestle1904" if lang == "greek" else "wlc"

            packet_refs = {
                r[0]
                for r in conn.execute(
                    "SELECT ref FROM batch_samples WHERE batch_id = ? AND lemma_id = ?",
                    (batch_id, lid),
                ).fetchall()
            }
            bench_rows = conn.execute(
                "SELECT DISTINCT hidden_gloss, hidden_domain FROM benchmark_hidden WHERE lang = ? AND lemma = ?",
                (lang, lemma),
            ).fetchall()

            sibling_results: list[dict] = []
            sibling_cited_sets: list[set[str]] = []
            for row in siblings:
                res, cited_set = _check_entry_level(row, packet_refs, bench_rows)
                sibling_results.append(res)
                sibling_cited_sets.append(cited_set)

            # Group benchmark check on split homographs vs unsplit single entry
            if len(sibling_results) == 1:
                if sibling_results[0]["benchmark_status"] == "divergent":
                    sibling_results[0]["warnings"].append("benchmark_gloss_divergent")
            else:
                grp_score, grp_status = compute_benchmark_alignment(
                    lang, [r["entry"] for r in sibling_results], bench_rows
                )
                if grp_status == "divergent":
                    sibling_results[0]["warnings"].append("benchmark_gloss_divergent")
                elif grp_status == "aligned":
                    for r in sibling_results:
                        if r["benchmark_status"] == "divergent":
                            r["benchmark_score"] = grp_score

            # Proper-noun group cross-check
            if lang in {"hebrew", "aramaic"}:
                proper_hits = conn.execute(
                    """
                    SELECT COUNT(*)
                    FROM tokens t
                    JOIN token_macula_internal m ON m.token_seq = t.token_seq
                    WHERE t.lang = ? AND t.lemma = ? AND m.proper_type = 'proper'
                    """,
                    (lang, lemma),
                ).fetchone()[0]
                internal_is_proper = proper_hits > 0
            else:
                internal_is_proper = bool(lemma and lemma[0].isupper())

            any_entry_proper = any(r["is_proper_noun"] for r in sibling_results)
            if any_entry_proper != internal_is_proper:
                sibling_results[0]["warnings"].append("proper_noun_mismatch")

            # Union packet citation coverage
            union_cited = set().union(*sibling_cited_sets) if sibling_cited_sets else set()
            if packet_refs and occ_count <= 25 and (len(union_cited) / len(packet_refs)) < 0.5:
                sibling_results[0]["warnings"].append(
                    f"low_citation_coverage:{len(union_cited)}/{len(packet_refs)}"
                )

            # Homograph QA on split siblings
            if len(sibling_results) > 1:
                if occ_count == 1:
                    for r in sibling_results:
                        r["flags"].append("single_occurrence_homograph_split")
                pos_list = [r["pos"] for r in sibling_results]
                if len(pos_list) != len(set(pos_list)):
                    sibling_results[0]["warnings"].append("same_pos_homograph_split")

                # Overlapping single-occurrence cited_refs across siblings
                single_occ_verses = {
                    r[0]
                    for r in conn.execute(
                        """
                        SELECT ref FROM tokens
                        WHERE lang = ? AND lemma = ?
                        GROUP BY ref
                        HAVING COUNT(*) = 1
                        """,
                        (lang, lemma),
                    ).fetchall()
                }
                seen_single_refs: dict[str, str] = {}
                overlap_warnings_added: set[str] = set()
                for r, cset in zip(sibling_results, sibling_cited_sets):
                    for ref in sorted(cset & single_occ_verses):
                        if ref in seen_single_refs and ref not in overlap_warnings_added:
                            sibling_results[0]["warnings"].append(f"overlapping_single_occ_cited_ref:{ref}")
                            overlap_warnings_added.add(ref)
                        else:
                            seen_single_refs[ref] = r["lexeme_id"]

            # Hebrew/Aramaic verb-stem coverage across verb siblings + sampler attribution
            if lang in {"hebrew", "aramaic"}:
                corpus_stem_counts: Counter[str] = Counter()
                total_ot_tokens = 0
                macula_verb_count = 0
                for m_class, m_pos, m_stem in conn.execute(
                    """
                    SELECT COALESCE(m.macula_class, ''), COALESCE(m.macula_pos, ''), COALESCE(m.stem, '')
                    FROM tokens t
                    LEFT JOIN token_macula_internal m ON m.token_seq = t.token_seq
                    WHERE t.lang = ? AND t.lemma = ?
                    """,
                    (lang, lemma),
                ).fetchall():
                    total_ot_tokens += 1
                    if m_class == "verb":
                        macula_verb_count += 1
                    stem_clean = m_stem.strip().lower()
                    if stem_clean and not stem_clean.startswith("unknown") and (m_pos == "verb" or stem_clean != ""):
                        corpus_stem_counts[stem_clean] += 1

                sampled_stems: set[str] = {
                    r[0].strip().lower()
                    for r in conn.execute(
                        """
                        SELECT DISTINCT m.stem
                        FROM batch_samples bs
                        JOIN tokens t ON t.corpus = ? AND t.ref = bs.ref
                        LEFT JOIN token_macula_internal m ON m.token_seq = t.token_seq
                        WHERE bs.batch_id = ? AND bs.lemma_id = ?
                          AND t.lang = ? AND t.lemma = ?
                          AND m.stem IS NOT NULL AND m.stem != ''
                          AND (m.macula_pos = 'verb' OR m.stem != '')
                        """,
                        (corpus, batch_id, lid, lang, lemma),
                    ).fetchall()
                }

                verb_siblings = [r for r in sibling_results if r["pos"] == "verb"]
                if verb_siblings and corpus_stem_counts:
                    frame_chunks: list[str] = []
                    for vr in verb_siblings:
                        ventry = vr["entry"]
                        frame_chunks.append(str(ventry.get("collocations_and_notes") or ""))
                        for vsense in ventry.get("senses", []):
                            frame_chunks.append(str(vsense.get("grammatical_frame") or ""))
                    frame_text = " ".join(frame_chunks).lower()

                    in_packet_tags: list[str] = []
                    not_sampled_tags: list[str] = []
                    major_in_packet: list[str] = []
                    minor_in_packet: list[str] = []
                    major_not_sampled: list[str] = []
                    minor_not_sampled: list[str] = []

                    for stem, cnt in sorted(corpus_stem_counts.items()):
                        if cnt < 2 and len(corpus_stem_counts) > 1:
                            continue
                        if not _stem_mentioned(stem, frame_text):
                            tag = f"{stem}({cnt})"
                            if stem not in sampled_stems:
                                not_sampled_tags.append(tag)
                                if cnt >= 10:
                                    major_not_sampled.append(tag)
                                else:
                                    minor_not_sampled.append(tag)
                            else:
                                in_packet_tags.append(tag)
                                if cnt >= 10:
                                    major_in_packet.append(tag)
                                else:
                                    minor_in_packet.append(tag)

                    for vr in verb_siblings:
                        vr["missing_stems"] = list(in_packet_tags)
                        vr["missing_stems_not_sampled"] = list(not_sampled_tags)
                        if major_in_packet:
                            vr["flags"].append("missing_major_verb_stems:" + ",".join(major_in_packet))
                        if minor_in_packet:
                            vr["warnings"].append("missing_minor_verb_stems:" + ",".join(minor_in_packet))
                        if major_not_sampled:
                            vr["flags"].append("missing_major_stem_not_sampled:" + ",".join(major_not_sampled))
                        if minor_not_sampled:
                            vr["warnings"].append("missing_minor_stem_not_sampled:" + ",".join(minor_not_sampled))

                elif not verb_siblings and total_ot_tokens > 0 and (macula_verb_count / total_ot_tokens) > 0.5:
                    sibling_results[0]["warnings"].append("missing_verb_homograph")

            # Store per-sibling verification_reports rows & accumulate stats
            grp_flag_bases: set[str] = set()
            grp_warn_bases: set[str] = set()
            group_passed = True

            for r in sibling_results:
                passed = len(r["flags"]) == 0
                if not passed:
                    group_passed = False
                r["passed"] = passed
                for fl in r["flags"]:
                    base = fl.split(":", 1)[0]
                    flag_counts[base] += 1
                    grp_flag_bases.add(base)
                for wr in r["warnings"]:
                    base = wr.split(":", 1)[0]
                    warning_counts[base] += 1
                    grp_warn_bases.add(base)
                bench_counts[r["benchmark_status"]] += 1

                conn.execute(
                    """
                    INSERT OR REPLACE INTO verification_reports (
                        lemma_id, homograph_index, lexeme_id, passed, flag_count, warning_count,
                        flags_json, warnings_json, benchmark_score, benchmark_status,
                        missing_stems_json, missing_stems_not_sampled_json, checked_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        r["lemma_id"],
                        r["homograph_index"],
                        r["lexeme_id"],
                        1 if passed else 0,
                        len(r["flags"]),
                        len(r["warnings"]),
                        json.dumps(r["flags"], ensure_ascii=False),
                        json.dumps(r["warnings"], ensure_ascii=False),
                        r["benchmark_score"],
                        r["benchmark_status"],
                        json.dumps(r["missing_stems"], ensure_ascii=False),
                        json.dumps(r["missing_stems_not_sampled"], ensure_ascii=False),
                        now,
                    ),
                )
                r_public = {k: v for k, v in r.items() if k != "entry"}
                all_results.append(r_public)

            for base in grp_flag_bases:
                hard_flag_counts_dedup[base] += 1
            for base in grp_warn_bases:
                warning_counts_dedup[base] += 1
            if group_passed:
                passed_lemmas += 1

            # Sole bidirectional status controller
            if apply_flags:
                if not group_passed and prior_status == "drafted":
                    conn.execute(
                        "UPDATE lemmas SET status = 'needs_review', updated_at = ? WHERE lemma_id = ?",
                        (now, lid),
                    )
                    marked_needs_review += 1
                elif group_passed and prior_status == "needs_review":
                    conn.execute(
                        "UPDATE lemmas SET status = 'drafted', updated_at = ? WHERE lemma_id = ?",
                        (now, lid),
                    )
                    recovered_to_drafted += 1

        conn.commit()

        total_lexemes = len(all_results)
        passed_lexemes = sum(1 for r in all_results if r["passed"])
        clean_no_warn = sum(1 for r in all_results if r["passed"] and not r["warnings"])
        total_lemmas = len(grouped_rows)

        summary = {
            "report_version": "2.0",
            "generated_at": now,
            "tier": tier,
            "total_checked": total_lexemes,
            "total_lexemes": total_lexemes,
            "passed_lexemes": passed_lexemes,
            "flagged_lexemes": total_lexemes - passed_lexemes,
            "passed_hard_checks": passed_lexemes,
            "flagged_hard_count": total_lexemes - passed_lexemes,
            "clean_no_warnings": clean_no_warn,
            "total_lemmas": total_lemmas,
            "passed_lemmas": passed_lemmas,
            "flagged_lemmas": total_lemmas - passed_lemmas,
            "marked_needs_review": marked_needs_review,
            "recovered_to_drafted": recovered_to_drafted,
            "benchmark_status_counts": dict(bench_counts),
            "hard_flag_counts": dict(flag_counts),
            "warning_counts": dict(warning_counts),
            "hard_flag_counts_dedup": dict(hard_flag_counts_dedup),
            "warning_counts_dedup": dict(warning_counts_dedup),
            "flagged_entries": [r for r in all_results if not r["passed"] or r["warnings"]],
        }
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

        if strict and (total_lexemes == 0 or summary["flagged_lexemes"] > 0):
            raise RuntimeError(
                f"Strict verification failed: total_lexemes={total_lexemes}, flagged_lexemes={summary['flagged_lexemes']}"
            )
        return summary
    finally:
        conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Run two-level verification on drafted lexicon entries.")
    parser.add_argument("--db", type=Path, default=DB_PATH, help="SQLite database path")
    parser.add_argument("--report", type=Path, default=REPORT_PATH, help="Verification report output JSON path")
    parser.add_argument("--tier", type=int, default=1, help="Priority tier to verify (default: 1; use 0 for all)")
    parser.add_argument(
        "--apply-flags",
        action="store_true",
        help="Reconcile lemmas.status bidirectionally between 'drafted' and 'needs_review' (leaves 'verified' untouched).",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit non-zero if any entry has a hard flag or total_checked == 0.",
    )
    args = parser.parse_args()

    try:
        summary = run_verify(
            db_path=args.db,
            report_path=args.report,
            tier=args.tier,
            apply_flags=args.apply_flags,
            strict=args.strict,
        )
    except RuntimeError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        sys.exit(1)

    print(f"=== VERIFICATION SUMMARY (Tier {args.tier}) ===")
    print(
        f"Lexemes: {summary['total_lexemes']:,} (passed {summary['passed_lexemes']:,}, "
        f"clean {summary['clean_no_warnings']:,}) | Lemmas: {summary['total_lemmas']:,} "
        f"(passed {summary['passed_lemmas']:,})"
    )
    print(f"Benchmark alignment: {summary['benchmark_status_counts']}")
    print(f"Hard flags (dedup):  {summary['hard_flag_counts_dedup']}")
    print(f"Warnings (dedup):    {summary['warning_counts_dedup']}")
    if args.apply_flags:
        print(
            f"Status updates -> needs_review: {summary['marked_needs_review']:,} | "
            f"recovered to drafted: {summary['recovered_to_drafted']:,}"
        )
    print(f"Report saved -> {args.report}")


if __name__ == "__main__":
    main()
