// FreelanceMate AI side panel.
// All dynamic content is inserted via textContent / DOM nodes: job text and CV text come from untrusted sources.
const $ = (id) => document.getElementById(id);
const DEFAULT_API = "http://localhost:8000";
const STATUSES = ["saved", "applied", "interview", "won", "rejected", "ignored"];
const MAX_CV_BYTES = 5 * 1024 * 1024;
let API = DEFAULT_API;
let state = { job: { title: "", description: "", url: "" }, result: null, proposal: null, review: null, jobId: null, proposalId: null };
let skills = [];
let cv = { text: null, filename: null, chars: 0, remove: false }; // text is only set for a freshly uploaded CV
let dirty = false;
let health = null;
let histFilter = "all";

// ---------- helpers ----------
function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (k === "class") el.className = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v);
  }
  for (const k of kids.flat()) if (k != null && k !== false) el.append(k.nodeType ? k : document.createTextNode(String(k)));
  return el;
}
const clear = (el) => el.replaceChildren();
const chips = (items, cls) => h("div", { class: "chips" }, items.map((s) => h("span", { class: `chip ${cls}` }, s)));
const tier = (pct) => (pct >= 70 ? "ok" : pct >= 40 ? "mid" : "low");
const bar = (pct) => h("div", { class: `bar ${pct >= 70 ? "ok" : pct >= 40 ? "" : "low"}` }, h("span", { style: `width:${pct}%` }));

const SVG_NS = "http://www.w3.org/2000/svg";
function ring(pct, size = 92, stroke = 7) {
  const r = (size - stroke) / 2, c = 2 * Math.PI * r;
  const svg = document.createElementNS(SVG_NS, "svg");
  svg.setAttribute("width", size); svg.setAttribute("height", size); svg.setAttribute("viewBox", `0 0 ${size} ${size}`);
  const mk = (cls) => {
    const el = document.createElementNS(SVG_NS, "circle");
    el.setAttribute("class", cls); el.setAttribute("cx", size / 2); el.setAttribute("cy", size / 2); el.setAttribute("r", r);
    el.setAttribute("fill", "none"); el.setAttribute("stroke-width", stroke); el.setAttribute("stroke-dasharray", c);
    return el;
  };
  const track = mk("track"), arc = mk("arc");
  arc.setAttribute("stroke-dashoffset", c);
  svg.append(track, arc);
  requestAnimationFrame(() => requestAnimationFrame(() => arc.setAttribute("stroke-dashoffset", c * (1 - Math.max(0, Math.min(100, pct)) / 100))));
  return h("div", { class: `ring ${tier(pct)}`, style: `width:${size}px;height:${size}px` }, svg, h("div", { class: "num" }, String(Math.round(pct)), h("small", {}, "%")));
}

let toastTimer;
function toast(msg, info = false) {
  const t = $("toast");
  t.textContent = msg; t.className = info ? "info" : ""; t.hidden = false;
  clearTimeout(toastTimer); toastTimer = setTimeout(() => (t.hidden = true), info ? 3500 : 6000);
}

async function api(path, { method = "GET", body } = {}) {
  let res;
  const isForm = body instanceof FormData;
  try {
    res = await fetch(API + path, {
      method,
      headers: body && !isForm ? { "Content-Type": "application/json" } : {},
      body: body ? (isForm ? body : JSON.stringify(body)) : undefined,
    });
  } catch {
    throw new Error(`Cannot reach the backend at ${API}. Is it running? Check Settings.`);
  }
  let data = null;
  try { data = await res.json(); } catch { /* non-JSON */ }
  if (!res.ok) throw new Error(typeof data?.detail === "string" ? data.detail : `Request failed (${res.status}).`);
  return data;
}

async function busy(btn, label, fn) {
  const orig = btn.textContent;
  btn.disabled = true; btn.replaceChildren(h("span", { class: "spinner" }), label);
  try { return await fn(); } catch (e) { toast(e.message); } finally { btn.disabled = false; btn.textContent = orig; }
}

const save = () => chrome.storage.local.set({ fmState: state });
const cap = (s) => (s ? s[0].toUpperCase() + s.slice(1) : s);

// ---------- tabs ----------
function showTab(name) {
  document.querySelectorAll("#tabs button").forEach((b) => b.classList.toggle("active", b.dataset.tab === name));
  document.querySelectorAll(".tab").forEach((t) => (t.hidden = t.id !== `tab-${name}`));
  if (name === "history") loadHistory();
  if (name === "profile") loadProfile();
  if (name === "settings") refreshHealth().then(renderProviders);
  window.scrollTo({ top: 0 });
}
$("tabs").addEventListener("click", (e) => e.target.dataset.tab && showTab(e.target.dataset.tab));
$("mode").onclick = () => showTab("settings");

// ---------- theme ----------
const darkMq = window.matchMedia("(prefers-color-scheme: dark)");
function applyTheme(t) {
  const root = document.documentElement;
  root.dataset.theme = t;
  root.classList.toggle("is-dark", t === "auto" && darkMq.matches);
  document.querySelectorAll("#themeSeg button").forEach((b) => b.classList.toggle("active", b.dataset.themeV === t));
}
darkMq.addEventListener("change", () => applyTheme(document.documentElement.dataset.theme || "auto"));
$("themeSeg").addEventListener("click", (e) => {
  const v = e.target.dataset.themeV;
  if (v) { applyTheme(v); chrome.storage.local.set({ theme: v }); }
});

// ---------- health / AI status ----------
async function refreshHealth() {
  const pill = $("mode");
  try {
    health = await api("/health");
    if (health.ai_mode === "llm") {
      const names = health.ai_order.map(cap);
      pill.textContent = names[0] + (names.length > 1 ? ` +${names.length - 1}` : ""); pill.className = "pill ok";
      pill.title = `AI engines active: ${names.join(" → ")}`;
    } else {
      pill.textContent = "Offline mode"; pill.className = "pill warn";
      pill.title = "No AI key configured. Using built-in heuristics. Open Settings to see how to add Gemini or Groq.";
    }
  } catch {
    health = null; pill.textContent = "Backend offline"; pill.className = "pill off"; pill.title = "Cannot reach the backend";
  }
}

function renderProviders() {
  const box = $("providerList"); clear(box);
  if (!health) return box.append(h("div", { class: "hint" }, "Backend not reachable. Check the URL below."));
  const labels = { gemini: "Google Gemini", groq: "Groq", openai: "OpenAI-compatible" };
  for (const p of health.ai_providers) {
    box.append(h("div", { class: `prov ${p.configured ? "on" : ""}` },
      h("span", { class: "dot" }),
      h("div", {}, h("b", {}, labels[p.name] || p.name), h("div", {}, h("code", {}, p.model))),
      h("span", { class: `tag ${p.configured ? "" : "off"}` }, p.configured ? (p.primary ? "Primary" : "Fallback") : "No key")));
  }
}

$("btnTestAI").onclick = () => busy($("btnTestAI"), "Testing…", async () => {
  const box = $("aiTestResult"); clear(box); box.hidden = false;
  try {
    const { results } = await api("/llm/test", { method: "POST" });
    for (const r of results) box.append(h("div", { class: `tr ${r.ok ? "ok" : "bad"}` }, r.ok ? `✓ ${cap(r.provider)} (${r.model}) replied in ${r.ms} ms` : `✕ ${cap(r.provider)}: ${r.error}`));
  } catch (e) { box.append(h("div", { class: "tr bad" }, e.message)); }
});

// ---------- home ----------
const updateJobCount = () => ($("jobCount").textContent = `${$("jobText").value.length.toLocaleString()} characters`);
$("jobText").addEventListener("input", updateJobCount);

async function injectExtractor(tab) {
  try {
    return await chrome.scripting.executeScript({ target: { tabId: tab.id }, files: ["extractor.js"] });
  } catch {
    // activeTab only covers the page the panel was opened on. Ask for this site once, on the user's click.
    // Some browsers (Edge) hide tab.url until permission is granted; then ask for all https sites once.
    let origin;
    try { origin = new URL(tab.url).origin + "/*"; } catch { origin = "https://*/*"; }
    const ok = await chrome.permissions.request({ origins: [origin] });
    if (!ok) throw new Error("Permission to read this page was not granted. Select the job text, right-click and choose “Analyze selection with FreelanceMate”, or paste it.");
    return await chrome.scripting.executeScript({ target: { tabId: tab.id }, files: ["extractor.js"] });
  }
}

$("btnExtract").onclick = () => busy($("btnExtract"), "Extracting…", async () => {
  const [tab] = await chrome.tabs.query({ active: true, lastFocusedWindow: true });
  if (!tab?.id || /^(chrome|edge|about|chrome-extension):/.test(tab.url || "")) throw new Error("This page cannot be read. Open a job page first.");
  const [{ result } = {}] = await injectExtractor(tab);
  if (!result?.text || result.text.length < 40) throw new Error("Could not find a job description on this page. Select the text and try again, or paste it.");
  $("jobText").value = result.text; $("jobTitle").value = result.title || ""; updateJobCount();
  state.job = { title: result.title || "", description: result.text, url: result.url };
  save();
  toast(result.source === "site-parser" ? "Job extracted. Please review it before analyzing." : "Page text extracted (generic). Please trim it to the job description.", true);
});

$("btnAnalyze").onclick = () => busy($("btnAnalyze"), "Analyzing…", async () => {
  const description = $("jobText").value.trim();
  if (description.length < 40) throw new Error("Please paste a longer job description (at least 40 characters).");
  state.job = { title: $("jobTitle").value.trim(), description, url: state.job.url || "" };
  const r = await api("/analyze-job", { method: "POST", body: { description, title: state.job.title || null, source_url: state.job.url || null } });
  state.result = r; state.jobId = r.job_id; state.proposal = null; state.review = null; state.proposalId = null;
  save(); renderResults(); showTab("results");
});

$("btnNudge").onclick = () => showTab("profile");

// ---------- analysis ----------
function renderResults() {
  const r = state.result;
  $("resultsEmpty").hidden = !!r; $("resultsBody").hidden = !r;
  $("proposalEmpty").hidden = !!r; $("proposalBody").hidden = !r;
  if (!r) return;
  const a = r.analysis, m = r.match, k = r.risk;

  const sum = $("cardSummary"); clear(sum);
  sum.append(h("h3", {}, a.title || "Job summary"), h("p", {}, a.summary));
  sum.append(h("div", { class: "facts" },
    [["Experience", cap(a.experience_level || "unspecified") + (a.years_experience ? ` · ${a.years_experience}+ yrs` : "")], ["Budget", a.budget || "Not stated"], ["Deadline", a.deadline || "Not stated"]]
      .map(([l, v]) => h("div", { class: "fact" }, h("span", {}, l), h("b", {}, v)))));
  if (a.required_skills?.length) sum.append(h("div", { class: "sub" }, "Required skills"), chips(a.required_skills, ""));
  if (a.requirements?.length) sum.append(h("div", { class: "sub" }, "Requirements"), h("ul", {}, a.requirements.map((q) => h("li", {}, q))));

  const mc = $("cardMatch"); clear(mc);
  const verdict = !m.has_profile ? "Profile needed" : m.score >= 75 ? "Strong fit" : m.score >= 50 ? "Good fit" : m.score >= 25 ? "Partial fit" : "Weak fit";
  mc.append(h("h3", {}, "Skill match"),
    h("div", { class: "score" }, ring(m.score), h("div", { class: "score-text" }, h("div", { class: "lbl" }, "Compatibility"), h("div", { class: "verdict" }, verdict))));
  if (m.matched.length) mc.append(h("div", { class: "sub" }, "Matching"), chips(m.matched, "ok"));
  if (m.weak.length) mc.append(h("div", { class: "sub" }, "Weakly supported"), chips(m.weak, "weak"));
  if (m.missing.length) mc.append(h("div", { class: "sub" }, "Missing"), chips(m.missing, "bad"));
  mc.append(h("p", { class: "hint" }, m.explanation));

  const rc = $("cardRisk"); clear(rc);
  rc.append(h("h3", {}, "Job risk check", h("span", { class: `badge ${k.level}` }, k.level)), h("p", {}, k.summary));
  if (k.flags.length) rc.append(h("ul", {}, k.flags.map((f) => h("li", {}, f.reason, f.evidence ? h("i", {}, ` — “${f.evidence}”`) : null))));
  rc.append(h("p", { class: "hint" }, k.disclaimer));

  const qc = $("cardQuestions"); clear(qc);
  qc.append(h("h3", {}, "Questions to ask the client"), h("ul", {}, r.questions.map((q) => h("li", {}, q))));
  $("savedNote").textContent = state.jobId ? "Saved to history" : "";
  renderProposal();
}
$("btnToProposal").onclick = () => showTab("proposal");

// ---------- proposal ----------
const updateWordCount = () => {
  const n = $("proposalText").value.trim().split(/\s+/).filter(Boolean).length;
  $("wordCount").textContent = `${n} word${n === 1 ? "" : "s"}${n ? (n < 90 ? " · a little short" : n > 260 ? " · consider trimming" : " · good length") : ""}`;
};
function renderProposal() {
  $("proposalText").value = state.proposal || "";
  $("btnGenerate").hidden = !!state.proposal; $("btnRegenerate").hidden = !state.proposal;
  updateWordCount(); renderReview();
}

function renderReview() {
  const c = $("cardReview"); const rv = state.review;
  c.hidden = !rv; if (!rv) return; clear(c);
  const label = rv.overall_score >= 80 ? "Ready to send" : rv.overall_score >= 60 ? "Solid, can improve" : "Needs work";
  c.append(h("h3", {}, "Proposal evaluation"),
    h("div", { class: "score" }, ring(rv.overall_score, 84), h("div", { class: "score-text" }, h("div", { class: "lbl" }, "Overall"), h("div", { class: "verdict" }, label))));
  for (const [name, val] of Object.entries(rv.scores))
    c.append(h("div", { class: "crit" }, h("span", {}, cap(name)), bar(val), h("span", {}, val)));
  c.append(h("div", { class: "sub" }, "Suggestions"), h("ul", {}, rv.suggestions.map((s) => h("li", {}, s))));
}

async function generate(btn) {
  await busy(btn, "Writing…", async () => {
    const r = await api("/generate-proposal", { method: "POST", body: {
      description: state.job.description, title: state.job.title || null, source_url: state.job.url || null,
      job_id: state.jobId, tone: $("tone").value, instructions: $("extra").value.trim() || null } });
    state.proposal = r.proposal; state.review = r.review; state.jobId = r.job_id; state.proposalId = r.proposal_id;
    save(); renderProposal();
  });
}
$("btnGenerate").onclick = () => generate($("btnGenerate"));
$("btnRegenerate").onclick = () => generate($("btnRegenerate"));
$("proposalText").addEventListener("input", () => { state.proposal = $("proposalText").value; updateWordCount(); save(); });

$("btnCopy").onclick = async () => {
  const t = $("proposalText").value; if (!t) return toast("Nothing to copy yet.");
  await navigator.clipboard.writeText(t); toast("Copied to clipboard.", true);
};
$("btnReview").onclick = () => busy($("btnReview"), "Evaluating…", async () => {
  const proposal = $("proposalText").value.trim();
  if (proposal.length < 20) throw new Error("Write or generate a proposal first.");
  state.review = await api("/review-proposal", { method: "POST", body: { job_description: state.job.description, proposal, proposal_id: state.proposalId } });
  save(); renderReview();
});

// ---------- history ----------
async function loadHistory() {
  const list = $("historyList"); $("historyDetail").hidden = true; list.hidden = false;
  $("historyStats").hidden = false; $("historyFilter").hidden = false; clear(list);
  try {
    const items = await api("/history");
    const scored = items.filter((i) => i.compatibility_score != null);
    const avg = scored.length ? Math.round(scored.reduce((s, i) => s + i.compatibility_score, 0) / scored.length) : "–";
    const st = $("historyStats"); clear(st);
    [["Jobs", items.length], ["Applied", items.filter((i) => ["applied", "interview", "won", "rejected"].includes(i.status)).length],
      ["Won", items.filter((i) => i.status === "won").length], ["Avg match", avg === "–" ? avg : avg + "%"]]
      .forEach(([l, v]) => st.append(h("div", { class: "stat" }, h("b", {}, v), h("span", {}, l))));

    const f = $("historyFilter"); clear(f);
    ["all", ...STATUSES].forEach((s) => f.append(h("button", { class: s === histFilter ? "active" : "", onclick: () => { histFilter = s; loadHistory(); } }, s)));

    const shown = items.filter((i) => histFilter === "all" || i.status === histFilter);
    if (!shown.length) return list.append(h("div", { class: "empty" }, h("div", { class: "empty-mark" }, "◇"), h("p", {}, items.length ? "Nothing with this status." : "No saved jobs yet."), h("span", {}, items.length ? "" : "Analyzed jobs are saved here automatically.")));
    for (const it of shown) {
      list.append(h("div", { class: `hist-item r-${it.risk_level || "low"}`, tabindex: "0", onclick: () => openHistory(it.id) },
        h("div", {}, h("div", { class: "t" }, it.title || "Untitled job"),
          h("div", { class: "m" }, [cap(it.status), `Risk ${it.risk_level ?? "–"}`, `${it.proposal_count} proposal${it.proposal_count === 1 ? "" : "s"}`, it.created_at?.slice(0, 10)].join(" · "))),
        h("div", { class: "sc" }, `${it.compatibility_score ?? "–"}${it.compatibility_score != null ? "%" : ""}`, h("small", {}, "match"))));
    }
  } catch (e) { toast(e.message); }
}

async function openHistory(id) {
  try {
    const j = await api(`/history/${id}`);
    const d = $("historyDetail"); clear(d);
    $("historyList").hidden = true; $("historyStats").hidden = true; $("historyFilter").hidden = true; d.hidden = false;
    const sel = h("select", { onchange: async (e) => { try { await api(`/history/${id}/status`, { method: "PATCH", body: { status: e.target.value } }); toast("Status updated.", true); } catch (er) { toast(er.message); } } },
      STATUSES.map((s) => { const o = h("option", { value: s }, cap(s)); if (s === j.status) o.selected = true; return o; }));
    const open = () => {
      const p0 = j.proposals[0];
      state = { job: { title: j.title || "", description: j.description, url: j.source_url || "" },
        result: { analysis: j.analysis, match: j.match, risk: j.risk, questions: j.questions, job_id: j.id },
        proposal: p0?.content || null, review: p0?.review ? { ...p0.review, suggestions: p0.review.suggestions || [] } : null, jobId: j.id, proposalId: p0?.id || null };
      $("jobText").value = j.description; $("jobTitle").value = j.title || ""; updateJobCount(); save(); renderResults(); showTab("results");
    };
    const del = async () => { if (!confirm("Delete this record?")) return; try { await api(`/history/${id}`, { method: "DELETE" }); toast("Deleted.", true); loadHistory(); } catch (er) { toast(er.message); } };
    d.append(
      h("div", { class: "actions" }, h("button", { class: "btn ghost", onclick: loadHistory }, "← Back"),
        h("div", { class: "actions left" }, h("button", { class: "btn primary", onclick: open }, "Open"), h("button", { class: "btn ghost danger", onclick: del }, "Delete"))),
      h("div", { class: "card", style: "margin-top:12px" }, h("h3", {}, j.title || "Untitled job"), h("label", {}, "Application status"), sel),
      h("div", { class: "card" }, h("h3", {}, "Job description"), h("p", {}, j.description.slice(0, 900) + (j.description.length > 900 ? "…" : ""))),
      ...j.proposals.map((p) => h("div", { class: "card" }, h("h3", {}, "Proposal", p.review ? h("span", { class: "badge low" }, `score ${p.review.score}`) : null), h("p", { style: "white-space:pre-wrap" }, p.content))));
  } catch (e) { toast(e.message); }
}

// ---------- profile ----------
function markDirty() { dirty = true; $("dirty").hidden = false; }
function renderSkills() {
  const box = $("skillChips"); clear(box);
  skills.forEach((s, i) => box.append(h("span", { class: "chip" }, s.name, h("span", { class: "lvl" }, s.proficiency), h("button", { title: "Remove", "aria-label": `Remove ${s.name}`, onclick: () => { skills.splice(i, 1); renderSkills(); markDirty(); } }, "×"))));
}
function addSkill(name, proficiency) {
  name = name.trim(); if (!name) return false;
  if (skills.some((s) => s.name.toLowerCase() === name.toLowerCase())) return false;
  skills.push({ name, proficiency }); return true;
}
$("btnAddSkill").onclick = () => {
  const name = $("skillName").value.trim(); if (!name) return;
  if (!addSkill(name, $("skillLevel").value)) return toast("Skill already added.");
  $("skillName").value = ""; renderSkills(); markDirty();
};
$("skillName").addEventListener("keydown", (e) => e.key === "Enter" && $("btnAddSkill").click());
["pName", "pEmail", "pHeadline", "pExperience", "pEducation", "pPortfolio", "pLinks"].forEach((id) => $(id).addEventListener("input", markDirty));

function renderCv() {
  const has = !!cv.filename && !cv.remove;
  $("dropzone").hidden = has; $("cvChip").hidden = !has;
  if (!has) return;
  $("cvName").textContent = cv.filename;
  $("cvMeta").textContent = cv.text ? `${cv.text.length.toLocaleString()} characters read · not saved yet, press Save profile` : `${cv.chars.toLocaleString()} characters stored · used for every proposal`;
}

function applyDraft(d) {
  const set = (id, v) => { if (typeof v === "string" && v.trim()) $(id).value = v.trim(); };
  set("pName", d.name); set("pEmail", d.email); set("pHeadline", d.headline);
  set("pExperience", d.experience); set("pEducation", d.education); set("pPortfolio", d.portfolio);
  if (d.links?.length) $("pLinks").value = d.links.join("\n");
  for (const s of d.skills || []) addSkill(s.name, s.proficiency || "intermediate");
  renderSkills();
}

async function importCv(file) {
  if (!file) return;
  if (!/\.(pdf|docx|txt|md)$/i.test(file.name)) return toast("Unsupported file type. Please upload a PDF, DOCX or TXT file.");
  if (file.size > MAX_CV_BYTES) return toast("The file is too large (maximum 5 MB).");
  const dz = $("dropzone"); dz.classList.add("busy");
  try {
    const fd = new FormData(); fd.append("file", file, file.name);
    const r = await api("/profile/import-cv", { method: "POST", body: fd });
    applyDraft(r.draft);
    cv = { text: r.cv_text, filename: r.cv_filename, chars: r.cv_text.length, remove: false };
    renderCv(); markDirty();
    toast(r.ai ? "CV read with AI. Review the details, then save your profile." : "CV read in basic mode (no AI key). Review the details, then save your profile.", true);
    $("dirty").scrollIntoView({ behavior: "smooth", block: "center" });
  } catch (e) { toast(e.message); } finally { dz.classList.remove("busy"); $("cvFile").value = ""; }
}
const pickCv = () => $("cvFile").click();
$("dropzone").addEventListener("click", pickCv);
$("dropzone").addEventListener("keydown", (e) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), pickCv()));
$("dropzone").addEventListener("dragover", (e) => { e.preventDefault(); $("dropzone").classList.add("drag"); });
$("dropzone").addEventListener("dragleave", () => $("dropzone").classList.remove("drag"));
$("dropzone").addEventListener("drop", (e) => { e.preventDefault(); $("dropzone").classList.remove("drag"); importCv(e.dataTransfer.files[0]); });
$("cvFile").addEventListener("change", (e) => importCv(e.target.files[0]));
$("btnReplaceCv").onclick = pickCv;
$("btnRemoveCv").onclick = () => { cv = { text: null, filename: null, chars: 0, remove: true }; renderCv(); markDirty(); };

async function loadProfile() {
  if (dirty) return; // keep unsaved edits when switching tabs
  try {
    const p = await api("/profile");
    $("pName").value = p.name || ""; $("pEmail").value = p.email || ""; $("pHeadline").value = p.headline || "";
    $("pExperience").value = p.experience || ""; $("pEducation").value = p.education || ""; $("pPortfolio").value = p.portfolio || "";
    $("pLinks").value = (p.links || []).join("\n"); skills = p.skills || []; renderSkills();
    cv = { text: null, filename: p.cv_filename || null, chars: p.cv_chars || 0, remove: false }; renderCv();
    $("profileNudge").hidden = !!p.name;
  } catch (e) { toast(e.message); }
}

$("btnSaveProfile").onclick = () => busy($("btnSaveProfile"), "Saving…", async () => {
  if (!$("pName").value.trim()) throw new Error("Please enter your name.");
  const body = {
    name: $("pName").value.trim(), email: $("pEmail").value.trim() || null, headline: $("pHeadline").value.trim() || null,
    experience: $("pExperience").value.trim() || null, education: $("pEducation").value.trim() || null,
    portfolio: $("pPortfolio").value.trim() || null, links: $("pLinks").value.split("\n").map((l) => l.trim()).filter(Boolean), skills };
  if (cv.text) { body.cv_text = cv.text; body.cv_filename = cv.filename; }
  if (cv.remove) body.remove_cv = true;
  const p = await api("/profile", { method: "POST", body });
  cv = { text: null, filename: p.cv_filename || null, chars: p.cv_chars || 0, remove: false }; renderCv();
  dirty = false; $("dirty").hidden = true; $("profileNudge").hidden = true;
  toast("Profile saved.", true);
});

// ---------- settings ----------
$("btnSaveSettings").onclick = async () => {
  const url = $("apiUrl").value.trim().replace(/\/+$/, "") || DEFAULT_API;
  if (!/^https?:\/\//.test(url)) return toast("URL must start with http:// or https://");
  API = url; await chrome.storage.local.set({ apiUrl: url }); toast("Settings saved.", true);
  await refreshHealth(); renderProviders();
};
$("btnTest").onclick = () => busy($("btnTest"), "Testing…", async () => {
  API = $("apiUrl").value.trim().replace(/\/+$/, "") || DEFAULT_API;
  const r = await api("/health"); $("testResult").textContent = `Connected. AI mode: ${r.ai_mode === "llm" ? "LLM (" + r.ai_order.join(" → ") + ")" : "offline heuristics"}.`;
  await refreshHealth(); renderProviders();
});

// ---------- right-click "Analyze selection" hand-off ----------
function takePendingJob(job) {
  if (!job?.text) return;
  $("jobText").value = job.text; $("jobTitle").value = (job.title || "").slice(0, 150); updateJobCount();
  state.job = { title: $("jobTitle").value, description: job.text, url: job.url || "" };
  chrome.storage.session.remove("pendingJob"); chrome.action.setBadgeText({ text: "" });
  save(); showTab("home"); toast("Selection received. Review it, then press Analyze job.", true);
}
chrome.storage.onChanged.addListener((changes, area) => { if (area === "session" && changes.pendingJob?.newValue) takePendingJob(changes.pendingJob.newValue); });

// ---------- init ----------
(async function init() {
  const { apiUrl, fmState, theme } = await chrome.storage.local.get(["apiUrl", "fmState", "theme"]);
  applyTheme(theme || "auto");
  API = apiUrl || DEFAULT_API; $("apiUrl").value = API;
  if (fmState) state = { ...state, ...fmState };
  $("jobText").value = state.job.description || ""; $("jobTitle").value = state.job.title || ""; updateJobCount();
  renderResults(); renderCv();
  refreshHealth().then(renderProviders);
  api("/profile").then((p) => { $("profileNudge").hidden = !!p.name; }).catch(() => {});
  const { pendingJob } = await chrome.storage.session.get("pendingJob");
  if (pendingJob) takePendingJob(pendingJob);
})();
