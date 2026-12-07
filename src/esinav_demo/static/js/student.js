// @ts-check
import { api, esc, liveSocket, confirmDialog, frameBrightness, percent } from "/static/js/common.js";

const $ = (id) => /** @type {any} */ (document.getElementById(id));
const ORDER = ["check", "consent", "verify", "exam"];

const app = {
  config: /** @type {any} */ (null),
  session: /** @type {any} */ (null),
  kk: /** @type {any} */ (null),
  socket: /** @type {any} */ (null),
  view: "login",
  state: "CREATED",
  checkStream: /** @type {MediaStream|null} */ (null),
};

function show(view) {
  app.view = view;
  document.querySelectorAll("[data-view]").forEach((el) => {
    /** @type {HTMLElement} */ (el).hidden = el.getAttribute("data-view") !== view;
  });
  const idx = ORDER.indexOf(view);
  $("steps").hidden = idx < 0;
  document.querySelectorAll("#steps li").forEach((li, i) => {
    li.classList.toggle("done", i < idx);
    if (i === idx) li.setAttribute("aria-current", "step");
    else li.removeAttribute("aria-current");
  });
  const first = document.querySelector(`[data-view="${view}"] h1, [data-view="${view}"] h2`);
  if (first) { first.setAttribute("tabindex", "-1"); /** @type {HTMLElement} */ (first).focus(); }
}

// ------------------------------------------------------------------ login
async function init() {
  app.config = await api("/api/config");
  $("exam-title").textContent = app.config.exam.title;
  const students = await api("/api/students");
  $("student-list").innerHTML = students.map((s) => `<option value="${esc(s.no)}">${esc(s.name)}</option>`).join("");
  if (students.length === 1) $("no").value = students[0].no;
  $("no").focus();
}

$("login-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  $("login-btn").disabled = true;
  $("login-err").hidden = true;
  try {
    app.session = await api("/api/exam/login", { json: { no: $("no").value } });
    $("who").textContent = `${app.session.student.name} (${app.session.student.no})`;
    app.socket = liveSocket(`/ws/student/${app.session.session_id}`, onBackend);
    show("check");
    runChecks();
  } catch (err) {
    $("login-err").textContent = err.message;
    $("login-err").hidden = false;
  } finally {
    $("login-btn").disabled = false;
  }
});

// ------------------------------------------------------------------ system check
function item(id, title) {
  return `<li id="ck-${id}"><span class="bubble idle" aria-hidden="true"></span><div><b>${title}</b><div class="detail">Kontrol ediliyor…</div></div></li>`;
}
function setItem(id, ok, detail) {
  const li = $(`ck-${id}`);
  li.querySelector(".bubble").className = `bubble ${ok === true ? "filled" : ok === "warn" ? "amber filled" : "alert filled"}`;
  li.querySelector(".detail").textContent = detail;
}

async function runChecks() {
  $("checklist").innerHTML = [item("browser", "Tarayıcı"), item("server", "KisiKontrol sunucusu"), item("camera", "Kamera"), item("light", "Ortam ışığı")].join("");
  $("check-next").disabled = true;
  $("check-err").hidden = true;
  let ok = true;

  const browserOk = !!(navigator.mediaDevices?.getUserMedia && window.WebSocket && HTMLCanvasElement.prototype.toBlob);
  setItem("browser", browserOk || "fail", browserOk ? "Kamera ve canlı bağlantı destekleniyor." : "Bu tarayıcı desteklenmiyor. Güncel Chrome, Edge veya Firefox kullanın.");
  ok &&= browserOk;

  try {
    const h = await (await fetch(`${app.config.kk_base}/health`)).json();
    setItem("server", h.ready || "fail", h.ready ? `Bağlantı kuruldu (sürüm ${h.version}).` : "Sunucu hazırlanıyor, birkaç saniye sonra tekrar deneyin.");
    ok &&= !!h.ready;
  } catch {
    setItem("server", "fail", "Sunucuya ulaşılamıyor. İnternet bağlantınızı kontrol edin.");
    ok = false;
  }

  try {
    app.checkStream ??= await navigator.mediaDevices.getUserMedia({ video: { width: 640, height: 480, facingMode: "user" } });
    const v = $("check-video");
    v.srcObject = app.checkStream;
    await v.play().catch(() => {});
    await new Promise((r) => setTimeout(r, 700));
    const label = app.checkStream.getVideoTracks()[0]?.label || "kamera";
    setItem("camera", true, `${label} çalışıyor.`);
    const b = frameBrightness(v);
    if (b === null) setItem("light", "warn", "Ölçülemedi.");
    else if (b < 50) { setItem("light", "fail", "Ortam çok karanlık. Yüzünüzü önden aydınlatın."); ok = false; }
    else setItem("light", true, "Yeterli.");
  } catch (err) {
    const denied = err?.name === "NotAllowedError";
    setItem("camera", "fail", denied ? "Kamera izni verilmedi. Adres çubuğundaki kamera simgesinden izin verin." : "Kamera bulunamadı.");
    setItem("light", "warn", "Kamera olmadan ölçülemedi.");
    ok = false;
  }
  $("check-next").disabled = !ok;
  if (!ok) { $("check-err").textContent = "Devam etmek için kırmızı işaretli sorunları giderin ve tekrar kontrol edin."; $("check-err").hidden = false; }
}
$("check-retry").addEventListener("click", runChecks);
$("check-next").addEventListener("click", () => {
  app.checkStream?.getTracks().forEach((t) => t.stop());
  app.checkStream = null;
  show("consent");
});

// ------------------------------------------------------------------ consent
$("consent-box").addEventListener("change", (e) => ($("consent-next").disabled = !e.target.checked));
$("consent-next").addEventListener("click", () => { show("verify"); startVerification(); });

// ------------------------------------------------------------------ verification (KisiKontrol SDK)
async function startVerification() {
  const { KisiKontrolClient } = await import(app.config.sdk_url);
  const kk = new KisiKontrolClient({
    streamUrl: app.session.stream_url,
    streamToken: app.session.stream_token,
    video: $("video"),
  });
  app.kk = kk;
  kk.addEventListener("hint", (e) => onHint(e.detail));
  kk.addEventListener("overlay", (e) => drawOverlay(e.detail));
  kk.addEventListener("connection", (e) => {
    const s = e.detail.state;
    $("conn").textContent = { connecting: "Bağlanıyor…", connected: "Bağlandı", reconnecting: "Bağlantı koptu, yeniden bağlanılıyor…", closed: "Bağlantı kapandı" }[s] ?? s;
    $("mon-dot").className = s === "connected" ? "bubble filled" : "bubble amber filled";
  });
  kk.addEventListener("camera", (e) => {
    if (e.detail.state !== "ready") {
      $("verify-err").textContent = e.detail.code === "CAMERA_PERMISSION_DENIED" ? "Kamera izni verilmedi. İzin verip sayfayı yenileyin." : "Kamera kapandı veya bulunamadı.";
      $("verify-err").hidden = false;
    }
  });
  kk.addEventListener("error", (e) => {
    if (e.detail.fatal) { $("verify-err").textContent = "Oturum geçersiz. Sayfayı yenileyip tekrar giriş yapın."; $("verify-err").hidden = false; }
  });
  try { await kk.start(); } catch { /* reported through the camera event */ }
}

function onHint(h) {
  const target = app.view === "exam" ? $("mon-hint") : $("hint");
  if (app.view === "exam") {
    target.textContent = h.code === "MONITORING" ? "" : h.message;
  } else {
    target.textContent = h.message;
    if (typeof h.progress === "number") $("progress").style.width = `${Math.round(h.progress * 100)}%`;
  }
}

function drawOverlay(o) {
  const canvas = app.view === "exam" ? $("mini-overlay") : $("overlay");
  const rect = canvas.getBoundingClientRect();
  canvas.width = rect.width * devicePixelRatio;
  canvas.height = rect.height * devicePixelRatio;
  const ctx = canvas.getContext("2d");
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  ctx.lineWidth = 3 * devicePixelRatio;
  for (const f of o.faces) {
    ctx.strokeStyle = f.primary && o.faces.length === 1 ? "#3fbf8f" : "#ff6a5f";
    ctx.strokeRect(f.x * canvas.width, f.y * canvas.height, f.w * canvas.width, f.h * canvas.height);
  }
}

// ------------------------------------------------------------------ backend (e-Sınav) messages
function onBackend(m) {
  if (m.type === "state") {
    app.state = m.state;
    if (m.finished || m.state === "ENDED") return finishView();
    if (m.state === "VERIFIED" && app.view === "verify") {
      $("start-exam").hidden = false;
      const conf = m.verification?.confidence;
      $("hint").textContent = m.verification?.status === "ENROLLED" ? "Kaydınız alındı. Sınava başlayabilirsiniz." : `Kimliğiniz doğrulandı${conf ? ` (${percent(conf)})` : ""}.`;
      $("progress").style.width = "100%";
    }
    if (m.state === "VERIFICATION_FAILED") {
      $("hint").textContent = "Kimliğiniz doğrulanamadı. Gözetmen size yeniden deneme hakkı verebilir; bu sayfada bekleyin.";
      $("progress").style.width = "0%";
    }
    if (m.state === "VERIFYING" && app.view === "exam") {
      $("mon-text").textContent = "Kimliğiniz yeniden doğrulanıyor…";
      $("mon-dot").className = "bubble amber filled";
    }
    if (m.state === "MONITORING" && app.view === "exam") {
      $("mon-text").textContent = "Sınav izleniyor";
      $("mon-dot").className = "bubble filled";
    }
    if (m.state === "MONITORING" && app.view === "verify") enterExam();
  } else if (m.type === "message") {
    const box = $("messages");
    box.hidden = false;
    box.insertAdjacentHTML("afterbegin", `<p><b>Gözetmen:</b> ${esc(m.text)}</p>`);
  } else if (m.type === "ended_by_proctor") {
    finishView("Sınavınız gözetmen tarafından sonlandırıldı", "Kamera kapatıldı. Lütfen gözetmeninizle iletişime geçin.");
  }
}

$("start-exam").addEventListener("click", async () => {
  $("start-exam").disabled = true;
  try {
    await api(`/api/exam/${app.session.session_id}/start`, { method: "POST" });
    enterExam();
  } catch (err) {
    $("verify-err").textContent = err.message;
    $("verify-err").hidden = false;
    $("start-exam").disabled = false;
  }
});

// ------------------------------------------------------------------ exam
let deadline = 0;
function enterExam() {
  if (app.view === "exam") return;
  show("exam");
  $("mini").srcObject = $("video").srcObject;
  $("exam-form").innerHTML = app.config.exam.questions
    .map(
      (q, i) => `<fieldset class="question" style="border:0;margin:0;padding:20px 0"><legend class="visually-hidden">Soru ${i + 1}</legend>
        <p>${i + 1}. ${esc(q.q)}</p>
        ${q.options.map((o, j) => `<label class="answer"><input type="radio" name="q${i}" value="${j}"><span class="bubble">${"ABCD"[j]}</span>${esc(o)}</label>`).join("")}
      </fieldset>`,
    )
    .join("");
  deadline = Date.now() + app.config.exam.duration_min * 60_000;
  setInterval(tickTimer, 1000);
  tickTimer();
  for (const evt of ["copy", "paste", "contextmenu"]) {
    document.addEventListener(evt, (e) => {
      e.preventDefault();
      report({ copy: "COPY", paste: "PASTE", contextmenu: "CONTEXT_MENU" }[evt]);
    });
  }
  document.addEventListener("fullscreenchange", () => report(document.fullscreenElement ? "FULLSCREEN_ENTER" : "FULLSCREEN_EXIT"));
}

function tickTimer() {
  const left = Math.max(0, deadline - Date.now());
  const m = Math.floor(left / 60000), s = Math.floor((left % 60000) / 1000);
  $("timer").textContent = `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
  $("timer").classList.toggle("low", left < 120_000);
  if (left === 0 && app.view === "exam") submit(true);
}

function report(code) {
  api(`/api/exam/${app.session.session_id}/event`, { json: { code } }).catch(() => {});
}

$("fullscreen").addEventListener("click", () => document.documentElement.requestFullscreen?.().catch(() => {}));
$("finish").addEventListener("click", async () => {
  if (await confirmDialog("Sınav teslim edilsin mi?", "Teslim ettikten sonra cevaplarınızı değiştiremezsiniz.", "Teslim et", false)) submit(false);
});

async function submit() {
  const answers = {};
  new FormData($("exam-form")).forEach((v, k) => (answers[k] = Number(v)));
  await api(`/api/exam/${app.session.session_id}/finish`, { json: { answers } }).catch(() => {});
  finishView();
}

function finishView(title, text) {
  if (app.view === "done") return;
  app.kk?.stop();
  app.socket?.close();
  if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
  if (title) $("done-title").textContent = title;
  if (text) $("done-text").textContent = text;
  show("done");
}

init().catch((err) => {
  $("login-err").textContent = `Sayfa yüklenemedi: ${err.message}`;
  $("login-err").hidden = false;
});
