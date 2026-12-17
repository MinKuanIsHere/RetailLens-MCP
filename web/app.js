const COMPARE = ["emp_n1", "mgr_n1n2", "rm_north", "acct_hq"];
let accounts = [];
let current = "mgr_n1n2";
const DEPT_LABEL = { ops: "營運部", sales: "銷售部", fin: "財務部" };

const $ = (s, el = document) => el.querySelector(s);
const el = (tag, cls, text) => {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined) e.textContent = text;
  return e;
};
const mode = () => $("input[name=mode]:checked").value;

async function init() {
  accounts = await (await fetch("/api/accounts")).json();
  renderAccountBar();
  renderPanes();
  document.querySelectorAll("input[name=mode]").forEach(r => r.addEventListener("change", () => { renderAccountBar(); renderPanes(); }));
  $("#ask").addEventListener("submit", e => { e.preventDefault(); askAll($("#q").value.trim()); });
  document.querySelectorAll(".presets button").forEach(b => b.addEventListener("click", () => {
    $(`input[name=mode][value=${b.dataset.compare ? "compare" : "single"}]`).checked = true;
    if (b.dataset.u) current = b.dataset.u;
    renderAccountBar(); renderPanes();
    $("#q").value = b.dataset.q;
    askAll(b.dataset.q);
  }));
}

function renderAccountBar() {
  const bar = $("#accountBar");
  bar.replaceChildren();
  if (mode() === "compare") {
    bar.append(el("span", "", `並排帳號：${COMPARE.join("、")}`));
    return;
  }
  for (const a of accounts) {
    const b = el("button", "acct" + (a.user_id === current ? " on" : ""), `${a.user_id}（${a.label}）`);
    b.onclick = () => { current = a.user_id; renderAccountBar(); renderPanes(); };
    bar.append(b);
  }
}

function renderPanes() {
  const users = mode() === "compare" ? COMPARE : [current];
  const panes = $("#panes");
  panes.className = "n" + users.length;
  panes.replaceChildren();
  for (const u of users) {
    const pane = $("#paneTpl").content.firstElementChild.cloneNode(true);
    pane.dataset.user = u;
    const a = accounts.find(x => x.user_id === u);
    $(".who", pane).textContent = `${u} · ${a.label}`;
    panes.append(pane);
    fetch(`/api/tools?user=${u}`).then(r => r.json()).then(tools => {
      const box = $(".toolsList", pane);
      box.append("可用工具（tools/list）：");
      tools.forEach(t => box.append(el("code", "", t)));
    });
  }
}

function askAll(q) {
  if (!q) return;
  document.querySelectorAll(".pane").forEach(p => ask(p, q));
}

function ask(pane, q) {
  const chat = $(".chat", pane), trace = $(".trace", pane);
  chat.append(el("div", "msg user", q));
  const thinking = el("div", "msg bot", "思考中…");
  chat.append(thinking);
  const calls = {};
  const es = new EventSource(`/api/chat?user=${encodeURIComponent(pane.dataset.user)}&q=${encodeURIComponent(q)}`);
  es.onmessage = m => {
    const ev = JSON.parse(m.data);
    if (ev.type === "tool_call") {
      const box = el("div", "call pending");
      box.append(el("div", "name", ev.department ? `${DEPT_LABEL[ev.department] || ev.department} MCP · ${ev.name}` : ev.name));
      box.append(el("pre", "", "參數 " + JSON.stringify(ev.input, null, 1)));
      trace.append(box);
      calls[ev.id] = box;
    } else if (ev.type === "tool_result") {
      renderResult(calls[ev.id] || trace.appendChild(el("div", "call")), ev);
    } else if (ev.type === "done") {
      thinking.textContent = ev.answer || "(無回答)";
    } else if (ev.type === "error") {
      thinking.className = "msg err";
      thinking.textContent = ev.message;
    }
  };
  es.addEventListener("end", () => es.close());
  es.onerror = () => es.close();
}

function renderResult(box, ev) {
  box.classList.remove("pending");
  const r = ev.result;
  if (ev.is_error) {
    box.classList.add("denied");
    const err = (r && r.error) || { code: "ERROR", message: typeof r === "string" ? r : JSON.stringify(r) };
    box.append(el("div", "reason", `${err.code}：${err.message}`));
    return;
  }
  const meta = r.meta || {};
  const masked = new Set(meta.masked_fields || []);
  box.append(Array.isArray(r.data) && r.data.length && typeof r.data[0] === "object"
    ? table(r.data.slice(0, 15), masked)
    : el("pre", "", JSON.stringify(r.data, null, 1)));
  const m = el("div", "meta");
  m.append(`scope=${JSON.stringify(meta.scope)} · as_of=${meta.as_of}` + (meta.is_partial_day ? " · 當日未結束" : ""));
  if (masked.size) m.append(el("div", "masked", `遮蔽欄位：${[...masked].join(", ")}`));
  const link = el("a", "", ` · ${meta.request_id}（查稽核 log）`);
  link.onclick = async () => {
    const rows = await (await fetch(`/api/audit?request_id=${meta.request_id}`)).json();
    m.append(el("pre", "", rows.length ? JSON.stringify(rows[0], null, 1) : "稽核 log 中找不到"));
  };
  m.append(link);
  box.append(m);
}

function table(rows, masked) {
  const t = el("table", "rows");
  const cols = Object.keys(rows[0]);
  const head = el("tr");
  cols.forEach(c => head.append(el("th", "", c)));
  t.append(head);
  for (const row of rows) {
    const tr = el("tr");
    cols.forEach(c => tr.append(masked.has(c) ? el("td", "masked", "●●●") : el("td", "", row[c] ?? "")));
    t.append(tr);
  }
  return t;
}

init();
