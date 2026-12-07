// @ts-check
/** Shared helpers for the demo pages. */

// `label` is the short legend text; `text` matches the proctor timeline (esinav_demo/texts.py).
export const VIOLATIONS = [
  { code: "USER_MISSING", letter: "Y", label: "Yüz görünmüyor", text: "Öğrenci kamerada görünmüyor" },
  { code: "MULTIPLE_FACES", letter: "Ç", label: "Çoklu kişi", text: "Kamerada birden fazla kişi var" },
  { code: "IDENTITY_MISMATCH", letter: "K", label: "Kimlik uyuşmuyor", text: "Kameradaki kişi kayıtlı öğrenciyle uyuşmuyor" },
  { code: "SPOOFING_ATTEMPT", letter: "S", label: "Sahte görüntü", text: "Kameraya fotoğraf veya ekran tutuluyor olabilir" },
  { code: "STREAM_INTERRUPTED", letter: "B", label: "Bağlantı kesildi", text: "Kamera görüntüsü kesildi" },
];

/** Match confidence as a percentage; never claims a perfect 100 %. @param {number|null|undefined} c */
export function percent(c) {
  if (c == null) return "";
  return c >= 0.995 ? "%99+" : `%${Math.round(c * 100)}`;
}

export const RISK_TEXT = { LOW: "Düşük", MEDIUM: "Orta", HIGH: "Yüksek" };

/** @param {string} s */
export function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c] ?? c);
}

/** @param {string} iso */
export function clock(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  return d.toLocaleTimeString("tr-TR", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

/**
 * @param {string} url
 * @param {RequestInit & {json?: unknown}} [opts]
 */
export async function api(url, opts = {}) {
  const init = { ...opts, headers: { ...(opts.headers ?? {}) } };
  if (opts.json !== undefined) {
    init.body = JSON.stringify(opts.json);
    init.method = init.method ?? "POST";
    /** @type {Record<string,string>} */ (init.headers)["content-type"] = "application/json";
  }
  const res = await fetch(url, init);
  if (!res.ok) {
    let message = `${res.status} ${res.statusText}`;
    try {
      const body = await res.json();
      const d = body.detail;
      message = typeof d === "string" ? d : d?.message ?? (Array.isArray(d) ? d[0]?.msg : message);
    } catch {
      /* not JSON */
    }
    throw new Error(message);
  }
  return res.status === 204 ? null : res.json();
}

/** @param {string} path */
export function wsUrl(path) {
  return `${location.protocol === "https:" ? "wss" : "ws"}://${location.host}${path}`;
}

/**
 * A WebSocket that reconnects by itself.
 * @param {string} path @param {(msg: any) => void} onMessage @param {(up: boolean) => void} [onStatus]
 */
export function liveSocket(path, onMessage, onStatus) {
  let ws;
  let delay = 500;
  let closed = false;
  let ping;
  const open = () => {
    ws = new WebSocket(wsUrl(path));
    ws.onopen = () => {
      delay = 500;
      onStatus?.(true);
      ping = setInterval(() => ws.readyState === 1 && ws.send("ping"), 15000);
    };
    ws.onmessage = (e) => onMessage(JSON.parse(e.data));
    ws.onclose = () => {
      clearInterval(ping);
      onStatus?.(false);
      if (!closed) setTimeout(open, (delay = Math.min(delay * 2, 5000)));
    };
  };
  open();
  return { close: () => { closed = true; ws?.close(); } };
}

/** Render the five violation bubbles. @param {string[]} active @param {Record<string, number>} [counts] */
export function violationBubbles(active, counts = {}) {
  return VIOLATIONS.map(({ code, letter, label }) => {
    const on = active.includes(code);
    const past = !on && (counts[code] ?? 0) > 0;
    const cls = on ? "alert filled" : past ? "past" : "idle";
    const state = on ? "şu anda" : past ? `${counts[code]} kez oldu` : "yok";
    return `<span class="bubble ${cls}" title="${label}: ${state}" aria-label="${label}: ${state}">${letter}</span>`;
  }).join("");
}

/** A small accessible confirmation dialog (never window.confirm). */
export function confirmDialog(title, body, confirmText, danger = true) {
  return new Promise((resolve) => {
    const d = document.createElement("dialog");
    d.className = "confirm";
    d.innerHTML = `<form method="dialog" class="stack">
      <h2>${esc(title)}</h2><p>${esc(body)}</p>
      <div class="row"><button class="btn ${danger ? "danger" : ""}" value="yes">${esc(confirmText)}</button>
      <button class="btn secondary" value="no" autofocus>Vazgeç</button></div></form>`;
    document.body.append(d);
    d.addEventListener("close", () => { resolve(d.returnValue === "yes"); d.remove(); });
    d.showModal();
  });
}

/** Mean luminance of a video frame, 0-255 (local pre-check only; the server decides). */
export function frameBrightness(video) {
  const c = document.createElement("canvas");
  c.width = 64; c.height = 48;
  const ctx = c.getContext("2d");
  if (!ctx || !video.videoWidth) return null;
  ctx.drawImage(video, 0, 0, 64, 48);
  const d = ctx.getImageData(0, 0, 64, 48).data;
  let sum = 0;
  for (let i = 0; i < d.length; i += 4) sum += 0.299 * d[i] + 0.587 * d[i + 1] + 0.114 * d[i + 2];
  return sum / (d.length / 4);
}
