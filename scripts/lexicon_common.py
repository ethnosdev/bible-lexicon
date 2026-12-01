#!/usr/bin/env python3
"""Shared constants, database connection pragmas, rendering, and audit helpers."""

import re
import sqlite3
import unicodedata
from pathlib import Path
from typing import Iterable, Optional

BASE_DIR = Path(__file__).resolve().parent.parent
SCHEMA_VERSION = 2
PROMPT_VERSION = "2.0"

POS_ENUM = (
    "noun",
    "verb",
    "adj",
    "adv",
    "pron",
    "prep",
    "conj",
    "ptcl",
    "art",
    "num",
    "interj",
    "foreign",
)

SEMANTIC_DOMAINS = (
    "Being & Existence",
    "Motion & Travel",
    "Speech & Communication",
    "Cognition & Perception",
    "Emotion & Attitude",
    "Kinship & Social",
    "Authority & Governance",
    "Law & Justice",
    "Conflict & Violence",
    "Ritual & Worship",
    "Supernatural & Divine",
    "Life & Body",
    "Nature & Environment",
    "Material & Artifacts",
    "Space & Location",
    "Time & Sequence",
    "Quantity & Degree",
    "Value & Ethics",
    "Possession & Exchange",
    "Grammatical & Function",
)

ROMAN_NUMERALS = {
    1: "I",
    2: "II",
    3: "III",
    4: "IV",
    5: "V",
    6: "VI",
    7: "VII",
    8: "VIII",
    9: "IX",
    10: "X",
}

FORBIDDEN_LEXICON_RE = re.compile(
    r"\b(BDAG|HALOT|DCH|Louw[- ]Nida|Strong'?s|BDB|Thayer'?s?|MACULA|OSHB|SDBH|Dodson)\b",
    re.IGNORECASE,
)
STRONGS_CODE_RE = re.compile(r"\b[GH]\d{3,5}[a-z]?\b")
ROOT_FALLACY_RE = re.compile(
    r"(?<!figura )\b(triliteral|three-letter root|3-letter root|biliteral|etymology|etymological)\b",
    re.IGNORECASE,
)

_PASEQ_RE = re.compile(r" *׀ *")
_MIDVERSE_PARAGRAPH_RE = re.compile(r"([ספ])(?! )")


def connect_db(
    db_path: Path,
    expected_version: Optional[int] = SCHEMA_VERSION,
) -> sqlite3.Connection:
    """Open SQLite with WAL/FK pragmas and enforce schema user_version when expected."""
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 5000")
    if expected_version is not None:
        actual = conn.execute("PRAGMA user_version").fetchone()[0]
        if actual != expected_version:
            conn.close()
            raise RuntimeError(
                f"Database schema mismatch in {db_path}: expected user_version={expected_version}, got {actual}. "
                "Rebuild lexicon.db via scripts/01_ingest.py."
            )
    return conn


def to_roman(number: int) -> str:
    """Return Roman numeral for positive integers, using ROMAN_NUMERALS for 1..10."""
    if number in ROMAN_NUMERALS:
        return ROMAN_NUMERALS[number]
    if number <= 0:
        return str(number)
    numerals = (
        (1000, "M"), (900, "CM"), (500, "D"), (400, "CD"),
        (100, "C"), (90, "XC"), (50, "L"), (40, "XL"),
        (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I"),
    )
    out = []
    rem = number
    for val, sym in numerals:
        while rem >= val:
            out.append(sym)
            rem -= val
    return "".join(out)


def make_lexeme_id(lemma_id: int, homograph_index: int) -> str:
    """Format deterministic lexeme identifier '{lemma_id}.{homograph_index}'."""
    return f"{lemma_id}.{homograph_index}"


def format_display_lemma(lemma: str, homograph_index: int, homograph_count: int) -> str:
    """Return plain lemma when unsplit, or '{lemma} {ROMAN}' when split."""
    if homograph_count <= 1:
        return lemma
    return f"{lemma} {to_roman(homograph_index)}"


def normalize_lemma_nfc(text: str) -> str:
    """Strip whitespace and apply Unicode NFC normalization (folds oxia to tonos)."""
    return unicodedata.normalize("NFC", (text or "").strip())


def nestle_pos_from_morph(tag: str) -> str:
    """Map CC0 Nestle 1904 Robinson morphology tags to POS_ENUM categories."""
    t = (tag or "").strip().upper()
    if not t:
        return ""
    if t.startswith("A-NUI"):
        return "num"
    if t.startswith("N-"):
        return "noun"
    if t.startswith("V-"):
        return "verb"
    if t.startswith("A-"):
        return "adj"
    if t.startswith("T-"):
        return "art"
    if t[:2] in {"P-", "R-", "C-", "D-", "K-", "I-", "X-", "Q-", "F-", "S-"}:
        return "pron"

    base = t.split("-", 1)[0]
    mapping = {
        "ADV": "adv",
        "CONJ": "conj",
        "COND": "conj",
        "PREP": "prep",
        "PRT": "ptcl",
        "INJ": "interj",
        "ARAM": "foreign",
        "HEB": "foreign",
        "PUNCT": "punct",
    }
    return mapping.get(base, t.lower())


def _normalize_after_text(after_text: str) -> str:
    """Normalize WLC paseq and paragraph markers idempotently so adjacent words stay separated."""
    if not after_text:
        return ""
    out = _PASEQ_RE.sub(" ׀ ", after_text)
    if out.strip() in {"ס", "פ"}:
        return f" {out.strip()} "
    out = _MIDVERSE_PARAGRAPH_RE.sub(r"\1 ", out)
    return out


def render_verse(
    token_rows: Iterable[tuple[str, str, str, str, str]],
    target_lemma: str,
    target_lang: str,
) -> str:
    """Reconstruct verse text from (before_text, surface, after_text, lemma, lang) rows."""
    target_nfc = normalize_lemma_nfc(target_lemma)
    parts: list[str] = []
    for before_text, surface, after_text, lemma, lang in token_rows:
        norm_after = _normalize_after_text(after_text)
        if lang == target_lang and normalize_lemma_nfc(lemma) == target_nfc:
            parts.append(f"{before_text}【{surface}】{norm_after}")
        else:
            parts.append(f"{before_text}{surface}{norm_after}")
    return "".join(parts).strip()
