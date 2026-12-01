#!/usr/bin/env python3
"""Zero-dependency unittest suite verifying Phase 2A pipeline invariants."""

import importlib.util
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = ROOT_DIR / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import lexicon_common as lc


def _load_script(filename: str, module_name: str):
    spec = importlib.util.spec_from_file_location(module_name, SCRIPTS_DIR / filename)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


ingest_mod = _load_script("01_ingest.py", "ingest_mod")
export_mod = _load_script("02_export.py", "export_mod")
import_mod = _load_script("03_import.py", "import_mod")
status_mod = _load_script("04_status.py", "status_mod")
publish_mod = _load_script("05_publish.py", "publish_mod")
verify_mod = _load_script("06_verify.py", "verify_mod")
site_mod = _load_script("07_build_site.py", "site_mod")


def _write_synthetic_sources(base: Path) -> tuple[Path, Path, Path]:
    nestle_dir = base / "nestle"
    wlc_dir = base / "wlc"
    nestle_dir.mkdir(parents=True, exist_ok=True)
    wlc_dir.mkdir(parents=True, exist_ok=True)
    dodson_csv = base / "dodson.csv"

    # Nestle 1904 synthetic fixture: MAT 3:6 elision, PHP 1:1 oxia/func_morph fallback, trailing punct
    nestle_rows = [
        "BCV\ttext\tfunc_morph\tform_morph\tstrongs\tlemma\tnormalized",
        "Matt 3:6\tὑπ’\tPREP\tPREP\t5259\tὑπό\tὑπ’",
        "Matt 3:6\tαὐτῶν.\tP-GPM\tP-GPM\t846\tαὐτός\tαὐτῶν",
        "Phil 1:1\tΒίβλος\tN-NSF\t\t976\tβίβλος\tΒίβλος",
        "Phil 1:1\tΠαῦλος\tN-NSM\tN-NSM\t3972&5656\tΠαῦλος\tΠαῦλος",
        "Phil 1:2\tμή\tPRT-N\tPRT-N\t3361\tμή\tμή",
        "Phil 1:2\tἈμήν,\tINJ\tINJ\t281\tἀμήν\tἈμήν",
    ]
    (nestle_dir / "Nestle1904.csv").write_text("\n".join(nestle_rows) + "\n", encoding="utf-8")

    dodson_rows = [
        "Strong's\tEnglish Definition (brief)\tEnglish Definition (longer)",
        "976\tbook, scroll\ta roll, scroll, book",
        "3972\tPaul\tPaul the apostle",
        "5259\tby, under\tunder, by",
        "5656\taorist marker\tshould never match",
    ]
    dodson_csv.write_text("\n".join(dodson_rows) + "\n", encoding="utf-8")

    # WLC synthetic fixture: GEN 1:1, GEN 1:2 maqqef, GEN 1:5 paseq, GEN 31:47 mixed Aramaic,
    # DEU 2:8 mid-verse setumah, syncopated empty text, empty gloss -> english fallback,
    # JON pronoun הוּא with multiple strongnumberx codes, homographs אֵת / עָנָה / יוֹנָה
    cols = [
        "xml:id", "ref", "class", "text", "transliteration", "after",
        "strongnumberx", "gloss", "english", "stem", "lang", "lemma", "pos", "type", "sdbh",
    ]

    def wrow(**kw):
        return "\t".join(kw.get(c, "") for c in cols)

    wlc_rows = ["\t".join(cols)]
    # GEN 1:1
    wlc_rows.append(wrow(ref="GEN 1:1!1", **{"class": "prep", "text": "בְּ", "after": "", "strongnumberx": "0871a", "gloss": "in", "english": "in", "lang": "H", "lemma": "בְּ", "pos": "prep"}))
    wlc_rows.append(wrow(ref="GEN 1:1!1", **{"class": "noun", "text": "רֵאשִׁית", "after": " ", "strongnumberx": "7225", "gloss": "[was].beginning", "english": "beginning", "lang": "H", "lemma": "רֵאשִׁית", "pos": "noun"}))
    wlc_rows.append(wrow(ref="GEN 1:1!2", **{"class": "verb", "text": "בָּרָא", "after": " ", "strongnumberx": "1254", "gloss": "he.created", "english": "created", "stem": "qal", "lang": "H", "lemma": "בָּרָא", "pos": "verb"}))
    wlc_rows.append(wrow(ref="GEN 1:1!3", **{"class": "om", "text": "אֵת", "after": " ", "strongnumberx": "0853", "gloss": "", "english": "[obj]", "lang": "H", "lemma": "אֵת", "pos": "om"}))
    # GEN 1:2 maqqef + syncopated definite article
    wlc_rows.append(wrow(ref="GEN 1:2!1", **{"class": "prep", "text": "עַל", "after": "־", "strongnumberx": "5921a", "gloss": "upon", "english": "upon", "lang": "H", "lemma": "עַל", "pos": "prep"}))
    wlc_rows.append(wrow(ref="GEN 1:2!2", **{"class": "art", "text": "", "after": "", "strongnumberx": "1886c", "gloss": "the", "english": "the", "lang": "H", "lemma": "הַ", "pos": "art"}))
    wlc_rows.append(wrow(ref="GEN 1:2!2", **{"class": "noun", "text": "פְּנֵי", "after": " ", "strongnumberx": "6440", "gloss": "surface", "english": "face", "lang": "H", "lemma": "פָּנִים", "pos": "noun"}))
    # GEN 1:5 paseq
    wlc_rows.append(wrow(ref="GEN 1:5!1", **{"class": "noun", "text": "אֱלֹהִים", "after": "׀", "strongnumberx": "0430", "gloss": "God", "english": "God", "lang": "H", "lemma": "אֱלֹהִים", "pos": "noun"}))
    wlc_rows.append(wrow(ref="GEN 1:5!2", **{"class": "noun", "text": "אוֹר", "after": " ", "strongnumberx": "0216", "gloss": "light", "english": "light", "lang": "H", "lemma": "אוֹר", "pos": "noun"}))
    # DEU 2:8 mid-verse paragraph marker
    wlc_rows.append(wrow(ref="DEU 2:8!1", **{"class": "noun", "text": "גָּבֶר", "after": "ס", "strongnumberx": "6100", "gloss": "Geber", "english": "Geber", "lang": "H", "lemma": "גָּבֶר", "pos": "noun"}))
    wlc_rows.append(wrow(ref="DEU 2:8!2", **{"class": "verb", "text": "וַנֵּפֶן", "after": " ", "strongnumberx": "6437", "gloss": "turned", "english": "turned", "stem": "qal", "lang": "H", "lemma": "פָּנָה", "pos": "verb"}))
    # GEN 31:47 mixed Hebrew/Aramaic
    wlc_rows.append(wrow(ref="GEN 31:47!1", **{"class": "noun", "text": "לָבָן", "after": " ", "strongnumberx": "3837a", "gloss": "Laban", "english": "Laban", "lang": "H", "lemma": "לָבָן", "pos": "noun", "type": "proper"}))
    wlc_rows.append(wrow(ref="GEN 31:47!2", **{"class": "noun", "text": "יְגַר", "after": " ", "strongnumberx": "3026", "gloss": "heap", "english": "heap", "lang": "A", "lemma": "יְגַר", "pos": "noun"}))
    wlc_rows.append(wrow(ref="GEN 31:47!3", **{"class": "verb", "text": "אֲמַר", "after": " ", "strongnumberx": "0560", "gloss": "said", "english": "said", "stem": "peal", "lang": "A", "lemma": "אֲמַר", "pos": "verb"}))
    wlc_rows.append(wrow(ref="JON 1:1!1", **{"class": "noun", "text": "יוֹנָה", "after": " ", "strongnumberx": "3124", "gloss": "Jonah", "english": "Jonah", "lang": "H", "lemma": "יוֹנָה", "pos": "noun", "type": "proper"}))
    wlc_rows.append(wrow(ref="JON 1:1!2", **{"class": "prep", "text": "אֵת", "after": " ", "strongnumberx": "0854", "gloss": "(et)", "english": "with", "lang": "H", "lemma": "אֵת", "pos": "prep"}))
    wlc_rows.append(wrow(ref="JON 1:1!3", **{"class": "noun", "text": "יוֹנָה", "after": " ", "strongnumberx": "3123", "gloss": "dove", "english": "dove", "lang": "H", "lemma": "יוֹנָה", "pos": "noun", "type": "common"}))
    # Pronoun הוּא in JON across 5 different strongnumberx codes
    for idx in range(1, 6):
        wlc_rows.append(wrow(ref=f"JON 1:{idx}!9", **{"class": "pron", "text": "הוּא", "after": " ", "strongnumberx": f"193{idx}a", "gloss": "he", "english": "he", "lang": "H", "lemma": "הוּא", "pos": "pron"}))
    # Verb עָנָה with Qal and Piel (x2) stems
    wlc_rows.append(wrow(ref="JON 2:3!1", **{"class": "verb", "text": "עָנָה", "after": " ", "strongnumberx": "6030b", "gloss": "answered", "english": "answered", "stem": "qal", "lang": "H", "lemma": "עָנָה", "pos": "verb"}))
    wlc_rows.append(wrow(ref="JON 2:4!1", **{"class": "verb", "text": "עִנָּה", "after": " ", "strongnumberx": "6031b", "gloss": "afflicted", "english": "afflicted", "stem": "piel", "lang": "H", "lemma": "עָנָה", "pos": "verb"}))
    wlc_rows.append(wrow(ref="JON 2:5!1", **{"class": "verb", "text": "עִנָּה", "after": " ", "strongnumberx": "6031b", "gloss": "afflicted", "english": "afflicted", "stem": "piel", "lang": "H", "lemma": "עָנָה", "pos": "verb"}))
    (wlc_dir / "macula-hebrew.tsv").write_text("\n".join(wlc_rows) + "\n", encoding="utf-8")
    return nestle_dir, wlc_dir, dodson_csv


class TestPhase2APipeline(unittest.TestCase):
    def test_lexicon_common_helpers(self):
        self.assertEqual(lc.nestle_pos_from_morph("A-NUI"), "num")
        self.assertEqual(lc.nestle_pos_from_morph("PRT-N"), "ptcl")
        self.assertEqual(lc.nestle_pos_from_morph("ADV-I"), "adv")
        self.assertEqual(lc.nestle_pos_from_morph("COND-K"), "conj")
        self.assertEqual(lc.nestle_pos_from_morph("INJ"), "interj")
        self.assertEqual(lc.format_display_lemma("אֵת", 1, 1), "אֵת")
        self.assertEqual(lc.format_display_lemma("אֵת", 2, 2), "אֵת II")
        self.assertEqual(lc.format_display_lemma("X", 11, 12), "X XI")
        self.assertEqual(lc.normalize_lemma_nfc("βίβλος"), "βίβλος")

    def test_connect_db_rejects_v1(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "v1.db"
            conn = sqlite3.connect(db)
            conn.execute("PRAGMA user_version = 1")
            conn.close()
            with self.assertRaises(RuntimeError):
                lc.connect_db(db, expected_version=2)

    def test_ingest_export_import_verify_publish_end_to_end(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            nestle_dir, wlc_dir, dodson_csv = _write_synthetic_sources(base)
            db = base / "lexicon.db"
            batch_md = base / "batches" / "current_batch.md"
            inbox_json = base / "inbox" / "response.json"
            archive_dir = base / "inbox" / "archive"
            report_json = base / "exports" / "verification_report.json"
            exports_dir = base / "exports"

            g_cnt, h_cnt, d_cnt, _ = ingest_mod.run_ingest(db, nestle_dir, wlc_dir, dodson_csv)
            self.assertEqual(g_cnt, 6)
            self.assertGreater(h_cnt, 10)
            self.assertGreaterEqual(d_cnt, 3)

            # Existing DB guard
            with self.assertRaises(FileExistsError):
                ingest_mod.run_ingest(db, nestle_dir, wlc_dir, dodson_csv)

            conn = lc.connect_db(db)
            # Schema check: lemmas has no pos column
            lemma_cols = {r[1] for r in conn.execute("PRAGMA table_info(lemmas)").fetchall()}
            self.assertNotIn("pos", lemma_cols)
            self.assertIn("orthographic_occurrences", lemma_cols)

            # Nestle elision kept, trailing punct stripped, form/func morph fallback worked
            mat36 = conn.execute(
                "SELECT surface, after_text, lemma FROM tokens WHERE ref = 'MAT 3:6' ORDER BY token_seq"
            ).fetchall()
            self.assertEqual(mat36[0], ("ὑπ’", " ", "ὑπό"))
            self.assertEqual(mat36[1], ("αὐτῶν", ". ", "αὐτός"))
            php11 = conn.execute(
                "SELECT lemma, greek_morph_cc0 FROM tokens WHERE ref = 'PHP 1:1' ORDER BY token_seq"
            ).fetchall()
            self.assertEqual(php11[0], ("βίβλος", "N-NSF"))  # oxia folded, func_morph fallback used

            # WLC maqqef, paseq, setumah, mixed Hebrew/Aramaic rendering
            gen12 = conn.execute(
                "SELECT before_text, surface, after_text, lemma, lang FROM tokens WHERE corpus='wlc' AND ref='GEN 1:2' ORDER BY token_seq"
            ).fetchall()
            self.assertEqual(lc.render_verse(gen12, "עַל", "hebrew"), "【עַל】־פְּנֵי")

            gen15 = conn.execute(
                "SELECT before_text, surface, after_text, lemma, lang FROM tokens WHERE corpus='wlc' AND ref='GEN 1:5' ORDER BY token_seq"
            ).fetchall()
            self.assertEqual(lc.render_verse(gen15, "אֱלֹהִים", "hebrew"), "【אֱלֹהִים】 ׀ אוֹר")

            deu28 = conn.execute(
                "SELECT before_text, surface, after_text, lemma, lang FROM tokens WHERE corpus='wlc' AND ref='DEU 2:8' ORDER BY token_seq"
            ).fetchall()
            self.assertEqual(lc.render_verse(deu28, "גָּבֶר", "hebrew"), "【גָּבֶר】 ס וַנֵּפֶן")

            gen3147 = conn.execute(
                "SELECT before_text, surface, after_text, lemma, lang FROM tokens WHERE corpus='wlc' AND ref='GEN 31:47' ORDER BY token_seq"
            ).fetchall()
            rendered_mixed = lc.render_verse(gen3147, "יְגַר", "aramaic")
            self.assertEqual(rendered_mixed, "לָבָן 【יְגַר】 אֲמַר")

            # DODSON &TVM check: 5656 should NOT be in benchmark_hidden
            bench_paul = conn.execute(
                "SELECT hidden_gloss FROM benchmark_hidden WHERE lang='greek' AND lemma='Παῦλος'"
            ).fetchall()
            self.assertEqual(len(bench_paul), 1)
            self.assertIn("Paul", bench_paul[0][0])
            self.assertNotIn("aorist marker", bench_paul[0][0])

            # Pick lemma IDs for targeted export/import/verify tests
            jonah_id = conn.execute("SELECT lemma_id FROM lemmas WHERE lang='hebrew' AND lemma='יוֹנָה'").fetchone()[0]
            anah_id = conn.execute("SELECT lemma_id FROM lemmas WHERE lang='hebrew' AND lemma='עָנָה'").fetchone()[0]
            beta_id = conn.execute("SELECT lemma_id FROM lemmas WHERE lang='greek' AND lemma='βίβλος'").fetchone()[0]
            conn.close()

            # Export Tier 1 batch -> check LEFT JOIN keeps Greek + crash-safe resume preserves batch_id
            bid1, exported_cnt = export_mod.run_export(db, batch_md, max_verses=100, max_lemmas=20, tier=1)
            self.assertIsNotNone(bid1)
            self.assertGreater(exported_cnt, 0)
            batch_text = batch_md.read_text(encoding="utf-8")
            self.assertIn("βίβλος", batch_text)
            self.assertIn("[N-NSF]", batch_text)

            # Active batch blocks --lemma-id
            with self.assertRaises(RuntimeError):
                export_mod.run_export(db, batch_md, lemma_id=jonah_id)

            # Resume returns identical batch_id (never "RESUMED")
            bid_resumed, _ = export_mod.run_export(db, batch_md)
            self.assertEqual(bid_resumed, bid1)

            # Partial import: import jonah (split noun + proper noun) and βίβλος (with oxia variant!) and עָנָה (Qal+Piel)
            # Check that omitted exported lemmas remain 'exported' and inbox/response.json is kept + archived
            payload = [
                {
                    "lemma_id": jonah_id,
                    "homograph_index": 1,
                    "lemma": "יוֹנָה",
                    "lang": "hebrew",
                    "pos": "noun",
                    "is_proper_noun": False,
                    "transliteration": "yônâ",
                    "core_meaning_summary": "A dove",
                    "senses": [{
                        "sense_id": "1a",
                        "grammatical_frame": "Noun feminine",
                        "semantic_domain": "Nature & Environment",
                        "definition": "A dove or pigeon",
                        "glosses": ["dove"],
                        "cited_refs": ["JON 1:1"],
                    }],
                    "collocations_and_notes": "Occurs once in Jonah fixture",
                    "confidence": "medium",
                    "uncertainty_note": "Single context in packet",
                },
                {
                    "lemma_id": jonah_id,
                    "homograph_index": 2,
                    "lemma": "יוֹנָה",
                    "lang": "hebrew",
                    "pos": "noun",
                    "is_proper_noun": True,
                    "transliteration": "yônâ",
                    "core_meaning_summary": "Prophet Jonah",
                    "senses": [{
                        "sense_id": "2a",
                        "grammatical_frame": "Proper noun",
                        "semantic_domain": "Kinship & Social",
                        "definition": "Name of the prophet",
                        "glosses": ["Jonah"],
                        "cited_refs": ["JON 1:1"],
                    }],
                    "collocations_and_notes": "Subject in Jonah 1:1",
                    "confidence": "high",
                    "uncertainty_note": None,
                },
                {
                    "lemma_id": beta_id,
                    "homograph_index": None,
                    "lemma": "βίβλος",  # oxia accent tolerated vs NFC tonos
                    "lang": "greek",
                    "pos": "noun",
                    "is_proper_noun": False,
                    "transliteration": "biblos",
                    "core_meaning_summary": "A scroll or written book",
                    "senses": [{
                        "sense_id": "1a",
                        "grammatical_frame": "Noun nominative",
                        "semantic_domain": "Material & Artifacts",
                        "definition": "Written book or scroll",
                        "glosses": ["book", "scroll"],
                        "cited_refs": ["PHP 1:1"],
                    }],
                    "collocations_and_notes": "Singular occurrence",
                    "confidence": "high",
                    "uncertainty_note": "null",
                },
                {
                    "lemma_id": anah_id,
                    "homograph_index": None,
                    "lemma": "עָנָה",
                    "lang": "hebrew",
                    "pos": "verb",
                    "is_proper_noun": False,
                    "transliteration": "ʿānâ",
                    "core_meaning_summary": "To answer or afflict",
                    "senses": [
                        {
                            "sense_id": "1a",
                            "grammatical_frame": "Qal active",
                            "semantic_domain": "Speech & Communication",
                            "definition": "To respond or answer",
                            "glosses": ["answer"],
                            "cited_refs": ["JON 2:3"],
                        },
                        {
                            "sense_id": "1b",
                            "grammatical_frame": "Piel intensive active",
                            "semantic_domain": "Conflict & Violence",
                            "definition": "To humble or afflict",
                            "glosses": ["afflict"],
                            "cited_refs": ["JON 2:4"],
                        },
                    ],
                    "collocations_and_notes": "Shows Qal and Piel stems",
                    "confidence": "high",
                    "uncertainty_note": None,
                },
            ]
            inbox_json.parent.mkdir(parents=True, exist_ok=True)
            inbox_json.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

            saved, rejected, omitted = import_mod.run_import(db, inbox_json, archive_dir, model_name="test-model")
            self.assertEqual(saved, 3)
            self.assertEqual(rejected, 0)
            self.assertGreater(omitted, 0)
            self.assertTrue(inbox_json.exists())  # retained because omitted > 0
            self.assertTrue(any(archive_dir.glob(f"{bid1}_*.json")))

            # Verify βίβλος is 'drafted' after import (sole status controller is 06_verify.py)
            conn = lc.connect_db(db)
            beta_status = conn.execute("SELECT status FROM lemmas WHERE lemma_id = ?", (beta_id,)).fetchone()[0]
            self.assertEqual(beta_status, "drafted")
            conn.close()

            # Verify Tier 1 with --apply-flags moves βίβλος (single-occ non-proper high confidence) to needs_review
            summary = verify_mod.run_verify(db, report_json, tier=1, apply_flags=True, strict=False)
            self.assertEqual(summary["total_lemmas"], 3)
            self.assertEqual(summary["marked_needs_review"], 1)

            conn = lc.connect_db(db)
            beta_status2 = conn.execute("SELECT status FROM lemmas WHERE lemma_id = ?", (beta_id,)).fetchone()[0]
            anah_status = conn.execute("SELECT status FROM lemmas WHERE lemma_id = ?", (anah_id,)).fetchone()[0]
            self.assertEqual(beta_status2, "needs_review")
            self.assertEqual(anah_status, "drafted")
            # Jonah split: proper_noun_mismatch is False (group has is_proper_noun=True matching MACULA proper_type)
            jonah_warnings = conn.execute(
                "SELECT warnings_json FROM verification_reports WHERE lemma_id = ? ORDER BY homograph_index",
                (jonah_id,),
            ).fetchall()
            self.assertNotIn("proper_noun_mismatch", jonah_warnings[0][0])
            conn.close()

            # --strict should fail when beta has hard flag
            with self.assertRaises(RuntimeError):
                verify_mod.run_verify(db, report_json, tier=1, strict=True)

            # Publish succeeds and passes CC0 Audit Gate
            lex_cnt, lem_cnt, _, _ = publish_mod.run_publish(db, exports_dir)
            self.assertEqual(lex_cnt, 4)  # 2 jonah + 1 beta + 1 anah
            self.assertEqual(lem_cnt, 3)
            pub_data = json.loads((exports_dir / "lexicon.json").read_text(encoding="utf-8"))
            self.assertEqual(pub_data["schema_version"], "2.0")
            beta_exports = [e for e in pub_data["entries"] if e["lemma_id"] == beta_id]
            self.assertEqual(len(beta_exports), 1)
            self.assertEqual(beta_exports[0]["lexeme_occurrences"], beta_exports[0]["orthographic_occurrences"])
            self.assertEqual(beta_exports[0]["homograph_index"], 1)
            # Split jonah entry should have lexeme_occurrences = None
            jon_exports = [e for e in pub_data["entries"] if e["lemma_id"] == jonah_id]
            self.assertEqual(len(jon_exports), 2)
            self.assertIsNone(jon_exports[0]["lexeme_occurrences"])

            # Pre-replace audit gate rejects leaked provenance / MACULA POS and preserves existing exports/lexicon.json
            before_bytes = (exports_dir / "lexicon.json").read_bytes()
            conn = lc.connect_db(db)
            conn.execute("UPDATE lexicon_entries SET pos = 'om' WHERE lemma_id = ?", (beta_id,))
            conn.commit()
            conn.close()
            with self.assertRaises(publish_mod.CC0AuditError):
                publish_mod.run_publish(db, exports_dir)
            self.assertEqual((exports_dir / "lexicon.json").read_bytes(), before_bytes)
            self.assertFalse((exports_dir / "lexicon.json.tmp").exists())

    def test_verify_strict_empty_and_status_print(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            nestle_dir, wlc_dir, dodson_csv = _write_synthetic_sources(base)
            db = base / "lexicon.db"
            ingest_mod.run_ingest(db, nestle_dir, wlc_dir, dodson_csv)
            report = status_mod.format_status_report(db)
            self.assertIn("BIBLE LEXICON PROGRESS", report)
            with self.assertRaises(RuntimeError):
                verify_mod.run_verify(db, base / "report.json", tier=1, strict=True)

    def test_sampler_pronoun_bound_tier_clamp_and_packing(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            nestle_dir, wlc_dir, dodson_csv = _write_synthetic_sources(base)
            db = base / "lexicon.db"
            batch_md = base / "batches" / "current_batch.md"
            ingest_mod.run_ingest(db, nestle_dir, wlc_dir, dodson_csv)
            conn = lc.connect_db(db)
            hu_refs, _ = export_mod.select_stratified_refs(conn, "hebrew", "הוּא", 5)
            # 5 different strongnumberx codes with class='pron' merge into 1 stratum -> all 5 distinct refs kept, sorted canonically
            self.assertEqual(hu_refs, ["JON 1:1", "JON 1:2", "JON 1:3", "JON 1:4", "JON 1:5"])
            conn.close()

            # Restricting --max-lemmas 1 packs only 1 Tier 1 lemma and leaves Tier 2 untouched
            _, cnt = export_mod.run_export(db, batch_md, max_lemmas=1, tier=1)
            self.assertEqual(cnt, 1)
            conn = lc.connect_db(db)
            tier2_exported = conn.execute(
                "SELECT COUNT(*) FROM lemmas WHERE priority_tier > 1 AND status = 'exported'"
            ).fetchone()[0]
            self.assertEqual(tier2_exported, 0)
            conn.close()

    def test_shrinking_homographs_rollback_and_verified_guard(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            nestle_dir, wlc_dir, dodson_csv = _write_synthetic_sources(base)
            db = base / "lexicon.db"
            batch_md = base / "batches" / "current_batch.md"
            inbox_json = base / "inbox" / "response.json"
            archive_dir = base / "inbox" / "archive"
            report_json = base / "exports" / "report.json"
            ingest_mod.run_ingest(db, nestle_dir, wlc_dir, dodson_csv)

            conn = lc.connect_db(db)
            jonah_id = conn.execute("SELECT lemma_id FROM lemmas WHERE lang='hebrew' AND lemma='יוֹנָה'").fetchone()[0]
            anah_id = conn.execute("SELECT lemma_id FROM lemmas WHERE lang='hebrew' AND lemma='עָנָה'").fetchone()[0]
            conn.close()

            # Export jonah via --lemma-id
            export_mod.run_export(db, batch_md, lemma_id=jonah_id)
            inbox_json.parent.mkdir(parents=True, exist_ok=True)
            # Import 2 homographs first
            def make_item(lid, h_idx, lemma, pos, is_proper, ref, domain="Kinship & Social", frame="Noun", conf="medium", note="Uncertain"):
                return {
                    "lemma_id": lid,
                    "homograph_index": h_idx,
                    "lemma": lemma,
                    "lang": "hebrew",
                    "pos": pos,
                    "is_proper_noun": is_proper,
                    "transliteration": "yônâ",
                    "core_meaning_summary": "Summary",
                    "senses": [{
                        "sense_id": "1a",
                        "grammatical_frame": frame,
                        "semantic_domain": domain,
                        "definition": "Def",
                        "glosses": ["gloss"],
                        "cited_refs": [ref],
                    }],
                    "collocations_and_notes": "Notes",
                    "confidence": conf,
                    "uncertainty_note": note,
                }

            inbox_json.write_text(
                json.dumps([
                    make_item(jonah_id, 1, "יוֹנָה", "noun", False, "JON 1:1", domain="Nature & Environment"),
                    make_item(jonah_id, 2, "יוֹנָה", "noun", True, "JON 1:1", conf="high", note=None),
                ]),
                encoding="utf-8",
            )
            saved, rej, omit = import_mod.run_import(db, inbox_json, archive_dir)
            self.assertEqual((saved, rej, omit), (1, 0, 0))

            # Mark verified and check --lemma-id guard & re-import guard
            conn = lc.connect_db(db)
            conn.execute("UPDATE lemmas SET status = 'verified' WHERE lemma_id = ?", (jonah_id,))
            conn.commit()
            conn.close()

            with self.assertRaises(RuntimeError):
                export_mod.run_export(db, batch_md, lemma_id=jonah_id)

            # Re-import invalid semantic_domain while verified -> rejected, status remains 'verified'
            inbox_json.write_text(
                json.dumps([make_item(jonah_id, None, "יוֹנָה", "noun", False, "JON 1:1", domain="Bad Domain")]),
                encoding="utf-8",
            )
            saved, rej, _ = import_mod.run_import(db, inbox_json, archive_dir)
            self.assertEqual((saved, rej), (0, 1))
            conn = lc.connect_db(db)
            self.assertEqual(conn.execute("SELECT status FROM lemmas WHERE lemma_id = ?", (jonah_id,)).fetchone()[0], "verified")
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM lexicon_entries WHERE lemma_id = ?", (jonah_id,)).fetchone()[0], 2)
            conn.close()

            # Force re-export and shrink 2 -> 1 entry; check zero orphan rows
            export_mod.run_export(db, batch_md, lemma_id=jonah_id, force=True)
            inbox_json.write_text(
                json.dumps([make_item(jonah_id, None, "יוֹנָה", "noun", True, "JON 1:1", conf="high", note=None)]),
                encoding="utf-8",
            )
            saved, rej, omit = import_mod.run_import(db, inbox_json, archive_dir, force=True)
            self.assertEqual((saved, rej, omit), (1, 0, 0))
            conn = lc.connect_db(db)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM lexicon_entries WHERE lemma_id = ?", (jonah_id,)).fetchone()[0], 1)
            conn.close()

            # Verify Aramaic & missing stem not sampled vs recovery
            export_mod.run_export(db, batch_md, lemma_id=anah_id)
            # Mark Qal only in packet -> Piel missing in packet!
            inbox_json.write_text(
                json.dumps([make_item(anah_id, None, "עָנָה", "verb", False, "JON 2:3", domain="Speech & Communication", frame="Qal active", conf="high", note=None)]),
                encoding="utf-8",
            )
            import_mod.run_import(db, inbox_json, archive_dir)
            summary = verify_mod.run_verify(db, report_json, tier=1, apply_flags=True)
            self.assertEqual(summary["warning_counts_dedup"].get("missing_minor_verb_stems"), 1)
            # Also confirm Aramaic STEM_ALIASES work via word boundary
            self.assertTrue(verify_mod._stem_mentioned("haphel", "uses haphel causative frame"))
            self.assertFalse(verify_mod._stem_mentioned("peal", "appealing form"))

    def test_build_site_bundles_cc0_clean(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            nestle_dir, wlc_dir, dodson_csv = _write_synthetic_sources(base)
            db = base / "lexicon.db"
            batch_md = base / "batches" / "current_batch.md"
            inbox_json = base / "inbox" / "response.json"
            archive_dir = base / "inbox" / "archive"
            site_data_dir = base / "site" / "data"
            ingest_mod.run_ingest(db, nestle_dir, wlc_dir, dodson_csv)

            # Create stale legacy file to verify cleanup
            site_data_dir.mkdir(parents=True, exist_ok=True)
            (site_data_dir / "tier1_entries.json").write_text("{}", encoding="utf-8")

            conn = lc.connect_db(db)
            jonah_id = conn.execute("SELECT lemma_id FROM lemmas WHERE lang='hebrew' AND lemma='יוֹנָה'").fetchone()[0]
            conn.close()

            export_mod.run_export(db, batch_md, lemma_id=jonah_id)
            inbox_json.parent.mkdir(parents=True, exist_ok=True)
            inbox_json.write_text(json.dumps([
                {
                    "lemma_id": jonah_id, "homograph_index": 1, "lemma": "יוֹנָה", "lang": "hebrew",
                    "pos": "noun", "is_proper_noun": False, "transliteration": "yônâ",
                    "core_meaning_summary": "A dove", "senses": [{"sense_id": "1a", "grammatical_frame": "Noun", "semantic_domain": "Nature & Environment", "definition": "Dove", "glosses": ["dove"], "cited_refs": ["JON 1:1"]}],
                    "collocations_and_notes": "Notes", "confidence": "medium", "uncertainty_note": "Uncertain single context",
                },
                {
                    "lemma_id": jonah_id, "homograph_index": 2, "lemma": "יוֹנָה", "lang": "hebrew",
                    "pos": "noun", "is_proper_noun": True, "transliteration": "yônâ",
                    "core_meaning_summary": "Prophet Jonah", "senses": [{"sense_id": "2a", "grammatical_frame": "Proper noun", "semantic_domain": "Kinship & Social", "definition": "Jonah", "glosses": ["Jonah"], "cited_refs": ["JON 1:1"]}],
                    "collocations_and_notes": "Subject", "confidence": "high", "uncertainty_note": None,
                },
            ]), encoding="utf-8")
            import_mod.run_import(db, inbox_json, archive_dir)

            overview = site_mod.build_site_data(db, site_data_dir)
            self.assertFalse((site_data_dir / "tier1_entries.json").exists())
            self.assertEqual(overview["progress"]["completed_lemmas"], 1)
            self.assertEqual(overview["progress"]["drafted_lexemes"], 2)
            self.assertEqual(overview["progress"]["split_lemmas"], 1)
            self.assertEqual(overview["progress"]["not_high_confidence_count"], 1)

            entries = json.loads((site_data_dir / "entries.json").read_text(encoding="utf-8"))
            self.assertEqual(len(entries), 2)
            self.assertNotIn("benchmark_ref", entries[0])
            self.assertNotIn("verification", entries[0])
            self.assertEqual(len(entries[0]["siblings"]), 2)
            self.assertIn("【יוֹנָה】", entries[0]["verses"]["JON 1:1"])

            all_lemmas = json.loads((site_data_dir / "all_lemmas.json").read_text(encoding="utf-8"))
            jonah_all = [x for x in all_lemmas if x["id"] == jonah_id][0]
            self.assertEqual(jonah_all["lexeme_ids"], [f"{jonah_id}.1", f"{jonah_id}.2"])
            # Queued mixed Hebrew/Aramaic sample renders cleanly without artificial spaces
            yegar = [x for x in all_lemmas if x["lemma"] == "יְגַר"][0]
            self.assertEqual(yegar["samples"][0]["text"], "לָבָן 【יְגַר】 אֲמַר")

    def test_parallel_multi_batch_export_resume_and_import(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            nestle_dir, wlc_dir, dodson_csv = _write_synthetic_sources(base)
            db = base / "lexicon.db"
            w1_md = base / "batches" / "w1.md"
            w2_md = base / "batches" / "w2.md"
            w2_resumed_md = base / "batches" / "w2_resumed.md"
            w1_json = base / "inbox" / "w1.json"
            archive_dir = base / "inbox" / "archive"
            ingest_mod.run_ingest(db, nestle_dir, wlc_dir, dodson_csv)

            # Export 2 parallel 1-lemma Tier 1 batches
            b1, cnt1 = export_mod.run_export(db, w1_md, max_lemmas=1, tier=1, new_batch=True)
            b2, cnt2 = export_mod.run_export(db, w2_md, max_lemmas=1, tier=1, new_batch=True)
            self.assertEqual((cnt1, cnt2), (1, 1))
            self.assertNotEqual(b1, b2)

            conn = lc.connect_db(db)
            b1_row = conn.execute("SELECT lemma_id, lang, lemma FROM lemmas WHERE batch_id = ?", (b1,)).fetchone()
            b2_row = conn.execute("SELECT lemma_id, lang, lemma FROM lemmas WHERE batch_id = ?", (b2,)).fetchone()
            b1_ref = conn.execute("SELECT ref FROM batch_samples WHERE batch_id = ?", (b1,)).fetchone()[0]
            conn.close()
            self.assertNotEqual(b1_row[0], b2_row[0])

            # Ambiguous bare resume without --batch-id or --new must fail cleanly
            with self.assertRaises(RuntimeError):
                export_mod.run_export(db, w1_md, tier=1)

            # Specific --batch-id resume works cleanly
            res_b2, res_cnt2 = export_mod.run_export(db, w2_resumed_md, resume_batch_id=b2)
            self.assertEqual((res_b2, res_cnt2), (b2, 1))
            self.assertEqual(w2_resumed_md.read_text(encoding="utf-8"), w2_md.read_text(encoding="utf-8"))

            # Cross-batch guard: passing b2's lemma under batch_id=b1 rejects b2's item without altering b2
            w1_json.parent.mkdir(parents=True, exist_ok=True)
            w1_json.write_text(json.dumps([
                {
                    "lemma_id": b2_row[0], "homograph_index": None, "lemma": b2_row[2], "lang": b2_row[1],
                    "pos": "noun", "is_proper_noun": False, "transliteration": "test",
                    "core_meaning_summary": "Test", "senses": [{"sense_id": "1a", "grammatical_frame": "Frame", "semantic_domain": "Being & Existence", "definition": "Def", "glosses": ["test"], "cited_refs": [b1_ref]}],
                    "collocations_and_notes": "Notes", "confidence": "medium", "uncertainty_note": "Test",
                }
            ]), encoding="utf-8")
            saved, rej, omit = import_mod.run_import(db, w1_json, archive_dir, batch_id=b1)
            self.assertEqual((saved, rej, omit), (0, 1, 1))

            # Importing b1 cleanly with --batch-id ignores b2's still-exported row
            w1_json.write_text(json.dumps([
                {
                    "lemma_id": b1_row[0], "homograph_index": None, "lemma": b1_row[2], "lang": b1_row[1],
                    "pos": "noun", "is_proper_noun": False, "transliteration": "test",
                    "core_meaning_summary": "Test", "senses": [{"sense_id": "1a", "grammatical_frame": "Frame", "semantic_domain": "Being & Existence", "definition": "Def", "glosses": ["test"], "cited_refs": [b1_ref]}],
                    "collocations_and_notes": "Notes", "confidence": "medium", "uncertainty_note": "Test",
                }
            ]), encoding="utf-8")
            saved, rej, omit = import_mod.run_import(db, w1_json, archive_dir, batch_id=b1)
            self.assertEqual((saved, rej, omit), (1, 0, 0))
            self.assertFalse(w1_json.exists())

            conn = lc.connect_db(db)
            self.assertEqual(conn.execute("SELECT status FROM lemmas WHERE lemma_id = ?", (b1_row[0],)).fetchone()[0], "drafted")
            self.assertEqual(conn.execute("SELECT status FROM lemmas WHERE lemma_id = ?", (b2_row[0],)).fetchone()[0], "exported")
            conn.close()


if __name__ == "__main__":
    unittest.main()
