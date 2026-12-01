const state = {
  overview: null,
  entries: [],
  entriesByLexemeId: new Map(),
  entriesFiltered: [],
  selectedLexemeId: null,
  preset: "all",
  allLemmas: null,
  allFiltered: [],
  selectedAllId: null,
  expandAllVerses: false,
  openRefs: new Set(),
};

const SHOWCASE_WORDS = new Set(
  [
    "אֵת", "אֵל", "עָנָה", "חָלַל", "יוֹנָה", "הָיָה", "עָשָׂה",
    "ἐπίσκοπος", "κενόω", "πολίτευμα", "κατατομή", "ἁρπαγμός",
  ].map(stripMarks)
);

function stripMarks(str) {
  if (!str) return "";
  return str
    .normalize("NFD")
    .replace(/[\u0300-\u036f\u0591-\u05c7\u02be\u02bf]/g, "")
    .replace(/\u0259/g, "e")
    .toLowerCase();
}

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function formatVerseSentence(sentence) {
  return escapeHtml(sentence).replace(/【([^】]+)】/g, '<mark class="target-token">$1</mark>');
}

function langClass(lang) {
  return lang === "greek" ? "lang-greek" : "lang-hebrew";
}

function capitalize(str) {
  if (!str) return "";
  return str.charAt(0).toUpperCase() + str.slice(1);
}

function confBadgeClass(conf) {
  if (conf === "high") return "badge-good";
  if (conf === "medium") return "badge-warn";
  return "badge-bad";
}

function loadScriptBundle(name) {
  return new Promise((resolve, reject) => {
    if (window.__LEXICON_DATA__ && window.__LEXICON_DATA__[name] !== undefined) {
      resolve(window.__LEXICON_DATA__[name]);
      return;
    }
    const script = document.createElement("script");
    script.src = `data/${name}.js`;
    script.onload = () => {
      if (window.__LEXICON_DATA__ && window.__LEXICON_DATA__[name] !== undefined) {
        resolve(window.__LEXICON_DATA__[name]);
      } else {
        reject(new Error(`Bundle data/${name}.js loaded without payload`));
      }
    };
    script.onerror = () => reject(new Error(`Failed to load data/${name}.js`));
    document.head.appendChild(script);
  });
}

async function loadBundle(name) {
  if (window.location.protocol !== "file:") {
    try {
      const res = await fetch(`data/${name}.json`);
      if (res.ok) return await res.json();
    } catch (_) {
      // Fall back to script bundle below
    }
  }
  return await loadScriptBundle(name);
}

async function init() {
  const [overview, entries] = await Promise.all([
    loadBundle("overview"),
    loadBundle("entries"),
  ]);
  state.overview = overview;
  state.entries = entries;
  state.entriesByLexemeId = new Map(entries.map(e => [e.lexeme_id, e]));

  renderOverview();
  populateBrowseDropdowns();
  applyBrowseFilters();
  wireEvents();
}

function renderOverview() {
  const ov = state.overview;
  const prog = ov.progress || {};
  const corpus = ov.corpus || {};
  const totalLemmas = corpus.total_lemmas || 0;
  const completedLemmas = prog.completed_lemmas ?? 0;
  const draftedLexemes = prog.drafted_lexemes ?? state.entries.length;
  const splitLemmas = prog.split_lemmas ?? 0;
  const conf = prog.confidence_counts || {};
  const notHighCount = prog.not_high_confidence_count ?? ((conf.medium || 0) + (conf.low || 0));
  const langDrafted = prog.lang_drafted_counts || {};
  const pct = totalLemmas ? ((completedLemmas / totalLemmas) * 100).toFixed(1) : "0.0";

  document.getElementById("tab-entries-count").textContent = draftedLexemes.toLocaleString();
  document.getElementById("tab-corpus-count").textContent = totalLemmas.toLocaleString();

  document.getElementById("preset-cnt-all").textContent = state.entries.length.toLocaleString();
  document.getElementById("preset-cnt-nothigh").textContent = state.entries.filter(e => e.confidence !== "high").length.toLocaleString();
  document.getElementById("preset-cnt-splits").textContent = state.entries.filter(e => e.is_homograph_split).length.toLocaleString();
  document.getElementById("preset-cnt-proper").textContent = state.entries.filter(e => e.is_proper_noun).length.toLocaleString();

  const langSub = Object.entries(langDrafted)
    .map(([lg, cnt]) => `${cnt.toLocaleString()} ${capitalize(lg)}`)
    .join(" + ") || "0 entries";

  document.getElementById("hero-progress-text").innerHTML = `
    So far, <strong>${draftedLexemes.toLocaleString()} dictionary entries</strong> covering
    <strong>${completedLemmas.toLocaleString()} biblical words</strong> (${splitLemmas.toLocaleString()} split into distinct homographs) are ready to browse,
    including <strong>${notHighCount.toLocaleString()}</strong> entries marked <em>medium</em> or <em>low</em> confidence.
  `;

  document.getElementById("overview-metrics").innerHTML = `
    <div class="stat-tile">
      <div class="stat-label">Entries Generated</div>
      <div class="stat-value">${draftedLexemes.toLocaleString()}</div>
      <div class="stat-sub">${escapeHtml(langSub)}</div>
    </div>
    <div class="stat-tile">
      <div class="stat-label">Words Covered</div>
      <div class="stat-value">${completedLemmas.toLocaleString()} / ${totalLemmas.toLocaleString()}</div>
      <div class="stat-sub">${pct}% of biblical vocabulary (${splitLemmas.toLocaleString()} homograph splits)</div>
    </div>
    <div class="stat-tile">
      <div class="stat-label">Not High Confidence</div>
      <div class="stat-value">${notHighCount.toLocaleString()}</div>
      <div class="stat-sub">${(conf.medium || 0).toLocaleString()} medium + ${(conf.low || 0).toLocaleString()} low (with notes)</div>
    </div>
    <div class="stat-tile">
      <div class="stat-label">Full Bible Corpus</div>
      <div class="stat-value">${totalLemmas.toLocaleString()}</div>
      <div class="stat-sub">${(corpus.total_tokens || 0).toLocaleString()} primary-text occurrences</div>
    </div>
  `;

  // Summarize progress per frequency tier cleanly (Generated vs Queued)
  const tierNames = {
    1: "Tier 1 — Pilot (Jonah + Philippians)",
    2: "Tier 2 — Common Vocabulary (10+ occurrences)",
    3: "Tier 3 — Mid-Frequency (3–9 occurrences)",
    4: "Tier 4 — Rare Words (1–2 occurrences)",
  };
  const tierMap = new Map();
  for (const r of ov.tier_status || []) {
    if (!tierMap.has(r.tier)) tierMap.set(r.tier, { generated: 0, queued: 0 });
    const bucket = tierMap.get(r.tier);
    if (r.status === "drafted" || r.status === "needs_review" || r.status === "verified") {
      bucket.generated += r.count;
    } else {
      bucket.queued += r.count;
    }
  }
  const rowsHtml = [...tierMap.entries()].sort((a, b) => a[0] - b[0]).map(([tier, b]) => {
    const tot = b.generated + b.queued;
    const tp = tot ? Math.round((b.generated / tot) * 100) : 0;
    const badge = b.queued === 0 && tot > 0
      ? '<span class="badge badge-good">Complete</span>'
      : b.generated > 0
        ? '<span class="badge badge-accent">In Progress</span>'
        : '<span class="badge">Queued</span>';
    return `
      <tr>
        <td>${escapeHtml(tierNames[tier] || `Tier ${tier}`)}</td>
        <td>${badge}</td>
        <td><strong>${b.generated.toLocaleString()}</strong> / ${tot.toLocaleString()} (${tp}%)</td>
      </tr>
    `;
  }).join("");

  document.getElementById("tier-table-wrap").innerHTML = `
    <table>
      <thead><tr><th>Priority Tier</th><th>Progress</th><th>Words Completed</th></tr></thead>
      <tbody>${rowsHtml}</tbody>
    </table>
  `;
}

function populateBrowseDropdowns() {
  const langCounts = new Map();
  const posCounts = new Map();
  const domCounts = new Map();

  for (const e of state.entries) {
    langCounts.set(e.lang, (langCounts.get(e.lang) || 0) + 1);
    if (e.pos) posCounts.set(e.pos, (posCounts.get(e.pos) || 0) + 1);
    for (const s of e.senses || []) {
      if (s.semantic_domain) domCounts.set(s.semantic_domain, (domCounts.get(s.semantic_domain) || 0) + 1);
    }
  }

  const langSel = document.getElementById("b-lang");
  for (const [lg, cnt] of [...langCounts.entries()].sort()) {
    const opt = document.createElement("option");
    opt.value = lg;
    opt.textContent = `${capitalize(lg)} (${cnt.toLocaleString()})`;
    langSel.appendChild(opt);
  }

  const posSel = document.getElementById("b-pos");
  for (const [pos, cnt] of [...posCounts.entries()].sort()) {
    const opt = document.createElement("option");
    opt.value = pos;
    opt.textContent = `${pos} (${cnt.toLocaleString()})`;
    posSel.appendChild(opt);
  }

  const domSel = document.getElementById("b-domain");
  for (const [dom, cnt] of [...domCounts.entries()].sort()) {
    const opt = document.createElement("option");
    opt.value = dom;
    opt.textContent = `${dom} (${cnt.toLocaleString()})`;
    domSel.appendChild(opt);
  }
}

function matchesPreset(entry) {
  switch (state.preset) {
    case "not_high_conf":
      return entry.confidence !== "high";
    case "splits":
      return Boolean(entry.is_homograph_split);
    case "proper":
      return Boolean(entry.is_proper_noun);
    case "showcase":
      return SHOWCASE_WORDS.has(stripMarks(entry.lemma));
    default:
      return true;
  }
}

function applyBrowseFilters() {
  const q = stripMarks(document.getElementById("b-search").value.trim());
  const lang = document.getElementById("b-lang").value;
  const pos = document.getElementById("b-pos").value;
  const domain = document.getElementById("b-domain").value;
  const conf = document.getElementById("b-conf").value;

  state.entriesFiltered = state.entries.filter(e => {
    if (!matchesPreset(e)) return false;
    if (lang && e.lang !== lang) return false;
    if (pos && e.pos !== pos) return false;
    if (domain && !(e.senses || []).some(s => s.semantic_domain === domain)) return false;
    if (conf === "not_high" && e.confidence === "high") return false;
    if (conf && conf !== "not_high" && e.confidence !== conf) return false;

    if (q) {
      const hay = stripMarks([
        e.lexeme_id,
        String(e.lemma_id),
        e.lemma,
        e.display_lemma,
        e.transliteration,
        e.core_meaning_summary,
        ...(e.senses || []).flatMap(s => [s.definition, ...(s.glosses || []), s.semantic_domain || ""]),
      ].join(" "));
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  document.getElementById("b-count-label").textContent =
    `Showing ${state.entriesFiltered.length.toLocaleString()} of ${state.entries.length.toLocaleString()} generated entries`;

  if (!state.entriesFiltered.some(e => e.lexeme_id === state.selectedLexemeId)) {
    state.selectedLexemeId = state.entriesFiltered[0]?.lexeme_id ?? null;
    state.openRefs.clear();
  }
  renderBrowseList();
  renderBrowseDetail();
}

function renderBrowseList() {
  const listEl = document.getElementById("b-list");
  if (state.entriesFiltered.length === 0) {
    listEl.innerHTML = '<div class="empty-state">No entries match your filters.</div>';
    return;
  }

  listEl.innerHTML = state.entriesFiltered.map(e => {
    const active = e.lexeme_id === state.selectedLexemeId ? "active" : "";
    const splitBadge = e.is_homograph_split ? '<span class="badge badge-accent">split</span>' : "";
    const properBadge = e.is_proper_noun ? '<span class="badge">proper</span>' : "";
    return `
      <div class="lemma-item ${active}" data-lexeme-id="${escapeHtml(e.lexeme_id)}">
        <div class="lemma-item-top">
          <span class="lemma-word ${langClass(e.lang)}">${escapeHtml(e.display_lemma)}</span>
          <span class="badge-row">
            ${splitBadge}
            ${properBadge}
            <span class="badge ${confBadgeClass(e.confidence)}">${escapeHtml(e.confidence)}</span>
          </span>
        </div>
        <div class="muted" style="font-size:0.78rem;">
          ${escapeHtml(e.transliteration)} · ${escapeHtml(e.pos || "—")} · ${e.orthographic_occurrences.toLocaleString()}× · ${escapeHtml(capitalize(e.lang))}
        </div>
        <div class="lemma-summary-preview">${escapeHtml(e.core_meaning_summary)}</div>
      </div>
    `;
  }).join("");
}

function renderBrowseDetail() {
  const detailEl = document.getElementById("b-detail");
  const entry = state.entriesFiltered.find(e => e.lexeme_id === state.selectedLexemeId);
  if (!entry) {
    detailEl.innerHTML = '<div class="empty-state">Select a word from the list to read its senses and Bible verse examples.</div>';
    return;
  }

  const isRtl = entry.lang !== "greek";
  const siblingsHtml = entry.siblings && entry.siblings.length > 1 ? `
    <div class="sibling-bar">
      <span class="muted" style="font-size:0.8rem;">Shared spelling (${entry.siblings.length} homographs):</span>
      ${entry.siblings.map(sib => {
        const isCurrent = sib.lexeme_id === entry.lexeme_id;
        return `<button class="sibling-btn ${isCurrent ? "active" : ""}" data-jump-lexeme="${escapeHtml(sib.lexeme_id)}">${escapeHtml(sib.display_lemma)} <span class="muted">(${escapeHtml(sib.pos)})</span></button>`;
      }).join("")}
    </div>
  ` : "";

  const occText = entry.is_homograph_split
    ? `${entry.orthographic_occurrences.toLocaleString()}× spelling occ. (split across ${entry.homograph_count} words)`
    : `${entry.orthographic_occurrences.toLocaleString()}× occurrences`;

  const sensesHtml = (entry.senses || []).map((s, idx) => {
    const refs = s.cited_refs || [];
    const openInSense = refs.filter(r => state.expandAllVerses || state.openRefs.has(`${entry.lexeme_id}:${idx}:${r}`));
    const refsHtml = refs.map(ref => {
      const key = `${entry.lexeme_id}:${idx}:${ref}`;
      const isOpen = state.expandAllVerses || state.openRefs.has(key);
      return `<button class="ref-btn ${isOpen ? "open" : ""}" data-ref-key="${escapeHtml(key)}">${escapeHtml(ref)}</button>`;
    }).join("");

    const versesHtml = openInSense.length ? `
      <div class="verse-drawer">
        ${openInSense.map(ref => `
          <div class="verse-box">
            <div class="verse-ref-label">${escapeHtml(ref)}</div>
            <div class="verse-text ${isRtl ? "rtl" : "ltr-greek"}">${formatVerseSentence(entry.verses[ref] || "(Verse text unavailable)")}</div>
          </div>
        `).join("")}
      </div>
    ` : "";

    return `
      <div class="sense-card">
        <div class="sense-top">
          <div><span class="sense-id">${escapeHtml(s.sense_id)}</span> <strong>${escapeHtml(s.semantic_domain || "")}</strong></div>
        </div>
        <div class="sense-frame">${escapeHtml(s.grammatical_frame || "")}</div>
        <div class="sense-def">${escapeHtml(s.definition || "")}</div>
        <div class="gloss-list">
          ${(s.glosses || []).map(g => `<span class="gloss-pill">${escapeHtml(g)}</span>`).join("")}
        </div>
        <div class="refs-bar">
          <span class="muted" style="font-size:0.78rem;">Cited Bible verses (click to expand):</span>
          ${refsHtml}
        </div>
        ${versesHtml}
      </div>
    `;
  }).join("");

  const citedSet = new Set((entry.senses || []).flatMap(s => s.cited_refs || []));
  const extraRefs = Object.keys(entry.verses || {}).filter(r => !citedSet.has(r));
  const extraHtml = extraRefs.length ? `
    <div class="section-block">
      <h3>Additional Corpus Examples (${extraRefs.length})</h3>
      <div class="verse-drawer">
        ${extraRefs.map(ref => `
          <div class="verse-box">
            <div class="verse-ref-label">${escapeHtml(ref)}</div>
            <div class="verse-text ${isRtl ? "rtl" : "ltr-greek"}">${formatVerseSentence(entry.verses[ref])}</div>
          </div>
        `).join("")}
      </div>
    </div>
  ` : "";

  detailEl.innerHTML = `
    <div class="entry-header">
      <div>
        <div class="entry-headword ${langClass(entry.lang)}" ${isRtl ? 'dir="rtl"' : ""}>${escapeHtml(entry.display_lemma)}</div>
        <div class="entry-translit">${escapeHtml(entry.transliteration)}</div>
      </div>
      <div class="badge-row">
        <span class="badge">ID ${escapeHtml(entry.lexeme_id)}</span>
        <span class="badge">${escapeHtml(capitalize(entry.lang))}</span>
        <span class="badge">${escapeHtml(entry.pos || "—")}</span>
        ${entry.is_proper_noun ? '<span class="badge badge-accent">Proper Name</span>' : ""}
        <span class="badge">${escapeHtml(occText)}</span>
        <span class="badge ${confBadgeClass(entry.confidence)}">Confidence: ${escapeHtml(entry.confidence)}</span>
      </div>
    </div>

    ${siblingsHtml}

    <div class="section-block">
      <h3>Core Meaning Summary</h3>
      <div class="core-summary">${escapeHtml(entry.core_meaning_summary)}</div>
    </div>

    ${entry.uncertainty_note ? `
      <div class="section-block">
        <h3>Uncertainty Note</h3>
        <div class="uncertainty-box">${escapeHtml(entry.uncertainty_note)}</div>
      </div>
    ` : ""}

    <div class="section-block">
      <h3>Meanings Observed in Context (${entry.senses.length})</h3>
      ${sensesHtml}
    </div>

    ${entry.collocations_and_notes ? `
      <div class="section-block">
        <h3>Grammar &amp; Usage Notes</h3>
        <p style="margin:0;">${escapeHtml(entry.collocations_and_notes)}</p>
      </div>
    ` : ""}

    ${extraHtml}
  `;
}

async function ensureAllLemmasLoaded() {
  if (state.allLemmas) return;
  state.allLemmas = await loadBundle("all_lemmas");

  const langCounts = new Map();
  for (const item of state.allLemmas) {
    langCounts.set(item.lang, (langCounts.get(item.lang) || 0) + 1);
  }
  const langSel = document.getElementById("all-lang");
  for (const [lg, cnt] of [...langCounts.entries()].sort()) {
    const opt = document.createElement("option");
    opt.value = lg;
    opt.textContent = `${capitalize(lg)} (${cnt.toLocaleString()})`;
    langSel.appendChild(opt);
  }

  applyAllLemmasFilter();
}

function applyAllLemmasFilter() {
  if (!state.allLemmas) return;
  const q = stripMarks(document.getElementById("all-search").value.trim());
  const lang = document.getElementById("all-lang").value;
  const tier = document.getElementById("all-tier").value;
  const progState = document.getElementById("all-state").value;

  state.allFiltered = state.allLemmas.filter(item => {
    if (lang && item.lang !== lang) return false;
    if (tier && String(item.tier) !== tier) return false;
    if (progState && item.state !== progState) return false;
    if (q) {
      const hay = stripMarks([
        String(item.id),
        ...(item.lexeme_ids || []),
        item.lemma,
        item.tr || "",
        item.sum || "",
      ].join(" "));
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  document.getElementById("all-count-label").textContent =
    `${state.allFiltered.length.toLocaleString()} matching words (of ${state.allLemmas.length.toLocaleString()})`;

  if (!state.allFiltered.slice(0, 150).some(x => x.id === state.selectedAllId)) {
    state.selectedAllId = state.allFiltered[0]?.id ?? null;
  }
  renderAllList();
  renderAllDetail();
}

function renderAllList() {
  const listEl = document.getElementById("all-list");
  const slice = state.allFiltered.slice(0, 150);
  if (slice.length === 0) {
    listEl.innerHTML = '<div class="empty-state">No words match your search.</div>';
    return;
  }
  listEl.innerHTML = slice.map(item => `
    <div class="lemma-item ${item.id === state.selectedAllId ? "active" : ""}" data-all-id="${item.id}">
      <div class="lemma-item-top">
        <span class="lemma-word ${langClass(item.lang)}">${escapeHtml(item.lemma)}</span>
        <span class="badge-row">
          <span class="badge">Tier ${item.tier}</span>
          <span class="badge ${item.state === "generated" ? "badge-accent" : ""}">${item.state === "generated" ? "Generated" : "Queued"}</span>
        </span>
      </div>
      <div class="muted" style="font-size:0.78rem;">
        #${item.id} · ${escapeHtml(capitalize(item.lang))} · ${escapeHtml(item.pos || "pending")} · ${item.cnt.toLocaleString()}×
      </div>
      ${item.sum ? `<div class="lemma-summary-preview">${escapeHtml(item.sum)}</div>` : ""}
    </div>
  `).join("");
}

function renderAllDetail() {
  const el = document.getElementById("all-detail");
  const item = state.allFiltered.find(x => x.id === state.selectedAllId);
  if (!item) {
    el.innerHTML = '<div class="empty-state">Select any word to view its Bible frequency and occurrences.</div>';
    return;
  }

  const isRtl = item.lang !== "greek";
  const linked = (item.lexeme_ids || []).map(id => state.entriesByLexemeId.get(id)).filter(Boolean);
  const samples = item.samples || [];

  el.innerHTML = `
    <div class="entry-header">
      <div>
        <div class="entry-headword ${langClass(item.lang)}" ${isRtl ? 'dir="rtl"' : ""}>${escapeHtml(item.lemma)}</div>
        ${item.tr ? `<div class="entry-translit">${escapeHtml(item.tr)}</div>` : ""}
      </div>
      <div class="badge-row">
        <span class="badge">Lemma #${item.id}</span>
        <span class="badge">${escapeHtml(capitalize(item.lang))}</span>
        ${item.pos ? `<span class="badge">${escapeHtml(item.pos)}</span>` : ""}
        <span class="badge">${item.cnt.toLocaleString()} occurrences</span>
        <span class="badge">Tier ${item.tier}</span>
        <span class="badge ${item.state === "generated" ? "badge-accent" : ""}">${item.state === "generated" ? "Generated" : "Queued"}</span>
      </div>
    </div>
    ${linked.length ? `
      <div class="section-block">
        <h3>Generated Lexicon ${linked.length > 1 ? `Entries (${linked.length} Homographs)` : "Entry"}</h3>
        ${linked.map(e => `
          <div class="sense-card" style="margin-bottom:0.65rem;">
            <div style="display:flex; justify-content:space-between; gap:0.5rem; align-items:center; flex-wrap:wrap; margin-bottom:0.35rem;">
              <strong>${escapeHtml(e.display_lemma)} <span class="muted">(${escapeHtml(e.pos)})</span></strong>
              <span class="badge ${confBadgeClass(e.confidence)}">Confidence: ${escapeHtml(e.confidence)}</span>
            </div>
            <p style="margin:0 0 0.65rem;">${escapeHtml(e.core_meaning_summary)}</p>
            <button class="btn btn-primary btn-sm" data-open-lexeme="${escapeHtml(e.lexeme_id)}">Open ${escapeHtml(e.display_lemma)} Full Entry</button>
          </div>
        `).join("")}
      </div>
    ` : `
      <div class="section-block">
        <h3>Queued for Empirical Drafting (Tier ${item.tier})</h3>
        <p class="muted">This word has not been drafted yet. Below are sample primary-text verses showing how it appears in the Bible:</p>
        <div class="verse-drawer">
          ${samples.map(s => `
            <div class="verse-box">
              <div class="verse-ref-label">${escapeHtml(s.ref)}</div>
              <div class="verse-text ${isRtl ? "rtl" : "ltr-greek"}">${formatVerseSentence(s.text)}</div>
            </div>
          `).join("")}
        </div>
      </div>
    `}
  `;
}

function switchTab(tabName) {
  document.querySelectorAll(".tab-btn").forEach(b => b.classList.toggle("active", b.dataset.tab === tabName));
  document.querySelectorAll(".tab-panel").forEach(p => p.classList.toggle("active", p.id === `tab-${tabName}`));
  if (tabName === "corpus") ensureAllLemmasLoaded();
}

function setPreset(preset) {
  state.preset = preset;
  document.querySelectorAll(".preset-btn").forEach(b => b.classList.toggle("active", b.dataset.preset === preset));
  applyBrowseFilters();
}

function resetBrowseFiltersAndSelect(lexemeId) {
  state.preset = "all";
  document.querySelectorAll(".preset-btn").forEach(b => b.classList.toggle("active", b.dataset.preset === "all"));
  document.getElementById("b-search").value = "";
  document.getElementById("b-lang").value = "";
  document.getElementById("b-pos").value = "";
  document.getElementById("b-domain").value = "";
  document.getElementById("b-conf").value = "";
  state.selectedLexemeId = lexemeId;
  state.openRefs.clear();
  applyBrowseFilters();
  switchTab("browse");
}

function wireEvents() {
  document.querySelectorAll(".tab-btn").forEach(btn => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
  });

  document.querySelectorAll("[data-jump-preset]").forEach(btn => {
    btn.addEventListener("click", () => {
      document.getElementById("b-search").value = "";
      document.getElementById("b-lang").value = "";
      document.getElementById("b-pos").value = "";
      document.getElementById("b-domain").value = "";
      document.getElementById("b-conf").value = "";
      switchTab("browse");
      setPreset(btn.dataset.jumpPreset);
    });
  });

  document.querySelectorAll(".preset-btn").forEach(btn => {
    btn.addEventListener("click", () => setPreset(btn.dataset.preset));
  });

  ["b-search", "b-lang", "b-pos", "b-domain", "b-conf"].forEach(id => {
    document.getElementById(id).addEventListener("input", applyBrowseFilters);
    document.getElementById(id).addEventListener("change", applyBrowseFilters);
  });

  document.getElementById("toggle-expand-verses").addEventListener("change", (ev) => {
    state.expandAllVerses = ev.target.checked;
    renderBrowseDetail();
  });

  document.getElementById("b-list").addEventListener("click", (ev) => {
    const item = ev.target.closest("[data-lexeme-id]");
    if (!item) return;
    state.selectedLexemeId = item.dataset.lexemeId;
    state.openRefs.clear();
    renderBrowseList();
    renderBrowseDetail();
  });

  document.getElementById("b-detail").addEventListener("click", (ev) => {
    const refBtn = ev.target.closest("[data-ref-key]");
    if (refBtn) {
      const key = refBtn.dataset.refKey;
      if (state.openRefs.has(key)) state.openRefs.delete(key);
      else state.openRefs.add(key);
      renderBrowseDetail();
      return;
    }
    const sibBtn = ev.target.closest("[data-jump-lexeme]");
    if (sibBtn) {
      resetBrowseFiltersAndSelect(sibBtn.dataset.jumpLexeme);
    }
  });

  ["all-search", "all-lang", "all-tier", "all-state"].forEach(id => {
    document.getElementById(id).addEventListener("input", applyAllLemmasFilter);
    document.getElementById(id).addEventListener("change", applyAllLemmasFilter);
  });

  document.getElementById("all-list").addEventListener("click", (ev) => {
    const item = ev.target.closest("[data-all-id]");
    if (!item) return;
    state.selectedAllId = Number(item.dataset.allId);
    renderAllList();
    renderAllDetail();
  });

  document.getElementById("all-detail").addEventListener("click", (ev) => {
    const btn = ev.target.closest("[data-open-lexeme]");
    if (!btn) return;
    resetBrowseFiltersAndSelect(btn.dataset.openLexeme);
  });
}

init().catch(err => {
  console.error(err);
  document.getElementById("overview-metrics").innerHTML =
    `<div class="card">Failed to load site data. Serve <code>site/</code> over HTTP (for example <code>python3 -m http.server -d site 8000</code>).</div>`;
});
