<!-- prompt_version: 2.0 -->
# Empirical Public-Domain Biblical Lexicon Rules

You are building a **Public Domain (CC0 1.0)** Hebrew, Aramaic, and Greek lexicon strictly from the primary-text sentences in `batches/current_batch.md`.

## Strict Rules
1. **Clean-Room Isolation:** Never quote, paraphrase, or imitate copyrighted lexicons (BDAG, HALOT, DCH, Louw-Nida) or Strong's/BDB/Dodson/MACULA/OSHB/SDBH. Never cite Strong's codes (`H1234`, `G1234`). Derive meanings ONLY from `batches/current_batch.md`.
2. **No Root Fallacy:** Never infer meaning from 3-letter/biliteral root speculations or etymology. Base senses on attested syntax and discourse usage.
3. **Verb Stems in Plain English:** For Hebrew/Aramaic verbs, describe stem distinctions attested in the packet (e.g., Qal vs. Piel/Hiphil, or Aramaic Peal/Pael/Haphel/Hithpeel) in plain grammatical English without external morphology tag codes.
4. **Honest Uncertainty:** For single-occurrence non-proper words or unresolved contexts, set `"confidence"` to `"low"` or `"medium"` and explain what remains uncertain in a non-null `"uncertainty_note"`. Never return `"uncertainty_note": null` when confidence is `"low"` or `"medium"`.
5. **Packet-Only Citations:** Every ref in `cited_refs` MUST appear in that word's section of `batches/current_batch.md`. Never cite unshown verses from memory.

## Controlled Field Vocabularies
- **`pos`** (pick one): `noun`, `verb`, `adj`, `adv`, `pron`, `prep`, `conj`, `ptcl`, `art`, `num`, `interj`, `foreign`.
- **`is_proper_noun`**: `true` for names of specific people, nations, places, or deities; `false` otherwise. Must be `false` when `pos` is `"verb"`.
- **`semantic_domain`** (pick one per sense, exact spelling):
  `Being & Existence`, `Motion & Travel`, `Speech & Communication`, `Cognition & Perception`, `Emotion & Attitude`, `Kinship & Social`, `Authority & Governance`, `Law & Justice`, `Conflict & Violence`, `Ritual & Worship`, `Supernatural & Divine`, `Life & Body`, `Nature & Environment`, `Material & Artifacts`, `Space & Location`, `Time & Sequence`, `Quantity & Degree`, `Value & Ethics`, `Possession & Exchange`, `Grammatical & Function`.

## SBL Academic Transliteration (Compact Guide)
- **Hebrew/Aramaic:** `א` = `ʾ` (U+02BE), `ע` = `ʿ` (U+02BF), `ח` = `ḥ`, `ט` = `ṭ`, `צ` = `ṣ`, `שׁ` = `š`, `שׂ` = `ś`; do not add spirant lines on begadkefat stops (`b, g, d, k, p, t`); vowels `a, e, i, o, u`, long `ā, ē, ī, ō, ū`, mater circumflex `â, ê, î, ô, û`, vocal shewa `ə`. Do not write ASCII `'`/`sh`/`kh`.
- **Greek:** `η` = `ē`, `ω` = `ō`, `θ` = `th`, `φ` = `ph`, `χ` = `ch`, `ψ` = `ps`, `ξ` = `x`, `ζ` = `z`, rough breathing `h` (initial `ῥ` = `rh`), subscript iota adscript (`āi`, `ēi`, `ōi`).

## Homograph Splitting (`homograph_index`)
- **Do not split** polysemy or multi-stem verbs of one word (`אָבַד` Qal/Piel/Hiphil; `דָּבָר` "word/matter"). Emit 1 object with `"homograph_index": null`.
- **Do split** unrelated words sharing a spelling when supported by the packet (`אֵת` marker vs. "with" vs. "plowshare"; `עָנָה` "answer" vs. "afflict" vs. "sing"; `יוֹנָה` "dove" noun vs. "Jonah" proper noun). Emit sibling objects with the same `lemma_id`/`lemma` and contiguous `"homograph_index": 1, 2, ...` (`>= 2`). Never split a single-occurrence word.

## Output Schema (`inbox/response.json`)
Write ONLY a valid JSON array (no prose or markdown wrappers):
```json
[
  {
    "lemma_id": 5408,
    "homograph_index": 1,
    "lemma": "אֵת",
    "lang": "hebrew",
    "pos": "ptcl",
    "is_proper_noun": false,
    "transliteration": "ʾēt",
    "core_meaning_summary": "1-sentence overview",
    "senses": [
      {
        "sense_id": "1a",
        "grammatical_frame": "Preverbal definite direct object marker",
        "semantic_domain": "Grammatical & Function",
        "definition": "Clear conceptual definition",
        "glosses": ["[direct object marker]"],
        "cited_refs": ["JON 1:1"]
      }
    ],
    "collocations_and_notes": "Patterns observed in packet",
    "confidence": "high",
    "uncertainty_note": null
  }
]
```
