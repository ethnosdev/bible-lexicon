#!/usr/bin/env python3
"""Ingest primary texts into lexicon.db with Zone A / Zone B table isolation."""

import argparse
import csv
import re
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

try:
    from lexicon_common import (
        BASE_DIR,
        SCHEMA_VERSION,
        connect_db,
        normalize_lemma_nfc,
    )
except ImportError:
    from scripts.lexicon_common import (
        BASE_DIR,
        SCHEMA_VERSION,
        connect_db,
        normalize_lemma_nfc,
    )

DB_PATH = BASE_DIR / "lexicon.db"
NESTLE_DIR = BASE_DIR / "raw_data" / "Nestle1904" / "morph"
WLC_DIR = BASE_DIR / "raw_data" / "macula-hebrew" / "WLC" / "tsv"
DODSON_CSV = BASE_DIR / "raw_data" / "Dodson-Greek-Lexicon" / "dodson.csv"

PILOT_BOOKS = {"JON", "Jonah", "PHP", "Phil", "Philippians"}
LEADING_GREEK_PUNCT = set("—([")
TRAILING_GREEK_PUNCT = set(".,;:··;!?)]—([")

NT_BOOK_MAP = {
    "40": "MAT", "41": "MRK", "42": "LUK", "43": "JHN", "44": "ACT",
    "45": "ROM", "46": "1CO", "47": "2CO", "48": "GAL", "49": "EPH",
    "50": "PHP", "51": "COL", "52": "1TH", "53": "2TH", "54": "1TI",
    "55": "2TI", "56": "TIT", "57": "PHM", "58": "HEB", "59": "JAS",
    "60": "1PE", "61": "2PE", "62": "1JN", "63": "2JN", "64": "3JN",
    "65": "JUD", "66": "REV",
    "Matt": "MAT", "Mark": "MRK", "Luke": "LUK", "John": "JHN", "Acts": "ACT",
    "Rom": "ROM", "1Cor": "1CO", "2Cor": "2CO", "Gal": "GAL", "Eph": "EPH",
    "Phil": "PHP", "Col": "COL", "1Thess": "1TH", "2Thess": "2TH", "1Tim": "1TI",
    "2Tim": "2TI", "Titus": "TIT", "Phlm": "PHM", "Heb": "HEB", "Jas": "JAS",
    "1Pet": "1PE", "2Pet": "2PE", "1John": "1JN", "2John": "2JN", "3John": "3JN",
    "Jude": "JUD", "Rev": "REV",
}

_ET_TAG_RE = re.compile(r"\(et\)", re.IGNORECASE)
_SPACE_COLLAPSE_RE = re.compile(r"\s+")


def init_db(conn: sqlite3.Connection) -> None:
    """Create Zone A (Core Pipeline) and Zone B (Internal-Only) tables."""
    conn.executescript("""
    CREATE TABLE tokens (
        token_seq       INTEGER PRIMARY KEY AUTOINCREMENT,
        corpus          TEXT NOT NULL,
        lang            TEXT NOT NULL,
        book            TEXT NOT NULL,
        chapter         INTEGER NOT NULL,
        verse           INTEGER NOT NULL,
        ref             TEXT NOT NULL,
        before_text     TEXT NOT NULL DEFAULT '',
        surface         TEXT NOT NULL,
        after_text      TEXT NOT NULL DEFAULT '',
        lemma           TEXT NOT NULL,
        greek_morph_cc0 TEXT
    );
    CREATE INDEX idx_tokens_lang_lemma ON tokens(lang, lemma);
    CREATE INDEX idx_tokens_corpus_ref ON tokens(corpus, ref);

    CREATE TABLE lemmas (
        lemma_id                 INTEGER PRIMARY KEY AUTOINCREMENT,
        lang                     TEXT NOT NULL,
        lemma                    TEXT NOT NULL,
        orthographic_occurrences INTEGER NOT NULL,
        priority_tier            INTEGER NOT NULL,
        status                   TEXT NOT NULL DEFAULT 'pending',
        batch_id                 TEXT,
        updated_at               TEXT,
        UNIQUE(lang, lemma)
    );

    CREATE TABLE lexicon_entries (
        lemma_id        INTEGER NOT NULL REFERENCES lemmas(lemma_id),
        homograph_index INTEGER NOT NULL DEFAULT 1,
        lexeme_id       TEXT NOT NULL UNIQUE,
        pos             TEXT NOT NULL,
        is_proper_noun  INTEGER NOT NULL DEFAULT 0,
        entry_json      TEXT NOT NULL,
        batch_id        TEXT NOT NULL,
        model_name      TEXT,
        prompt_version  TEXT,
        created_at      TEXT NOT NULL,
        PRIMARY KEY (lemma_id, homograph_index)
    );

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
    """)


def pick_col(row: dict, candidates: list[str]) -> str:
    """Return the first non-empty stripped candidate column value."""
    lower_map = {k.lower().strip(): v for k, v in row.items() if k}
    for c in candidates:
        val = lower_map.get(c.lower())
        if val is not None:
            stripped = val.strip()
            if stripped:
                return stripped
    return ""


def pick_raw_col(row: dict, candidates: list[str]) -> str:
    """Return the first present candidate column value without stripping whitespace."""
    lower_map = {k.lower().strip(): v for k, v in row.items() if k}
    for c in candidates:
        val = lower_map.get(c.lower())
        if val is not None:
            return val
    return ""


def parse_ref(raw_ref: str, book_fallback: str = "", ch_fallback: str = "", vs_fallback: str = "") -> tuple[str, int, int, str]:
    if raw_ref:
        clean = raw_ref.split("!")[0].split("#")[0].strip()
        m = re.match(r"^([1-3]?[A-Za-z]+)[.\s]+(\d+)[:.](\d+)", clean)
        if m:
            bk = NT_BOOK_MAP.get(m.group(1), m.group(1).upper())
            ch, vs = int(m.group(2)), int(m.group(3))
            return bk, ch, vs, f"{bk} {ch}:{vs}"
        if clean.isdigit() and len(clean) >= 6:
            bk_num = clean[:2]
            bk = NT_BOOK_MAP.get(bk_num, bk_num)
            rest = clean[2:]
            mid = len(rest) // 2
            ch, vs = int(rest[:mid]), int(rest[mid:])
            return bk, ch, vs, f"{bk} {ch}:{vs}"
    bk = NT_BOOK_MAP.get(book_fallback, book_fallback.upper() or "UNK")
    ch = int(ch_fallback) if str(ch_fallback).isdigit() else 0
    vs = int(vs_fallback) if str(vs_fallback).isdigit() else 0
    return bk, ch, vs, f"{bk} {ch}:{vs}"


def split_greek_punctuation(raw_surface: str) -> tuple[str, str, str]:
    """Separate non-Greek punctuation from Greek surface forms while keeping elision apostrophes."""
    text = (raw_surface or "").strip()
    start = 0
    while start < len(text) and text[start] in LEADING_GREEK_PUNCT:
        start += 1
    end = len(text)
    while end > start and text[end - 1] in TRAILING_GREEK_PUNCT:
        end -= 1
    return text[:start], text[start:end], text[end:] + " "


def clean_macula_gloss(raw_gloss: str) -> str:
    """Remove dot-concatenated interlinear connectors and bracket/Marker noise."""
    if not raw_gloss:
        return ""
    cleaned = _ET_TAG_RE.sub(" ", raw_gloss)
    cleaned = cleaned.replace(".", " ").replace("[", " ").replace("]", " ")
    return _SPACE_COLLAPSE_RE.sub(" ", cleaned).strip()


def extract_greek_strongs(raw_strongs: str) -> list[str]:
    """Extract zero-padded 4-digit Greek Strong's base numbers (<= 5624) ignoring &TVM parsing codes."""
    keys: list[str] = []
    if not raw_strongs:
        return keys
    for part in re.split(r"[\s,;]+", raw_strongs.strip()):
        if not part:
            continue
        base = part.split("&", 1)[0]
        for digits in re.findall(r"\d+", base):
            num = int(digits)
            if 1 <= num <= 5624:
                keys.append(f"{num:04d}")
    return keys


def ingest_nestle1904(conn: sqlite3.Connection, nestle_dir: Path) -> int:
    csv_files = sorted(nestle_dir.glob("*.csv")) if nestle_dir.exists() else []
    if not csv_files:
        raise FileNotFoundError(f"No Nestle 1904 CSV files found in {nestle_dir}")

    count = 0
    for fpath in csv_files:
        with fpath.open("r", encoding="utf-8-sig") as f:
            sample = f.readline()
            f.seek(0)
            delim = "\t" if "\t" in sample else ","
            reader = csv.DictReader(f, delimiter=delim)
            print(f"[INFO] Reading Greek: {fpath.name} | Columns: {reader.fieldnames}")
            rows = []
            for row in reader:
                raw_surface = pick_col(row, ["text", "word", "surface", "form", "unicode"])
                lemma = normalize_lemma_nfc(pick_col(row, ["lemma", "lex", "dict_form"]))
                if not raw_surface or not lemma:
                    continue
                before_text, surface, after_text = split_greek_punctuation(raw_surface)
                if not surface:
                    continue
                raw_ref = pick_col(row, ["BCV", "ref", "bcv", "verse_id"])
                bk, ch, vs, ref = parse_ref(
                    raw_ref,
                    pick_col(row, ["book"]),
                    pick_col(row, ["chapter"]),
                    pick_col(row, ["verse"]),
                )
                morph = pick_col(
                    row,
                    ["form_morph", "morph", "parsing", "func_morph", "func_tag", "pos", "part_of_speech"],
                )
                rows.append((
                    "nestle1904", "greek", bk, ch, vs, ref,
                    before_text, surface, after_text, lemma, morph or None,
                ))
            conn.executemany(
                """
                INSERT INTO tokens (
                    corpus, lang, book, chapter, verse, ref,
                    before_text, surface, after_text, lemma, greek_morph_cc0
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                rows,
            )
            count += len(rows)
    return count


def ingest_wlc(conn: sqlite3.Connection, wlc_dir: Path) -> int:
    tsv_files = sorted(wlc_dir.rglob("*.tsv")) if wlc_dir.exists() else []
    if not tsv_files:
        raise FileNotFoundError(f"No WLC TSV files found in {wlc_dir}")

    count = 0
    syncopated_skipped = 0
    macula_rows = []
    hidden_rows = []

    for fpath in tsv_files:
        with fpath.open("r", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f, delimiter="\t")
            print(f"[INFO] Reading Hebrew/Aramaic: {fpath.name} | Columns: {reader.fieldnames}")
            for row in reader:
                raw_text = pick_raw_col(row, ["text", "unicode", "surface", "word"])
                surface = raw_text.strip()
                lemma = normalize_lemma_nfc(pick_col(row, ["lemma", "lex"]))
                if not surface:
                    if lemma:
                        syncopated_skipped += 1
                    continue
                if not lemma:
                    continue

                raw_ref = pick_col(row, ["ref", "xml:id", "bcv"])
                bk, ch, vs, ref = parse_ref(raw_ref)
                after_text = pick_raw_col(row, ["after"])
                raw_lang = pick_col(row, ["lang", "language"]).lower()
                lang = "aramaic" if raw_lang.startswith("a") else "hebrew"

                cursor = conn.execute(
                    """
                    INSERT INTO tokens (
                        corpus, lang, book, chapter, verse, ref,
                        before_text, surface, after_text, lemma, greek_morph_cc0
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)
                    """,
                    ("wlc", lang, bk, ch, vs, ref, "", surface, after_text, lemma),
                )
                token_seq = cursor.lastrowid
                count += 1

                macula_class = pick_col(row, ["class"])
                macula_pos = pick_col(row, ["pos"])
                stem = pick_col(row, ["stem"])
                proper_type = pick_col(row, ["type", "proper_type"])
                strongnumberx = pick_col(row, ["strongnumberx"])
                macula_rows.append((
                    token_seq, macula_class, macula_pos, stem, proper_type, strongnumberx,
                ))

                gloss = clean_macula_gloss(pick_col(row, ["gloss", "english"]))
                if not gloss:
                    gloss = clean_macula_gloss(pick_col(row, ["english"]))
                domain = pick_col(row, ["sdbh", "domain"])
                if gloss or domain:
                    hidden_rows.append((lang, lemma, gloss, domain))

    if macula_rows:
        conn.executemany(
            """
            INSERT INTO token_macula_internal (
                token_seq, macula_class, macula_pos, stem, proper_type, strongnumberx
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            macula_rows,
        )
    if hidden_rows:
        conn.executemany(
            "INSERT OR IGNORE INTO benchmark_hidden (lang, lemma, hidden_gloss, hidden_domain) VALUES (?, ?, ?, ?)",
            hidden_rows,
        )
    print(f"[INFO] Skipped {syncopated_skipped:,} empty-surface syncopated definite-article tokens in WLC.")
    return count


def load_dodson_map(dodson_csv: Path) -> dict[str, tuple[str, str]]:
    """Load Strong's -> (brief_gloss, longer_def) from Dodson Greek Lexicon."""
    if not dodson_csv.exists():
        raise FileNotFoundError(f"Dodson lexicon not found at {dodson_csv}")
    mapping: dict[str, tuple[str, str]] = {}
    with dodson_csv.open("r", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f, delimiter="\t")
        for row in reader:
            raw_s = pick_col(row, ["Strong's", "strongs"])
            brief = pick_col(row, ["English Definition (brief)", "brief"])
            longer = pick_col(row, ["English Definition (longer)", "longer"])
            for key in extract_greek_strongs(raw_s):
                if key not in mapping:
                    mapping[key] = (brief, longer)
    return mapping


def ingest_dodson_benchmark(
    conn: sqlite3.Connection,
    nestle_dir: Path,
    dodson_csv: Path,
) -> int:
    """Populate benchmark_hidden for Greek lemmas using Nestle 1904 Strong's -> Dodson."""
    dodson = load_dodson_map(dodson_csv)
    csv_files = sorted(nestle_dir.glob("*.csv")) if nestle_dir.exists() else []
    if not csv_files:
        raise FileNotFoundError(f"No Nestle 1904 CSV files found in {nestle_dir}")

    lemma_glosses: dict[str, list[tuple[str, str]]] = {}
    seen: set[tuple[str, str]] = set()
    for fpath in csv_files:
        with fpath.open("r", encoding="utf-8-sig") as f:
            sample = f.readline()
            f.seek(0)
            delim = "\t" if "\t" in sample else ","
            for row in csv.DictReader(f, delimiter=delim):
                lemma = normalize_lemma_nfc(pick_col(row, ["lemma", "lex", "dict_form"]))
                strongs = pick_col(row, ["strongs", "strong"])
                if not lemma or not strongs:
                    continue
                for key in extract_greek_strongs(strongs):
                    if key in dodson and (lemma, key) not in seen:
                        seen.add((lemma, key))
                        lemma_glosses.setdefault(lemma, []).append(dodson[key])

    rows = []
    for lemma, entries in lemma_glosses.items():
        brief = "; ".join(dict.fromkeys(b for b, _ in entries if b))
        longer = " | ".join(dict.fromkeys(lg for _, lg in entries if lg))
        if brief or longer:
            rows.append(("greek", lemma, brief, longer))
    if rows:
        conn.executemany(
            "INSERT OR IGNORE INTO benchmark_hidden (lang, lemma, hidden_gloss, hidden_domain) VALUES (?, ?, ?, ?)",
            rows,
        )
    return len(rows)


def build_lemma_queue(conn: sqlite3.Connection) -> int:
    now = datetime.now(timezone.utc).isoformat()
    cur = conn.execute("""
        SELECT
            lang,
            lemma,
            COUNT(*) AS cnt,
            GROUP_CONCAT(DISTINCT book) AS books
        FROM tokens
        GROUP BY lang, lemma
        ORDER BY cnt DESC, lang ASC, lemma ASC
    """)
    inserted = 0
    for lang, lemma, cnt, books_str in cur.fetchall():
        books = set((books_str or "").split(","))
        if books & PILOT_BOOKS:
            tier = 1
        elif cnt >= 10:
            tier = 2
        elif cnt >= 3:
            tier = 3
        else:
            tier = 4
        conn.execute(
            """
            INSERT INTO lemmas (lang, lemma, orthographic_occurrences, priority_tier, status, updated_at)
            VALUES (?, ?, ?, ?, 'pending', ?)
            """,
            (lang, lemma, cnt, tier, now),
        )
        inserted += 1
    return inserted


def run_ingest(
    db_path: Path = DB_PATH,
    nestle_dir: Path = NESTLE_DIR,
    wlc_dir: Path = WLC_DIR,
    dodson_csv: Path = DODSON_CSV,
) -> tuple[int, int, int, int]:
    """Create a fresh lexicon.db from primary sources and stamp user_version."""
    if db_path.exists():
        raise FileExistsError(
            f"{db_path} already exists. Archive and remove lexicon.db* before running 01_ingest.py."
        )
    if not nestle_dir.exists() or not any(nestle_dir.glob("*.csv")):
        raise FileNotFoundError(f"Missing Nestle 1904 CSV source directory: {nestle_dir}")
    if not wlc_dir.exists() or not any(wlc_dir.rglob("*.tsv")):
        raise FileNotFoundError(f"Missing WLC TSV source directory: {wlc_dir}")
    if not dodson_csv.exists():
        raise FileNotFoundError(f"Missing Dodson CSV file: {dodson_csv}")

    conn = connect_db(db_path, expected_version=None)
    try:
        init_db(conn)
        g_cnt = ingest_nestle1904(conn, nestle_dir)
        h_cnt = ingest_wlc(conn, wlc_dir)
        d_cnt = ingest_dodson_benchmark(conn, nestle_dir, dodson_csv)
        l_cnt = build_lemma_queue(conn)
        conn.commit()
        conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        conn.commit()
        return g_cnt, h_cnt, d_cnt, l_cnt
    except Exception:
        conn.close()
        if db_path.exists():
            db_path.unlink()
        raise
    finally:
        try:
            conn.close()
        except Exception:
            pass


def main() -> None:
    parser = argparse.ArgumentParser(description="Build fresh lexicon.db (schema v2) from primary texts.")
    parser.add_argument("--db", type=Path, default=DB_PATH, help="Target SQLite database path")
    parser.add_argument("--nestle-dir", type=Path, default=NESTLE_DIR, help="Directory with Nestle 1904 CSVs")
    parser.add_argument("--wlc-dir", type=Path, default=WLC_DIR, help="Directory with WLC/MACULA TSVs")
    parser.add_argument("--dodson-csv", type=Path, default=DODSON_CSV, help="Dodson Greek lexicon file path")
    args = parser.parse_args()

    try:
        g_cnt, h_cnt, d_cnt, l_cnt = run_ingest(
            db_path=args.db,
            nestle_dir=args.nestle_dir,
            wlc_dir=args.wlc_dir,
            dodson_csv=args.dodson_csv,
        )
    except (FileExistsError, FileNotFoundError, RuntimeError) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        sys.exit(1)

    print(f"\n[DONE] Ingested {g_cnt:,} Greek tokens + {h_cnt:,} Hebrew/Aramaic tokens.")
    print(f"[DONE] Created deterministic work queue with {l_cnt:,} unique lemmas (+ {d_cnt:,} Greek Dodson benchmark rows).")
    print(f"[DONE] Stamped {args.db} with PRAGMA user_version = {SCHEMA_VERSION}.")


if __name__ == "__main__":
    main()
