const form = document.querySelector("#searchForm");
const queryInput = document.querySelector("#query");
const daysSelect = document.querySelector("#days");
const perPageSelect = document.querySelector("#perPage");
const resultsEl = document.querySelector("#results");
const statusEl = document.querySelector("#status");
const countEl = document.querySelector("#count");
const windowEl = document.querySelector("#window");
const timestampEl = document.querySelector("#timestamp");

const scoreCache = new Map();
const scoreQueue = [];
let activeScores = 0;
const MAX_CONCURRENT_SCORES = 2;

const typeMap = {
  RULE: "Rule",
  PROPOSED_RULE: "Proposed Rule",
  NOTICE: "Notice",
  PRESIDENTIAL_DOCUMENT: "Presidential Document",
};

function escapeHtml(value) {
  return String(value || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/\"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function setStatus(text, isError = false) {
  statusEl.textContent = text;
  statusEl.style.background = isError
    ? "rgba(153, 0, 0, 0.15)"
    : "rgba(201, 162, 39, 0.18)";
}

function formatDate(value) {
  if (!value) return "—";
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return value;
  return d.toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
  });
}

function formatType(value) {
  if (!value) return "Update";
  return typeMap[value] || value.replace(/_/g, " ").toLowerCase();
}

function excerptFrom(item) {
  if (item.abstract) return item.abstract;
  if (Array.isArray(item.excerpts) && item.excerpts.length > 0) {
    return item.excerpts[0];
  }
  return "No abstract provided. Open the document for full details.";
}

function abstractForScore(item) {
  if (item.abstract) return item.abstract;
  if (Array.isArray(item.excerpts) && item.excerpts.length > 0) {
    return item.excerpts[0];
  }
  return "";
}

function agenciesFrom(item) {
  if (!Array.isArray(item.agencies)) return "";
  const names = item.agencies.map((a) => a.name).filter(Boolean);
  return [...new Set(names)].join(" • ");
}

function scoreColor(score) {
  const t = (score - 1) / 9;
  const start = { r: 14, g: 74, b: 154 }; // saturated blue
  const end = { r: 175, g: 0, b: 0 }; // saturated red
  const r = Math.round(start.r + (end.r - start.r) * t);
  const g = Math.round(start.g + (end.g - start.g) * t);
  const b = Math.round(start.b + (end.b - start.b) * t);
  const a = 0.12 + t * 0.22;
  return { r, g, b, a };
}

function applyScoreStyle(card, score) {
  const { r, g, b, a } = scoreColor(score);
  card.style.background = `linear-gradient(135deg, rgba(${r}, ${g}, ${b}, ${a}), rgba(255, 255, 255, 0.95) 72%)`;
  card.style.borderColor = `rgba(${r}, ${g}, ${b}, 0.35)`;
}

function enqueueScore(task) {
  scoreQueue.push(task);
  runScoreQueue();
}

function runScoreQueue() {
  if (activeScores >= MAX_CONCURRENT_SCORES || scoreQueue.length === 0) return;
  const task = scoreQueue.shift();
  activeScores += 1;
  task()
    .catch(() => {})
    .finally(() => {
      activeScores -= 1;
      runScoreQueue();
    });
}

async function scoreItem(item, card) {
  const key = item.document_number || item.title || Math.random().toString(36);
  const scoreEl = card.querySelector("[data-score]");
  const justificationEl = card.querySelector("[data-justification]");

  if (scoreCache.has(key)) {
    const cached = scoreCache.get(key);
    scoreEl.textContent = cached.score;
    justificationEl.textContent = cached.justification;
    applyScoreStyle(card, cached.score);
    return;
  }

  const payload = {
    title: item.title || "",
    abstract: abstractForScore(item),
    document_number: item.document_number || "",
  };

  try {
    const resp = await fetch("/api/score", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!resp.ok) throw new Error(`Score request failed (${resp.status})`);
    const data = await resp.json();
    if (!data || typeof data.score !== "number") {
      throw new Error("Score unavailable");
    }
    scoreCache.set(key, data);
    scoreEl.textContent = data.score;
    justificationEl.textContent = data.justification || "No justification provided.";
    applyScoreStyle(card, data.score);
  } catch (err) {
    scoreEl.textContent = "—";
    justificationEl.textContent = "Ideology score unavailable.";
  }
}

function renderResults(items) {
  resultsEl.innerHTML = "";
  if (!items.length) {
    resultsEl.innerHTML = `<div class="card" style="--i:0">
      <h3>No results found.</h3>
      <p>Try widening the date range or adjusting your search terms.</p>
    </div>`;
    return;
  }

  items.forEach((item, idx) => {
    const card = document.createElement("article");
    card.className = "card";
    card.style.setProperty("--i", idx.toString());

    const agencies = escapeHtml(agenciesFrom(item));
    const excerpt = escapeHtml(excerptFrom(item));
    const typeLabel = formatType(item.type);
    const title = escapeHtml(item.title || "Untitled");
    const docNumber = escapeHtml(item.document_number || "—");

    card.innerHTML = `
      <div class="meta">
        <span class="badge">${typeLabel}</span>
        <span>${formatDate(item.publication_date)}</span>
        <span>Doc. ${docNumber}</span>
      </div>
      <h3>${title}</h3>
      <p>${excerpt}</p>
      <div class="score-row">
        <span class="score-label">Ideology score</span>
        <span class="score-value" data-score>…</span>
      </div>
      <p class="justification" data-justification>Scoring in progress…</p>
      ${agencies ? `<div class="meta">${agencies}</div>` : ""}
      <div class="links">
        ${item.html_url ? `<a href="${item.html_url}" target="_blank" rel="noopener">Open on Federal Register</a>` : ""}
        ${item.pdf_url ? `<a href="${item.pdf_url}" target="_blank" rel="noopener">Download PDF</a>` : ""}
      </div>
    `;

    resultsEl.appendChild(card);
    enqueueScore(() => scoreItem(item, card));
  });
}

async function fetchResults() {
  const query = queryInput.value.trim() || "artificial intelligence";
  const days = daysSelect.value;
  const perPage = perPageSelect.value;

  setStatus("Fetching updates…");

  try {
    const resp = await fetch(
      `/api/fr?q=${encodeURIComponent(query)}&days=${days}&per_page=${perPage}`
    );
    if (!resp.ok) throw new Error(`Request failed (${resp.status})`);
    const data = await resp.json();
    const items = data.results || [];

    countEl.textContent = data.count ?? items.length;
    windowEl.textContent = `Past ${days} days`;
    timestampEl.textContent = `Updated ${new Date().toLocaleString("en-US")}`;
    setStatus("Live from the Federal Register");

    renderResults(items);
  } catch (err) {
    setStatus("Unable to fetch data", true);
    resultsEl.innerHTML = `<div class="card" style="--i:0">
      <h3>We hit a snag.</h3>
      <p>${err.message}</p>
    </div>`;
  }
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  fetchResults();
});

fetchResults();
