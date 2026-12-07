# KisiKontrol — Teknik Rapor

7 Aralık 2026 · Furkan Selim Özkan · sürüm 1.0.0-rc1

> Bu rapor projenin tamamını Türkçe olarak tek belgede anlatır. Ayrıntılar için bağlantı
> verilen İngilizce teknik belgelere bakılabilir.

## İçindekiler

1. [Özet](#1-özet)
2. [Problem tanımı ve gereksinimler](#2-problem-tanımı-ve-gereksinimler)
3. [Sistem mimarisi](#3-sistem-mimarisi)
4. [Kimlik doğrulama ve canlılık kontrolü](#4-kimlik-doğrulama-ve-canlılık-kontrolü)
5. [İzleme ve tolerans algoritması](#5-izleme-ve-tolerans-algoritması)
6. [Protokol, güvenlik ve KVKK](#6-protokol-güvenlik-ve-kvkk)
7. [Demo e-Sınav arayüzü](#7-demo-e-sınav-arayüzü)
8. [Test ve kalite güvencesi](#8-test-ve-kalite-güvencesi)
9. [Performans ve kapasite planı](#9-performans-ve-kapasite-planı)
10. [Kurulum, entegrasyon ve BİDB'den beklenenler](#10-kurulum-entegrasyon-ve-bidbden-beklenenler)
11. [Sınırlamalar, riskler ve yol haritası](#11-sınırlamalar-riskler-ve-yol-haritası)
12. [Sonuç](#12-sonuç)

## 1. Özet

KisiKontrol, ESTÜ'nün web tabanlı e-Sınav sistemine eklenecek merkezi bir kimlik doğrulama ve
sınav izleme sunucusudur. Sürüm 1.0.0-rc1 tamamlanmıştır: sistem uçtan uca çalışmakta, demo
arayüzüyle gösterilebilmekte ve BİDB entegrasyonuna hazır durumdadır.

Öğrenci sınava kendi dizüstü bilgisayarında, tarayıcıdan girer; bilgisayarına hiçbir program
kurulmaz. Sınav sayfasına eklenen küçük bir JavaScript kütüphanesi (SDK) kameradan saniyede 2
kare alıp sunucuya gönderir. Sunucu önce kameradaki kişiyi ÖBS'deki resmi fotoğrafla
karşılaştırır (Faz 1), ardından sınav boyunca ihlalleri zaman toleranslarıyla tespit edip
gözetmene bildirir (Faz 2).

| Başlık | Durum |
| --- | --- |
| Kimlik doğrulama | Resmi fotoğrafla, canlılık kontrolüyle; sentetik testte 4 sn'de, %99+ güvenle doğrulandı |
| İzleme | 5 ihlal + 2 uyarı, hepsi gerçek modellerle tarayıcıda test edildi |
| Otomatik testler | 205 test, satır kapsamı %90 (iş kuralları %94–100) |
| Performans | Kare başına 43 ms (p50) tek CPU çekirdeğinde; 300 eşzamanlı öğrenci için 50–80 vCPU |
| Gizlilik | Hiçbir görüntü, fotoğraf veya yüz vektörü diske, loga veya üçüncü tarafa yazılmaz |
| Sonraki adım | Gerçek kameralarla eşik kalibrasyonu (M6) ve e-Sınav entegrasyonu (M8) |

KisiKontrol yalnızca bildirir; sınavı iptal etmez, not vermez. Karar her zaman gözetmenindir.

## 2. Problem tanımı ve gereksinimler

Uzaktan veya kendi cihazıyla yapılan sınavlarda iki soru vardır: sınava giren kişi gerçekten
kayıtlı öğrenci mi, ve sınav boyunca yalnız mı? BİDB'nin senaryosu bu iki soruyu iki fazda
cevaplar.

**Faz 1 – Kimlik doğrulama.** Sınav başında canlı yüz, ÖBS'deki resmi fotoğrafla
karşılaştırılır. Ortam karanlıksa önce ışık uyarısı verilir. Güven %85 ve üstündeyse ve
canlılık kontrolü geçilirse öğrenci `VERIFIED` olur.

**Faz 2 – İzleme.** Sınav boyunca saniyede 2 kare incelenir. Bir durum ancak tolerans süresi
boyunca kesintisiz devam ederse ihlal olarak bildirilir:

| Kod | Gözetmenin gördüğü | Tolerans | Neden bu süre |
| --- | --- | --- | --- |
| `USER_MISSING` (Y) | Öğrenci kamerada görünmüyor | 3 sn | Kalem almak için eğilmek alarm üretmesin |
| `MULTIPLE_FACES` (Ç) | Kamerada birden fazla kişi var | 2 sn | Arkadan geçen biri anlık görünebilir |
| `IDENTITY_MISMATCH` (K) | Kişi kayıtlı öğrenciyle uyuşmuyor | 0,5 sn (2 kare) | BİDB'nin 0 sn talebi; tek hatalı kare alarm üretmesin diye 2 kare |
| `SPOOFING_ATTEMPT` (S) | Fotoğraf veya ekran tutuluyor olabilir | 5 sn | Canlılık sinyali gürültülüdür |
| `STREAM_INTERRUPTED` (B) | Kamera görüntüsü kesildi | 5 sn | Kısa ağ dalgalanmaları sayılmasın |

Uyarılar (ihlal sayılmaz): `LOW_LIGHT` (ortam çok karanlık) ve `LOOKING_AWAY` (uzun süre başka
yere bakma). Bütün süreler yapılandırma dosyasından değiştirilebilir.

**BİDB ile netleşen kararlar:**

- Sistem web tabanlıdır; öğrenciler kendi bilgisayarlarını kullanır, kurulum yoktur, izleme
  merkezidir.
- KisiKontrol yalnızca gözetmeni bilgilendirir; sınavı otomatik iptal etmez.
- Görüntü saklanmaz; KVKK süreci BİDB'nin sorumluluğundadır.
- Referans, ÖBS'deki resmi fotoğraftır; bağlantı koptuktan sonra yeniden doğrulama yapılır.
- Eşikler yol göstericidir ve gerçek koşullarda kalibre edilecektir.
- Kapasite bilinmediği için sistem makul bir standarda (300 eşzamanlı öğrenci) göre
  boyutlandırılmıştır.

Gereksinimlerin tamamı, kimlik numaralarıyla (`FR-VER-01`, `FR-MON-03` gibi) ve her birini
doğrulayan testlerle birlikte [01-requirements.md](01-requirements.md) belgesindedir.

## 3. Sistem mimarisi

Sistem üç taraf arasında iki ayrı WebSocket kanalıyla çalışır: öğrencinin tarayıcısı
güvenilmez taraftır ve yalnızca görüntü gönderir, e-Sınav backend'i güvenilir taraftır ve
oturumları yönetir, KisiKontrol sunucusu ise bütün kararları verir.

```mermaid
flowchart LR
    subgraph B["Öğrenci tarayıcısı (güvenilmez)"]
        SDK["Sınav sayfası + SDK<br/>Web kamerası"]
    end
    subgraph KK["KisiKontrol sunucusu (Docker)"]
        API["API (FastAPI)<br/>/v1/stream ve /v1/control"]
        SM["Oturum yöneticisi<br/>tolerans kuralları, durum"]
        W["İşçi süreçler<br/>YuNet, SFace, MiniFASNet"]
        API --> SM <--> W
    end
    subgraph E["e-Sınav (güvenilir)"]
        BE["e-Sınav backend<br/>API anahtarı"]
        G["Gözetmen ekranı<br/>ihlaller, rapor, karar"]
        BE --> G
    end
    SDK -- "kareler" --> API
    API -- "ipuçları" --> SDK
    BE -- "komutlar" --> API
    API -- "olaylar" --> BE
```

Tarayıcı ile e-Sınav backend'i birbirine doğrudan bağlanmaz; ikisi de yalnızca KisiKontrol
sunucusuyla, kendi kanalı üzerinden konuşur.

| Kanal | Kim bağlanır | Kimlik doğrulama | Taşıdığı |
| --- | --- | --- | --- |
| `/v1/control` | e-Sınav backend'i | API anahtarı (Bearer, TLS üzerinden) | oturum açma, resmi fotoğraf, durum, doğrulama sonucu, ihlal olayları, rapor |
| `/v1/stream` | öğrencinin tarayıcısı (SDK) | tek oturumluk, tahmin edilemez belirteç + Origin kontrolü | 640×480 JPEG kareler (2/sn) yukarı; kamera ipuçları ve yüz çerçevesi aşağı |

Bu ayrımın amacı güvenliktir ([ADR-0009](adr/0009-central-server-browser-stream.md)): resmi
fotoğraf ve ihlal olayları hiçbir zaman tarayıcıdan geçmez. Öğrenci tarayıcıyı değiştirse bile
kendi doğrulama sonucunu üretemez, ihlal olayını silemez. Zaman damgaları da sunucuda, karenin
geliş anına göre konur.

**Katmanlı (hexagonal) mimari.** Sunucu kodu dört katmana ayrılmıştır. Bağımlılıklar yalnızca
içe doğrudur, yani iş kuralları dış dünyadan habersizdir
([ADR-0003](adr/0003-hexagonal-architecture.md)):

| Katman | Klasör | Sorumluluk |
| --- | --- | --- |
| İş kuralları | `src/kisikontrol/domain/` | tolerans zamanlayıcıları, doğrulama takibi, oturum durum makinesi, canlılık sinyali, risk puanı; yalnızca Python standart kütüphanesi, saat bile parametre |
| Görüntü işleme | `src/kisikontrol/vision/` | YuNet, SFace, MiniFASNet; ayrı işçi süreçlerde çalışır, dışarıya piksel değil yalnızca ölçüm döndürür |
| Uygulama | `src/kisikontrol/app/` | oturum yöneticisi, sınav oturumu, işçi havuzu, kareyi kurallara çeviren yorumlayıcı |
| Adaptörler | `src/kisikontrol/api/`, `infra/` | WebSocket/HTTP uçları, protokol modelleri, yapılandırma, log, metrikler |

Bu ayrım bir kural dosyasıyla zorlanır: `domain/` klasöründe OpenCV, numpy, web kütüphanesi
veya `time` modülü içe aktarılırsa lint kontrolü başarısız olur. Böylece en kritik mantık
(tolerans hesabı) milisaniyelik, tamamen deterministik testlerle doğrulanabilir.

**Eşzamanlılık ve geri basınç.** Görüntü analizi CPU yoğun olduğu için ayrı işçi süreçlerinde
(`ProcessPoolExecutor`) çalışır; web sunucusu hiç bloklanmaz. Her oturum için aynı anda en
fazla 1 kare işlenir ve 1 kare bekler; daha fazlası gelirse eski bekleyen kare atılır. Böylece
yavaş bir anda kuyruk büyümez, gecikme birikmez ve bir öğrencinin sorunu diğerlerini
etkilemez. Çöken bir işçi süreci otomatik yeniden başlatılır.

Ayrıntılı mimari: [03-architecture.md](03-architecture.md).

## 4. Kimlik doğrulama ve canlılık kontrolü

Her kare dört adımda incelenir ve toplam süre tek CPU çekirdeğinde ortalama 49 ms'dir.
Kullanılan üç model de açık lisanslıdır ve ticari/kurumsal kullanıma uygundur
([ADR-0004](adr/0004-face-models.md)).

| Adım | Model / yöntem | Çıktı | Lisans |
| --- | --- | --- | --- |
| 1. Yüz tespiti | YuNet (OpenCV Zoo) | yüz kutuları + 5 yüz noktası (gözler, burun, ağız köşeleri) | MIT |
| 2. Kalite | parlaklık, netlik (Laplace varyansı), yüz boyutu | ışık/odak/uzaklık uyarıları | — |
| 3. Yüz tanıma | SFace (OpenCV Zoo) | hizalanmış yüzden 128 boyutlu öznitelik vektörü | Apache-2.0 |
| 4. Canlılık | MiniFASNet V2 + V1SE ve sabit sahne dedektörü | gerçek yüz / sahte görüntü olasılığı | Apache-2.0 |

**Güven skoru.** Canlı yüzün vektörü ile resmi fotoğrafın vektörü arasındaki kosinüs
benzerliği hesaplanır. Ham benzerlik, okunması kolay bir 0–1 güven değerine lojistik bir
fonksiyonla dönüştürülür:

```text
G = 1 / (1 + exp(-k · (s - c0)))      k = 12,  c0 = 0,2184
```

Burada `s` kosinüs benzerliği, `G` ise güven değeridir. Bu parametrelerle SFace için
OpenCV'nin önerdiği 0,363 benzerlik eşiği tam olarak %85 güvene karşılık gelir. Böylece
BİDB'nin istediği "%85 güven" kuralı, modelin bilinen doğru çalışma noktasına bağlanmış olur.
Parametreler M6'da gerçek fotoğraflarla yeniden hesaplanacaktır.

**Doğrulama kuralı.** Öğrenci, art arda 3 karede hem %85 üzerinde güven hem de canlılık
kontrolünü geçerse `VERIFIED` olur. 60 saniye içinde başaramazsa sonuç, en baskın sorunla
birlikte (karanlık, yüz yok, eşleşmedi, canlılık geçilemedi) gözetmene bildirilir ve gözetmen
yeniden deneme izni verebilir. Doğrulama sırasında öğrenciye Türkçe yönlendirmeler gösterilir:
"Yüzünüzü çerçevenin ortasına getirin", "Ortam çok karanlık" gibi.

**Canlılık (iki bağımsız sinyal).** Basılı fotoğraf veya telefon ekranıyla sistemi kandırmaya
karşı iki farklı yöntem birlikte kullanılır. Biri sahte derse kare sahte sayılır
([ADR-0005](adr/0005-liveness.md)):

1. **MiniFASNet:** Yüzün iki farklı ölçekteki kesiti iki küçük sinir ağına verilir; ağlar
   ekran pikseli, baskı dokusu ve yansıma gibi izleri arar. İki modelin ortalaması 0,5
   eşiğiyle karşılaştırılır.
2. **Sabit sahne dedektörü:** Gerçek bir insan hiç kıpırdamadan duramaz. 3 saniyelik pencerede
   yüz noktalarının oynaması gözler arası mesafenin %0,4'ünden azsa görüntü "donmuş" kabul
   edilir. Bu, en kolay saldırı olan masaya dayanmış fotoğrafı yakalar.

**Bağlantı kopması.** Akış kesilip yeniden bağlanırsa öğrenci kısa bir yeniden doğrulamadan
geçer. Böylece kopma sırasında yerine başkasının oturması yakalanır.

**Kayıt modu (yedek).** Resmi fotoğraf yoksa veya kullanılamazsa `ENROLLMENT_ONLY` modunda sınav
başındaki canlı görüntüden geçici bir şablon oluşturulur
([ADR-0010](adr/0010-official-photo-and-enrollment.md)). Bu modda gözetmen, kimliğin resmi
fotoğrafla doğrulanmadığını açıkça görür.

## 5. İzleme ve tolerans algoritması

Her ihlal türü için ayrı bir "kalıcılık zamanlayıcısı" (`PersistenceTimer`) çalışır.
Zamanlayıcı, kare sayısını değil gerçek süreyi ölçer ve sunucunun kareyi aldığı anı kullanır
([ADR-0007](adr/0007-time-based-tolerance.md)). Bu sayede ağ yavaşlasa veya FPS düşse de
"3 saniye" gerçekten 3 saniye demektir.

**Üç değerli mantık.** Her kare her durum için DOĞRU, YANLIŞ veya BİLİNMİYOR (`UNKNOWN`) sonucu
üretir. Örneğin çok karanlık bir karede kimlik eşleşmesi güvenilir şekilde hesaplanamaz; bu
durumda sonuç `UNKNOWN` olur ve zamanlayıcı donar. Yani belirsiz bir kare ne alarmı başlatır ne
de devam eden bir alarmı yanlışlıkla kapatır.

**Zamanlayıcının kuralları:**

- **Başlama:** Durum, tolerans süresi boyunca kesintisiz DOĞRU kalırsa ihlal başlar.
  `IDENTITY_MISMATCH` için ayrıca en az 2 kare şartı vardır.
- **Bitiş (histerezis):** İhlal, durum en az 1 saniye (canlılıkta 1,5 saniye) YANLIŞ kalınca
  biter. Böylece sınırda gidip gelen bir durum saniyede bir alarm açıp kapatmaz.
- **Boşluk kontrolü:** İki kare arasında 1,5 saniyeden fazla boşluk varsa o aralık süreye
  eklenmez. Boşluk uzarsa bu kendi başına `STREAM_INTERRUPTED` ihlalidir.
- **Olay:** İhlal başlayınca `violation.started`, bitince gerçek süresiyle `violation.ended`
  olayı e-Sınav backend'ine gönderilir.

**Canlı test sonucu.** 7 Aralık 2026'da demo, geliştiricinin bilgisayarında Chrome'da gerçek
modellerle ve sentetik bir kamerayla (NASA'nın telif hakkı olmayan portreleri) çalıştırıldı.
Tüm senaryolar beklendiği gibi sonuçlandı:

| Senaryo | Uygulanan | Gözetmen panelinde |
| --- | --- | --- |
| Kısa çıkış | 2 sn kamerada kimse yok | uyarı yok (tolerans içinde) |
| Kamerada yok | 6 sn boş oda | Y – 6,0 sn |
| Çoklu kişi | 5 sn iki yüz | Ç – 5,0 sn |
| Başka biri | 4 sn farklı kişi | K – 4,0 sn |
| Karanlık | 8 sn ışık kapalı | "Ortam çok karanlık" uyarısı, ışıkla kalktı |
| Sahte görüntü | 10 sn hiç kıpırdamayan fotoğraf | S – 7,0 sn |
| Bağlantı kesildi | 7 sn kare gönderimi durduruldu | B – 7,8 sn |

**Risk puanı.** Her oturum için ihlallerin türüne ve süresine göre ağırlıklı bir puan (0–100)
hesaplanır: 20 ve üstü Orta, 50 ve üstü Yüksek risk. Puan yalnızca gözetmenin hangi öğrenciye
önce bakacağını seçmesine yardım eder; bir karar değildir. Yukarıdaki test oturumu 100 puanla
Yüksek risk olarak raporlandı.

## 6. Protokol, güvenlik ve KVKK

**Protokol v1.** Tüm mesajlar aynı JSON zarfını kullanır: sürüm (`v`), mesaj tipi (`type`),
mesaj kimliği (`id`), zaman (`ts`), oturum (`session_id`), sıra numarası (`seq`) ve içerik
(`payload`). Protokol [04-protocol.md](04-protocol.md) belgesinde örnekleriyle tanımlanır ve
[schema/protocol-v1.json](schema/protocol-v1.json) dosyasında JSON Schema olarak yayımlanır.
Sözleşme testleri belgedeki her JSON örneğini koda karşı doğrular; belge ile kod birbirinden
kopamaz.

Kontrol kanalındaki her olayın oturum içinde artan bir sıra numarası vardır. e-Sınav
backend'inin bağlantısı koparsa `control.resume` mesajıyla son aldığı numarayı bildirir ve
kaçırdığı olaylar yeniden gönderilir. Böylece bir ihlal olayı ağ kesintisinde kaybolmaz.

**Güvenlik önlemleri:**

| Tehdit | Önlem |
| --- | --- |
| Yetkisiz backend bağlantısı | Kontrol kanalı API anahtarı ister; yanlış anahtarda bağlantı 4401 koduyla kapanır. Anahtar yalnızca ortam değişkeninden okunur |
| Başka öğrencinin oturumuna bağlanma | Her oturum için tek kullanımlık, tahmin edilemez akış belirteci; başka oturumun verisine erişilemez |
| Başka bir siteden bağlanma | Akış kanalında Origin kontrolü; izinli olmayan adreste 4403 ile kapanır |
| Tarayıcının kurcalanması | Tarayıcı yalnızca piksel gönderir; doğrulama sonucu, ihlal ve zaman damgası sunucuda üretilir |
| Kaynak tüketme (DoS) | Kare boyutu sınırı, saniye başına kare limiti (token bucket), sürekli limit aşımında bağlantıyı kapatma, 5 sn içinde kimlik bildirme zorunluluğu, eşzamanlı oturum üst sınırı |
| Bir oturumun hatasının yayılması | Oturum başına geri basınç, işçi çökmesinde otomatik yeniden başlatma, oturumlar birbirinden yalıtılmış |

**Gizlilik ve KVKK ([ADR-0006](adr/0006-no-image-storage.md)).** Sistem "veri en aza indirme"
ilkesiyle tasarlanmıştır:

- Kameradan gelen kareler yalnızca bellekte, analiz süresince tutulur; diske, veritabanına,
  loglara, metriklere veya üçüncü taraflara yazılmaz.
- İşçi süreçler dışarıya görüntü değil, yalnızca sayısal ölçümler döndürür (yüz sayısı, güven,
  parlaklık).
- Oturum bitince resmi fotoğrafın yüz vektörü, şablon ve kare yuvaları silinir.
- Log sistemi belirteçleri ve API anahtarlarını otomatik maskeler; bunu bir test zorunlu kılar.
- Rapor yalnızca olayları ve süreleri içerir, görüntü içermez.
- Gözetmenin anlık canlı görüntü isteme özelliği ([ADR-0012](adr/0012-proctor-live-view.md))
  varsayılan olarak kapalıdır; yalnızca KVKK onayıyla açılabilir.
- Depoya hiçbir gerçek kişi görüntüsü girmez; testler telif hakkı olmayan NASA portreleriyle
  yapılır.

Aydınlatma metni ve açık rıza süreci BİDB tarafından hazırlanacaktır; demodaki metin örnek
amaçlıdır.

## 7. Demo e-Sınav arayüzü

Gerçek e-Sınav'a bağlanmadan sistemi gösterebilmek için küçük bir sahte e-Sınav yazılmıştır
(`src/esinav_demo/`). Tek komutla (`uv run kisikontrol-demo`) KisiKontrol sunucusu 8080'de,
demo 8000 portunda açılır. Demo, gerçek entegrasyonun yapacağı işi birebir yapar: kontrol
kanalına API anahtarıyla bağlanır, öğrenci sayfasına SDK'yı gömer.

| Sayfa | Adres | Ne yapılır |
| --- | --- | --- |
| ÖBS kaydı | `/kayit` | öğrenci eklenir, kameradan veya dosyadan "resmi fotoğraf" alınır (gerçekte bu fotoğraf ÖBS'den gelir) |
| Öğrenci | `/ogrenci` | 4 adımlı sınav girişi ve sınav |
| Gözetmen | `/gozetmen` | tüm öğrencilerin canlı durumu |
| Rapor | `/rapor` | oturum bitince yazdırılabilir rapor |

**Öğrenci akışı:**

1. **Sistem kontrolü:** tarayıcı desteği, sunucuya erişim, kamera ve ortam ışığı sınav
   başlamadan kontrol edilir.
2. **Aydınlatma metni:** görüntülerin kaydedilmediği ve kararı gözetmenin verdiği açıklanır;
   öğrenci onaylar.
3. **Kimlik doğrulama:** yeşil bir çerçeve yüzü takip eder, ilerleme çubuğu dolar; sorun varsa
   Türkçe ipucu gösterilir.
4. **Sınav:** soruların yanında küçük bir kamera önizlemesi, kalan süre ve tam ekran düğmesi
   bulunur. Sekme değiştirme olayı da gözetmene bildirilir.

**Gözetmen paneli.** Her öğrenci bir kartla görünür. Karttaki beş harf (Y, Ç, K, S, B), Türk
öğrencilerin tanıdığı optik form balonları gibi tasarlanmıştır: ihlal devam ederken kırmızı
dolar, daha önce olduysa yarı dolu kalır. Kartta ayrıca durum, risk puanı, alınan kare hızı ve
son olay görünür. Aktif ihlali ve riski yüksek olan öğrenciler üste sıralanır. Karta tıklayınca
resmi fotoğraf, zaman çizelgesi, öğrenciye mesaj gönderme, gözetmen notu, "Yeniden doğrulama
izni ver" ve "Sınavı sonlandır" (insan kararı) seçenekleri açılır.

**Mevcut sistemlerden alınan iyi uygulamalar.** Piyasadaki uzaktan sınav gözetim ürünlerinde
yaygın olan şu özellikler demoya eklenmiştir: sınav öncesi sistem ve ortam kontrolü, doğrulama
sırasında kullanıcıyı yönlendiren ipuçları, risk puanına göre önceliklendirme, olay zaman
çizelgesi, gözetmen-öğrenci mesajlaşması, sekme değiştirme takibi ve sınav sonu raporu. Bu
ürünlerde eleştirilen iki nokta ise bilinçli olarak alınmamıştır: görüntü kaydı tutmak ve
sınavı otomatik iptal etmek.

Sunum senaryosu: [demo-guide.md](demo-guide.md).

## 8. Test ve kalite güvencesi

Projede 205 otomatik test vardır ve satır kapsamı %90'dır (iş kuralları katmanında %94–100).
Testler, hızlı ve çok sayıda olan alt katmandan yavaş ve az sayıda olan üst katmana doğru bir
piramit oluşturur:

| Katman | Test sayısı | Neyi kanıtlar |
| --- | --- | --- |
| Birim (unit) | 122 | tolerans zamanlayıcısı, kurallar, doğrulama, durum makinesi, canlılık, risk puanı; Hypothesis ile özellik tabanlı testler her çalıştırmada yüzlerce rastgele kare dizisi üretir |
| Sözleşme (contract) | 26 | protokol belgesindeki her JSON örneği kodla ve JSON Schema ile uyumlu |
| Adaptör | 12 | gerçek modeller telifsiz portrelerde doğru yüzü bulur, aynı kişiyi eşler, farklı kişiyi ayırt eder |
| Entegrasyon | 44 | sunucu uçtan uca: oturum açma, doğrulama, her ihlal, yeniden bağlanma, güvenlik kuralları (yanlış anahtar, yanlış Origin, limit aşımı) |
| Uçtan uca (E2E) | 1 | Playwright ile gerçek Chromium, sahte kamera videosu ve gerçek modellerle tam demo yolculuğu |

**Deterministik zaman.** Entegrasyon testleri gerçek saat yerine elle ilerletilen bir test
saati (`ManualClock`) ve senaryoya göre kare üreten sahte bir analiz motoru kullanır.
"6 saniye kamerada yok" senaryosu bu sayede milisaniyeler içinde ve her çalıştırmada aynı
sonuçla test edilir.

**Sürekli entegrasyon (CI).** GitHub Actions her push'ta üç iş çalıştırır:

- **Kalite:** ruff (lint ve biçim), mypy --strict (tür kontrolü), protokol şemasının
  güncelliği ve hızlı testler; Ubuntu ve Windows üzerinde.
- **Modeller ve tarayıcı:** modeller SHA-256 doğrulamasıyla indirilir, adaptör testleri ve
  Chromium'da E2E testi çalışır.
- **Docker:** imaj derlenir, konteyner başlatılır ve `/health` uç noktası hazır olana kadar
  beklenir.

Ana dalın (`main`) son CI çalışması tüm işlerde başarılıdır.

**Geliştirme süreci.** Her iş ayrı bir dalda (`feat/...`) yapılır, Conventional Commits
biçiminde commit edilir ve kontrol listeli bir Pull Request ile ana dala alınır. Mimari, model,
protokol veya gizlilikle ilgili her önemli karar önce bir ADR (Architecture Decision Record)
olarak yazılır; projede 12 ADR vardır ([adr/](adr/)). Geliştirme günlüğü [devlog/](devlog/)
klasöründe tutulur. Ayrıntılar: [05-test-strategy.md](05-test-strategy.md),
[07-development-process.md](07-development-process.md).

## 9. Performans ve kapasite planı

300 eşzamanlı öğrenci için GPU'suz bir sunucuda yaklaşık 50–80 vCPU gerekir. Bu sayı tahmine
değil, ölçüme dayanır: BİDB'de de eşzamanlı öğrenci sayısı ve donanım henüz bilinmediği için
plan, gerçek modellerle ölçülen kare maliyetinden hesaplandı.

**Kare başına ölçülen maliyet** (`tools/benchmark.py`, 150 kare, tek iş parçacığı, paylaşımlı
bulut vCPU, 7 Aralık 2026):

| Aşama | p50 (ms) | p95 (ms) | Ortalama (ms) |
| --- | --- | --- | --- |
| JPEG çözme | 1,0 | 1,6 | 1,1 |
| YuNet yüz tespiti | 16,3 | 31,7 | 19,0 |
| SFace hizalama + vektör | 17,6 | 32,8 | 20,3 |
| MiniFASNet canlılık (2 model) | 8,1 | 13,3 | 8,9 |
| **Toplam** | **43,2** | **80,4** | **49,3** |

Her öğrenci saniyede 2 kare gönderdiği için bir çekirdek kuramsal olarak 6–10 öğrenciye yeter.
Planlamada çekirdeklerin %60 dolulukta çalışacağı varsayıldı; bu da çekirdek başına 3,7–6
öğrenci eder.

| Profil | Eşzamanlı öğrenci | vCPU | RAM | Gelen bant genişliği |
| --- | --- | --- | --- | --- |
| P1 pilot | 100 | 17–27 | 8–12 GB | ≈ 80 Mbit/sn |
| **P2 standart (v1 hedefi)** | **300** | **50–80** | **16–24 GB** | **≈ 240 Mbit/sn** |
| P3 büyük | 1.000+ | 170–270 veya GPU | — | ≈ 800 Mbit/sn |

Öğrenci tarafında gereken yükleme hızı 0,4–0,8 Mbit/sn'dir (640×480 JPEG, kare başına
25–50 kB); bu, sıradan bir ev bağlantısının rahatlıkla karşılayabileceği bir değerdir.

**Kapasiteyi artırma seçenekleri.** Gerekirse yüz tespiti 320×240 çözünürlükte yapılabilir
(toplam maliyette yaklaşık %35 tasarruf), canlılık her iki karede bir çalıştırılabilir
(yaklaşık %10) veya yoğunlukta kare hızı sunucudan 1/sn'ye düşürülebilir (2 kat). Çok büyük
sınavlar için GPU ile toplu işleme veya sınavı gruplara bölme seçenekleri M6 sonrasında
değerlendirilecektir ([ADR-0011](adr/0011-capacity-and-scaling.md)).

Hedef sunucuda `tools/benchmark.py` yeniden çalıştırılmalıdır; ayrılmış fiziksel çekirdekler
paylaşımlı bulut vCPU'larından genellikle daha hızlıdır ve sayılar düşebilir. Ayrıntılar:
[08-capacity-plan.md](08-capacity-plan.md).

## 10. Kurulum, entegrasyon ve BİDB'den beklenenler

e-Sınav'a bağlanmak için iki küçük geliştirme yeterlidir: e-Sınav backend'inde bir WebSocket
bağlantısı ve sınav sayfasında bir script etiketi. Ayrıntılı rehber
[integration-guide.md](integration-guide.md), çalışan bir örnek ise demo backend'idir
(`src/esinav_demo/`).

**e-Sınav backend'i:**

1. `wss://<kisikontrol>/v1/control` adresine API anahtarıyla tek bir kalıcı bağlantı açılır.
2. Öğrenci sınavı açınca `session.create` ile ÖBS'deki resmi fotoğraf gönderilir; cevapta
   öğrenciye özel akış adresi ve belirteci gelir.
3. Bu iki değer, oturum açmış öğrencinin sınav sayfasına HTTPS ile iletilir.
4. Gelen olaylar (doğrulama sonucu, ihlal başladı/bitti, uyarı, rapor) gözetmen ekranında
   gösterilir.
5. Sınav başlayınca `monitoring.start`, bitince `session.end` gönderilir.

**Sınav sayfası:** `/sdk/kisikontrol-client.js` modülü içe aktarılır, bir video elemanı ve iki
değerle başlatılır. SDK kamera izni, kare gönderimi, yeniden bağlanma ve geri basınç işlerini
kendisi yapar; sayfa hiçbir karar vermez.

**Sunucu kurulumu.** Sistem tek bir Docker imajı olarak dağıtılır. İmaj derlenirken modeller
indirilip SHA-256 ile doğrulanır ve konteyner yetkisiz bir kullanıcıyla çalışır. TLS, önündeki
nginx'te sonlanır; örnek nginx yapılandırması [deployment.md](deployment.md) belgesindedir.
İzleme için `/health` (modeller yüklendi mi) ve `/metrics` (Prometheus: aktif oturum, kare
sayıları, işleme süresi, ihlaller) uç noktaları vardır. Tüm ayarlar ortam değişkenleriyle
(`KISIKONTROL__BÖLÜM__AYAR`) değiştirilebilir.

**BİDB'den beklenenler:**

| # | İhtiyaç | Neden gerekli | Açık soru |
| --- | --- | --- | --- |
| 1 | e-Sınav backend'inin teknolojisi (dil, çatı) ve bir test ortamına erişim | kontrol kanalı entegrasyonunu yazmak ve test etmek | V-17, V-19 |
| 2 | ÖBS resmi fotoğraflarının e-Sınav'a nasıl aktarılacağı ve örnek fotoğraf kalitesi | doğrulama doğruluğu doğrudan fotoğrafın yeni ve net olmasına bağlı | V-22 |
| 3 | Sunucu: Linux VM, Docker izni, çekirdek/RAM, GPU olup olmadığı | kapasite planına göre boyutlandırma | V-15, V-20 |
| 4 | Tahmini en yüksek eşzamanlı öğrenci sayısı | 100 / 300 / 1.000 profillerinden birini seçmek | V-15 |
| 5 | Alan adı ve TLS sertifikası (örn. kisikontrol.eskisehir.edu.tr) | tarayıcılar kamerayı yalnızca HTTPS sayfalarda açar | — |
| 6 | KVKK aydınlatma metni ve açık rıza metni | demodaki metin yalnızca örnektir | — |
| 7 | Gözetmenin anlık canlı görüntü isteyip isteyemeyeceği | KVKK açısından karar gerekiyor; şu an kapalı | V-21 |
| 8 | Kalibrasyon için gönüllü öğrencilerle yazılı onaylı deneme çekimi izni | eşiklerin gerçek kameralarda ayarlanması (M6) | — |
| 9 | Gözetmen ekranını kimin geliştireceği ve öğrencinin ihlal uyarılarını görüp görmeyeceği | arayüz kapsamını netleştirmek | V-16, V-17 |

Açık soruların tamamı: [02-open-questions.md](02-open-questions.md).

## 11. Sınırlamalar, riskler ve yol haritası

**Bilinen sınırlamalar.** Bunlar açıkça belirtilmiştir ki gözetmen ve BİDB sistemden ne
bekleyeceğini doğru bilsin:

- Eşikler henüz gerçek öğrenci kameraları ve odalarıyla kalibre edilmedi; testler telifsiz
  portreler ve sentetik kamerayla yapıldı.
- Pasif canlılık kontrolü, yüksek kaliteli bir ekranda oynatılan hareketli bir videoyu her
  zaman yakalayamayabilir. Bu yüzden karar gözetmene bırakılır.
- Sistem telefon, kitap gibi nesneleri veya sesi algılamaz; yalnızca yüz tabanlı durumları
  izler. Ekran paylaşımı veya ikinci monitör tespiti kapsam dışıdır.
- Yalnızca güncel masaüstü Chrome, Edge ve Firefox desteklenir; mobil cihazlar desteklenmez.
- Eski veya düşük kaliteli resmi fotoğraflar hatalı reddetmeye yol açabilir.

**Riskler:**

| Risk | Olasılık | Etki | Önlem |
| --- | --- | --- | --- |
| Büyük sınavlarda sunucu kapasitesi | orta | yüksek | ölçülmüş maliyet; düşük çözünürlükte tespit ve kare hızı ayarı |
| Öğrencinin yükleme hızı | orta | yüksek | kare başına 25–50 kB; kare hızı sunucudan düşürülebilir |
| Eski resmi fotoğraflar nedeniyle hatalı ret | orta | yüksek | fotoğraf kalite kontrolü, gerçek fotoğraflarla kalibrasyon, kayıt modu yedeği |
| İyi bir ekran saldırısının kaçırılması | orta | orta | iki bağımsız canlılık sinyali, şeffaf raporlama, gözetmen kararı |
| Arka plandaki sekmenin kamerayı yavaşlatması | orta | orta | SDK'da Worker tabanlı zamanlayıcı; sekme gizlenince gözetmene bildirim |
| e-Sınav entegrasyonunun gecikmesi | yüksek | düşük | önce sözleşme (protokol) tasarlandı; demo, API'nin çalıştığını kanıtlıyor |

**Yol haritası.** M0–M5 tamamlandı (temel altyapı, model seçimi, iş kuralları, görüntü işleme,
sunucu, SDK ve demo). Kalan adımlar ([06-roadmap.md](06-roadmap.md)):

| Kilometre taşı | İçerik | Tahmini süre |
| --- | --- | --- |
| M6 – Kalibrasyon ve kapasite | gönüllülerle yazılı onaylı senaryo çekimleri, ROC/FAR/FRR analizi, eşiklerin gerçek kameralarda ayarlanması, yük testi, kapasite raporunun güncellenmesi | 1–2 hafta |
| M7 – Sağlamlık ve güvenlik | 8 saatlik dayanıklılık testi, işçi çökme tatbikatı, güvenlik incelemesi, işletim rehberi, v1.0.0 sürümü | 1 hafta |
| M8 – BİDB entegrasyonu | e-Sınav backend'inin kontrol kanalına bağlanması, sınav sayfasına SDK, BİDB altyapısında kabul testi | e-Sınav ekibine bağlı |

## 12. Sonuç

KisiKontrol, BİDB'nin tanımladığı iki fazlı senaryonun tamamını karşılayan, test edilmiş ve
belgelenmiş bir sistemdir. Kimlik doğrulama, beş ihlal ve iki uyarı gerçek modellerle
tarayıcıda doğrulandı; tasarım görüntü saklamadan ve kararı insana bırakarak çalışır. Bir
sonraki adım, BİDB'nin yukarıdaki listedeki bilgileri ve altyapıyı sağlamasıyla gerçek
kameralarda kalibrasyon ve e-Sınav entegrasyonudur.

**Kaynak kod ve belgeler:** github.com/furkanselimozkan07/kisikontrol-exam-verification (özel
depo; erişim için geliştiriciyle iletişime geçin).

**Hazırlayan:** Furkan Selim Özkan – Bilgisayar Mühendisliği, Eskişehir Teknik Üniversitesi
