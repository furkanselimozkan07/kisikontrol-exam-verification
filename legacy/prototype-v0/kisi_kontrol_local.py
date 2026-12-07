#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
KisiKontrol - Local Camera Mode
Açıklama: Lokal kamerayla çalışan basit versiyon
WebSocket yok - direkt kamera ve terminal output
"""

import cv2
import numpy as np
import logging
import time
from enum import Enum
from typing import Dict, Optional, List, Tuple
from datetime import datetime

# ==================== LOGGİNG SETUP ====================
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# ==================== SABİTLER ====================
MIN_CONFIDENCE_THRESHOLD = 60   # %60 - LBP+Hist kombine için optimize
BRIGHTNESS_THRESHOLD = 30       # Işık seviyesi eşiği
FRAME_INTERVAL_MS = 500         # 2 FPS → her 500ms'de bir analiz frame'i

# ==================== TOLERANS SÜRELERİ (saniye) ====================
TOLERANCE_USER_MISSING       = 3
TOLERANCE_MULTIPLE_FACES     = 2
TOLERANCE_IDENTITY_MISMATCH  = 0   # Anında
TOLERANCE_SPOOFING           = 5

# ==================== STATE MACHINE ENUM ====================
class SystemState(Enum):
    IDLE       = "IDLE"
    VERIFYING  = "VERIFYING"
    MONITORING = "MONITORING"
    ERROR      = "ERROR"

class ViolationType(Enum):
    USER_MISSING       = "USER_MISSING"
    MULTIPLE_FACES     = "MULTIPLE_FACES"
    IDENTITY_MISMATCH  = "IDENTITY_MISMATCH"
    SPOOFING_ATTEMPT   = "SPOOFING_ATTEMPT"

# ==================== YARDIMCI FONKSİYONLAR ====================

def calculate_brightness(frame: np.ndarray) -> float:
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    return float(np.mean(gray))


def detect_face_cascade(frame: np.ndarray) -> Tuple[int, List]:
    """
    Hem frontal hem profil cascade kullanarak daha güvenilir yüz tespiti.
    scaleFactor ve minNeighbors değerleri performans/doğruluk dengesi için ayarlandı.
    """
    frontal_cascade = cv2.CascadeClassifier(
        cv2.data.haarcascades + 'haarcascade_frontalface_default.xml'
    )
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    # equalizeHist → farklı ışık koşullarında tespiti iyileştirir
    gray_eq = cv2.equalizeHist(gray)

    faces = frontal_cascade.detectMultiScale(
        gray_eq,
        scaleFactor=1.1,
        minNeighbors=5,
        minSize=(80, 80)       # Küçük/yanlış pozitif yüzleri filtrele
    )

    if len(faces) == 0:
        return 0, []
    return len(faces), [tuple(f) for f in faces]


def extract_face_feature(frame: np.ndarray, face: tuple) -> Optional[np.ndarray]:
    """
    LBP (Local Binary Pattern) + renk histogramı kombine özellik vektörü.
    Saf histogram'a kıyasla kişi ayrımında çok daha güvenilir.
    """
    x, y, w, h = face
    # Biraz margin ekle, yüz kenarları kesilmesin
    margin = int(min(w, h) * 0.1)
    x1 = max(0, x - margin)
    y1 = max(0, y - margin)
    x2 = min(frame.shape[1], x + w + margin)
    y2 = min(frame.shape[0], y + h + margin)

    face_roi = frame[y1:y2, x1:x2]
    if face_roi.size == 0:
        return None

    face_resized = cv2.resize(face_roi, (64, 64))

    # --- LBP özelliği ---
    gray_face = cv2.cvtColor(face_resized, cv2.COLOR_BGR2GRAY)
    lbp = _compute_lbp(gray_face)
    lbp_hist, _ = np.histogram(lbp.ravel(), bins=256, range=(0, 256))
    lbp_hist = lbp_hist.astype(np.float32)
    lbp_hist /= (lbp_hist.sum() + 1e-7)

    # --- Renk histogramı (HSV uzayında daha kararlı) ---
    hsv_face = cv2.cvtColor(face_resized, cv2.COLOR_BGR2HSV)
    h_hist = cv2.calcHist([hsv_face], [0], None, [32], [0, 180]).flatten()
    s_hist = cv2.calcHist([hsv_face], [1], None, [32], [0, 256]).flatten()
    h_hist /= (h_hist.sum() + 1e-7)
    s_hist /= (s_hist.sum() + 1e-7)

    feature = np.concatenate([lbp_hist, h_hist, s_hist])
    return feature.astype(np.float32)


def _compute_lbp(gray: np.ndarray) -> np.ndarray:
    """Basit LBP hesaplama (8-komşu, uniform)."""
    lbp = np.zeros_like(gray, dtype=np.uint8)
    for dy, dx in [(-1,-1),(-1,0),(-1,1),(0,1),(1,1),(1,0),(1,-1),(0,-1)]:
        shifted = np.roll(np.roll(gray, dy, axis=0), dx, axis=1)
        lbp = (lbp << 1) | (gray >= shifted).astype(np.uint8)
    return lbp


def calculate_similarity(f1: np.ndarray, f2: np.ndarray) -> float:
    """
    Cosine similarity (0–100).
    LBP+Hist vektörü için Bhattacharyya'dan daha kararlı.
    """
    if f1 is None or f2 is None:
        return 0.0
    dot   = float(np.dot(f1, f2))
    norm  = (np.linalg.norm(f1) * np.linalg.norm(f2)) + 1e-7
    cos   = dot / norm                # -1 … 1
    score = max(0.0, cos) * 100.0     # 0 … 100
    return score


def mock_liveness_check(frame: np.ndarray, face: tuple) -> bool:
    """Canlılık kontrolü taslak – şimdilik her zaman True döner."""
    return True

# ==================== KISİKONTROL SINIFI ====================

class KisiKontrol:
    """Lokal kamerayla yüz doğrulama ve izleme."""

    def __init__(self):
        self.state = SystemState.IDLE
        self.camera: Optional[cv2.VideoCapture] = None
        self.reference_feature: Optional[np.ndarray] = None

        self.violation_counters: Dict[ViolationType, float] = {
            ViolationType.USER_MISSING:      0.0,
            ViolationType.MULTIPLE_FACES:    0.0,
            ViolationType.IDENTITY_MISMATCH: 0.0,
            ViolationType.SPOOFING_ATTEMPT:  0.0,
        }
        self.violation_thresholds: Dict[ViolationType, float] = {
            ViolationType.USER_MISSING:      TOLERANCE_USER_MISSING,
            ViolationType.MULTIPLE_FACES:    TOLERANCE_MULTIPLE_FACES,
            ViolationType.IDENTITY_MISMATCH: TOLERANCE_IDENTITY_MISMATCH,
            ViolationType.SPOOFING_ATTEMPT:  TOLERANCE_SPOOFING,
        }
        self.last_violation_sent: Optional[ViolationType] = None
        logger.info("✓ KisiKontrol sistemi başlatıldı (Local Camera Mode)")

    def reset_violation_counters(self):
        for k in self.violation_counters:
            self.violation_counters[k] = 0.0

    def initialize_camera(self) -> bool:
        try:
            self.camera = cv2.VideoCapture(0)
            if not self.camera.isOpened():
                logger.error("✗ Kamera açılamadı")
                return False
            self.camera.set(cv2.CAP_PROP_FRAME_WIDTH,  640)
            self.camera.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
            self.camera.set(cv2.CAP_PROP_FPS, 30)
            logger.info("✓ Kamera başarıyla başlatıldı")
            return True
        except Exception as e:
            logger.error(f"✗ Kamera başlatma hatası: {e}")
            return False

    def release_camera(self):
        if self.camera:
            self.camera.release()
            self.camera = None

    # ------------------------------------------------------------------
    # FAZ 1 – Manuel fotoğraf çekimi ile referans kayıt
    # ------------------------------------------------------------------
    def phase1_verify_identity(self) -> bool:
        """
        Kamerayı aç, canlı görüntü göster.
        Kullanıcı hazır olunca SPACE'e basar → referans fotoğraf çekilir.
        Başarılı yakalamada VERIFIED bildirilir.
        """
        logger.info("╔════════════════════════════════════╗")
        logger.info("║   FAZ 1: KİŞİ DOĞRULAMA            ║")
        logger.info("╚════════════════════════════════════╝")
        self.state = SystemState.VERIFYING

        if not self.initialize_camera():
            return False

        window_name = "KisiKontrol - Referans Fotograf Cek"
        logger.info("📸 Kamera açık. Yüzünüzü ortala ve SPACE tuşuna basın.")
        logger.info("   Çıkmak için 'q'.\n")

        captured = False

        while True:
            ret, frame = self.camera.read()
            if not ret:
                logger.error("✗ Kameradan görüntü alınamadı")
                break

            # Işık kontrolü
            brightness = calculate_brightness(frame)
            low_light  = brightness < BRIGHTNESS_THRESHOLD

            # Yüz tespiti (sadece görsel için)
            face_count, faces = detect_face_cascade(frame)
            display = frame.copy()

            for (x, y, w, h) in faces:
                color = (0, 255, 0) if face_count == 1 else (0, 0, 255)
                cv2.rectangle(display, (x, y), (x+w, y+h), color, 2)

            # Yönlendirme mesajı
            if low_light:
                msg    = "DUSUK ISIK - Daha fazla aydinlatma saglayin!"
                mcolor = (0, 0, 255)
            elif face_count == 0:
                msg    = "Yuz bulunamadi - Kameraya dogru bakin"
                mcolor = (0, 165, 255)
            elif face_count > 1:
                msg    = "Birden fazla yuz! Sadece siz olun."
                mcolor = (0, 0, 255)
            else:
                msg    = "Hazir! SPACE = Fotograf cek  |  Q = Cikis"
                mcolor = (0, 255, 0)

            cv2.putText(display, msg, (10, 30),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.65, mcolor, 2)
            cv2.putText(display, f"Isik: {brightness:.0f}  Yuz: {face_count}", (10, 60),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, (200, 200, 200), 1)

            cv2.imshow(window_name, display)
            key = cv2.waitKey(1) & 0xFF

            if key == ord('q'):
                logger.info("✗ Kullanıcı çıktı.")
                break

            if key == ord(' '):   # SPACE → fotoğraf çek
                if low_light:
                    logger.warning("⚠️  Işık yetersiz, fotoğraf çekilemedi.")
                    continue
                if face_count != 1:
                    logger.warning(f"⚠️  Tam olarak 1 yüz gerekli (şu an: {face_count}). Tekrar deneyin.")
                    continue

                # Referans özelliği çıkart
                self.reference_feature = extract_face_feature(frame, faces[0])
                if self.reference_feature is not None:
                    # Ekranda 1 sn yeşil onay göster
                    ok_display = display.copy()
                    cv2.putText(ok_display, "REFERANS KAYDEDILDI - VERIFIED",
                                (10, display.shape[0] - 20),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
                    cv2.imshow(window_name, ok_display)
                    cv2.waitKey(1200)

                    logger.info("✓ Referans yüz başarıyla kaydedildi! → VERIFIED")
                    self.state = SystemState.MONITORING
                    captured = True
                    break
                else:
                    logger.warning("⚠️  Özellik çıkarılamadı, tekrar deneyin.")

        cv2.destroyWindow(window_name)
        return captured

    # ------------------------------------------------------------------
    # FAZ 2 – Gerçek Zamanlı İzleme
    # ------------------------------------------------------------------
    def phase2_monitor_violations(self) -> None:
        """
        2 FPS analiz hızında sürekli izleme.
        UI her frame'de güncellenir (kasma yok), analiz ise
        FRAME_INTERVAL_MS'de bir yapılır.
        """
        logger.info("\n╔════════════════════════════════════╗")
        logger.info("║   FAZ 2: GERCEK ZAMANLI IZLEME     ║")
        logger.info("╚════════════════════════════════════╝")
        logger.info("→ Çıkmak için 'q'\n")

        self.reset_violation_counters()

        window_name = "KisiKontrol - Izleme Modu"
        frame_count  = 0
        start_time   = time.time()
        last_analysis_time = 0.0   # son analiz zamanı

        # Her analiz döngüsünde geçen süreyi ölçeceğiz
        interval_sec = FRAME_INTERVAL_MS / 1000.0  # 0.5 s

        try:
            while self.state == SystemState.MONITORING and self.camera:
                ret, frame = self.camera.read()
                if not ret:
                    break

                now = time.time()
                display = frame.copy()

                # --- ANALIZ BLOGU (2 FPS) ---
                do_analysis = (now - last_analysis_time) >= interval_sec
                violations_detected = []

                if do_analysis:
                    last_analysis_time = now
                    frame_count += 1

                    face_count, faces = detect_face_cascade(frame)

                    # Yüz çerçeveleri
                    for (x, y, w, h) in faces:
                        color = (0, 255, 0) if face_count == 1 else (0, 0, 255)
                        cv2.rectangle(display, (x, y), (x+w, y+h), color, 2)

                    # 1. USER_MISSING
                    if face_count == 0:
                        self.violation_counters[ViolationType.USER_MISSING]      += interval_sec
                        self.violation_counters[ViolationType.MULTIPLE_FACES]     = 0.0
                        self.violation_counters[ViolationType.IDENTITY_MISMATCH]  = 0.0
                        if self.violation_counters[ViolationType.USER_MISSING] >= \
                           self.violation_thresholds[ViolationType.USER_MISSING]:
                            violations_detected.append(ViolationType.USER_MISSING)

                    # 2. MULTIPLE_FACES
                    elif face_count > 1:
                        self.violation_counters[ViolationType.MULTIPLE_FACES]    += interval_sec
                        self.violation_counters[ViolationType.USER_MISSING]       = 0.0
                        self.violation_counters[ViolationType.IDENTITY_MISMATCH]  = 0.0
                        if self.violation_counters[ViolationType.MULTIPLE_FACES] >= \
                           self.violation_thresholds[ViolationType.MULTIPLE_FACES]:
                            violations_detected.append(ViolationType.MULTIPLE_FACES)

                    # 3. IDENTITY_MISMATCH + SPOOFING
                    else:  # face_count == 1
                        self.violation_counters[ViolationType.USER_MISSING]    = 0.0
                        self.violation_counters[ViolationType.MULTIPLE_FACES]  = 0.0

                        feature = extract_face_feature(frame, faces[0])
                        if feature is not None and self.reference_feature is not None:
                            similarity = calculate_similarity(feature, self.reference_feature)

                            # Ekrana benzerlik yüzdesi yaz
                            sim_color = (0, 255, 0) if similarity >= MIN_CONFIDENCE_THRESHOLD else (0, 0, 255)
                            cv2.putText(display,
                                        f"Benzerlik: %{similarity:.1f}",
                                        (10, 90),
                                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, sim_color, 2)

                            if similarity < MIN_CONFIDENCE_THRESHOLD:
                                # IDENTITY_MISMATCH anında tetiklenir (tolerans=0)
                                violations_detected.append(ViolationType.IDENTITY_MISMATCH)
                                self.violation_counters[ViolationType.IDENTITY_MISMATCH] += interval_sec
                            else:
                                self.violation_counters[ViolationType.IDENTITY_MISMATCH] = 0.0

                        # SPOOFING (taslak)
                        is_live = mock_liveness_check(frame, faces[0])
                        if not is_live:
                            self.violation_counters[ViolationType.SPOOFING_ATTEMPT] += interval_sec
                            if self.violation_counters[ViolationType.SPOOFING_ATTEMPT] >= \
                               self.violation_thresholds[ViolationType.SPOOFING_ATTEMPT]:
                                violations_detected.append(ViolationType.SPOOFING_ATTEMPT)
                        else:
                            self.violation_counters[ViolationType.SPOOFING_ATTEMPT] = 0.0

                    # Alert log
                    for v in violations_detected:
                        if self.last_violation_sent != v:
                            logger.warning(f"⚠️  ALERT: {v.value}")
                            self.last_violation_sent = v

                    if not violations_detected:
                        self.last_violation_sent = None

                    # Her 10 analiz frame'inde özet log
                    if frame_count % 10 == 0:
                        active = {k.value: f"{v:.1f}s"
                                  for k, v in self.violation_counters.items() if v > 0}
                        if active:
                            logger.info(f"📊 Sayaçlar: {active}")

                # --- UI BLOGU (her frame) ---
                elapsed = now - start_time
                cv2.putText(display,
                            f"Frame:{frame_count}  Sure:{elapsed:.1f}s",
                            (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)

                # İhlal sayaçları
                cy = 60
                for vtype, cnt in self.violation_counters.items():
                    if cnt > 0:
                        thr   = self.violation_thresholds[vtype]
                        color = (0, 0, 255) if cnt >= thr else (0, 165, 255)
                        cv2.putText(display,
                                    f"{vtype.value}: {cnt:.1f}s / {thr}s",
                                    (10, cy), cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 1)
                        cy += 22

                # Aktif alert banner
                if self.last_violation_sent:
                    h = display.shape[0]
                    cv2.rectangle(display, (0, h-50), (display.shape[1], h), (0, 0, 180), -1)
                    cv2.putText(display,
                                f"ALERT: {self.last_violation_sent.value}",
                                (10, h-15),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.85, (255, 255, 255), 2)

                cv2.imshow(window_name, display)
                if cv2.waitKey(1) & 0xFF == ord('q'):
                    break

        finally:
            cv2.destroyWindow(window_name)
            self.release_camera()
            total = time.time() - start_time
            logger.info(f"\n╔════════════════════════════════════╗")
            logger.info(f"║   IZLEME TAMAMLANDI                ║")
            logger.info(f"╚════════════════════════════════════╝")
            logger.info(f"Toplam Analiz Frame: {frame_count}  |  Süre: {total:.1f}s")

    # ------------------------------------------------------------------
    # ANA OTURUM
    # ------------------------------------------------------------------
    def start_monitoring_session(self) -> None:
        # Faz 1
        if not self.phase1_verify_identity():
            logger.error("✗ Doğrulama başarısız, izleme başlatılamadı.")
            self.release_camera()
            return

        # Kamera Faz 1'den açık kalıyor; Faz 2 direkt devam eder
        logger.info("\n⏳ Faz 2 başlıyor...\n")
        time.sleep(0.5)
        self.phase2_monitor_violations()


# ==================== MAIN ====================
if __name__ == "__main__":
    logger.info("╔════════════════════════════════════════════╗")
    logger.info("║   KisiKontrol - Local Camera Mode          ║")
    logger.info("║   E-Sınav Yüz Doğrulama Sistemi            ║")
    logger.info("╚════════════════════════════════════════════╝\n")
    try:
        system = KisiKontrol()
        system.start_monitoring_session()
    except KeyboardInterrupt:
        logger.info("\n✓ Program durduruldu (Ctrl+C)")
    except Exception as e:
        logger.error(f"✗ Hata: {e}")
