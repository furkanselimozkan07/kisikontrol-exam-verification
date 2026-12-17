# KisiKontrol

**Türkçe** · [English](README.en.md)

**ESTÜ'nün web tabanlı e-Sınav sistemi için kimlik doğrulama ve gerçek zamanlı sınav izleme.**
Eskişehir Teknik Üniversitesi Bilgi İşlem Daire Başkanlığı (BİDB) için geliştirilmiştir.

> Açık kaynak kodlu depo. BİDB'nin incelemesi ve e-Sınav entegrasyonu için herkese açıktır.
> Depoda hiçbir gerçek kişi görüntüsü, model dosyası veya gizli anahtar bulunmaz.

Öğrenciler sınava kendi dizüstü bilgisayarlarında, tarayıcıdan girer; bilgisayarlarına hiçbir
şey kurulmaz. Sınav sayfasına eklenen küçük bir betik, kameradan saniyede iki kare alıp
KisiKontrol sunucusuna gönderir. Sunucu:

1. **Doğrular:** Kameradaki kişinin kayıtlı öğrenci olduğunu, canlı yüzü ÖBS'deki resmi
   fotoğrafla karşılaştırarak kontrol eder. Canlılık kontrolü sayesinde basılı fotoğraf veya
   telefon ekranı ile doğrulama geçilemez.
2. **İzler:** Sınav boyunca aşağıdaki durumları gözetmene bildirir. Toleranslar sayesinde
   düşen bir kalemi almak için eğilmek alarm üretmez.

| İhlal | Anlamı | Başlama toleransı |
|---|---|---|
| `USER_MISSING` | kamerada yüz yok | 3 sn |
| `MULTIPLE_FACES` | ikinci bir kişi görünüyor | 2 sn |
| `IDENTITY_MISMATCH` | kameradaki kişi kayıtlı öğrenci değil | 0,5 sn |
| `SPOOFING_ATTEMPT` | kameraya fotoğraf veya ekran tutuluyor | 5 sn |
| `STREAM_INTERRUPTED` | kamera görüntüsü kesildi | 5 sn |

Uyarılar (ihlal sayılmaz): `LOW_LIGHT` (ortam çok karanlık), `LOOKING_AWAY` (uzun süre başka
yere bakma).

KisiKontrol yalnızca **bildirir**; **karar her zaman gözetmenindir**. **Hiçbir görüntü
kaydedilmez.**

```
Öğrenci tarayıcısı ──JPEG 2/sn──▶ KisiKontrol sunucusu ◀──oturum / olaylar──▶ e-Sınav backend ──▶ Gözetmen
   (SDK, güvenilmez)              (modeller + kurallar)       (güvenilir, API anahtarı)
```

## Demoyu çalıştırma (Windows, macOS veya Linux)

Gerekenler: [uv](https://docs.astral.sh/uv/) (Python'ı kendisi kurar), bir web kamerası,
güncel Chrome, Edge veya Firefox.

```bash
git clone https://github.com/furkanselimozkan07/kisikontrol-exam-verification.git
cd kisikontrol-exam-verification
uv sync
uv run python tools/download_models.py     # ~41 MB, SHA-256 ile doğrulanır
uv run kisikontrol-demo                    # http://localhost:8000 adresini açar
```

Ardından [`docs/demo-guide.md`](docs/demo-guide.md) adımlarını izleyin: ÖBS sayfasından
fotoğraflı bir öğrenci kaydedin, bir pencerede gözetmen panelini açın, diğer pencerede öğrenci
olarak sınava girin.

| Sayfa | Adres | Görevi |
|---|---|---|
| Ana sayfa | http://localhost:8000 | bağlantılar ve sunucu durumu |
| ÖBS kaydı | http://localhost:8000/kayit | üniversite öğrenci kaydının yerine geçer |
| Öğrenci | http://localhost:8000/ogrenci | SDK'nın gömülü olduğu sınav sayfası |
| Gözetmen | http://localhost:8000/gozetmen | canlı izleme paneli |

## Depoda neler var

| Bölüm | Konum |
|---|---|
| Sunucu (FastAPI, WebSocket kontrol + akış kanalları, işçi süreç havuzu) | `src/kisikontrol/` |
| İş kuralları (saf Python, G/Ç yok) | `src/kisikontrol/domain/` |
| Tarayıcı SDK'sı (derleme adımı yok) | `src/kisikontrol/static/kisikontrol-client.js` |
| Demo e-Sınav: ÖBS kaydı, öğrenci sınav akışı, gözetmen paneli, raporlar | `src/esinav_demo/` |
| Testler: birim, sözleşme, adaptör (gerçek modeller), entegrasyon, Chromium'da uçtan uca | `tests/` |
| Araçlar: model indirme, test görselleri, şema dışa aktarma, performans ölçümü | `tools/` |

## Kalite

- 205 otomatik test (satır kapsamı %90, iş kuralları %94–100): tolerans mantığı için
  özellik tabanlı (property-based) testler, protokol belgesini kodla senkron tutan sözleşme
  testleri, telifsiz yüz görselleriyle gerçek model testleri ve sahte kamera videosuyla tam
  tarayıcı senaryosu.
- `ruff`, `mypy --strict`, Ubuntu ve Windows üzerinde GitHub Actions, Docker imajı.
- Ölçülen maliyet: tek CPU çekirdeğinde **kare başına 43 ms (p50)** → kapasite planına bakın.

```bash
uv run pytest -m "not e2e"      # hızlı test takımı
uv run pytest                   # tarayıcı testi dahil hepsi
```

## Belgeler

Kaynak kod, commit mesajları ve teknik belgeler yazılım dünyasındaki yaygın uygulamaya uygun
olarak İngilizcedir. Projenin tamamını Türkçe anlatan belge teknik rapordur.

| Belge | İçerik |
|---|---|
| [**Teknik rapor**](docs/teknik-rapor.md) | projenin tamamı tek belgede, BİDB için (Türkçe) |
| [Demo rehberi](docs/demo-guide.md) | 10 dakikalık sunum senaryosu |
| [Gereksinimler (SRS)](docs/01-requirements.md) | sistemin yapması gerekenler, testlerle izlenebilirlik |
| [Açık sorular](docs/02-open-questions.md) | varsayımlar ve BİDB'nin cevapları |
| [Mimari](docs/03-architecture.md) | bileşenler, durum makinesi, tolerans algoritması, ölçekleme |
| [Protokol v1](docs/04-protocol.md) · [şema](docs/schema/protocol-v1.json) | e-Sınav ile sözleşme |
| [Test stratejisi](docs/05-test-strategy.md) | doğruluğun nasıl kanıtlandığı |
| [Yol haritası](docs/06-roadmap.md) | kilometre taşları ve riskler |
| [Geliştirme süreci](docs/07-development-process.md) | git akışı, "bitti" tanımı |
| [Kapasite planı](docs/08-capacity-plan.md) | ölçülen maliyet, 100 / 300 / 1000 öğrenci için donanım |
| [Entegrasyon rehberi](docs/integration-guide.md) | e-Sınav ekibi için |
| [Kurulum](docs/deployment.md) | Docker, nginx, yapılandırma |
| [Kararlar (ADR)](docs/adr/) | neden böyle tasarlandığı |
| [Geliştirme günlüğü](docs/devlog/) | gün gün notlar |

## Modeller ve lisanslar

| Model | Amaç | Lisans |
|---|---|---|
| YuNet (OpenCV Zoo) | yüz tespiti + yüz noktaları | MIT |
| SFace (OpenCV Zoo) | yüz öznitelik vektörü | Apache-2.0 |
| MiniFASNet V2 / V1SE (Silent-Face-Anti-Spoofing) | canlılık | Apache-2.0 |

İlk prototip (Haar cascade + LBP, Ekim 2026) [`legacy/prototype-v0`](legacy/prototype-v0/NOTES.md)
klasöründe arşivlenmiştir.

## Geliştiren
Furkan Selim Özkan — Bilgisayar Mühendisliği, Eskişehir Teknik Üniversitesi
