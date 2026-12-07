// @ts-check
import { api, esc, clock, liveSocket, violationBubbles, confirmDialog, VIOLATIONS, RISK_TEXT, percent } from "/static/js/common.js";

const $ = (id) => /** @type {any} */ (document.getElementById(id));
/** @type {Map<string, any>} */
const sessions = new Map();
/** @type {any[]} */
let events = [];
let openId = null;
let liveTimer = null;
const seen = new Set();

$("legend").innerHTML = VIOLATIONS.map((v) => `<span><span class="bubble alert filled" aria-hidden="true">${v.letter}</span>${v.label}</span>`).join("")
  + `<span><span class="bubble past" aria-hidden="true">Y</span>Daha önce oldu (yarı dolu)</span>`;

// ------------------------------------------------------------------ live connection
liveSocket("/ws/proctor", onMessage, (up) => {
  $("live-dot").className = up ? "bubble filled" : "bubble amber filled";
  $("live-text").textContent = up ? "Canlı" : "Yeniden bağlanıyor";
});

function onMessage(m) {
  if (m.type === "snapshot") {
    $("exam-title").textContent = m.exam.title;
    sessions.clear();
    m.sessions.forEach((s) => sessions.set(s.id, s));
    events = m.events;
    events.forEach((e) => seen.add(e.id));
    renderAll();
  } else if (m.type === "session") {
    sessions.set(m.session.id, m.session);
    renderTiles();
    if (openId === m.session.id) renderDrawer();
  } else if (m.type === "event") {
    sessions.set(m.session.id, m.session);
    events.push(m.event);
    if (events.length > 1000) events = events.slice(-1000);
    if (m.event.severity === "high" && $("sound").checked) beep();
    renderAll(m.event.id);
  }
}

// ------------------------------------------------------------------ render
function sorted() {
  const rank = (s) => (s.state === "ENDED" ? -1000 : 0) + s.active_violations.length * 100 + s.unread * 10 + s.risk_score;
  return [...sessions.values()].sort((a, b) => rank(b) - rank(a) || a.student.name.localeCompare(b.student.name, "tr"));
}

function renderAll(freshId) {
  renderTiles();
  renderFeed(freshId);
  if (openId) renderDrawer();
}

function renderTiles() {
  const list = sorted();
  $("empty").hidden = list.length > 0;
  const active = list.filter((s) => s.state !== "ENDED");
  $("c-total").textContent = active.length;
  $("c-exam").textContent = active.filter((s) => s.state === "MONITORING").length;
  $("c-wait").textContent = active.filter((s) => ["CREATED", "VERIFYING", "VERIFIED", "VERIFICATION_FAILED"].includes(s.state)).length;
  const hot = active.filter((s) => s.active_violations.length).length;
  $("c-alert").textContent = hot;
  $("c-alert-box").classList.toggle("hot", hot > 0);

  $("tiles").innerHTML = list
    .map((s) => {
      const hotTile = s.active_violations.length > 0 || s.state === "VERIFICATION_FAILED";
      const last = s.last_event ? `${clock(s.last_event.at)} ${s.last_event.text}` : "";
      const conn = s.state === "ENDED" ? "" : s.stream_connected ? `${s.fps ? s.fps.toFixed(1) : "–"} kare/sn` : "kamera bağlı değil";
      return `<button class="tile risk-${s.risk_level} ${hotTile ? "hot" : ""} ${s.state === "ENDED" ? "ended" : ""}" data-id="${s.id}"
          aria-label="${esc(s.student.name)}, ${esc(s.state_text)}, risk ${s.risk_score}">
        <div class="who"><b>${esc(s.student.name)}</b>${s.unread ? `<span class="badge" title="Görülmemiş uyarı">${s.unread}</span>` : `<span class="muted small">${esc(s.student.no)}</span>`}</div>
        <div class="state">${esc(s.state_text)}${s.mode === "ENROLLMENT_ONLY" ? ", fotoğrafsız kayıt" : ""}</div>
        <div class="bubbles">${violationBubbles(s.active_violations, s.violation_counts)}</div>
        <div class="risk ${s.risk_level}"><span>Risk ${s.risk_score}</span><span class="bar"><div style="width:${s.risk_score}%"></div></span><span class="muted">${conn}</span></div>
        <div class="last">${esc(last)}</div>
      </button>`;
    })
    .join("");
}

function eventHtml(e, fresh) {
  return `<div class="event ${e.severity} ${fresh ? "fresh" : ""}"><time datetime="${e.at}">${clock(e.at)}</time>
    <div><span class="who">${esc(e.student)}</span> <span class="text">${esc(e.text)}</span></div></div>`;
}

function renderFeed(freshId) {
  const only = $("only-alerts").checked;
  $("feed").innerHTML = events
    .filter((e) => !only || e.severity !== "info")
    .slice(-150)
    .reverse()
    .map((e) => eventHtml(e, e.id === freshId && !seen.has(e.id)))
    .join("") || `<p class="muted small" style="margin-top:12px">Olay yok.</p>`;
  if (freshId) seen.add(freshId);
}
$("only-alerts").addEventListener("change", () => renderFeed());

// ------------------------------------------------------------------ drawer
$("tiles").addEventListener("click", (e) => {
  const id = e.target.closest(".tile")?.dataset.id;
  if (id) openDrawer(id);
});

function openDrawer(id) {
  openId = id;
  const s = sessions.get(id);
  $("d-official").src = `/api/students/${encodeURIComponent(s.student.no)}/photo`;
  $("d-official").onerror = () => ($("d-official").alt = "Resmi fotoğraf yok");
  $("d-report").href = `/rapor?id=${id}`;
  stopLive();
  renderDrawer();
  $("drawer").showModal();
}

function renderDrawer() {
  const s = sessions.get(openId);
  if (!s) return;
  $("d-name").textContent = s.student.name;
  $("d-sub").textContent = `${s.student.no}, ${s.state_text}`;
  const v = s.verification;
  const verText = !v ? "Bekleniyor" : v.status === "VERIFIED" ? `Doğrulandı${v.confidence ? ` (${percent(v.confidence)})` : ""}` : v.status === "ENROLLED" ? "Fotoğrafsız kayıt" : "Başarısız";
  $("d-facts").innerHTML = [
    ["Kimlik", verText],
    ["Risk puanı", `${s.risk_score} (${RISK_TEXT[s.risk_level]})`],
    ["Kamera", s.stream_connected ? `Bağlı, ${s.fps ? s.fps.toFixed(1) : "–"} kare/sn` : "Bağlı değil"],
    ["Giriş", clock(s.started_at)],
  ].map(([k, val]) => `<div><dt>${k}</dt><dd>${esc(val)}</dd></div>`).join("");
  $("d-bubbles").innerHTML = violationBubbles(s.active_violations, s.violation_counts)
    + (s.warnings.length ? `<span class="muted small" style="margin-left:8px">Uyarı: ${s.warnings.map((w) => (w === "LOW_LIGHT" ? "ortam karanlık" : "ekrandan uzağa bakıyor")).join(", ")}</span>` : "");
  $("d-retry").hidden = s.state !== "VERIFICATION_FAILED";
  $("d-end").disabled = s.state === "ENDED";
  $("d-live-btn").disabled = !s.stream_connected;
  const tl = events.filter((e) => e.session_id === s.id).slice().reverse();
  $("d-timeline").innerHTML = tl.map((e) => eventHtml(e, false)).join("") || `<p class="muted">Henüz olay yok.</p>`;
}

function closeDrawer() {
  stopLive();
  openId = null;
  $("drawer").close();
}
$("d-close").addEventListener("click", closeDrawer);
$("drawer").addEventListener("close", () => { stopLive(); openId = null; });

// Live view: the proctor explicitly asks for it; frames are fetched on demand, never stored.
$("d-live-btn").addEventListener("click", () => (liveTimer ? stopLive() : startLive()));
function startLive() {
  const id = openId;
  const load = async () => {
    try {
      const res = await fetch(`/api/proctor/${id}/snapshot`);
      if (!res.ok) throw new Error((await res.json()).detail);
      const url = URL.createObjectURL(await res.blob());
      const img = $("d-live");
      const old = img.src;
      img.src = url;
      img.hidden = false;
      $("d-live-ph").hidden = true;
      if (old.startsWith("blob:")) URL.revokeObjectURL(old);
    } catch (err) {
      $("d-live-ph").textContent = `Görüntü alınamadı: ${err.message}`;
      $("d-live-ph").hidden = false;
      $("d-live").hidden = true;
    }
  };
  load();
  liveTimer = setInterval(load, 1500);
  $("d-live-btn").textContent = "Görüntüyü kapat";
}
function stopLive() {
  clearInterval(liveTimer);
  liveTimer = null;
  $("d-live").hidden = true;
  $("d-live-ph").hidden = false;
  $("d-live-ph").textContent = "Canlı görüntü kapalı";
  $("d-live-btn").textContent = "Görüntüyü aç";
}

$("d-msg-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const text = $("d-msg").value.trim();
  if (!text) return;
  await api(`/api/proctor/${openId}/message`, { json: { text } });
  $("d-msg").value = "";
});
$("d-ack").addEventListener("click", () => api(`/api/proctor/${openId}/ack`, { method: "POST" }));
$("d-retry").addEventListener("click", () => api(`/api/proctor/${openId}/retry`, { method: "POST" }).catch((err) => alertInline(err.message)));
$("d-note").addEventListener("click", async () => {
  const text = $("d-msg").value.trim();
  if (!text) { $("d-msg").focus(); $("d-msg").placeholder = "Önce notu bu alana yazın"; return; }
  await api(`/api/proctor/${openId}/note`, { json: { text } });
  $("d-msg").value = "";
});
$("d-end").addEventListener("click", async () => {
  const s = sessions.get(openId);
  if (await confirmDialog("Sınav sonlandırılsın mı?", `${s.student.name} adlı öğrencinin sınavı şimdi kapatılacak. Bu kararı yalnızca gözetmen verebilir.`, "Sınavı sonlandır")) {
    await api(`/api/proctor/${openId}/end`, { method: "POST" });
  }
});

function alertInline(msg) {
  $("d-timeline").insertAdjacentHTML("afterbegin", `<p class="notice error">${esc(msg)}</p>`);
}

// ------------------------------------------------------------------ sound
let audio;
function beep() {
  try {
    audio ??= new AudioContext();
    const o = audio.createOscillator();
    const g = audio.createGain();
    o.frequency.value = 880;
    g.gain.setValueAtTime(0.0001, audio.currentTime);
    g.gain.exponentialRampToValueAtTime(0.2, audio.currentTime + 0.02);
    g.gain.exponentialRampToValueAtTime(0.0001, audio.currentTime + 0.35);
    o.connect(g).connect(audio.destination);
    o.start();
    o.stop(audio.currentTime + 0.4);
  } catch { /* audio not allowed yet */ }
}
