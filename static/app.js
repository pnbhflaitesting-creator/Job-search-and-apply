/* Job Search Voice Bot — front-end.
 * Web Speech API for speech-to-text and text-to-speech. Sends the request
 * (plus an optional resume file) to the Flask backend, renders scored jobs,
 * and offers an Excel download. Falls back to typed input where speech
 * recognition isn't available (e.g. Firefox).
 */

const micBtn = document.getElementById("micBtn");
const statusEl = document.getElementById("status");
const heardEl = document.getElementById("heard");
const textInput = document.getElementById("textInput");
const askBtn = document.getElementById("askBtn");
const resumeInput = document.getElementById("resumeInput");
const resumeName = document.getElementById("resumeName");
const clearResume = document.getElementById("clearResume");
const resumeLabel = document.querySelector(".resume-label");
const answerEl = document.getElementById("answer");
const answerTitle = document.getElementById("answerTitle");
const answerMeta = document.getElementById("answerMeta");
const criteriaEl = document.getElementById("criteria");
const jobList = document.getElementById("jobList");
const replayBtn = document.getElementById("replayBtn");
const downloadBtn = document.getElementById("downloadBtn");

let lastSpoken = "";
let lastResults = [];
let lastQuery = "";

// ---------------------------------------------------------------- speech out
function speak(text) {
  if (!("speechSynthesis" in window) || !text) return;
  window.speechSynthesis.cancel();
  const u = new SpeechSynthesisUtterance(text);
  u.rate = 1.02;
  const voices = window.speechSynthesis.getVoices();
  const preferred = voices.find(v => /en[-_]IN/i.test(v.lang)) ||
                    voices.find(v => /^en/i.test(v.lang));
  if (preferred) u.voice = preferred;
  window.speechSynthesis.speak(u);
}

// ------------------------------------------------------------------ ask API
async function ask(query) {
  if (!query || !query.trim()) return;
  heardEl.textContent = `You asked: “${query}”`;
  statusEl.textContent = "Searching jobs…";

  const form = new FormData();
  form.append("q", query);
  if (resumeInput.files[0]) form.append("resume", resumeInput.files[0]);

  try {
    const res = await fetch("/api/search", { method: "POST", body: form });
    const data = await res.json();
    render(data);
    lastSpoken = data.spoken;
    lastResults = data.results || [];
    lastQuery = query;
    speak(data.spoken);
    statusEl.textContent = "Tap the mic and describe the job you want";
  } catch (err) {
    statusEl.textContent = "Something went wrong. Please try again.";
    console.error(err);
  }
}

function scoreClass(s) { return s >= 75 ? "good" : s >= 50 ? "mid" : "weak"; }

function render(data) {
  const p = data.parsed || {};
  const results = data.results || [];
  const roleLabel = p.title ? titleCase(p.title) : "matching";
  answerTitle.textContent = `${results.length} ${roleLabel} job${results.length === 1 ? "" : "s"} — best matches first`;

  const srcText = data.source === "live"
    ? `live · ${(data.sources_used || []).join(", ")}`
    : "sample data (live sources unreachable)";
  answerMeta.textContent =
    `Scanned ${data.count_considered} postings · ranked by relevancy · ${srcText}`;

  // Criteria chips — show what the bot understood.
  criteriaEl.innerHTML = "";
  addTag(`Role: <b>${escapeHtml(p.title ? titleCase(p.title) : "any")}</b>`);
  if (p.years != null) addTag(`Experience: <b>${p.years} yr${p.years === 1 ? "" : "s"}</b>`);
  if (p.company_type) addTag(`Company: <b>${escapeHtml(companyLabel(p.company_type))}</b>`);
  if (p.min_salary) addTag(`Min salary: <b>${formatSalary(p.min_salary)}</b>`);
  if (p.remote_only) addTag(`<b>Remote</b>`);
  for (const s of (p.skills || [])) addTag(escapeHtml(s), "skill");
  if (data.resume && data.resume.note) addTag(`📎 ${escapeHtml(data.resume.note)}`);

  // Job cards.
  jobList.innerHTML = "";
  if (!results.length) {
    const li = document.createElement("li");
    li.textContent = "No matching jobs found. Try a different title or add skills you've worked on.";
    jobList.appendChild(li);
  }
  results.forEach((r, idx) => jobList.appendChild(jobCard(r, idx)));

  downloadBtn.disabled = results.length === 0;
  answerEl.hidden = false;
}

function jobCard(r, idx) {
  const li = document.createElement("li");
  const sc = scoreClass(r.score);
  const sub = [];
  if (r.company_type_label && r.company_type_label !== "other")
    sub.push(`<span class="pill">${escapeHtml(r.company_type_label)}</span>`);
  if (r.location) sub.push(`<span class="pill">${escapeHtml(r.location)}</span>`);
  if (r.remote) sub.push(`<span class="pill">Remote</span>`);
  if (r.salary) sub.push(`<span class="pill">${escapeHtml(r.salary)}</span>`);

  const matched = (r.matched_skills || []).length
    ? `<div class="matched">Matched skills: <b>${r.matched_skills.map(escapeHtml).join("</b>, <b>")}</b></div>`
    : "";

  const applyBtn = r.apply_url
    ? `<a class="apply-link" href="${escapeAttr(r.apply_url)}" target="_blank" rel="noopener">Apply / View →</a>`
    : "";

  li.innerHTML = `
    <div class="score-badge">
      <div class="score-ring ${sc}">${r.score}</div>
      <div class="score-lbl">match</div>
    </div>
    <div class="job-info">
      <div class="job-title">${escapeHtml(r.title)}</div>
      <div class="job-company">${escapeHtml(r.company)}</div>
      <div class="job-sub">${sub.join("")}</div>
      ${matched}
      <div class="job-actions">
        ${applyBtn}
        <button class="breakdown-btn" data-idx="${idx}">Why this score?</button>
      </div>
      <div class="breakdown" id="bd-${idx}">${breakdownHtml(r.score_breakdown)}</div>
    </div>`;
  return li;
}

function breakdownHtml(bd) {
  if (!bd) return "";
  const maxes = { title: 40, skills: 35, experience: 12, company_type: 8, salary: 5 };
  const labels = { title: "Title", skills: "Skills", experience: "Experience", company_type: "Company type", salary: "Salary" };
  return Object.keys(maxes).map(k => {
    const val = bd[k] || 0;
    const pct = Math.round(100 * val / maxes[k]);
    return `<div class="bd-row">
      <span class="bd-label">${labels[k]}</span>
      <span class="bd-track"><span class="bd-bar" style="width:${pct}%;display:block"></span></span>
      <span>${val}/${maxes[k]}</span>
    </div>`;
  }).join("");
}

// ---------------------------------------------------------------- Excel
async function downloadExcel() {
  if (!lastResults.length) return;
  downloadBtn.disabled = true;
  const original = downloadBtn.textContent;
  downloadBtn.textContent = "Building…";
  try {
    const res = await fetch("/api/export", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ results: lastResults, query: lastQuery }),
    });
    if (!res.ok) throw new Error("export failed");
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "job_matches.xlsx";
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  } catch (err) {
    console.error(err);
    statusEl.textContent = "Couldn't build the Excel file. Please try again.";
  } finally {
    downloadBtn.textContent = original;
    downloadBtn.disabled = false;
  }
}

// -------------------------------------------------------------- helpers
function addTag(html, cls) {
  const span = document.createElement("span");
  span.className = "tag" + (cls ? " " + cls : "");
  span.innerHTML = html;
  criteriaEl.appendChild(span);
}
function titleCase(s) {
  return String(s).replace(/\b\w/g, c => c.toUpperCase());
}
function companyLabel(t) {
  return { startup: "startup", big4: "Big 4", bigtech: "big tech", enterprise: "enterprise / MNC" }[t] || t;
}
function formatSalary(n) {
  if (n >= 10000000) return `₹${(n / 10000000).toFixed(1)} Cr`;
  if (n >= 100000) return `₹${(n / 100000).toFixed(0)} L`;
  if (n >= 1000) return `${(n / 1000).toFixed(0)}k`;
  return String(n);
}
function escapeHtml(s) {
  return String(s == null ? "" : s).replace(/[&<>"']/g, c => (
    { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]
  ));
}
function escapeAttr(s) { return escapeHtml(s); }

// -------------------------------------------------------------- speech in
const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
let recognition = null;
let listening = false;

if (SR) {
  recognition = new SR();
  recognition.lang = "en-IN";
  recognition.interimResults = false;
  recognition.maxAlternatives = 1;

  recognition.onstart = () => {
    listening = true;
    micBtn.classList.add("listening");
    statusEl.textContent = "Listening… describe the job you want";
  };
  recognition.onresult = (e) => {
    const transcript = e.results[0][0].transcript;
    textInput.value = transcript;
    ask(transcript);
  };
  recognition.onerror = (e) => {
    statusEl.textContent = e.error === "not-allowed"
      ? "Microphone access denied. You can type instead."
      : "Didn't catch that. Try again or type your request.";
  };
  recognition.onend = () => {
    listening = false;
    micBtn.classList.remove("listening");
  };

  micBtn.addEventListener("click", () => {
    if (listening) { recognition.stop(); return; }
    window.speechSynthesis && window.speechSynthesis.cancel();
    try { recognition.start(); } catch (_) {}
  });
} else {
  const isFirefox = /firefox/i.test(navigator.userAgent);
  if (!window.isSecureContext) {
    statusEl.innerHTML = "🎙️ Voice needs a secure page. Open this at " +
      "<b>http://localhost:5000</b> (not an IP or file://) in Chrome or Edge. " +
      "You can type your request below for now.";
  } else if (isFirefox) {
    statusEl.innerHTML = "🎙️ Firefox doesn't support speech-to-text. " +
      "Open this in <b>Chrome or Edge</b> to talk to the bot — " +
      "or type your request below (answers are still read aloud).";
  } else {
    statusEl.textContent = "Voice input isn't supported in this browser — " +
      "try Chrome or Edge. You can type your request below.";
  }
  micBtn.addEventListener("click", () => textInput.focus());
}

// ----------------------------------------------------------------- wiring
askBtn.addEventListener("click", () => ask(textInput.value));
textInput.addEventListener("keydown", (e) => { if (e.key === "Enter") ask(textInput.value); });
replayBtn.addEventListener("click", () => speak(lastSpoken));
downloadBtn.addEventListener("click", downloadExcel);

resumeInput.addEventListener("change", () => {
  const f = resumeInput.files[0];
  if (f) {
    resumeName.textContent = f.name;
    resumeLabel.classList.add("has-file");
    clearResume.hidden = false;
  }
});
clearResume.addEventListener("click", () => {
  resumeInput.value = "";
  resumeName.textContent = "Attach resume (PDF / DOCX) — optional, sharpens your match score";
  resumeLabel.classList.remove("has-file");
  clearResume.hidden = true;
});

jobList.addEventListener("click", (e) => {
  const btn = e.target.closest(".breakdown-btn");
  if (!btn) return;
  const bd = document.getElementById("bd-" + btn.dataset.idx);
  if (bd) bd.classList.toggle("open");
});

document.querySelectorAll(".chip").forEach(chip => {
  chip.addEventListener("click", () => { textInput.value = chip.dataset.q; ask(chip.dataset.q); });
});

if ("speechSynthesis" in window) {
  window.speechSynthesis.onvoiceschanged = () => window.speechSynthesis.getVoices();
}
