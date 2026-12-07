// @ts-check
/**
 * KisiKontrol browser SDK - embeds in the e-Sınav exam page (no build step, no dependencies).
 *
 *   import { KisiKontrolClient } from "https://kisikontrol.example.edu.tr/sdk/kisikontrol-client.js";
 *   const kk = new KisiKontrolClient({ streamUrl, streamToken, video: document.querySelector("video") });
 *   kk.addEventListener("hint", (e) => show(e.detail.message));
 *   await kk.start();
 *
 * The SDK only captures camera frames and sends them; every decision is made on the
 * server (ADR-0009). It never stores images.
 *
 * Events (CustomEvent.detail):
 *   "connection"  { state: "connecting" | "connected" | "reconnecting" | "closed", reason? }
 *   "hint"        { code, message, progress? }
 *   "overlay"     { faces: [{x, y, w, h, primary}], brightness, state }   (normalised boxes)
 *   "camera"      { state: "ready" | "error" | "ended", code?, label? }
 *   "error"       { code, message, fatal }
 */

export const SDK_VERSION = "1.0.0";

const FATAL_CLOSE_REASONS = new Set(["SESSION_ENDED", "REPLACED_BY_NEW_CONNECTION", "RATE_LIMITED"]);
const MAX_BACKOFF_MS = 10000;

/**
 * A timer that keeps ticking in background tabs: browsers throttle setTimeout in hidden
 * tabs, but not in dedicated workers.
 * @param {number} intervalMs
 * @param {() => void} onTick
 */
function startTicker(intervalMs, onTick) {
  try {
    const src = `let t=null;onmessage=(e)=>{clearInterval(t);if(e.data>0)t=setInterval(()=>postMessage(0),e.data)}`;
    const url = URL.createObjectURL(new Blob([src], { type: "text/javascript" }));
    const worker = new Worker(url);
    URL.revokeObjectURL(url);
    worker.onmessage = onTick;
    worker.postMessage(intervalMs);
    return () => worker.terminate();
  } catch {
    const id = setInterval(onTick, intervalMs);
    return () => clearInterval(id);
  }
}

/** @param {string} type @param {object} payload @param {string|null} sessionId */
function envelope(type, payload, sessionId = null) {
  return JSON.stringify({
    v: 1,
    type,
    id: crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) + Math.random(),
    ts: new Date().toISOString(),
    session_id: sessionId,
    seq: null,
    payload,
  });
}

export class KisiKontrolClient extends EventTarget {
  /**
   * @param {{ streamUrl: string, streamToken: string, video?: HTMLVideoElement,
   *           constraints?: MediaTrackConstraints }} options
   */
  constructor(options) {
    super();
    if (!options?.streamUrl || !options?.streamToken) {
      throw new Error("streamUrl and streamToken are required");
    }
    this.streamUrl = options.streamUrl;
    this.streamToken = options.streamToken;
    this.video = options.video ?? document.createElement("video");
    this.constraints = options.constraints ?? {
      width: { ideal: 640 },
      height: { ideal: 480 },
      facingMode: "user",
    };
    /** @type {WebSocket | null} */ this.ws = null;
    /** @type {MediaStream | null} */ this.stream = null;
    this.sessionId = null;
    this.config = { target_fps: 2, width: 640, height: 480, jpeg_quality: 0.75 };
    this.stopped = false;
    this.fatal = false;
    this.attempt = 0;
    this.sending = false;
    /** @type {(() => void) | null} */ this.stopTicker = null;
    /** @type {ReturnType<typeof setTimeout> | null} */ this.reconnectTimer = null;
    this.canvas = document.createElement("canvas");
    this.onVisibility = () =>
      this.sendEvent(document.visibilityState === "hidden" ? "PAGE_HIDDEN" : "PAGE_VISIBLE");
    this.onBlur = () => this.sendEvent("WINDOW_BLUR");
    this.onFocus = () => this.sendEvent("WINDOW_FOCUS");
  }

  /** @param {string} type @param {object} detail */
  emit(type, detail) {
    this.dispatchEvent(new CustomEvent(type, { detail }));
  }

  /** Connect to the server, then open the camera. */
  async start() {
    this.stopped = false;
    this.connect();
    document.addEventListener("visibilitychange", this.onVisibility);
    window.addEventListener("blur", this.onBlur);
    window.addEventListener("focus", this.onFocus);
    await this.openCamera();
  }

  async openCamera() {
    if (!navigator.mediaDevices?.getUserMedia) {
      this.cameraFailed("CAMERA_NOT_FOUND");
      throw new Error("This browser cannot access a camera");
    }
    try {
      this.stream = await navigator.mediaDevices.getUserMedia({ video: this.constraints, audio: false });
    } catch (err) {
      const name = /** @type {DOMException} */ (err).name;
      this.cameraFailed(name === "NotAllowedError" || name === "SecurityError" ? "CAMERA_PERMISSION_DENIED" : "CAMERA_NOT_FOUND");
      throw err;
    }
    const track = this.stream.getVideoTracks()[0];
    track.addEventListener("ended", () => {
      this.sendEvent("CAMERA_ENDED");
      this.emit("camera", { state: "ended" });
    });
    this.video.muted = true;
    this.video.playsInline = true;
    this.video.srcObject = this.stream;
    await this.video.play().catch(() => {});
    this.emit("camera", { state: "ready", label: track.label });
  }

  /** @param {string} code */
  cameraFailed(code) {
    this.sendEvent(code);
    this.emit("camera", { state: "error", code });
  }

  connect() {
    if (this.stopped || this.fatal) return;
    this.emit("connection", { state: this.attempt ? "reconnecting" : "connecting" });
    const ws = new WebSocket(this.streamUrl);
    ws.binaryType = "arraybuffer";
    this.ws = ws;
    ws.onopen = () => {
      const track = this.stream?.getVideoTracks()[0];
      const settings = track?.getSettings?.() ?? {};
      ws.send(
        envelope("stream.hello", {
          stream_token: this.streamToken,
          client: {
            sdk_version: SDK_VERSION,
            user_agent: navigator.userAgent.slice(0, 500),
            camera_label: track?.label?.slice(0, 250) ?? "",
            width: settings.width ?? 0,
            height: settings.height ?? 0,
          },
        }),
      );
    };
    ws.onmessage = (ev) => this.onMessage(ev);
    ws.onclose = (ev) => this.onClose(ev);
  }

  /** @param {MessageEvent} ev */
  onMessage(ev) {
    if (typeof ev.data !== "string") return;
    let msg;
    try {
      msg = JSON.parse(ev.data);
    } catch {
      return;
    }
    const p = msg.payload ?? {};
    switch (msg.type) {
      case "stream.ready":
      case "stream.config":
        this.sessionId = msg.session_id;
        this.config = { ...this.config, ...p };
        this.attempt = 0;
        this.emit("connection", { state: "connected" });
        this.startCapture();
        break;
      case "hint":
        this.emit("hint", p);
        break;
      case "frame.result":
        this.emit("overlay", p);
        break;
      case "stream.closed":
        if (FATAL_CLOSE_REASONS.has(p.reason)) this.fatal = true;
        this.emit("connection", { state: "closed", reason: p.reason });
        break;
      case "error":
        if (p.fatal) this.fatal = true;
        this.emit("error", p);
        break;
      default:
        break; // forward compatibility: ignore unknown messages
    }
  }

  /** @param {CloseEvent} ev */
  onClose(ev) {
    this.stopCapture();
    if (this.stopped || this.fatal || ev.code === 4401 || ev.code === 4403) {
      this.emit("connection", { state: "closed", reason: ev.reason || String(ev.code) });
      return;
    }
    this.attempt += 1;
    const delay = Math.min(MAX_BACKOFF_MS, 1000 * 2 ** (this.attempt - 1));
    this.emit("connection", { state: "reconnecting", in_ms: delay });
    this.reconnectTimer = setTimeout(() => this.connect(), delay);
  }

  startCapture() {
    this.stopCapture();
    const interval = Math.max(100, 1000 / (this.config.target_fps || 2));
    this.stopTicker = startTicker(interval, () => this.captureFrame());
  }

  stopCapture() {
    this.stopTicker?.();
    this.stopTicker = null;
  }

  captureFrame() {
    const ws = this.ws;
    const v = this.video;
    if (!ws || ws.readyState !== WebSocket.OPEN || this.sending) return;
    if (!v.videoWidth || v.readyState < 2) return;
    // Client-side backpressure: never queue frames on a slow network.
    if (ws.bufferedAmount > 256 * 1024) return;
    const scale = Math.min(1, this.config.width / v.videoWidth, this.config.height / v.videoHeight);
    const w = Math.round(v.videoWidth * scale);
    const h = Math.round(v.videoHeight * scale);
    if (this.canvas.width !== w) this.canvas.width = w;
    if (this.canvas.height !== h) this.canvas.height = h;
    const ctx = this.canvas.getContext("2d", { alpha: false });
    if (!ctx) return;
    ctx.drawImage(v, 0, 0, w, h);
    this.sending = true;
    this.canvas.toBlob(
      (blob) => {
        this.sending = false;
        if (blob && ws.readyState === WebSocket.OPEN) ws.send(blob);
      },
      "image/jpeg",
      this.config.jpeg_quality,
    );
  }

  /** @param {string} code */
  sendEvent(code) {
    if (this.ws?.readyState === WebSocket.OPEN) {
      this.ws.send(envelope("client.event", { code }, this.sessionId));
    }
  }

  /** Stop the camera and close the connection. */
  stop() {
    this.stopped = true;
    this.stopCapture();
    if (this.reconnectTimer) clearTimeout(this.reconnectTimer);
    document.removeEventListener("visibilitychange", this.onVisibility);
    window.removeEventListener("blur", this.onBlur);
    window.removeEventListener("focus", this.onFocus);
    this.stream?.getTracks().forEach((t) => t.stop());
    this.stream = null;
    this.ws?.close(1000, "client stop");
    this.ws = null;
  }
}
