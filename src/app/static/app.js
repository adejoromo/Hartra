"use strict";
let S = {};
const $ = (s) => document.querySelector(s);
const t = (k) => S[k] || k;
let LANG = localStorage.getItem("hartra.lang") || "en";
// Backend labels (categories, states, flags) are translated when a key exists; otherwise shown as sent.
const lbl = (prefix, v) => (S[prefix + v] ? S[prefix + v] : v);
const STATE_KEY = { "likely qualifies": "state.qualifies", "likely does not qualify": "state.not", "confirm with the tax office": "state.confirm" };
const ISSUE_KEY = { "needs an owner answer": "issue.needs_answer", "no receipt above the receipt limit": "issue.no_receipt", "cash entry with no third-party record": "issue.cash_no_record" };
const TX_FILTERS = [
  { id: "all", key: "tx.filter_all" },
  { id: "review", key: "tx.filter_review" },
  { id: "in", key: "tx.filter_in" },
  { id: "out", key: "tx.filter_out" },
];
const stateText = (v) => t(STATE_KEY[v] || v);
const issueText = (v) => t(ISSUE_KEY[v] || v);
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const inlineMarkdown = (text) => {
  const links = [];
  text = text.replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, (_match, label, url) => {
    const token = `\u0000${links.length}\u0000`;
    links.push(`<a href="${url}" target="_blank" rel="noopener noreferrer">${label}</a>`);
    return token;
  });
  text = text
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/__(.+?)__/g, "<strong>$1</strong>")
    .replace(/(^|[^*])\*([^*\n]+)\*(?!\*)/g, "$1<em>$2</em>")
    .replace(/(^|[^_])_([^_\n]+)_(?!_)/g, "$1<em>$2</em>");
  return text.replace(/\u0000(\d+)\u0000/g, (_match, index) => links[Number(index)]);
};

function markdownTableCells(line) {
  const source = line.trim();
  const cells = [];
  let cell = "";
  for (let i = 0; i < source.length; i += 1) {
    if (source[i] === "\\" && source[i + 1] === "|") {
      cell += "|";
      i += 1;
    } else if (source[i] === "|") {
      cells.push(cell.trim());
      cell = "";
    } else {
      cell += source[i];
    }
  }
  cells.push(cell.trim());
  if (source.startsWith("|")) cells.shift();
  if (source.endsWith("|") && !source.endsWith("\\|")) cells.pop();
  return cells;
}

function markdownTableAlignment(line) {
  const cells = markdownTableCells(line);
  if (!cells.length || !cells.every((cell) => /^:?-{3,}:?$/.test(cell))) return null;
  return cells.map((cell) => cell.startsWith(":") && cell.endsWith(":")
    ? "center" : cell.endsWith(":") ? "right" : "left");
}

function renderMarkdown(markdown) {
  const lines = esc(markdown).replace(/\r\n?/g, "\n").split("\n");
  const html = [];
  let paragraph = [];
  let list = "";
  const flushParagraph = () => {
    if (paragraph.length) html.push(`<p>${inlineMarkdown(paragraph.join(" "))}</p>`);
    paragraph = [];
  };
  const closeList = () => {
    if (list) html.push(`</${list}>`);
    list = "";
  };
  for (let i = 0; i < lines.length; i += 1) {
    const line = lines[i];
    const heading = line.match(/^\s{0,3}(#{1,3})\s+(.+?)\s*#*\s*$/);
    const unordered = line.match(/^\s*[-*+]\s+(.+)$/);
    const ordered = line.match(/^\s*\d+[.)]\s+(.+)$/);
    const alignments = i + 1 < lines.length ? markdownTableAlignment(lines[i + 1]) : null;
    if (line.includes("|") && alignments) {
      flushParagraph();
      closeList();
      const headers = markdownTableCells(line);
      if (headers.length === alignments.length) {
        const rows = [];
        let rowIndex = i + 2;
        while (rowIndex < lines.length && lines[rowIndex].trim() && lines[rowIndex].includes("|")) {
          rows.push(markdownTableCells(lines[rowIndex]));
          rowIndex += 1;
        }
        html.push('<div class="markdown-table-wrap"><table><thead><tr>');
        headers.forEach((header, index) => {
          html.push(`<th scope="col" class="align-${alignments[index]}">${inlineMarkdown(header)}</th>`);
        });
        html.push("</tr></thead><tbody>");
        rows.forEach((row) => {
          html.push("<tr>");
          headers.forEach((_header, index) => {
            html.push(`<td class="align-${alignments[index]}">${inlineMarkdown(row[index] || "")}</td>`);
          });
          html.push("</tr>");
        });
        html.push("</tbody></table></div>");
        i = rowIndex - 1;
      } else {
        paragraph.push(line.trim());
      }
    } else if (!line.trim()) {
      flushParagraph();
      closeList();
    } else if (heading) {
      flushParagraph();
      closeList();
      const level = heading[1].length;
      html.push(`<h${level}>${inlineMarkdown(heading[2])}</h${level}>`);
    } else if (unordered || ordered) {
      flushParagraph();
      const nextList = unordered ? "ul" : "ol";
      if (list !== nextList) {
        closeList();
        html.push(`<${nextList}>`);
        list = nextList;
      }
      html.push(`<li>${inlineMarkdown((unordered || ordered)[1])}</li>`);
    } else if (/^\s*([-*_])\s*\1\s*\1\s*$/.test(line)) {
      flushParagraph();
      closeList();
      html.push("<hr>");
    } else {
      closeList();
      paragraph.push(line.trim());
    }
  }
  flushParagraph();
  closeList();
  return html.join("");
}
let txRows = [];
let txFilter = "all";
let txSearch = "";

async function api(path, opts) {
  const r = await fetch(path, opts);
  const body = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(body.detail || t("err.generic"));
  return body;
}
const post = (path, data) => api(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data || {}) });

function applyStrings() {
  document.querySelectorAll("[data-i]").forEach((el) => { el.textContent = t(el.dataset.i); });
}

function show(tab) {
  document.querySelectorAll(".screen").forEach((s) => s.classList.toggle("active", s.id === tab));
  document.querySelectorAll("nav button").forEach((b) => b.classList.toggle("on", b.dataset.tab === tab));
  ({ sync: loadState, transactions: loadTx, flagged: loadFlagged, estimate: loadEstimate, approval: loadApproval })[tab]();
}

async function busy(btn, fn) {
  const status = $("#sync-status");
  document.querySelectorAll("button").forEach((b) => (b.disabled = true));
  status.textContent = t("sync.running");
  try { return await fn(); }
  catch (e) { status.textContent = e.message; }
  finally { document.querySelectorAll("button").forEach((b) => (b.disabled = false)); }
}

async function loadState() {
  const s = await api("/api/state");
  $("#sync-counts").textContent = `${s.transactions} ${t("sync.transactions")}; ${s.waiting_for_owner} ${t("sync.waiting")}; ${s.new_at_bank} ${t("sync.at_bank")}`;
}

function syncText(r) {
  return `${t("sync.done")} ${r.intake.added} ${t("sync.added")}, ${r.intake.skipped} ${t("sync.skipped")}.`;
}

async function loadTx() {
  txRows = await api("/api/transactions");
  renderTx();
}

function isNeedsReview(x) { return x.category === "ask_owner" || x.flags.length > 0; }

function renderTx() {
  const counts = {
    all: txRows.length,
    review: txRows.filter(isNeedsReview).length,
    in: txRows.filter((x) => x.direction === "in").length,
    out: txRows.filter((x) => x.direction === "out").length,
  };
  $("#tx-summary").innerHTML = TX_FILTERS.map((f) => `
    <button class="summary-card ${txFilter === f.id ? "selected" : ""}" data-tx-filter="${f.id}"
      aria-pressed="${txFilter === f.id}">
      <span>${esc(t(f.key))}</span><strong>${counts[f.id]}</strong>
      <small>${esc(t("tx.tap_to_filter"))}</small>
    </button>`).join("");
  $("#tx-filters").innerHTML = TX_FILTERS.map((f) => `
    <button class="filter-chip ${txFilter === f.id ? "selected" : ""}" data-tx-filter="${f.id}"
      aria-pressed="${txFilter === f.id}">${esc(t(f.key))}<span>${counts[f.id]}</span></button>`).join("");

  const query = txSearch.trim().toLowerCase();
  const rows = txRows.filter((x) => {
    const filterMatch = txFilter === "all" ||
      (txFilter === "review" ? isNeedsReview(x) : x.direction === txFilter);
    const searchText = [x.id, x.counterparty, x.narration, x.category, x.reason, x.date]
      .filter(Boolean).join(" ").toLowerCase();
    return filterMatch && (!query || searchText.includes(query));
  });
  $("#tx-result-count").textContent = `${rows.length} ${t(rows.length === 1 ? "tx.result_one" : "tx.results")}`;
  $("#tx-list").innerHTML = rows.length ? rows.map((x) => `
    <div class="card ${x.category === "ask_owner" ? "ask" : ""}">
      <div class="row"><strong>${esc(x.counterparty || "-")}</strong><span>${esc(x.amount)}</span></div>
      <div class="muted"><strong>${esc(x.id)}</strong> · ${esc(x.date)} · ${esc(x.direction === "in" ? t("tx.in") : t("tx.out"))} · ${esc(x.source)}${x.narration ? " · " + esc(x.narration) : ""}</div>
      <div><span class="badge ${x.category === "ask_owner" ? "warn" : "ok"}">${esc(x.category === "ask_owner" ? t("tx.ask") : lbl("cat.", x.category))}</span>
      ${x.flags.map((f) => `<span class="badge warn">${esc(issueText(f))}</span>`).join("")}</div>
      <div class="muted">${esc(t("tx.reason"))}: ${esc(x.reason || "")}</div>
    </div>`).join("") : `<p class="empty-state">${t(txRows.length ? "tx.no_matches" : "tx.empty")}</p>`;
}

async function loadFlagged() {
  const f = await api("/api/flagged");
  let html = "";
  if (!f.questions.length && !f.evidence.length) html = `<p>${t("flag.none")}</p>`;
  if (f.questions.length) {
    html += `<h3>${t("flag.questions")} (${f.questions.length})</h3>` + f.questions.map((q) => `
      <div class="card ask">
        <div class="row"><strong>${esc(q.counterparty || "-")}</strong><span>${esc(q.amount)}</span></div>
        <div class="muted"><strong>${esc(q.transaction_id)}</strong> · ${esc(q.date)} · ${esc(q.direction === "in" ? t("tx.in") : t("tx.out"))}${q.narration ? " · " + esc(q.narration) : ""}</div>
        <div class="muted">${esc(t("flag.why"))}: ${esc(q.why)}</div>
        ${q.options.map((o) => `<button data-answer="${esc(o)}" data-tx="${esc(q.transaction_id)}">${t("answer." + o)}</button>`).join("")}
      </div>`).join("");
  }
  if (f.evidence.length) {
    html += `<h3>${t("flag.evidence")} (${f.evidence.length})</h3>` + f.evidence.map((e) => `
      <div class="card">
        <div class="row"><strong>${esc(e.counterparty || "-")}</strong><span>${esc(e.amount)}</span></div>
        <div class="muted"><strong>${esc(e.id)}</strong> · ${esc(e.date)} ${esc(e.narration || "")}</div>
        ${e.issues.map((i) => `<span class="badge warn">${esc(issueText(i))}</span>`).join("")}
        <label>${t("flag.upload")}<input type="file" accept="image/*,.pdf" data-receipt="${esc(e.id)}"></label>
        <label>${t("flag.note")}<input type="text" data-notefor="${esc(e.id)}"></label>
        <button data-savenote="${esc(e.id)}">${t("flag.note_save")}</button>
      </div>`).join("");
  }
  $("#flag-body").innerHTML = html;
}

function money(label, v) { return `<div class="row"><span>${t(label)}</span><strong>${esc(v)}</strong></div>`; }

async function loadEstimate() {
  const d = await api("/api/estimate");
  const e = d.estimate;
  const stateCls = e.threshold_state === "likely qualifies" ? "ok" : "confirm";
  let html = `<div class="card"><h3>${t("est.threshold")}</h3>
      <span class="badge ${stateCls}">${esc(stateText(e.threshold_state))}</span>
      <p class="muted">${esc(t("est.reasons"))}:</p><ul>${e.threshold_reasons.map((r) => `<li>${esc(r)}</li>`).join("")}</ul>
      ${e.threshold_versions.map((v) => `<div class="muted">${esc(v.rule)}: ${esc(v.turnover_limit)}${v.fixed_assets_limit ? " / " + esc(v.fixed_assets_limit) : ""} (${esc(v.turnover_result)}, ${esc(v.fixed_assets_result)})</div>`).join("")}
      ${d.needs_confirmation ? `<p class="badge confirm">${t("banner.confirm")}</p>` : ""}</div>
    <div class="card">${money("est.turnover", e.turnover)}${money("est.waiting", e.turnover_waiting_on_owner_answers)}
      ${money("est.annualised", e.annualised_turnover)}${money("est.annualised_if", e.annualised_turnover_if_waiting_items_are_sales)}
      ${money("est.fixed_assets", e.fixed_assets)}${money("est.expenses", e.expenses)}${money("est.net", e.net_position)}
      <div class="muted">${esc(e.annualisation_note)}</div>
      <div class="muted">${esc(t("est.tax"))}: ${esc(e.estimated_tax)}</div></div>
    <div class="card"><div class="row"><span>${t("est.completeness")}</span><strong>${esc(e.completeness_score)}</strong></div>
      <div class="bar"><div style="width:${parseInt(e.completeness_score, 10) || 0}%"></div></div>
      <div class="muted">${t("est.attention")}: ${esc(e.items_needing_attention)}</div></div>
    <h3>${t("est.rules")}</h3>` + d.rules.map((r) => `
    <div class="card"><strong>${esc(r.title)}</strong>
      <p>${esc(r.text)}</p>
      <blockquote>${esc(r.quote)}</blockquote>
      <div class="muted">${t("est.source")}: ${esc(r.source_file)}<br>${t("est.section")}: ${esc(r.section)}<br>${t("est.effective")}: ${esc(r.effective_date)}<br>${esc(r.version)}</div>
      <span class="badge confirm">${esc(r.status)}</span> <span class="muted">${t("est.confirm_with")}: ${esc(r.confirm_with)}</span>
      <div class="muted">${t("banner.confirm")}</div></div>`).join("");
  if (d.gaps.length) html += `<h3>${t("est.gaps")}</h3>` + d.gaps.map((g) => `<div class="card"><span class="badge warn">${esc(g.id)}</span> ${esc(g.title)}<div class="muted">${esc(g.status)}</div></div>`).join("");
  html += `<p class="banner sim">${t("banner.simulated")}</p><p class="banner guide">${t("banner.guidance")}</p>`;
  $("#est-body").innerHTML = html;
}

async function loadShare() {
  const st = await api("/api/auditor/status");
  const b = $("#btn-share");
  b.textContent = t(st.shared ? "aud.share_on" : "aud.share_off");
  b.dataset.shared = st.shared ? "1" : "";
  b.className = st.shared ? "primary" : "";
}

async function loadApproval() {
  loadShare();
  const a = await api("/api/approvals");
  let html = `<h3>${t("appr.pending")}</h3>`;
  html += a.pending.length ? a.pending.map((p) => `
    <div class="card ask"><strong>${esc(p.kind)}</strong>: ${esc(p.subject)}
      <div><button class="primary" data-approve-kind="${esc(p.kind)}" data-approve-subject="${esc(p.subject)}">${t("appr.button")}</button></div></div>`).join("") : `<p>${t("appr.none")}</p>`;
  html += `<h3>${t("appr.drafts")}</h3>`;
  html += a.drafts.length ? a.drafts.map((d) => `
    <div class="card"><span class="badge ${d.status === "sent" ? "ok" : "warn"}">${d.status === "sent" ? t("appr.sent") : t("appr.draft_status")}</span>
      <div class="muted">${t("appr.office")}: ${esc(d.office)}</div><strong>${esc(d.subject)}</strong><pre>${esc(d.body)}</pre>
      ${d.status === "drafted" ? `<button class="primary" data-send="${d.id}">${t("appr.send")}</button>` : ""}</div>`).join("") : `<p>${t("appr.no_drafts")}</p>`;
  $("#appr-body").innerHTML = html;
}

document.addEventListener("click", async (ev) => {
  const b = ev.target.closest("button");
  if (!b) return;
  if (b.dataset.closeDialog) {
    document.getElementById(b.dataset.closeDialog).close();
    return;
  }
  if (b.dataset.tab) {
    const dialog = b.closest("dialog");
    if (dialog && dialog.open) dialog.close();
    return show(b.dataset.tab);
  }
  if (b.dataset.txFilter) {
    txFilter = b.dataset.txFilter;
    renderTx();
    return;
  }
  try {
    if (b.dataset.answer) { await post("/api/answer", { transaction_id: b.dataset.tx, answer: b.dataset.answer }); loadFlagged(); }
    else if (b.dataset.savenote) {
      const input = document.querySelector(`[data-notefor="${CSS.escape(b.dataset.savenote)}"]`);
      await post("/api/note", { transaction_id: b.dataset.savenote, note: input.value }); loadFlagged();
    } else if (b.dataset.send) {
      await post(`/api/drafts/${b.dataset.send}/send`); loadApproval();
    } else if (b.dataset.approveKind) {
      await post("/api/approve", { kind: b.dataset.approveKind, subject: b.dataset.approveSubject });
      loadApproval(); alert(t("appr.after"));
    }
  } catch (e) { alert(e.message); }
});

$("#tx-search").addEventListener("input", (e) => {
  txSearch = e.target.value;
  renderTx();
});

document.addEventListener("change", async (ev) => {
  const el = ev.target;
  if (!el.dataset.receipt || !el.files.length) return;
  const fd = new FormData();
  fd.append("transaction_id", el.dataset.receipt);
  fd.append("file", el.files[0]);
  try { await api("/api/receipt", { method: "POST", body: fd }); loadFlagged(); } catch (e) { alert(e.message); }
});

$("#btn-sync").onclick = (e) => busy(e.target, async () => { $("#sync-status").textContent = syncText(await post("/api/sync")); loadState(); });
$("#btn-simulate").onclick = (e) => busy(e.target, async () => { const r = await post("/api/simulate"); $("#sync-status").textContent = r.already_released ? t("sync.already") : t("sync.released"); loadState(); });
$("#btn-run").onclick = async () => {
  const dialog = $("#daily-check-dialog");
  const status = $("#daily-check-status");
  const summary = $("#agent-summary");
  const button = $("#btn-run");
  status.textContent = t("sync.running");
  $("#agent-text").textContent = "";
  summary.classList.add("hidden");
  dialog.showModal();
  button.disabled = true;
  try {
    const r = await post("/api/agent/run", { lang: LANG });
    status.textContent = t("sync.done");
    $("#agent-text").innerHTML = renderMarkdown(r.summary);
    summary.classList.remove("hidden");
    loadState();
  } catch (err) {
    status.textContent = err.message;
  } finally {
    button.disabled = false;
  }
};
$("#btn-refresh").onclick = loadEstimate;
$("#btn-manual-add").onclick = () => {
  const form = $("#cash-form");
  form.reset();
  $("#cash-status").textContent = "";
  $("#cash-dialog").showModal();
  form.querySelector('input[name="date"]').focus();
};
$("#btn-share").onclick = async (e) => {
  try { await post("/api/auditor/share", { enabled: !e.target.dataset.shared }); loadShare(); }
  catch (err) { alert(err.message); }
};
$("#cash-form").onsubmit = async (e) => {
  e.preventDefault();
  const f = Object.fromEntries(new FormData(e.target));
  try {
    await post("/api/cash", f);
    e.target.reset();
    $("#cash-dialog").close();
    $("#sync-status").textContent = t("sync.done");
    loadState();
    show("transactions");
  }
  catch (err) { $("#cash-status").textContent = err.message; }
};

async function setLang(lang) {
  LANG = lang;
  localStorage.setItem("hartra.lang", lang);
  S = await api(`/i18n/${lang}.json`);  // missing strings already fall back to English on the server
  document.documentElement.lang = lang;
  $("#lang").value = lang;
  $("#draft-note").classList.toggle("hidden", lang === "en");
  applyStrings();
  const on = document.querySelector("nav button.on");
  show(on ? on.dataset.tab : "sync");
}
$("#lang").onchange = (e) => setLang(e.target.value);

(async () => { await setLang(LANG); })();
