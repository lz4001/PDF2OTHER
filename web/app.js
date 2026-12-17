/* PDFHub 前端：原生 JS，无构建链。所有渲染走 textContent，不拼 HTML 字符串。 */

const state = { me: null, files: [], jobs: [], caps: null, es: null, pollTimer: null, mode: "from_pdf" };

const $ = (id) => document.getElementById(id);
const IMAGE_EXT = [".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tif", ".tiff", ".gif"];
const OFFICE_EXT = [".doc", ".docx", ".rtf", ".odt", ".xls", ".xlsx", ".ods", ".ppt", ".pptx", ".odp"];
const PDF_EXT = [".pdf"];

/* 三个入口各自收什么、怎么提示。选择文件框的过滤也跟着走，
   免得人在「转成 PDF」里挑了个 PDF 才被告知不对。 */
const MODES = {
  to_pdf: {
    accept: IMAGE_EXT.concat(OFFICE_EXT).join(","),
    hint: "这个入口收图片和 Office 文件：图片转 PDF（多张合成一份）、Word / Excel / PPT 转 PDF。",
  },
  from_pdf: {
    accept: ".pdf",
    hint: "这个入口收 PDF：转成 Word / Excel / PPT / 图片 / 纯文本 / HTML。",
  },
  toolbox: {
    accept: ".pdf",
    hint: "这个入口收 PDF：合并、拆分、抽页、加密、水印、压缩、提取图片文字等。",
  },
};

const STATUS_TEXT = { pending: "排队中", running: "转换中", done: "完成", failed: "失败" };

/* ---------- 基础请求 ---------- */

async function api(path, opts = {}) {
  const res = await fetch(path, { credentials: "same-origin", ...opts });
  if (res.status === 401) {
    showLogin();
    throw new Error("请先填写姓名");
  }
  if (!res.ok) {
    let detail = `请求失败（${res.status}）`;
    try {
      const body = await res.json();
      if (body && body.detail) detail = body.detail;
    } catch (_) { /* 非 JSON 响应，保留默认文案 */ }
    throw new Error(detail);
  }
  return res.json();
}

/* ---------- 身份 ---------- */

function showLogin() {
  $("login").classList.add("show");
  setTimeout(() => $("name").focus(), 50);
}

function hideLogin() {
  $("login").classList.remove("show");
}

async function login(event) {
  event.preventDefault();
  const name = $("name").value.trim();
  if (!name) return;
  try {
    await api("/api/session", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, emp_no: $("empNo").value.trim() }),
    });
    state.me = await api("/api/me");
    hideLogin();
    await loadJobs();
    connectStream();
  } catch (err) {
    alert(err.message);
  }
}

/* ---------- 顶栏状态 ---------- */

async function loadHealth() {
  const box = $("status");
  try {
    const h = await api("/api/system/health");
    const ver = $("ver");
    if (ver && h.version) ver.textContent = "v" + h.version;
    box.textContent = "";
    const office = h.office.microsoft ? "MS Office 就绪"
      : h.office.libreoffice ? "LibreOffice 就绪" : "Office 转换不可用";
    addPill(box, office, h.office_ready ? "ok" : "err");
    addPill(box, `并发 ${h.workers}`, "");
    const free = h.disk.free_gb;
    addPill(box, `磁盘剩余 ${free}G`, free < 20 ? "warn" : "");
    addPill(box, `排队 ${h.jobs.pending} · 运行 ${h.jobs.running}`, "");
  } catch (err) {
    box.textContent = "";
    addPill(box, "服务状态获取失败", "err");
  }
}

function addPill(box, text, cls) {
  const span = document.createElement("span");
  span.className = "pill" + (cls ? " " + cls : "");
  span.textContent = text;
  box.appendChild(span);
}

async function loadCaps() {
  try {
    state.caps = await api("/api/system/capabilities");
    state.supportedHint = "支持：" + state.caps.supported_hint;
    applyHint();
    fillTargets();
    fillTools();
    const scope = $("scope");
    scope.textContent = "";
    const done = document.createElement("span");
    done.textContent = "已可用：" + state.caps.types.map(t => t.label).join("、") + "。";
    scope.appendChild(done);
    if (state.caps.unsupported && state.caps.unsupported.length) {
      const rest = document.createElement("span");
      rest.style.color = "#8891a6";
      rest.textContent = " 后续版本：" + state.caps.unsupported.join("；") + "。";
      scope.appendChild(rest);
    }
  } catch (err) {
    $("hint").textContent = err.message;
  }
}

/* ---------- 入口切换 ---------- */

function applyHint() {
  const cfg = MODES[state.mode];
  $("hint").textContent = cfg ? cfg.hint : (state.supportedHint || "");
}

function setMode(mode) {
  if (!MODES[mode]) return;
  state.mode = mode;
  document.querySelectorAll(".mode").forEach((btn) => {
    btn.classList.toggle("on", btn.dataset.mode === mode);
  });
  $("picker").accept = MODES[mode].accept;
  applyHint();
  updatePanels();
}

/* ---------- 选文件 ---------- */

function extOf(name) {
  const i = name.lastIndexOf(".");
  return i < 0 ? "" : name.slice(i).toLowerCase();
}

function addFiles(list) {
  const incoming = Array.from(list);
  for (const f of incoming) {
    const dup = state.files.some(x => x.name === f.name && x.size === f.size);
    if (!dup) state.files.push(f);
  }

  const kind = currentKind();
  let msg = "";
  let bad = false;
  if (kind === "mixed") {
    msg = "一次只能处理同一种类型：PDF、图片、Office 请分开提交。";
    bad = true;
  } else if (kind === "unknown") {
    msg = "有文件格式本期不支持，请移出后再提交。";
    bad = true;
  } else if (kind === "pdf" && state.mode === "to_pdf") {
    setMode("from_pdf");
    msg = "这是 PDF 文件，已切到「PDF 转出去」入口。";
  } else if ((kind === "image" || kind === "office") && state.mode !== "to_pdf") {
    setMode("to_pdf");
    msg = "这是图片 / Office 文件，已切到「转成 PDF」入口。";
  }
  showNotice(msg, bad);
  $("submit").disabled = state.files.length === 0 || bad;
  updatePanels();
  renderPicked();
}

/* 当前这批文件属于哪一类 */
function currentKind() {
  if (!state.files.length) return "";
  const kinds = new Set(state.files.map(f => {
    const e = extOf(f.name);
    if (PDF_EXT.includes(e)) return "pdf";
    if (IMAGE_EXT.includes(e)) return "image";
    if (OFFICE_EXT.includes(e)) return "office";
    return "unknown";
  }));
  if (kinds.has("unknown")) return "unknown";
  return kinds.size > 1 ? "mixed" : [...kinds][0];
}

/* 按入口 + 文件类型显示对应面板，不让人看见用不上的选项 */
function updatePanels() {
  const kind = currentKind();
  const isTool = state.mode === "toolbox";
  const isPdf = kind === "pdf";

  // 工具箱只在对应入口出现；没选文件时也露出来，方便先看有哪些功能
  $("toolbox").hidden = !(isTool && (isPdf || state.files.length === 0));
  $("toolSubmit").disabled = !(isTool && isPdf && state.files.length > 0);

  $("pdfField").hidden = isTool || !isPdf;
  const target = currentTarget();
  $("dpiField").hidden = isTool || !(isPdf && target && target.key === "pdf_to_image");
  $("imageField").hidden = isTool || kind !== "image";
  $("submit").hidden = isTool;
}

function currentTarget() {
  const targets = (state.caps && state.caps.pdf_targets) || [];
  const idx = parseInt($("pdfTarget").value || "0", 10);
  return targets[idx] || targets[0] || null;
}

function fillTargets() {
  const select = $("pdfTarget");
  select.textContent = "";
  ((state.caps && state.caps.pdf_targets) || []).forEach((t, i) => {
    const opt = document.createElement("option");
    opt.value = String(i);
    opt.textContent = t.label;
    select.appendChild(opt);
  });
  updatePanels();
}

/* 组装提交参数：类型 + 选项 */
function buildTask() {
  const kind = currentKind();
  if (kind === "pdf") {
    const target = currentTarget() || { key: "pdf_to_docx", options: { mode: "editable" } };
    const options = Object.assign({}, target.options || {});
    if (target.key === "pdf_to_image") options.dpi = parseInt($("dpi").value, 10);
    return { type: target.key, options };
  }
  if (kind === "image") return { type: "auto", options: { page_size: $("pageSize").value } };
  return { type: "auto", options: {} };
}

/* ---------- 工具箱 ---------- */

function currentTool() {
  const tools = (state.caps && state.caps.tools) || [];
  const idx = parseInt($("toolKey").value || "0", 10);
  return tools[idx] || tools[0] || null;
}

function fillTools() {
  const select = $("toolKey");
  select.textContent = "";
  ((state.caps && state.caps.tools) || []).forEach((t, i) => {
    const opt = document.createElement("option");
    opt.value = String(i);
    opt.textContent = t.label;
    select.appendChild(opt);
  });
  renderToolFields();
}

/* 按服务端给的表单定义渲染参数，加新工具不用改前端 */
function renderToolFields() {
  const tool = currentTool();
  const box = $("toolFields");
  box.textContent = "";
  $("toolHint").textContent = tool ? (tool.hint || "") : "";
  if (!tool) return;
  (tool.fields || []).forEach(f => {
    const wrap = document.createElement("label");
    wrap.className = "field";
    wrap.appendChild(document.createTextNode(f.label));
    let input;
    if (f.type === "select") {
      input = document.createElement("select");
      (f.options || []).forEach(o => {
        const opt = document.createElement("option");
        opt.value = o.value;
        opt.textContent = o.label;
        if (String(o.value) === String(f.default)) opt.selected = true;
        input.appendChild(opt);
      });
    } else {
      input = document.createElement("input");
      input.type = f.type === "number" ? "number" : f.type === "password" ? "password" : "text";
      if (f.default) input.value = f.default;
      if (f.placeholder) input.placeholder = f.placeholder;
      if (f.type === "text") input.className = "wide";
    }
    input.dataset.key = f.key;
    wrap.appendChild(input);
    box.appendChild(wrap);
  });
}

function collectToolOptions() {
  const options = {};
  $("toolFields").querySelectorAll("[data-key]").forEach(el => {
    const val = (el.value || "").trim();
    if (val !== "") options[el.dataset.key] = val;
  });
  return options;
}

function renderPicked() {  const box = $("picked");
  box.textContent = "";
  state.files.slice(0, 6).forEach(f => {
    const li = document.createElement("li");
    li.textContent = f.name;
    li.title = f.name;
    box.appendChild(li);
  });
  if (state.files.length > 6) {
    const li = document.createElement("li");
    li.className = "more";
    li.textContent = `还有 ${state.files.length - 6} 个`;
    box.appendChild(li);
  }
}

function showNotice(text, isError) {
  const box = $("notice");
  box.hidden = !text;
  box.textContent = text || "";
  box.className = "notice" + (isError ? " error" : "");
}

/* ---------- 提交 ---------- */

function submit() {
  if (!state.files.length) return;
  const task = buildTask();
  upload(task.type, task.options, $("submit"), "开始转换");
}

function submitTool() {
  if (!state.files.length) return;
  const tool = currentTool();
  if (!tool) return;
  upload(tool.key, collectToolOptions(), $("toolSubmit"), "执行");
}

function upload(type, options, btn, idleText) {
  const form = new FormData();
  state.files.forEach(f => form.append("files", f, f.name));
  form.append("type", type);
  form.append("options", JSON.stringify(options));

  btn.disabled = true;
  btn.textContent = "上传中 0%";

  const xhr = new XMLHttpRequest();
  xhr.open("POST", "/api/jobs");
  xhr.upload.onprogress = (e) => {
    if (e.lengthComputable) btn.textContent = `上传中 ${Math.round(e.loaded / e.total * 100)}%`;
  };
  xhr.onload = () => {
    btn.textContent = idleText;
    if (xhr.status === 200) {
      state.files = [];
      renderPicked();
      updatePanels();
      $("submit").disabled = true;
      $("toolSubmit").disabled = true;
      showNotice("", false);
      loadJobs();
      loadHealth();
    } else {
      let msg = `提交失败（${xhr.status}）`;
      try { msg = JSON.parse(xhr.responseText).detail || msg; } catch (_) {}
      showNotice(msg, true);
      btn.disabled = false;
    }
  };
  xhr.onerror = () => {
    btn.textContent = idleText;
    btn.disabled = false;
    showNotice("网络中断，上传失败", true);
  };
  xhr.send(form);
}

/* ---------- 任务列表 ---------- */

async function loadJobs() {
  if (!state.me) return;
  try {
    const data = await api("/api/jobs");
    state.jobs = data.jobs || [];
    renderJobs();
  } catch (_) { /* 登录态失效时 api 已处理 */ }
}

function fmtBytes(n) {
  if (!n) return "0 B";
  if (n > 1024 ** 3) return (n / 1024 ** 3).toFixed(1) + " GB";
  if (n > 1024 ** 2) return (n / 1024 ** 2).toFixed(1) + " MB";
  if (n > 1024) return (n / 1024).toFixed(0) + " KB";
  return n + " B";
}

function fmtTime(ts) {
  if (!ts) return "";
  const diff = (Date.now() / 1000) - ts;
  if (diff < 60) return "刚刚";
  if (diff < 3600) return Math.floor(diff / 60) + " 分钟前";
  if (diff < 86400) return Math.floor(diff / 3600) + " 小时前";
  const d = new Date(ts * 1000);
  return `${d.getMonth() + 1}-${String(d.getDate()).padStart(2, "0")} ${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}

function renderJobs() {
  const box = $("jobs");
  box.textContent = "";
  if (!state.jobs.length) {
    const p = document.createElement("p");
    p.className = "empty";
    p.textContent = "还没有任务，上面拖个文件试试";
    box.appendChild(p);
    return;
  }
  state.jobs.forEach(job => box.appendChild(jobNode(job)));
}

function jobNode(job) {
  const wrap = document.createElement("div");
  wrap.className = "job";

  const head = document.createElement("div");
  head.className = "job-head";

  const tag = document.createElement("span");
  tag.className = "tag " + job.status;
  tag.textContent = STATUS_TEXT[job.status] || job.status;

  const title = document.createElement("span");
  title.className = "job-title";
  title.textContent = job.label;

  const meta = document.createElement("span");
  meta.className = "job-meta";
  const parts = [`${job.file_count} 个文件`, fmtBytes(job.bytes_in), fmtTime(job.created_at)];
  if (job.status === "done") parts.push("产出 " + fmtBytes(job.bytes_out));
  meta.textContent = parts.join(" · ");

  head.append(tag, title, meta);
  const spacer = document.createElement("span");
  spacer.className = "spacer";
  head.appendChild(spacer);

  if (job.download) {
    const a = document.createElement("a");
    a.href = job.download;
    if (job.outputs.length > 1) {
      a.textContent = `下载 ZIP（${job.outputs.length} 个）`;
    } else {
      const suffix = (job.outputs[0].name.split(".").pop() || "").toUpperCase();
      a.textContent = `下载 ${suffix}`;
    }
    head.appendChild(a);
  }
  if (job.status === "failed" || job.status === "done") {
    head.appendChild(actionBtn("重试", () => retryJob(job.id)));
  }
  if (job.status !== "running") {
    head.appendChild(actionBtn("删除", () => deleteJob(job.id)));
  }
  wrap.appendChild(head);

  const bar = document.createElement("div");
  bar.className = "bar " + (job.status === "done" ? "done" : job.status === "failed" ? "failed" : "");
  const fill = document.createElement("i");
  const pct = job.status === "done" ? 100 : Math.round((job.progress || 0) * 100);
  fill.style.width = pct + "%";
  bar.appendChild(fill);
  wrap.appendChild(bar);

  const foot = document.createElement("div");
  foot.className = "job-foot";
  if (job.status === "failed" && job.error) {
    const err = document.createElement("span");
    err.className = "err";
    err.textContent = job.error;
    foot.appendChild(err);
  } else if (job.status === "running") {
    const s = document.createElement("span");
    s.textContent = `${pct}%${job.message ? " · " + job.message : ""}`;
    foot.appendChild(s);
  } else if (job.status === "done") {
    const s = document.createElement("span");
    s.textContent = job.message && job.message !== "完成" ? job.message : "已生成，7 天后自动清理";
    foot.appendChild(s);
  } else {
    const s = document.createElement("span");
    s.textContent = "等待空闲进程…";
    foot.appendChild(s);
  }
  wrap.appendChild(foot);
  return wrap;
}

function actionBtn(text, handler) {
  const b = document.createElement("button");
  b.className = "ghost";
  b.type = "button";
  b.textContent = text;
  b.onclick = handler;
  return b;
}

async function retryJob(id) {
  try {
    await api(`/api/jobs/${id}/retry`, { method: "POST" });
    loadJobs();
  } catch (err) { alert(err.message); }
}

async function deleteJob(id) {
  if (!confirm("删除这个任务及其结果文件？")) return;
  try {
    await api(`/api/jobs/${id}`, { method: "DELETE" });
    loadJobs();
  } catch (err) { alert(err.message); }
}

/* ---------- 实时推送（SSE，失败降级轮询） ---------- */

function connectStream() {
  if (!state.me || typeof EventSource === "undefined") return;
  if (state.es) state.es.close();
  const es = new EventSource("/api/jobs/stream");
  state.es = es;
  es.onmessage = (e) => {
    try {
      const data = JSON.parse(e.data);
      if (data.jobs) {
        state.jobs = data.jobs;
        renderJobs();
        loadHealthThrottled();
      }
    } catch (_) {}
  };
  es.onerror = () => {
    es.close();
    state.es = null;
    if (state.pollTimer) return;
    state.pollTimer = setInterval(loadJobs, 3000);
  };
}

let lastHealth = 0;
function loadHealthThrottled() {
  const now = Date.now();
  if (now - lastHealth < 8000) return;
  lastHealth = now;
  loadHealth();
}

/* ---------- 绑定 ---------- */

function bind() {
  $("modes").addEventListener("click", (e) => {
    const btn = e.target.closest(".mode");
    if (btn) setMode(btn.dataset.mode);
  });
  $("loginForm").addEventListener("submit", login);
  $("pick").addEventListener("click", () => $("picker").click());
  $("picker").addEventListener("change", (e) => { addFiles(e.target.files); e.target.value = ""; });
  $("submit").addEventListener("click", submit);
  $("refresh").addEventListener("click", () => { loadJobs(); loadHealth(); });
  $("pdfTarget").addEventListener("change", updatePanels);
  $("dpi").addEventListener("change", updatePanels);
  $("toolKey").addEventListener("change", renderToolFields);
  $("toolSubmit").addEventListener("click", submitTool);

  const drop = $("drop");
  ["dragenter", "dragover"].forEach(ev => drop.addEventListener(ev, (e) => {
    e.preventDefault();
    drop.classList.add("over");
  }));
  ["dragleave", "drop"].forEach(ev => drop.addEventListener(ev, (e) => {
    e.preventDefault();
    drop.classList.remove("over");
  }));
  drop.addEventListener("drop", (e) => {
    if (e.dataTransfer && e.dataTransfer.files) addFiles(e.dataTransfer.files);
  });
}

/* ---------- 心跳：桌面版靠它判断页面还开着 ---------- */

function startHeartbeat() {
  const ping = () => {
    fetch("/api/ping", { method: "POST", cache: "no-store" }).catch(() => {});
  };
  ping();
  setInterval(ping, 5000);
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) ping();
  });
}

async function boot() {
  bind();
  setMode(state.mode);
  startHeartbeat();
  loadCaps();
  loadHealth();
  try {
    state.me = await api("/api/me");
    hideLogin();
    await loadJobs();
    connectStream();
  } catch (_) {
    showLogin();
  }
  setInterval(loadHealth, 30000);
}

boot();
