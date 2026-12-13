"use strict";

const RISK_ORDER = { CRITICAL: 0, HIGH: 1, MED: 2, LOW: 3 };
const RISK_NAME = { LOW: "low", MED: "medium", HIGH: "high", CRITICAL: "critical" };
const HIDDEN_BY_DEFAULT = new Set(["HIGH", "CRITICAL"]);
const REFRESH_MS = 5 * 60 * 1000;

const $ = (id) => document.getElementById(id);
const state = { latest: null, view: null, runId: "latest" };

// ---------- formatting ----------
const usd = (v) => {
  if (v == null) return "–";
  const a = Math.abs(v);
  if (a >= 1e9) return `$${(v / 1e9).toFixed(1)}B`;
  if (a >= 1e6) return `$${(v / 1e6).toFixed(1)}M`;
  if (a >= 1e3) return `$${(v / 1e3).toFixed(0)}k`;
  return `$${v.toFixed(0)}`;
};
const pct = (v) => (v == null ? "–" : `${v > 0 ? "+" : ""}${Math.abs(v) >= 100 ? v.toFixed(0) : v.toFixed(1)}%`);
const dir = (v) => (v == null || v === 0 ? "" : v > 0 ? "up" : "down");
const fmtTime = (iso, withDate = true) => {
  if (!iso) return "";
  const d = new Date(iso);
  return d.toLocaleString(undefined, withDate
    ? { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }
    : { hour: "2-digit", minute: "2-digit" });
};
// Report keys are "YYYY-MM-DD HH:00" in the PC's local time.
const fmtKey = (key) => {
  const d = new Date(key.replace(" ", "T"));
  return isNaN(d) ? key : d.toLocaleString(undefined, { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
};

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v == null || v === false) continue;
    if (k === "class") node.className = v;
    else if (k === "text") node.textContent = v;
    else node.setAttribute(k, v);
  }
  for (const c of children.flat()) if (c != null) node.append(c);
  return node;
}

// ---------- AI brief: keep only a small, safe subset of HTML ----------
const ALLOWED = new Set(["H3", "P", "UL", "OL", "LI", "B", "STRONG", "I", "EM", "CODE", "A", "BR"]);
const DROP = new Set(["SCRIPT", "STYLE", "IFRAME", "OBJECT", "TEMPLATE", "NOSCRIPT", "SVG", "MATH"]);
function sanitize(html) {
  const doc = new DOMParser().parseFromString(`<div>${html}</div>`, "text/html");
  const clean = (src, dst) => {
    for (const n of src.childNodes) {
      if (n.nodeType === Node.TEXT_NODE) { dst.append(n.textContent); continue; }
      if (n.nodeType !== Node.ELEMENT_NODE) continue;
      if (DROP.has(n.tagName)) continue;                         // drop the tag and its content
      if (!ALLOWED.has(n.tagName)) { clean(n, dst); continue; }  // drop the tag, keep its text
      const out = document.createElement(n.tagName === "STRONG" ? "B" : n.tagName === "EM" ? "I" : n.tagName);
      if (n.tagName === "A") {
        const href = n.getAttribute("href") || "";
        if (/^https:\/\//i.test(href)) { out.href = href; out.target = "_blank"; out.rel = "noopener noreferrer"; }
      }
      clean(n, out);
      dst.append(out);
    }
  };
  const frag = document.createDocumentFragment();
  clean(doc.body.firstChild, frag);
  return frag;
}

// ---------- data ----------
async function getJSON(path) {
  const res = await fetch(path, { cache: "no-store" });
  if (!res.ok) throw new Error(`${path}: HTTP ${res.status}`);
  return res.json();
}

async function load() {
  try {
    state.latest = await getJSON("data/latest.json");
  } catch (e) {
    $("hour").textContent = "Can't load the data";
    $("pulse").textContent = "The website couldn't read the agent's results. If you're on the PC, check that the website task is running.";
    return;
  }
  fillRunSelect();
  if (state.runId === "latest") {
    state.view = { market: state.latest.market, ai: state.latest.ai, latest: true };
  } else {
    await showRun(state.runId);
    return;
  }
  render();
}

async function showRun(id) {
  state.runId = id;
  if (id === "latest") { state.view = { market: state.latest.market, ai: state.latest.ai, latest: true }; render(); return; }
  try {
    const run = await getJSON(`data/run/${encodeURIComponent(id)}.json`);
    state.view = { market: run.market, ai: run.ai, latest: false };
  } catch {
    state.view = { market: null, ai: null, latest: false };
  }
  render();
}

function fillRunSelect() {
  const sel = $("run-select");
  const current = state.runId;
  sel.replaceChildren(el("option", { value: "latest", text: "Latest" }));
  for (const r of state.latest.runs) {
    const what = r.kinds.includes("ai") ? (r.kinds.includes("market") ? "data + AI" : "AI only") : "data";
    sel.append(el("option", { value: r.id, text: `${fmtKey(r.key)} (${what})` }));
  }
  sel.value = [...sel.options].some((o) => o.value === current) ? current : "latest";
}

// ---------- rendering ----------
function render() {
  const { market, ai } = state.view;
  renderHeader(market);
  renderBrief(ai, market);
  renderTokens(market);
  $("updated").textContent = state.latest ? `Page data built ${fmtTime(state.latest.generated_at)}.` : "";
}

function renderHeader(market) {
  const spectrum = $("spectrum");
  const legend = $("legend");
  spectrum.replaceChildren();
  legend.replaceChildren();
  if (!market) {
    $("hour").textContent = "No market data yet";
    $("pulse").textContent = "The agent saves a report every hour. The first one appears after its next run.";
    return;
  }
  $("hour").textContent = fmtKey(market.key);
  const counts = { LOW: 0, MED: 0, HIGH: 0, CRITICAL: 0 };
  for (const t of market.tokens) counts[t.risk_level]++;
  const parts = [];
  for (const level of ["LOW", "MED", "HIGH", "CRITICAL"]) {
    if (counts[level]) spectrum.append(el("span", { class: `r-${level}`, style: `flex-grow:${counts[level]}`, title: `${counts[level]} ${RISK_NAME[level]} risk` }));
    legend.append(el("li", {}, el("i", { class: `r-${level}` }), el("b", { text: String(counts[level]) }), `${RISK_NAME[level]} risk`));
    parts.push(`${counts[level]} ${RISK_NAME[level]}`);
  }
  spectrum.setAttribute("aria-label", `Risk mix: ${parts.join(", ")}`);

  const s = market.summary;
  let text = `${s.tokens} tokens traded ${usd(s.volume_24h)} in the last 24 hours. ${s.up} are up and ${s.down} are down on the day.`;
  if (s.previous_snapshot) text += ` Since the previous hour, ${s.joined} joined the list and ${s.dropped} dropped off.`;
  $("pulse").textContent = text;
}

function renderBrief(ai, market) {
  const body = $("brief");
  const more = $("brief-more");
  body.classList.remove("clamped");
  more.hidden = true;
  if (!ai) {
    $("brief-meta").textContent = "";
    body.replaceChildren(el("p", { class: "brief-empty", text: state.view.latest
      ? "No AI brief yet. The Claude app writes one every hour while this PC is on; the market data below updates either way."
      : "No AI brief was written for this hour." }));
    return;
  }
  let meta = `Written ${fmtTime(ai.created_at)}`;
  if (market && ai.key !== market.key) meta += ` for the ${fmtKey(ai.key)} data`;
  $("brief-meta").textContent = meta;
  body.replaceChildren(sanitize(ai.html || ""));
  if (body.scrollHeight > 560) {
    body.classList.add("clamped");
    more.hidden = false;
  }
}

function sortValue(t, key) {
  if (key === "risk") return -RISK_ORDER[t.risk_level] * 1e15 + (t.volume_24h || 0) / 1e3;
  return t[key] ?? -Infinity;
}

function renderTokens(market) {
  const list = $("tokens");
  list.replaceChildren();
  $("dropped").textContent = "";
  if (!market) { $("tok-meta").textContent = ""; list.append(el("p", { class: "empty", text: "No tokens to show for this hour." })); return; }

  const showRisky = $("show-risky").checked;
  const q = $("search").value.trim().toLowerCase();
  const sortKey = $("sort").value;
  const risky = market.tokens.filter((t) => HIDDEN_BY_DEFAULT.has(t.risk_level)).length;
  $("show-risky-label").textContent = `Show high-risk tokens (${risky})`;

  const rows = market.tokens
    .filter((t) => showRisky || !HIDDEN_BY_DEFAULT.has(t.risk_level))
    .filter((t) => !q || [t.symbol, t.name, t.mint].some((v) => (v || "").toLowerCase().includes(q)))
    .sort((a, b) => sortValue(b, sortKey) - sortValue(a, sortKey));

  $("tok-meta").textContent = `Saved ${fmtTime(market.created_at)}. Showing ${rows.length} of ${market.tokens.length}.`;
  if (!rows.length) {
    list.append(el("p", { class: "empty", text: q ? "No token matches that search." : "Every token this hour is high-risk. Tick “Show high-risk tokens” to see them." }));
  }
  for (const t of rows) list.append(tokenRow(t));

  if (market.dropped?.length) {
    $("dropped").textContent = `Dropped off since the previous hour: ${market.dropped.map((d) => d.symbol || d.mint.slice(0, 6)).join(", ")}.`;
  }
}

function numCell(label, value, cls = "") {
  return el("span", { class: `num ${cls}` }, el("span", { class: "lbl", text: label }), value);
}

function tokenRow(t) {
  const rc = t.rugcheck;
  const tags = [];
  if (t.is_new) tags.push(el("span", { class: "tag", text: "new this hour" }));
  if (t.pair_age_hours != null && t.pair_age_hours < 24) tags.push(el("span", { class: "tag", text: `${Math.round(t.pair_age_hours)}h old` }));

  const summary = el("summary", {},
    el("span", {},
      el("span", { class: "sym", text: t.symbol || "?" }), tags,
      el("span", { class: "name", text: `${t.name || ""} · ${RISK_NAME[t.risk_level]} risk` })),
    numCell("Mcap", usd(t.market_cap)),
    numCell("Liquidity", usd(t.liquidity_usd)),
    numCell("Vol 24h", usd(t.volume_24h)),
    numCell("24h", pct(t.change_24h), dir(t.change_24h)),
    numCell("1h", pct(t.change_1h), dir(t.change_1h)),
    numCell("Since last", pct(t.since_last_pct), dir(t.since_last_pct)),
    numCell("Buy/sell", t.buy_sell_ratio == null ? "–" : t.buy_sell_ratio.toFixed(2)),
    numCell("RugCheck", rc?.score == null ? "–" : `${rc.score}/100`),
  );

  const flags = t.flags.length
    ? el("ul", {}, t.flags.map((f) => el("li", {}, el("i", { class: `risk-dot r-${f.severity}`, title: RISK_NAME[f.severity] }), f.message)))
    : el("p", { text: "No rule flagged this token." });

  const facts = el("dl", {},
    rc ? [
      el("dt", { text: "Top 10 holders" }), el("dd", { text: rc.top10_pct == null ? "–" : `${rc.top10_pct.toFixed(1)}%` }),
      el("dt", { text: "Insider holdings" }), el("dd", { text: rc.insider_pct == null ? "–" : `${rc.insider_pct.toFixed(1)}%` }),
      el("dt", { text: "Holders" }), el("dd", { text: rc.holders == null ? "–" : rc.holders.toLocaleString() }),
      el("dt", { text: "Mint authority" }), el("dd", { text: rc.mint_renounced ? "renounced" : "still active" }),
      el("dt", { text: "Freeze authority" }), el("dd", { text: rc.freeze_renounced ? "renounced" : "still active" }),
    ] : [el("dt", { text: "RugCheck" }), el("dd", { text: "not checked" })],
    el("dt", { text: "Buys / sells 24h" }), el("dd", { text: `${t.buys_24h ?? "–"} / ${t.sells_24h ?? "–"}` }),
    el("dt", { text: "Tracked before" }), el("dd", { text: t.days_tracked ? `on ${t.days_tracked} earlier day${t.days_tracked > 1 ? "s" : ""}` : "first seen today" }),
    t.launchpad ? [el("dt", { text: "Launchpad" }), el("dd", { text: t.launchpad })] : null,
  );

  const copy = el("button", { class: "copy", type: "button", text: "Copy address" });
  copy.addEventListener("click", async () => {
    try { await navigator.clipboard.writeText(t.mint); copy.textContent = "Copied"; }
    catch { copy.textContent = "Copy failed"; }
    setTimeout(() => (copy.textContent = "Copy address"), 1500);
  });

  const links = [];
  if (t.url && /^https:\/\//.test(t.url)) links.push(el("a", { href: t.url, target: "_blank", rel: "noopener noreferrer", text: "Chart" }));
  links.push(el("a", { href: `https://rugcheck.xyz/tokens/${encodeURIComponent(t.mint)}`, target: "_blank", rel: "noopener noreferrer", text: "RugCheck report" }));

  const detail = el("div", { class: "tok-detail" },
    el("div", {}, el("h4", { text: "Why this risk level" }), flags),
    el("div", {}, el("h4", { text: "Safety and activity" }), facts),
    el("div", { class: "mint" }, el("code", { text: t.mint }), copy, links),
  );
  return el("details", { class: `tok ${t.risk_level}` }, summary, detail);
}

// ---------- events ----------
$("run-select").addEventListener("change", (e) => showRun(e.target.value));
for (const id of ["search", "sort", "show-risky"]) $(id).addEventListener("input", () => renderTokens(state.view?.market));
$("brief-more").addEventListener("click", () => { $("brief").classList.remove("clamped"); $("brief-more").hidden = true; });
setInterval(() => { if (state.runId === "latest" && !document.hidden) load(); }, REFRESH_MS);
load();
