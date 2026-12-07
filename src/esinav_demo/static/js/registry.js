// @ts-check
import { api, esc, confirmDialog } from "/static/js/common.js";

const $ = (id) => /** @type {any} */ (document.getElementById(id));
const video = $("video");
const preview = $("preview");
let photo = null; // data URL
let stream = null;

function showError(msg) {
  $("err").textContent = msg;
  $("err").hidden = !msg;
}

$("cam-btn").addEventListener("click", async () => {
  try {
    stream = await navigator.mediaDevices.getUserMedia({ video: { width: 640, height: 480, facingMode: "user" } });
    video.srcObject = stream;
    video.hidden = false;
    preview.hidden = true;
    $("guide").hidden = false;
    $("shot-btn").hidden = false;
    $("cam-caption").textContent = "Yüzünüzü çerçevenin içine alın ve fotoğrafı çekin";
    showError("");
  } catch {
    showError("Kameraya erişilemedi. Tarayıcı izinlerini kontrol edin veya dosya yükleyin.");
  }
});

$("shot-btn").addEventListener("click", () => {
  const c = document.createElement("canvas");
  c.width = video.videoWidth;
  c.height = video.videoHeight;
  const ctx = c.getContext("2d");
  if (!ctx) return;
  ctx.drawImage(video, 0, 0);
  photo = c.toDataURL("image/jpeg", 0.92);
  stopCamera();
  preview.src = photo;
  preview.hidden = false;
  $("cam-caption").textContent = "Fotoğraf hazır";
});

$("file").addEventListener("change", (e) => {
  const f = e.target.files?.[0];
  if (!f) return;
  if (f.size > 4_000_000) return showError("Fotoğraf 4 MB'tan büyük olamaz.");
  const reader = new FileReader();
  reader.onload = () => {
    photo = /** @type {string} */ (reader.result);
    stopCamera();
    preview.src = photo;
    preview.hidden = false;
    $("cam-caption").textContent = f.name;
  };
  reader.readAsDataURL(f);
});

function stopCamera() {
  stream?.getTracks().forEach((t) => t.stop());
  stream = null;
  video.hidden = true;
  $("guide").hidden = true;
  $("shot-btn").hidden = true;
}

$("form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const no = $("no").value.trim();
  const name = $("name").value.trim();
  if (!/^[0-9A-Za-z]{3,20}$/.test(no)) return showError("Öğrenci numarası 3-20 harf veya rakamdan oluşmalı.");
  if (name.length < 2) return showError("Ad soyad girin.");
  if (!photo) {
    const ok = await confirmDialog(
      "Fotoğrafsız kaydedilsin mi?",
      "Resmi fotoğraf olmadan kimlik doğrulanamaz; KisiKontrol yalnızca sınav başında bir kayıt alır ve gözetmen bunu görür.",
      "Fotoğrafsız kaydet",
      false,
    );
    if (!ok) return;
  }
  try {
    await api("/api/students", { json: { no, name, photo_base64: photo } });
    $("form").reset();
    photo = null;
    preview.hidden = true;
    $("cam-caption").textContent = "Fotoğraf seçilmedi";
    showError("");
    load();
  } catch (err) {
    showError(err.message);
  }
});

async function load() {
  const list = await api("/api/students");
  $("empty").hidden = list.length > 0;
  $("rows").innerHTML = list
    .map(
      (s) => `<tr>
        <td>${s.has_photo ? `<img class="thumb" alt="" src="/api/students/${encodeURIComponent(s.no)}/photo?t=${Date.now()}">` : `<span class="bubble idle" title="Fotoğraf yok">?</span>`}</td>
        <td>${esc(s.no)}</td><td>${esc(s.name)}</td>
        <td><button class="btn danger small" data-del="${esc(s.no)}">Sil</button></td></tr>`,
    )
    .join("");
}

$("rows").addEventListener("click", async (e) => {
  const no = e.target.closest("[data-del]")?.dataset.del;
  if (!no) return;
  if (await confirmDialog("Öğrenci silinsin mi?", `${no} numaralı öğrencinin kaydı silinecek.`, "Sil")) {
    await api(`/api/students/${encodeURIComponent(no)}`, { method: "DELETE" });
    load();
  }
});

load();
