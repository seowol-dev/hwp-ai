"use strict";
const $ = (id) => document.getElementById(id);
// 내부 아이콘 이름 → Flaticon UIcons 클래스
const FI = {
  work: "file-edit", dash: "chart-histogram", settings: "settings-sliders",
  send: "paper-plane", clip: "clip", image: "picture", download: "download",
  trash: "trash", plus: "plus", check: "check", refresh: "refresh",
  zap: "magic-wand", user: "user", eye: "eye", doc: "document",
  cpu: "cpu", coin: "coin", layers: "layers",
};
const icon = (n, c = "") => `<i class="fi fi-rr-${FI[n] || n}${/\bsm\b/.test(c) ? " ifs" : ""}"></i>`;

/* ---- 테마 ---- */
function applyTheme(t) {
  document.documentElement.setAttribute("data-theme", t);
  try { localStorage.setItem("theme", t); } catch {}
  const i = document.querySelector("#themeBtn i");
  if (i) i.className = "fi fi-rr-" + (t === "light" ? "sun" : "moon");
}
function initTheme() {
  let t; try { t = localStorage.getItem("theme"); } catch {}
  applyTheme(t || "dark");
  const btn = $("themeBtn");
  if (btn) btn.onclick = () =>
    applyTheme(document.documentElement.getAttribute("data-theme") === "light" ? "dark" : "light");
}
const esc = (s) => (s ?? "").toString().replace(/[&<>"]/g, (m) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[m]));

let CONFIG = null;
let sessionId = null;

async function getJSON(path, opts) {
  const res = await fetch(path, opts);
  if (!res.ok) {
    let d = ""; try { d = (await res.json()).detail; } catch {}
    throw new Error(d || res.statusText);
  }
  return res.json();
}

/* =========================================================== Init */
async function init() {
  try { CONFIG = await getJSON("/api/config"); }
  catch { CONFIG = { onboarded: false, profile: {}, settings: {}, models: [], efforts: [] }; }
  if (CONFIG.onboarded) enterApp();
  else startOnboarding();
}

/* =========================================================== Onboarding */
const wiz = { step: 0, profile: {}, settings: {}, connected: null };
const WIZ_TITLES = ["환영합니다", "사용자 정보", "에이전트 설정", "Claude 연결", "준비 완료"];

function startOnboarding() {
  $("onboarding").classList.remove("hidden");
  wiz.profile = { ...CONFIG.profile };
  wiz.settings = { ...CONFIG.settings };
  wiz.step = 0;
  renderWiz();
}

function renderWiz() {
  const steps = $("wizSteps");
  steps.innerHTML = WIZ_TITLES.map((_, i) => `<div class="dot ${i <= wiz.step ? "on" : ""}"></div>`).join("");
  $("wizBody").innerHTML = WIZ_BODY[wiz.step]();
  $("wizBack").style.visibility = wiz.step === 0 ? "hidden" : "visible";
  $("wizNext").textContent = wiz.step === 4 ? "시작하기" : (wiz.step === 0 ? "시작" : "다음");
  showWizErr("");
  if (WIZ_AFTER[wiz.step]) WIZ_AFTER[wiz.step]();
}

function showWizErr(m) { const e = $("wizErr"); if (e) e.textContent = m || ""; }

function validateStep() {
  if (wiz.step === 1) {
    const p = wiz.profile;
    if (!p.name) return "이름을 입력하세요.";
    if (!p.nationality) return "국적을 입력하세요.";
    if (!p.age) return "나이를 입력하세요.";
    if (!p.gender) return "성별을 선택하세요.";
    if (!p.occupation) return "직업/용도를 입력하세요.";
  }
  if (wiz.step === 3 && wiz.connected !== true) {
    return "‘연결 테스트’로 Claude 연결을 먼저 확인하세요.";
  }
  return "";
}

const WIZ_BODY = [
  () => `
    <img src="/mascot.svg" class="welcome-mascot" alt=""/>
    <h1 style="text-align:center">HWPX 양식, 대화로 완성하세요</h1>
    <p class="sub" style="text-align:center">한글 양식을 올리고 말로 지시하면 AI가 채우고, 표·이미지·그래프까지 편집합니다.</p>
    <div class="welcome-feats">
      <div class="f"><div class="ico">${icon("work")}</div><div><b>대화형 자동 채움</b><p>참고문서(PDF·DOCX) 기반 채움 지원</p></div></div>
      <div class="f"><div class="ico">${icon("image")}</div><div><b>이미지·그래프 삽입</b><p>데이터로 차트 생성, 파이썬 그래프까지</p></div></div>
      <div class="f"><div class="ico">${icon("layers")}</div><div><b>세션·설정 관리</b><p>작업이 저장되고 토큰 사용량을 한눈에</p></div></div>
    </div>`,
  () => `
    <h1>사용자 정보</h1>
    <p class="sub">입력하신 정보로 에이전트의 호칭·표현·예시를 최적화합니다.</p>
    <div class="row2">
      <div class="field"><label>이름</label><input id="p_name" value="${esc(wiz.profile.name)}" placeholder="홍길동"/></div>
      <div class="field"><label>국적</label><input id="p_nat" value="${esc(wiz.profile.nationality)}" placeholder="대한민국"/></div>
    </div>
    <div class="row2">
      <div class="field"><label>나이</label><input id="p_age" value="${esc(wiz.profile.age)}" placeholder="예: 30"/></div>
      <div class="field"><label>성별</label><select id="p_gender">
        ${["", "남성", "여성", "기타/비공개"].map((g) => `<option ${wiz.profile.gender === g ? "selected" : ""}>${g || "선택 안 함"}</option>`).join("")}
      </select></div>
    </div>
    <div class="row2">
      <div class="field"><label>주요 언어</label><input id="p_lang" value="${esc(wiz.profile.language || "한국어")}"/></div>
      <div class="field"><label>직업 / 용도</label><input id="p_occ" value="${esc(wiz.profile.occupation)}" placeholder="예: 교사, 연구원"/></div>
    </div>`,
  () => `
    <h1>에이전트 설정</h1>
    <p class="sub">모든 작업에 적용되는 기본값입니다. 나중에 설정 탭에서 바꿀 수 있어요.</p>
    <div class="row2">
      <div class="field"><label>모델</label><select id="s_model">${modelOpts(wiz.settings.model)}</select></div>
      <div class="field"><label>노력 수준</label><select id="s_effort">${effortOpts(wiz.settings.effort)}</select></div>
    </div>
    <div class="field"><label>어투</label><input id="s_tone" value="${esc(wiz.settings.tone || "정중하고 전문적인")}" placeholder="예: 정중하고 전문적인"/></div>
    <div class="field"><label>항상 지킬 규칙 (모든 세션 공통)</label>
      <textarea id="s_rules" placeholder="예: 날짜는 YYYY-MM-DD 형식으로, 금액은 천단위 콤마로 표기">${esc(wiz.settings.global_rules)}</textarea></div>`,
  () => `
    <h1>Claude 연결</h1>
    <p class="sub">이 앱은 설치된 <b>Claude 구독 로그인</b>을 그대로 사용합니다(별도 키 불필요).<br/>아래로 연결을 확인하세요.</p>
    <button class="btn ghost" id="connBtn">${icon("refresh", "ic sm")} 연결 테스트</button>
    <div id="connStatus"></div>
    <div class="field" style="margin-top:18px"><label>또는 Anthropic API 키 직접 입력 (선택)</label>
      <input id="s_apikey" type="password" placeholder="sk-ant-... (비우면 구독 로그인 사용)"/>
      <span class="hint">키를 입력하면 구독 대신 해당 키로 과금됩니다.</span></div>`,
  () => `
    <div class="done-hero">
      <img src="/mascot.svg" class="welcome-mascot" alt=""/>
      <h2>이제 작업을 시작할 수 있습니다!</h2>
      <p>${esc(wiz.profile.name) || "사용자"}님, 환영합니다. 양식을 올리고 대화를 시작하세요.</p>
    </div>`,
];

const WIZ_AFTER = [
  null, null, null,
  () => { $("connBtn").onclick = runConnTest; },
  null,
];

function modelOpts(sel) {
  return (CONFIG.models || []).map((m) => `<option value="${m.id}" ${m.id === sel ? "selected" : ""}>${esc(m.label)}</option>`).join("");
}
function effortOpts(sel) {
  return (CONFIG.efforts || []).map((e) => `<option value="${e}" ${e === sel ? "selected" : ""}>${e}</option>`).join("");
}

async function runConnTest() {
  const box = $("connStatus");
  box.innerHTML = `<div class="conn-status">${icon("refresh", "ic sm")} 확인 중…</div>`;
  try {
    const apikey = $("s_apikey") ? $("s_apikey").value.trim() : "";
    if (apikey) { wiz.settings.api_key = apikey; await getJSON("/api/settings", jsonBody({ api_key: apikey })); }
    const r = await getJSON("/api/claude/test", { method: "POST" });
    wiz.connected = r.connected;
    box.innerHTML = `<div class="conn-status ${r.connected ? "ok" : "bad"}">${icon(r.connected ? "check" : "zap", "ic sm")} ${esc(r.detail)}</div>`;
  } catch (e) {
    box.innerHTML = `<div class="conn-status bad">${icon("zap", "ic sm")} ${esc(e.message)}</div>`;
  }
}

function collectWizStep() {
  if (wiz.step === 1) {
    wiz.profile = {
      name: $("p_name").value.trim(), nationality: $("p_nat").value.trim(),
      age: $("p_age").value.trim(), gender: ($("p_gender").value || "").replace("선택 안 함", ""),
      language: $("p_lang").value.trim(), occupation: $("p_occ").value.trim(),
    };
  } else if (wiz.step === 2) {
    wiz.settings = {
      ...wiz.settings,
      model: $("s_model").value, effort: $("s_effort").value,
      tone: $("s_tone").value.trim(), global_rules: $("s_rules").value.trim(),
    };
  } else if (wiz.step === 3) {
    const k = $("s_apikey") ? $("s_apikey").value.trim() : "";
    if (k) wiz.settings.api_key = k;
  }
}

function jsonBody(obj) {
  return { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(obj) };
}

function bindWizNav() {
  $("wizBack").onclick = () => { if (wiz.step > 0) { wiz.step--; renderWiz(); } };
  $("wizNext").onclick = async () => {
    collectWizStep();
    const err = validateStep();
    if (err) { showWizErr(err); return; }
    if (wiz.step < 4) { wiz.step++; renderWiz(); return; }
    await getJSON("/api/onboarding", jsonBody({ profile: wiz.profile, settings: wiz.settings }));
    CONFIG = await getJSON("/api/config");
    $("onboarding").classList.add("hidden");
    enterApp();
  };
}

/* =========================================================== App shell */
async function enterApp() {
  $("app").classList.remove("hidden");
  document.querySelectorAll(".nav-rail .tab[data-tab]").forEach((b) => {
    b.onclick = () => switchTab(b.dataset.tab);
  });
  bindWork();
  $("sessionList").innerHTML = `<div style="padding:6px 8px">${skelRows(3)}</div>`;
  await refreshSessions();
  // 인사말은 새 접속(브라우저 세션)당 1회만 — 새로고침 시엔 생략하고 바로 이어서 작업
  let greeted = false; try { greeted = sessionStorage.getItem("greeted") === "1"; } catch {}
  if (!greeted) { try { sessionStorage.setItem("greeted", "1"); } catch {} await showGreeting(); }
  // 자동 복원: 마지막으로 작업하던 채팅 이어서 열기 (새로고침/재방문해도)
  let last = null; try { last = localStorage.getItem("lastChat"); } catch {}
  if (last) await loadSession(last).catch(() => {});
  // 마지막으로 보던 탭 복원
  let tab = null; try { tab = localStorage.getItem("lastTab"); } catch {}
  if (tab && tab !== "work") switchTab(tab);
}

function switchTab(name) {
  document.querySelectorAll(".nav-rail .tab[data-tab]").forEach((b) => b.classList.toggle("active", b.dataset.tab === name));
  document.querySelectorAll(".tabpanel").forEach((p) => p.classList.toggle("active", p.id === "tab-" + name));
  try { localStorage.setItem("lastTab", name); } catch {}
  if (name === "edit") loadEditPage();
  if (name === "dashboard") loadDashboard();
  if (name === "settings") loadSettings();
}

/* =========================================================== Work tab */
function addMsg(cls, text) {
  const empty = $("messages").querySelector(".empty");
  if (empty) empty.remove();
  const div = document.createElement("div");
  div.className = "msg " + cls;
  if (cls === "tool") div.innerHTML = `${icon("zap", "ic sm")}<span>${esc(text)}</span>`;
  else div.textContent = text;
  $("messages").appendChild(div);
  $("messages").scrollTop = $("messages").scrollHeight;
  return div;
}

function enableInputs(on) { for (const id of ["input", "sendBtn", "refBtn", "imgBtn", "webBtn"]) $(id).disabled = !on; }

let webOn = false;

/* ---- 3초 호버 커스텀 툴팁 ---- */
(function tooltips() {
  const tip = document.createElement("div"); tip.className = "tooltip"; document.body.appendChild(tip);
  let timer = null, cur = null;
  function findHint(el) {
    let e = el;
    while (e && e !== document.body) {
      if (e.dataset && e.dataset.hint) return [e, e.dataset.hint];
      if (e.getAttribute && e.getAttribute("title")) {
        const t = e.getAttribute("title"); e.dataset.hint = t; e.removeAttribute("title"); return [e, t];
      }
      e = e.parentElement;
    }
    return [null, null];
  }
  document.addEventListener("mouseover", (ev) => {
    const [el, hint] = findHint(ev.target);
    if (!el || el === cur) return;
    clearTimeout(timer); hide(); cur = el;
    timer = setTimeout(() => show(el, hint), 3000); // 3초 지속해야 표시
  });
  document.addEventListener("mouseout", (ev) => {
    if (cur && !cur.contains(ev.relatedTarget)) { clearTimeout(timer); hide(); cur = null; }
  });
  document.addEventListener("mousedown", () => { clearTimeout(timer); hide(); cur = null; });
  function show(el, text) {
    tip.textContent = text; tip.classList.add("show");
    const r = el.getBoundingClientRect(), tr = tip.getBoundingClientRect();
    let top = r.bottom + 8, left = r.left + r.width / 2 - tr.width / 2;
    if (top + tr.height > innerHeight - 6) top = r.top - tr.height - 8;
    left = Math.max(6, Math.min(left, innerWidth - tr.width - 6));
    tip.style.top = top + "px"; tip.style.left = left + "px";
  }
  function hide() { tip.classList.remove("show"); }
})();

function bindWork() {
  $("uploadBtn").onclick = () => $("fileInput").click();
  $("newSessBtn").onclick = () => $("fileInput").click();
  $("fileInput").onchange = onUploadForm;
  $("refBtn").onclick = () => $("refInput").click();
  $("refInput").onchange = onUploadRef;
  $("imgBtn").onclick = () => $("imgInput").click();
  $("imgInput").onchange = onUploadImage;
  $("webBtn").onclick = () => { webOn = !webOn; $("webBtn").classList.toggle("active", webOn); };
  $("composer").onsubmit = onChatSubmit;
  $("input").addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); $("composer").requestSubmit(); }
  });
  $("addMemoBtn").onclick = addMemo;
  $("applyMemoBtn").onclick = applyMemos;
  setupDragDrop();
}

async function uploadForm(file) {
  $("chatTitle").textContent = "업로드 중…";
  const fd = new FormData(); fd.append("file", file);
  const data = await getJSON("/api/upload", { method: "POST", body: fd });
  sessionId = data.session_id;
  try { localStorage.setItem("lastChat", sessionId); } catch {}
  $("chatTitle").textContent = `${data.original_name} · ${data.summary}`;
  enableInputs(true);
  $("messages").innerHTML = "";
  addMsg("bot", `양식을 분석했어요.\n${data.summary}\n\n무엇을 채워드릴까요? 이미지·그래프 삽입, 참고문서 기반 채움도 됩니다.`);
  renderRefs([]); renderImages([]); renderFiles([{ name: "input.hwpx" }], "input.hwpx");
  refreshSessions(); $("input").focus();
}
async function uploadRef(file) {
  const fd = new FormData(); fd.append("session_id", sessionId); fd.append("file", file);
  const d = await getJSON("/api/upload_reference", { method: "POST", body: fd });
  addMsg("tool", `참고문서 추가: ${d.name} · ${d.note}`);
}
async function uploadImage(file) {
  const fd = new FormData(); fd.append("session_id", sessionId); fd.append("file", file);
  const d = await getJSON("/api/upload_image", { method: "POST", body: fd });
  addMsg("tool", `이미지 첨부: ${d.name} — "이 이미지를 ○○에 넣어줘"`);
}

async function onUploadForm(e) {
  const file = e.target.files[0]; if (!file) return;
  try { await uploadForm(file); } catch (err) { $("chatTitle").textContent = "업로드 실패: " + err.message; }
  e.target.value = "";
}
async function onUploadRef(e) {
  const file = e.target.files[0]; if (!file || !sessionId) return;
  try { await uploadRef(file); refreshReferences(); } catch (err) { addMsg("bot", "⚠ 참고문서 실패: " + err.message); }
  e.target.value = "";
}
async function onUploadImage(e) {
  const file = e.target.files[0]; if (!file || !sessionId) return;
  try { await uploadImage(file); refreshImages(); } catch (err) { addMsg("bot", "⚠ 이미지 실패: " + err.message); }
  e.target.value = "";
}

/* ---- 드래그앤드롭 + 용도 선택 ---- */
const IMG_EXT = ["png", "jpg", "jpeg", "gif", "bmp", "webp"];
function defaultKind(name) {
  const ext = (name.split(".").pop() || "").toLowerCase();
  if (ext === "hwpx") return "form";
  if (IMG_EXT.includes(ext)) return "image";
  return "reference";
}
let _dropFiles = [];
function setupDragDrop() {
  const zone = $("dropOverlay");
  let depth = 0;
  const show = () => zone.classList.remove("hidden");
  const hide = () => zone.classList.add("hidden");
  window.addEventListener("dragenter", (e) => { if (e.dataTransfer && [...e.dataTransfer.types].includes("Files")) { depth++; show(); } });
  window.addEventListener("dragover", (e) => { e.preventDefault(); });
  window.addEventListener("dragleave", () => { depth = Math.max(0, depth - 1); if (!depth) hide(); });
  window.addEventListener("drop", (e) => {
    e.preventDefault(); depth = 0; hide();
    const files = [...(e.dataTransfer?.files || [])];
    if (files.length) openDropChooser(files);
  });
  $("dropCancel").onclick = () => $("dropModal").classList.add("hidden");
  $("dropConfirm").onclick = confirmDropChooser;
}
function openDropChooser(files) {
  _dropFiles = files;
  const noChat = !sessionId;
  $("dropList").innerHTML = files.map((f, i) => {
    const k = defaultKind(f.name);
    return `<div class="drop-row">
      <i class="fi fi-rr-${k === "image" ? "picture" : k === "form" ? "file-edit" : "document"}"></i>
      <span class="dn" title="${esc(f.name)}">${esc(f.name)}</span>
      <select data-i="${i}">
        <option value="form" ${k === "form" ? "selected" : ""}>양식</option>
        <option value="reference" ${k === "reference" ? "selected" : ""}>참고문서</option>
        <option value="image" ${k === "image" ? "selected" : ""}>이미지·요소</option>
      </select></div>`;
  }).join("") + (noChat ? '<p class="hint" style="margin-top:10px">참고문서·이미지는 양식을 먼저 올려야 추가됩니다. (양식 하나를 꼭 선택하세요)</p>' : "");
  $("dropModal").classList.remove("hidden");
}
async function confirmDropChooser() {
  const sels = [...$("dropList").querySelectorAll("select")];
  const items = sels.map((s) => ({ file: _dropFiles[+s.dataset.i], kind: s.value }));
  $("dropModal").classList.add("hidden");
  switchTab("work");
  try {
    // 1) 양식 먼저 (새 채팅 생성)
    for (const it of items.filter((x) => x.kind === "form")) await uploadForm(it.file);
    // 2) 나머지는 현재 채팅에 첨부
    const rest = items.filter((x) => x.kind !== "form");
    if (rest.length && !sessionId) { alert("참고문서·이미지를 추가하려면 먼저 양식을 올려 채팅을 시작하세요."); return; }
    for (const it of rest) {
      if (it.kind === "reference") await uploadRef(it.file);
      else if (it.kind === "image") await uploadImage(it.file);
    }
    refreshReferences(); refreshImages();
  } catch (err) { addMsg("bot", "⚠ 업로드 실패: " + err.message); }
}

async function onChatSubmit(e) {
  e.preventDefault();
  const text = $("input").value.trim(); if (!text || !sessionId) return;
  $("input").value = "";
  sendMessage(text);
}

async function consumeStream(res) {
  let bot = null;
  const reader = res.body.getReader(); const dec = new TextDecoder(); let buf = "";
  while (true) {
    const { done, value } = await reader.read(); if (done) break;
    buf += dec.decode(value, { stream: true }); let nl;
    while ((nl = buf.indexOf("\n")) >= 0) {
      const line = buf.slice(0, nl).trim(); buf = buf.slice(nl + 1); if (!line) continue;
      let ev; try { ev = JSON.parse(line); } catch { continue; }
      if (ev.type === "text") { if (!bot) bot = addMsg("bot", ""); bot.textContent += ev.text; $("messages").scrollTop = $("messages").scrollHeight; }
      else if (ev.type === "tool") { addMsg("tool", ev.name + " 실행…"); bot = null; }
      else if (ev.type === "error") addMsg("bot", "⚠ " + ev.message);
    }
  }
}

async function sendMessage(text) {
  text = (text || "").trim(); if (!text || !sessionId) return;
  addMsg("user", text);
  enableInputs(false);
  const fd = new FormData(); fd.append("session_id", sessionId); fd.append("message", text);
  fd.append("web", webOn ? "true" : "false");
  try {
    const res = await fetch("/api/chat", { method: "POST", body: fd });
    if (res.status === 409) addMsg("bot", "⚠ 이미 작업이 진행 중이에요. 끝난 뒤 다시 시도하세요.");
    else await consumeStream(res);  // 도중에 나가도 서버는 백그라운드로 계속 진행
  } catch (err) { addMsg("bot", "⚠ 통신 오류: " + err.message); }
  finally { enableInputs(true); $("input").focus(); refreshFiles("output.hwpx"); }
}

// 진행 중인 백그라운드 작업에 다시 연결(브라우저를 나갔다 와도 이어서 표시)
async function reconnectStream(id) {
  enableInputs(false);
  addMsg("tool", "백그라운드에서 진행 중인 작업에 다시 연결했어요…");
  try { const res = await fetch("/api/chat_stream/" + id); await consumeStream(res); }
  catch {} finally { if (sessionId === id) { enableInputs(true); $("input").focus(); refreshFiles("output.hwpx"); } }
}

async function refreshSessions() {
  try {
    const data = await getJSON("/api/sessions");
    const list = $("sessionList");
    if (!data.sessions.length) { list.innerHTML = '<span class="empty" style="padding:10px;display:block">없음</span>'; return; }
    list.innerHTML = "";
    for (const s of data.sessions) {
      const div = document.createElement("div");
      div.className = "sess" + (s.id === sessionId ? " active" : "");
      const when = (s.created || "").replace("T", " ").slice(5, 16);
      div.innerHTML = `<div class="t" title="${esc(s.title)} — 클릭해 이어서 작업">${esc(s.title)}</div>
        <div class="m"><span>${when}</span><a href="#" class="del" title="이 채팅 삭제">${icon("trash", "ic sm")}</a></div>`;
      div.onclick = () => loadSession(s.id);
      div.querySelector(".del").onclick = (ev) => deleteSession(s.id, ev);
      list.appendChild(div);
    }
  } catch {}
}

async function loadSession(id) {
  sessionId = id;
  try { localStorage.setItem("lastChat", id); } catch {}
  enableInputs(true);
  // 1) 구조부터: 모든 영역을 스켈레톤으로 먼저 채워 자리를 잡는다
  $("chatTitle").textContent = "불러오는 중…";
  paintWorkSkeletons();
  // 2) 한 번의 요청으로 받아 동시에 렌더(요소마다 따로 깜빡이지 않게)
  let data;
  try { data = await getJSON("/api/sessions/" + id); }
  catch { try { localStorage.removeItem("lastChat"); } catch {} resetWorkEmpty(); return; }
  $("chatTitle").textContent = `${data.title || id} · ${data.summary || ""}`;
  $("messages").innerHTML = "";
  if (data.chat && data.chat.length) for (const m of data.chat) addMsg(m.role === "user" ? "user" : "bot", m.text);
  else addMsg("bot", "채팅을 불러왔어요. 이어서 작업하세요. (문서·첨부·대화는 그대로 유지됩니다)");
  renderRefs(data.references);
  renderImages(data.images);
  renderFiles(data.files, "output.hwpx");
  refreshSessions();
  $("input").focus();
  // 백그라운드 작업이 진행 중이면 다시 연결해 이어서 표시
  try { const st = await getJSON("/api/chat_status/" + id); if (st.running && sessionId === id) reconnectStream(id); } catch {}
}

async function deleteSession(id, ev) {
  ev.stopPropagation();
  if (!confirm("이 채팅(작업)을 삭제할까요? 되돌릴 수 없습니다.")) return;
  await fetch("/api/sessions/" + id, { method: "DELETE" });
  if (sessionId === id) {
    sessionId = null; enableInputs(false);
    try { localStorage.removeItem("lastChat"); } catch {}
    $("messages").innerHTML = '<div class="empty" style="margin:auto">왼쪽에서 채팅을 고르거나 양식을 업로드해 새 작업을 시작하세요.</div>';
    $("preview").src = "about:blank"; $("chatTitle").textContent = "양식을 업로드해 시작하세요";
    for (const x of ["fileList", "imgList", "refList"]) $(x).innerHTML = '<span class="empty">없음</span>';
  }
  refreshSessions();
}

/* ---- 스켈레톤 ---- */
const skelRows = (n) => Array.from({ length: n }, () => '<div class="skel" style="height:15px;margin:7px 0"></div>').join("");
const skelThumbs = (n) => Array.from({ length: n }, () => '<div class="skel" style="width:60px;height:46px"></div>').join("");
function skelMessages() {
  return `<div class="msg bot" style="align-self:stretch"><div class="skel" style="height:52px"></div></div>
    <div class="msg user" style="width:42%"><div class="skel" style="height:28px"></div></div>
    <div class="msg bot" style="align-self:stretch"><div class="skel" style="height:74px"></div></div>`;
}
function paintWorkSkeletons() {
  $("messages").innerHTML = skelMessages();
  $("fileList").innerHTML = skelRows(2);
  $("refList").innerHTML = skelRows(1);
  $("imgList").innerHTML = skelThumbs(1);
  $("prevLoading").classList.remove("hidden");
}

/* ---- 데이터 기반 렌더 (한꺼번에) ---- */
function renderFiles(files, previewName) {
  const list = $("fileList");
  if (!files || !files.length) { list.innerHTML = '<span class="empty">아직 없음</span>'; $("prevLoading").classList.add("hidden"); return; }
  list.innerHTML = "";
  for (const f of files) {
    const row = document.createElement("div"); row.className = "file-row";
    row.innerHTML = `<span class="nm" title="${esc(f.name)}">${esc(f.name)}</span>
      <a href="/api/download/${sessionId}/${encodeURIComponent(f.name)}" title="다운로드">${icon("download", "ic sm")}</a>
      <a href="#" class="pv" title="PDF 미리보기">${icon("eye", "ic sm")}</a>`;
    list.appendChild(row);
    row.querySelector(".pv").onclick = (e) => { e.preventDefault(); showPreview(f.name); };
  }
  const has = (nm) => files.some((x) => x.name === nm);
  const target = (previewName && has(previewName)) ? previewName : (has("output.hwpx") ? "output.hwpx" : null);
  if (target) showPreview(target); else $("prevLoading").classList.add("hidden");
}
async function refreshFiles(previewName) {
  if (!sessionId) return;
  try { const d = await getJSON("/api/files/" + sessionId); renderFiles(d.files, previewName); } catch {}
}

function renderRefs(refs) {
  const list = $("refList");
  list.innerHTML = (refs && refs.length) ? "" : '<span class="empty">없음</span>';
  for (const f of (refs || [])) {
    const row = document.createElement("div"); row.className = "file-row";
    row.innerHTML = `${icon("doc", "ic sm")}<span class="nm" title="${esc(f.name)}">${esc(f.name)}</span>`;
    list.appendChild(row);
  }
}
async function refreshReferences() {
  if (!sessionId) return;
  try { const d = await getJSON("/api/references/" + sessionId); renderRefs(d.references); } catch {}
}

function renderImages(images) {
  const list = $("imgList");
  list.innerHTML = (images && images.length) ? "" : '<span class="empty">없음</span>';
  for (const f of (images || [])) {
    const d = document.createElement("div"); d.className = "thumb";
    d.innerHTML = `<img src="/api/image/${sessionId}/${encodeURIComponent(f.name)}"/><span title="${esc(f.name)}">${esc(f.name)}</span>`;
    list.appendChild(d);
  }
}
async function refreshImages() {
  if (!sessionId) return;
  try { const d = await getJSON("/api/images/" + sessionId); renderImages(d.images); } catch {}
}

async function showPreview(name) {
  if (!sessionId) return;
  const load = $("prevLoading"); if (load) load.classList.remove("hidden");
  try {
    const res = await fetch(`/api/preview_pdf/${sessionId}/${encodeURIComponent(name)}?t=${Date.now()}`);
    if (!res.ok) throw new Error("pdf");
    $("preview").src = URL.createObjectURL(await res.blob());
  } catch {
    $("preview").src = `/api/preview/${sessionId}/${encodeURIComponent(name)}?t=${Date.now()}`; // HTML 폴백
  } finally {
    setTimeout(() => { if (load) load.classList.add("hidden"); }, 400);
  }
}

function resetWorkEmpty() {
  sessionId = null; enableInputs(false);
  $("chatTitle").textContent = "양식을 업로드해 시작하세요";
  $("messages").innerHTML = '<div class="empty" style="margin:auto;text-align:center;max-width:340px">'
    + '<img src="/mascot.svg" class="empty-mascot" alt=""/>양식(.hwpx)을 업로드한 뒤, 대화로 지시하세요.</div>';
  $("preview").src = "about:blank"; $("prevLoading").classList.add("hidden");
  for (const x of ["fileList", "refList", "imgList"]) $(x).innerHTML = '<span class="empty">없음</span>';
}

/* ---- 수정 메모(코멘트) ---- */
/* ---- 수정 페이지: 미리보기 위에 자유 배치 메모 ---- */
let memos = [];
let memoSession = null;
const memoKey = (id) => "memos:" + id;
function loadMemos(id) {
  memoSession = id; memos = [];
  try { memos = JSON.parse(localStorage.getItem(memoKey(id)) || "[]"); } catch {}
}
function saveMemos() { if (memoSession) try { localStorage.setItem(memoKey(memoSession), JSON.stringify(memos)); } catch {} }

let editWin = null, editPages = [];
async function loadEditPage() {
  const ok = !!sessionId;
  $("addMemoBtn").disabled = !ok; $("applyMemoBtn").disabled = !ok;
  if (!ok) {
    $("editTitle").textContent = "왼쪽 작업 탭에서 채팅을 먼저 여세요";
    $("editPreview").src = "about:blank"; $("memoLayer").innerHTML = ""; editWin = null; editPages = []; return;
  }
  $("editTitle").textContent = $("chatTitle").textContent;
  loadMemos(sessionId);
  const load = $("editLoading"); load.classList.remove("hidden");
  // output.hwpx 우선, 없으면 input.hwpx
  let name = "input.hwpx";
  try { const f = await getJSON("/api/files/" + sessionId); if (f.files.some((x) => x.name === "output.hwpx")) name = "output.hwpx"; } catch {}
  const iframe = $("editPreview");
  iframe.onload = () => {
    setupMemoSync(iframe);
    renderMemos();
    setTimeout(() => load.classList.add("hidden"), 200);
  };
  iframe.src = `/api/preview_html/${sessionId}/${name}?t=${Date.now()}`;
}
function setupMemoSync(iframe) {
  try {
    editWin = iframe.contentWindow;
    const doc = iframe.contentDocument;
    editPages = [...doc.querySelectorAll(".hwpx-preview-page")].map((el, i) => ({ top: el.offsetTop, height: el.offsetHeight, idx: i }));
    editWin.addEventListener("scroll", positionMemos, { passive: true });
  } catch { editWin = null; editPages = []; }
}
function editScrollY() { try { return editWin ? (editWin.scrollY || editWin.pageYOffset || 0) : 0; } catch { return 0; } }
function memoPage(docY) {
  for (const p of editPages) if (docY >= p.top && docY < p.top + p.height) return p.idx + 1;
  if (editPages.length) return Math.max(1, Math.min(editPages.length, Math.floor(docY / (editPages[0].height || 900)) + 1));
  return null;
}
function positionMemos() {
  const layer = $("memoLayer"); const sy = editScrollY();
  [...layer.children].forEach((note, i) => {
    if (!memos[i]) return;
    note.style.left = (memos[i].x ?? 30) + "px";
    note.style.top = ((memos[i].docY ?? 30) - sy) + "px";
  });
}
function renderMemos() {
  const layer = $("memoLayer"); layer.innerHTML = "";
  memos.forEach((m, i) => {
    const note = document.createElement("div"); note.className = "memo";
    note.innerHTML = `<div class="memo-head" title="드래그해서 문서 위에 붙이기"><span class="grip"></span>
        <button class="memo-del" title="메모 삭제"><i class="fi fi-rr-cross-small"></i></button></div>
      <textarea placeholder="이 위치를 이렇게 고쳐줘…">${esc(m.text)}</textarea>`;
    note.querySelector("textarea").oninput = (e) => { memos[i].text = e.target.value; saveMemos(); };
    note.querySelector(".memo-del").onclick = () => { memos.splice(i, 1); saveMemos(); renderMemos(); };
    enableMemoDrag(note, note.querySelector(".memo-head"), i);
    layer.appendChild(note);
  });
  positionMemos();
}
function enableMemoDrag(note, handle, i) {
  handle.addEventListener("mousedown", (e) => {
    if (e.target.closest(".memo-del")) return;
    e.preventDefault();
    const stage = $("editStage").getBoundingClientRect();
    const sx = e.clientX, sy = e.clientY, ox = note.offsetLeft, oy = note.offsetTop;
    const mv = (ev) => {
      let nx = ox + (ev.clientX - sx), ny = oy + (ev.clientY - sy);
      nx = Math.max(0, Math.min(nx, stage.width - note.offsetWidth));
      ny = Math.max(0, Math.min(ny, stage.height - 40));
      note.style.left = nx + "px"; note.style.top = ny + "px";
      memos[i].x = nx; memos[i].docY = ny + editScrollY();  // 문서 기준 위치
    };
    const up = () => { document.removeEventListener("mousemove", mv); document.removeEventListener("mouseup", up); saveMemos(); };
    document.addEventListener("mousemove", mv); document.addEventListener("mouseup", up);
  });
}
function addMemo() {
  if (!sessionId) return;
  const off = (memos.length * 22) % 180;
  memos.push({ x: 30 + off, docY: editScrollY() + 30 + off, text: "" });  // 현재 보고 있는 문서 위치에 붙임
  saveMemos(); renderMemos();
  const t = $("memoLayer").querySelector(".memo:last-child textarea"); if (t) t.focus();
}
function applyMemos() {
  const valid = memos.filter((m) => (m.text || "").trim());
  if (!valid.length || !sessionId) { alert("먼저 메모를 작성하세요."); return; }
  const lines = valid.map((m) => {
    const pg = memoPage(m.docY ?? 0);
    return `- ${pg ? `(${pg}페이지) ` : ""}${m.text.trim()}`;
  }).join("\n");
  sendMessage(`미리보기 문서에 붙인 아래 메모대로, 각 메모가 가리키는 위치(페이지)의 내용을 그대로 수정하고 output.hwpx에 저장해줘:\n${lines}`);
  switchTab("work");
}

/* ---- 인사말 ---- */
async function showGreeting() {
  const ov = $("greeting");
  ov.classList.remove("hidden", "fade");
  // 인사말 로드(최대 3.5초 대기), 그동안 로딩 점이 돈다
  try {
    const g = await Promise.race([
      getJSON("/api/greeting"),
      new Promise((res) => setTimeout(() => res(null), 3500)),
    ]);
    $("greetText").textContent = (g && g.text) || "환영합니다!";
  } catch { $("greetText").textContent = "환영합니다!"; }
  // 잠깐 보여준 뒤 자동으로 메인으로 전환(버튼 없음)
  await new Promise((r) => setTimeout(r, 1500));
  ov.classList.add("fade");
  setTimeout(() => ov.classList.add("hidden"), 450);
}

/* =========================================================== Dashboard */
async function loadDashboard() {
  const page = $("dashPage");
  page.innerHTML = `<h1>대시보드</h1><p class="lead">토큰 사용량과 활동을 한눈에 봅니다.</p>
    <div class="cards">${Array(4).fill('<div class="card"><div class="skel skel-card"></div></div>').join("")}</div>
    <div class="chartcard"><div class="skel" style="height:240px"></div></div>`;
  let d; try { d = await getJSON("/api/dashboard"); } catch { page.innerHTML = "<p class='empty'>불러오기 실패</p>"; return; }
  const t = d.totals;
  const maxVal = Math.max(1, ...d.weekly.map((w) => w.total));
  const rate = d.usd_krw || 0;
  const krw = (usd) => fmt(Math.round((usd || 0) * rate));
  page.innerHTML = `
    <h1>대시보드</h1><p class="lead">이 프로그램에서 사용한 토큰만 집계합니다. (Claude Agent SDK 실제 사용량 · 환율 $1=₩${fmt(Math.round(rate))})</p>
    <div class="cards">
      ${card("coin", "총 비용", "$" + (t.cost_usd || 0).toFixed(4), `₩${krw(t.cost_usd)}`)}
      ${card("layers", "총 토큰", fmt(t.total_tokens), `입력 ${fmt(t.input_tokens)} · 출력 ${fmt(t.output_tokens)} · 캐시 ${fmt(t.cache_tokens)}`)}
      ${card("cpu", "대화 턴", fmt(t.turns))}
      ${card("work", "채팅 수", fmt(d.session_count))}
    </div>
    <div class="chartcard">
      <h3>최근 7일 토큰 사용량</h3>
      <div class="bars">
        ${d.weekly.map((w) => `<div class="bcol">
          <div class="bar" style="height:${Math.round((w.total / maxVal) * 100)}%" data-v="${fmt(w.total)} 토큰 · $${(w.cost || 0).toFixed(4)} (₩${krw(w.cost)}) · ${w.turns}턴"></div>
          <div class="blbl">${w.label}</div></div>`).join("")}
      </div>
    </div>`;
}
function card(ic, k, v, sub) {
  return `<div class="card"><div class="k">${icon(ic, "ic sm")} ${k}</div><div class="v">${v}${sub ? ` <small>${sub}</small>` : ""}</div></div>`;
}
function fmt(n) { return (n || 0).toLocaleString(); }

/* =========================================================== Settings */
async function loadSettings() {
  const page = $("settingsPage");
  page.innerHTML = `<h1>설정</h1><p class="lead">불러오는 중…</p><div class="formcard"><div class="skel" style="height:160px"></div></div>`;
  CONFIG = await getJSON("/api/config");
  const p = CONFIG.profile, s = CONFIG.settings;
  page.innerHTML = `
    <h1>설정</h1><p class="lead">모든 세션에 적용되는 전역 설정입니다.</p>

    <div class="formcard">
      <h3>에이전트</h3><p class="desc">모델·노력·어투·항상 지킬 규칙</p>
      <div class="row2">
        <div class="field"><label>모델</label><select id="cs_model">${modelOpts(s.model)}</select></div>
        <div class="field"><label>노력 수준</label><select id="cs_effort">${effortOpts(s.effort)}</select></div>
      </div>
      <div class="field"><label>어투</label><input id="cs_tone" value="${esc(s.tone)}"/></div>
      <div class="field"><label>항상 지킬 규칙 (모든 세션 공통)</label><textarea id="cs_rules">${esc(s.global_rules)}</textarea></div>
      <div class="save-row"><button class="btn" id="saveAgent">${icon("check", "ic sm")} 저장</button><span class="saved" id="savedAgent">저장됨</span></div>
    </div>

    <div class="formcard">
      <h3>사용자 정보</h3><p class="desc">호칭·표현 최적화에 사용됩니다.</p>
      <div class="row2">
        <div class="field"><label>이름</label><input id="cp_name" value="${esc(p.name)}"/></div>
        <div class="field"><label>국적</label><input id="cp_nat" value="${esc(p.nationality)}"/></div>
      </div>
      <div class="row2">
        <div class="field"><label>나이</label><input id="cp_age" value="${esc(p.age)}"/></div>
        <div class="field"><label>직업/용도</label><input id="cp_occ" value="${esc(p.occupation)}"/></div>
      </div>
      <div class="save-row"><button class="btn" id="saveProfile">${icon("check", "ic sm")} 저장</button><span class="saved" id="savedProfile">저장됨</span></div>
    </div>

    <div class="formcard">
      <h3>Claude 연결</h3><p class="desc">구독 로그인 사용(기본). 또는 API 키 직접 입력.</p>
      <div class="field"><label>Anthropic API 키 ${s.api_key_set ? "(설정됨)" : "(미설정)"}</label>
        <input id="cs_apikey" type="password" placeholder="${s.api_key_set ? "변경하려면 입력" : "비우면 구독 로그인"}"/></div>
      <div class="save-row">
        <button class="btn ghost" id="testConn">${icon("refresh", "ic sm")} 연결 테스트</button>
        <button class="btn" id="saveKey">${icon("check", "ic sm")} 키 저장</button>
        <span class="saved" id="savedKey">저장됨</span>
      </div>
      <div id="connResult"></div>
    </div>`;

  $("saveAgent").onclick = async () => {
    await getJSON("/api/settings", jsonBody({
      model: $("cs_model").value, effort: $("cs_effort").value,
      tone: $("cs_tone").value.trim(), global_rules: $("cs_rules").value.trim(),
    }));
    flash("savedAgent");
  };
  $("saveProfile").onclick = async () => {
    await getJSON("/api/profile", jsonBody({
      name: $("cp_name").value.trim(), nationality: $("cp_nat").value.trim(),
      age: $("cp_age").value.trim(), occupation: $("cp_occ").value.trim(),
    }));
    flash("savedProfile");
  };
  $("saveKey").onclick = async () => {
    await getJSON("/api/settings", jsonBody({ api_key: $("cs_apikey").value.trim() }));
    flash("savedKey");
  };
  $("testConn").onclick = async () => {
    const box = $("connResult");
    box.innerHTML = `<div class="conn-status">${icon("refresh", "ic sm")} 확인 중…</div>`;
    try { const r = await getJSON("/api/claude/test", { method: "POST" });
      box.innerHTML = `<div class="conn-status ${r.connected ? "ok" : "bad"}">${icon(r.connected ? "check" : "zap", "ic sm")} ${esc(r.detail)}</div>`;
    } catch (e) { box.innerHTML = `<div class="conn-status bad">${esc(e.message)}</div>`; }
  };
}
function flash(id) { const e = $(id); e.classList.add("show"); setTimeout(() => e.classList.remove("show"), 1500); }

/* =========================================================== boot */
initTheme();
bindWizNav();
init();
