# KisiKontrol - E-Sınav Yüz Doğrulama Sistemi

[![Python](https://img.shields.io/badge/Python-3.8+-blue.svg)](https://www.python.org/)
[![OpenCV](https://img.shields.io/badge/OpenCV-4.8+-green.svg)](https://opencv.org/)
[![License](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

## 📋 Proje Açıklaması

**KisiKontrol**, e-sınav sistemleri için geliştirilmiş gerçek zamanlı yüz doğrulama ve kopya/ihlal izleme modülüdür.

### 🎯 Ana Özellikler

- **Manuel Referans Fotoğraf Çekimi**: SPACE tuşuyla kullanıcı onaylı çekim
- **Yüz Doğrulama**: LBP + HSV histogram kombine algoritmasıyla güvenilir kimlik kontrolü
- **Akıcı Kamera**: UI her frame güncellenir, analiz 2 FPS'de ayrı tutulur
- **Gerçek Zamanlı İzleme**: 4 ihlal türü
  - `USER_MISSING` – 3 sn tolerans
  - `MULTIPLE_FACES` – 2 sn tolerans
  - `IDENTITY_MISMATCH` – anında (0 sn)
  - `SPOOFING_ATTEMPT` – 5 sn tolerans (taslak)

---

## 🚀 Kurulum

### Ön Gereksinimler

- Python 3.8+
- Webcam (yerleşik veya harici)
- Windows / Linux / macOS

### Adım Adım

```bash
# 1. Sanal ortam oluşturun (önerilir)
python -m venv venv
venv\Scripts\activate        # Windows
# source venv/bin/activate   # Linux/Mac

# 2. Gereksinimleri yükleyin
pip install -r requirements.txt

# 3. Kurulumu doğrulayın
python -c "import cv2; print('OpenCV:', cv2.__version__)"
```

---

## 🎮 Kullanım

```bash
python kisi_kontrol_local.py
```

### Faz 1 – Referans Fotoğraf Çekimi

| Tuş     | İşlev                              |
|---------|------------------------------------|
| `SPACE` | Referans fotoğrafı çek (1 yüz gerekli) |
| `Q`     | Programı kapat                     |

**Ekran mesajları:**
- 🟢 `Hazir! SPACE = Fotograf cek` → çekebilirsiniz
- 🟠 `Yuz bulunamadi` → kameraya daha yakın durun
- 🔴 `DUSUK ISIK` → aydınlatmayı artırın
- 🔴 `Birden fazla yuz!` → tek başınıza olun

### Faz 2 – İzleme Modu

Referans kaydedilince otomatik başlar. Ekranda:
- **Benzerlik %** – anlık kimlik eşleşme skoru (yeşil ≥ %60, kırmızı < %60)
- **İhlal sayaçları** – turuncu (artıyor) / kırmızı (eşik aşıldı)
- **ALERT banner** – ekran altında kırmızı şerit

---

## 🧪 Test Senaryoları

| Senaryo             | Nasıl Test Edilir                              | Tetikleme Süresi |
|---------------------|------------------------------------------------|------------------|
| `USER_MISSING`      | Kameradan uzaklaşın / yüzü kapatın             | 3 sn             |
| `MULTIPLE_FACES`    | Başka kişi kameraya girsin                     | 2 sn             |
| `IDENTITY_MISMATCH` | Farklı kişi baksın veya yüzü iyice eğin        | Anında           |
| `SPOOFING_ATTEMPT`  | (Taslak – liveness ileride eklenecek)           | 5 sn             |

---

## 🔧 Teknik Detaylar

### Algoritma

| Bileşen             | Yöntem                                        |
|---------------------|-----------------------------------------------|
| Yüz Tespiti         | Haar Cascade (frontal) + equalizeHist          |
| Özellik Çıkarımı    | LBP (256-bin) + HSV H/S histogramı (32-bin×2) |
| Benzerlik           | Cosine Similarity → 0–100 skor                |
| Eşik                | %60 (MIN_CONFIDENCE_THRESHOLD)                |

### Performans

- **UI FPS**: ~30 (kasma yok, kamera direkt akıyor)
- **Analiz FPS**: 2 (her 500 ms)
- **Minimum yüz boyutu**: 80×80 px (yanlış pozitif filtresi)

---

## 📁 Dosya Yapısı

```
kisi-kontrol/
├── kisi_kontrol_local.py   # Ana uygulama
├── requirements.txt         # Bağımlılıklar
└── README.md                # Bu dosya
```

---

## 🐛 Sorun Giderme

| Hata | Çözüm |
|------|-------|
| Kamera açılmıyor | Başka uygulama kamerayı kullanıyor olabilir; `CAMERA_INDEX = 1` deneyin |
| Yüz tespit edilmiyor | Daha iyi aydınlatma, kameraya yaklaşın, gözlüğü çıkarın |
| Benzerlik düşük kalıyor | Faz 1'de tam cepheden, sakin ifadeyle SPACE'e basın |
| `DLL load failed` | `pip install --upgrade opencv-python` + Visual C++ Redistributable kurun |

---

## 📈 Geliştirme Notları

- **Yeni ihlal eklemek**: `ViolationType` enum → `violation_thresholds` → `phase2_monitor_violations` içinde kontrol bloğu
- **Farklı kamera**: `cv2.VideoCapture(0)` → index değiştirin
- **WebSocket entegrasyonu**: `start_monitoring_session` metodunu WebSocket event loop'una bağlayın

---

**Not**: Bu sistem eğitim amaçlı geliştirilmiştir.
