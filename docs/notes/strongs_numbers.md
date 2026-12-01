# Strong's Numbers, Their Limitations, and How a Clean-Room CC0 Lexicon Can Do Better

This lesson explains what Strong's numbers were originally built to do, why they create persistent problems for biblical lexicography and Bible software, how datasets like MACULA and STEPBible have worked around them, and how our project can define cleaner lexical identities without cutting off compatibility with existing tools.

---

## 1. What Strong's Numbers Actually Are (and Why They Won the Internet)

In 1890, James Strong published *The Exhaustive Concordance of the Bible*. In the back of the book, he included a Hebrew/Aramaic dictionary and a Greek dictionary, numbering the words alphabetically:

* **Hebrew & Aramaic (`H1`–`H8674`)** from `אָב` (*ʾāb*) to `תִּרְעָתִי` (*tirʿātî*)
* **Greek (`G1`–`G5624`)** from `Α` (*Alpha*) to `ὠφέλιμος` (*ōphelimos*)

Crucially, Strong did **not** design this numbering system as a linguistic theory of what counts as a distinct lexeme. He built it as a **lookup index for English readers of the King James Version (KJV)**. When an English reader saw a word in the KJV, the concordance printed a small integer next to it so the reader could flip to the back of the book and see the underlying Hebrew, Aramaic, or Greek word.

Despite those 19th-century origins, Strong's numbers became the de facto primary key of digital Bible software (Sword, e-Sword, Blue Letter Bible, early Logos modules, Paratext, and many web apps) for three practical reasons:

1. **Public Domain:** Expired copyright meant any developer could bundle Strong's numbering free of legal hurdles.
2. **Ascii-Safe Integer Keys:** Before Unicode support and Hebrew/Greek diacritic normalization became reliable across databases and browsers, joining tables on `H1697` or `G3056` was far easier than matching pointed Hebrew or polytonic Greek strings.
3. **Network Effects:** Once interlinear Bibles, concordances, and dictionaries all used `H####`/`G####` as their shared key, every new dataset had to support Strong's numbers to plug into existing tools.

That historical convenience locked modern software into an 1890 word list—and every shortcut James Strong took in 1890 still propagates through Bible apps today.

---

## 2. The Seven Core Problems with Strong's Numbers

Every example below is verified directly against our project's `raw_data/Nestle1904` and `raw_data/macula-hebrew` files.

### Problem 1: Wrong Textual Basis (KJV / *Textus Receptus* vs. Critical Editions)
Strong's Greek index was built from the *Textus Receptus* behind the 1611 KJV, not modern critical editions like Nestle 1904, SBLGNT, or NA28. When a critical edition differs in spelling, compound formation, or word choice, Strong's numbers fail to align cleanly:

* Words absent from the *Textus Receptus* have no native Strong's number.
* Differences in compound or variant forms force a single Strong's number onto multiple distinct Greek lemmas in `raw_data/Nestle1904`:
  * `G4057` maps to both `περισσῶς` ("exceedingly") and `ὑπερεκπερισσῶς` ("superabundantly").
  * `G3461` maps to both `μυριάς` ("ten thousand") and `δισμυριάς` ("twenty thousand").
  * `G1501` maps to both `εἴκοσι` ("twenty") and `εἰκοσιτρεῖς` ("twenty-three").

### Problem 2: Missing Hebrew Morphemes (Prefixes and Pronominal Suffixes)
Hebrew attaches prepositions, conjunctions, the definite article, and pronominal objects/possessives directly onto host words as single-letter prefixes and suffixes (`וְ` "and", `הַ` "the", `בְּ` "in", `לְ` "to/for", `כְּ` "like/as", `-וֹ` "his", `-הֶם` "their"). Because the KJV either translates these words invisibly or blends them with the host word, Strong's 1890 gave **zero numbers** to standalone attached morphemes.

In our WLC corpus (`475,911` morpheme rows), **176,411 rows** cannot be represented by an unaltered 1890 Strong's number—including the five most common words in the Hebrew Bible (`וְ`, `הַ`, `לְ`, `בְּ`, `כְּ`).

### Problem 3: Homograph Conflation (Unrelated Words Under One Number)
Strong's frequently merged historically unrelated words that happened to share the same spelling (homographs) into one entry:

* `חָלַל` (`H2490`) lumps together at least three or four unrelated verbs: "profane/defile", "begin", "pierce/wound", and "play the flute".
* `בָּרָא` (`H1254`) merges "create" with "fatten / cut down".
* `עָנָה` only receives two Strong's numbers (`H6030`, `H6031`), whereas modern scholarly lexicons (BDB, HALOT) recognize four distinct verbs: "answer", "be afflicted/humble", "sing", and "be occupied/busy".
* `אֵל` (`H0410`) merges "God/deity" with "power/strength".

If a Bible app keys its lexicon on `H2490`, a reader clicking "begin" gets a definition starting with "to bore, wound, profane."

### Problem 4: Arbitrary Over-Splitting (One Word Split Across Multiple Numbers)
Conversely, Strong's often splits a single lexeme into multiple numbers based on inflection, spelling, Aramaic vs. Hebrew language boundary, or referent:

* **Referent splitting:** In `Nestle1904`, `Ἰούδας` carries `G2448` when referring to the tribe or region of Judah and `G2455` when referring to Judas/Jude—even though it is the same Greek proper noun.
* **Language-boundary splitting:** Because Strong mixed Hebrew and Aramaic into one alphabetical list, cognate words in Ezra and Daniel get separate numbers from Hebrew (e.g., `רוּחַ` is `H7307` in Hebrew and `H7308` in Aramaic).
* **Bolted-on parsing codes:** Many digital Greek texts append non-Strong's Tense-Voice-Mood (TVM) numbers (`5625`–`5777`) onto Strong's strings—for example, `1080&5656` for `ἐγέννησεν` (`γεννάω`) in `Nestle1904` Matt 1:2—making the field a hybrid of lemma ID and morphology code.

### Problem 5: Part-of-Speech and Proper-Noun Confusion
Strong's numbers encode no formal part-of-speech (POS) metadata or proper-noun distinction. Identical Hebrew letter strings sit under adjacent numbers with nothing in the ID schema telling software how they relate:

* `אֵת` spans `H0853` (definite direct object marker), `H0854` (preposition "with"), and `H0855` (noun "plowshare/mattock").
* `יוֹנָה` spans `H3123` (common noun "dove") and `H3124` (proper noun "Jonah").

### Problem 6: Outdated 19th-Century Philology and Root Fallacies
Strong's short glosses predate the discovery of Ugaritic, the Dead Sea Scrolls, and thousands of Koine Greek documentary papyri. His definitions also routinely explain word meanings by chaining back to a "primitive root" rather than documenting how words actually behave in syntactic context.

### Problem 7: Confusing a "Pointer" with a "Lexeme"
The deepest software flaw is architectural: projects treat Strong's numbers as the *definition of lexical identity*. Once a database schema uses `strongs_id` as its primary key, it can no longer split homographs, merge over-split variants, or tag Hebrew prefixes cleanly without inventing custom hacks.

---

## 3. How MACULA and Other Major Projects Handled the Problem

Every serious biblical-computing project after 2000 ran into these seven problems and chose one of four workarounds:

### A. Extended Strong's with Letter Suffixes: OSHB & Clear-Bible `macula-hebrew` (`CC BY 4.0`)
OpenScriptures Hebrew Bible (OSHB) and Clear-Bible's `macula-hebrew` kept 1890 Strong's numbers for backward compatibility, then added lowercase letter suffixes (`a`, `b`, `c`, `d`) in a `strongnumberx` column to patch the gaps:

* **Homograph patches:** `2490` vs `2490a` vs `2490b` for `חָלַל`; `1254` vs `1254b` for `בָּרָא`; `0410` vs `0410a` for `אֵל`.
* **Missing prefix patches:** `2050b` for `וְ`, `1886a` for `הַ`, `3807a` for `לְ`, `0871a` for `בְּ`, `3509a` for `כְּ`.
* **Polysemous sense numbering:** MACULA separately added a `sensenumber` column for distinct senses of the same word (e.g., `אָבַד` = `0006` has `sensenumber` `1` and `2`; `דָּבָר` = `1697` has `sensenumber` `1`–`6`).

**Why `strongnumberx` is still problematic as a primary key:**
1. **Pronominal suffix explosion:** Inspection of `raw_data/macula-hebrew` shows that `strongnumberx` assigns **15+ different codes** to the single lemma `הוּא` to encode person, gender, and number (`2050c`, `3963a`, `2967a`, `3509b`, `1886d`, `3641b`, `5105a`, `1931`, `2004`, etc.). Using `strongnumberx` blindly as a homograph key would shatter one pronoun into 15 fake dictionary entries.
2. **Licensing:** While 1890 Strong's numbers are Public Domain, the extended `strongnumberx` codes and token-level annotations in `macula-hebrew` are licensed under **CC BY 4.0**.

### B. Competing Extended Strong's Dialects: STEPBible / Tyndale House (`CC BY 4.0`)
Tyndale House's STEPBible (`TBESH` / `TBESG`) also extended Strong's numbers using suffixes like `H####G`, `H####H`, and `G####a`—and even fixed missing Aramaic/critical-text words. However, **STEPBible's suffixes do not match MACULA/OSHB's suffixes**. Instead of one standard, the open ecosystem ended up with incompatible "extended Strong's" dialects.

### C. Clean Replacement Numbers: Goodrick–Kohlenberger (`GK`, Copyrighted)
Goodrick and Kohlenberger threw out Strong's numbering altogether in the NIV Exhaustive Concordance, assigning fresh numbers (`GK`) that fixed alphabetical order, separated Aramaic from Hebrew, and split homographs cleanly. Linguistically this worked well—but `GK` numbers are proprietary and cannot be used freely in public-domain software.

### D. Lexeme + Semantic Domain Models: SDBH, Louw–Nida, and Modern Greek Datasets
Modern linguistic projects stopped letting concordance numbers define word identity:
* **SDBH** (*Semantic Dictionary of Biblical Hebrew*, UBS) and **Louw–Nida** (Greek NT) organize entries by **lexeme + grammatical frame + semantic domain**, treating Strong's at most as a cross-reference.
* Modern open Greek NT datasets (**Nestle 1904**, **MorphGNT/SBLGNT**, **Macula-Greek**) increasingly treat the **normalized Unicode Greek lemma** (paired with POS where needed) as the primary lexical key, relegating Strong's to an optional lookup column.

---

## 4. How a Freshly Built CC0 Lexicon Like Ours Can Offer a Better Option

Because we are building a lexicon from scratch under **CC0 1.0 (Public Domain)** rather than retrofitting an 1890 concordance, we can break free from Strong's-first design:

```mermaid
flowchart LR
    subgraph Legacy ["Legacy Strong's-Centric Model"]
        S1["1890 Strong's ID (Primary Key)"] --> W1["Conflated Homographs + Missing Prefixes"]
        W1 --> D1["Downstream Lexicon Inherits 1890 Boundaries"]
    end

    subgraph Modern ["Clean-Room Lexeme-First Model"]
        L1["CC0 Lexeme ID<br/>(lang + lemma + empirical POS / homograph)"] --> Senses["Empirical Senses<br/>(syntactic frame + domain + cited refs)"]
        L1 -. "Optional many-to-many crosswalk" .-> S2["1890 Strong's IDs<br/>(Interoperability only)"]
    end
```

Four architectural principles make this model stronger and more reusable for the wider world:

1. **Separate *Lexical Identity* from *Legacy Crosswalks*:**
   Our primary key (`lemma_id` and canonical `(lang, display_lemma, pos)`) should belong strictly to the CC0 lexicon. If Bible apps need Strong's lookups later, we can publish an optional, separate **many-to-many `strongs_crosswalk`** mapping 1890 Public Domain Strong's numbers to our clean entries—without forcing our entries to mirror Strong's broken splits or merges.
2. **Decouple *Homographs* from *Polysemous Senses*:**
   A clean lexicon treats these as two different layers:
   * **Homographs** are unrelated words that share spelling (e.g., `אֵת` object marker vs. preposition "with" vs. noun "plowshare"; `חָלַל` "profane" vs. "begin" vs. "pierce").
   * **Senses (`1a`, `1b`, ...)** are related meanings of a single lexeme distinguished by grammatical frame and stem (e.g., `אָבַד` Qal "perish" vs. Piel/Hiphil "destroy").
3. **Empirically Grounded Metadata Without CC-BY Encumbrance:**
   Instead of inheriting MACULA's `class` or `stem` tags into public exports, our CC0 deliverables carry empirically derived `pos`, controlled semantic domains, SBL transliteration, plain-English stem descriptions, and verified primary-text citations—giving open Bible tools modern, structured data with zero licensing friction.
4. **Full Morpheme & Critical-Text Coverage:**
   Every Hebrew prefix/particle (`וְ`, `הַ`, `בְּ`, `לְ`, `כְּ`) and every critical-edition Greek word (`Nestle 1904`) is a first-class entry with its own syntactic frames and citations—not an unnumbered afterthought or an "&" parsing hack.
