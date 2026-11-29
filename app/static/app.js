"use strict";
const $ = (id) => document.getElementById(id);
const state = { page: 1, sortBy: "timestamp", order: "desc", pages: 1 };

const store = {
  get(k) { try { return sessionStorage.getItem(k) || ""; } catch { return ""; } },
  set(k, v) { try { sessionStorage.setItem(k, v); } catch { /* ignore */ } },
};

function params(extra = {}) {
  const p = new URLSearchParams();
  if ($("q").value.trim()) p.set("q", $("q").value.trim());
  if ($("source").value) p.set("source", $("source").value);
  // datetime-local -> UTC ISO
  for (const [id, name] of [["from", "from"], ["to", "to"]]) {
    if ($(id).value) p.set(name, new Date($(id).value).toISOString());
  }
  document.querySelectorAll("input[name=level]:checked").forEach((c) => p.append("level", c.value));
  p.set("sort_by", state.sortBy);
  p.set("order", state.order);
  for (const [k, v] of Object.entries(extra)) p.set(k, v);
  return p;
}

async function api(path, opts = {}) {
  const headers = Object.assign({ "X-API-Key": $("apiKey").value }, opts.headers || {});
  const resp = await fetch(path, Object.assign({}, opts, { headers }));
  if (!resp.ok) {
    let detail = resp.statusText;
    try { const j = await resp.json(); detail = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail); } catch { /* not json */ }
    const err = new Error(`${resp.status}: ${detail}`);
    err.status = resp.status;
    throw err;
  }
  return resp;
}

function setStatus(text, isError = false) {
  const el = $("status");
  el.textContent = text;
  el.className = isError ? "error" : "";
}

function cell(tag, text, cls) {
  const el = document.createElement(tag);
  el.textContent = text;           // textContent: захист від XSS у вмісті логів
  if (cls) el.className = cls;
  return el;
}

function render(data) {
  const body = $("rows");
  body.replaceChildren();
  for (const item of data.items) {
    const tr = document.createElement("tr");
    tr.className = "row";
    const badge = cell("span", item.level, "badge " + item.level);
    const lv = document.createElement("td");
    lv.append(badge);
    tr.append(cell("td", new Date(item.timestamp).toLocaleString("uk-UA"), "ts"), lv,
              cell("td", item.source), cell("td", item.message, "msg"));
    tr.addEventListener("click", () => toggleDetail(tr, item));
    body.append(tr);
  }
  state.pages = data.pages;
  $("pageInfo").textContent = `Сторінка ${data.page} з ${data.pages} · записів: ${data.total}`;
  $("prev").disabled = data.page <= 1;
  $("next").disabled = data.page >= data.pages;
  setStatus(data.total ? "" : "Нічого не знайдено");
  document.querySelectorAll("th[data-sort]").forEach((th) => {
    th.classList.remove("asc", "desc");
    if (th.dataset.sort === state.sortBy) th.classList.add(state.order);
  });
}

function toggleDetail(tr, item) {
  const next = tr.nextElementSibling;
  if (next && next.classList.contains("detail")) { next.remove(); return; }
  const d = document.createElement("tr");
  d.className = "detail";
  const td = document.createElement("td");
  td.colSpan = 4;
  const pre = document.createElement("pre");
  pre.textContent = JSON.stringify({ id: item.id, attributes: item.attributes, raw: item.raw }, null, 2);
  td.append(pre);
  d.append(td);
  tr.after(d);
}

async function load() {
  try {
    const resp = await api("/api/v1/logs?" + params({ page: state.page, page_size: $("pageSize").value }));
    render(await resp.json());
  } catch (e) {
    $("rows").replaceChildren();
    setStatus(e.status === 401 ? "Введіть дійсний API-ключ для перегляду" : e.message, true);
  }
}

async function loadSources() {
  try {
    const { sources } = await (await api("/api/v1/sources")).json();
    const sel = $("source"), keep = sel.value;
    sel.replaceChildren(new Option("усі", ""), ...sources.map((s) => new Option(s, s)));
    sel.value = keep;
  } catch { /* ключ ще не введено */ }
}

async function exportAs(format) {
  try {
    const resp = await api("/api/v1/logs/export?" + params({ format }));
    const blob = await resp.blob();
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `logs.${format}`;
    a.click();
    URL.revokeObjectURL(a.href);
  } catch (e) { setStatus("Експорт не вдався — " + e.message, true); }
}

async function checkHealth() {
  const el = $("health");
  try { const r = await fetch("/health"); el.className = "health " + (r.ok ? "up" : "down"); }
  catch { el.className = "health down"; }
}

$("filters").addEventListener("submit", (e) => { e.preventDefault(); state.page = 1; load(); });
$("reset").addEventListener("click", () => setTimeout(() => { state.page = 1; load(); }));
$("exportCsv").addEventListener("click", () => exportAs("csv"));
$("exportJson").addEventListener("click", () => exportAs("json"));
$("prev").addEventListener("click", () => { if (state.page > 1) { state.page--; load(); } });
$("next").addEventListener("click", () => { if (state.page < state.pages) { state.page++; load(); } });
$("pageSize").addEventListener("change", () => { state.page = 1; load(); });
$("saveKey").addEventListener("click", () => { store.set("readKey", $("apiKey").value); loadSources(); load(); });
document.querySelectorAll("th[data-sort]").forEach((th) => th.addEventListener("click", () => {
  if (state.sortBy === th.dataset.sort) state.order = state.order === "asc" ? "desc" : "asc";
  else { state.sortBy = th.dataset.sort; state.order = "asc"; }
  state.page = 1; load();
}));

$("importForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const out = $("importResult");
  out.hidden = false;
  out.textContent = "Імпорт…";
  const fd = new FormData();
  fd.append("file", $("file").files[0]);
  fd.append("format", $("importFormat").value);
  if ($("importSource").value.trim()) fd.append("source", $("importSource").value.trim());
  try {
    const resp = await fetch("/api/v1/import", { method: "POST", body: fd,
      headers: { "X-API-Key": $("ingestKey").value } });
    out.textContent = JSON.stringify(await resp.json(), null, 2);
    if (resp.ok) { loadSources(); load(); }
  } catch (err) { out.textContent = "Помилка: " + err.message; }
});

$("apiKey").value = store.get("readKey");
checkHealth(); setInterval(checkHealth, 15000);
loadSources(); load();
