# Zoom Security RSS Bot

Infra Maps RSS feed'ini takip eden ve yeni güvenlik zafiyetlerini Zoom Team Chat kanalına otomatik olarak ileten Python uygulaması.

## Özellikler

- İlk çalıştırmada RSS feed'inde mevcut olan tüm zafiyetleri gönderir.
- Sonraki kontrollerde yalnızca daha önce gönderilmemiş CVE'leri paylaşır.
- SQLite ile gönderim geçmişini kalıcı olarak saklar; yeniden başlatınca aynı CVE'leri tekrar göndermez.
- Önerilen kullanımda `--interval 300` ile RSS feed'ini 5 dakikada bir kontrol eder.
- Zafiyet başlığı, severity, yayın tarihi (Türkiye saati) ve detay bağlantısını ayrıştırır.
- Severity'yi renkli emojilerle gösterir.
- Zoom Incoming Webhook üzerinden yapılandırılmış mesajlar gönderir.
- Geçici hatalarda bir sonraki kontrol döngüsünde yeniden dener.

## Mimari

```mermaid
flowchart TD
    A[Infra Maps RSS Feed] --> B[Python Bot - RSS Parser]
    B --> C{CVE daha önce gönderildi mi?}
    C -->|Hayır| D[Zoom Incoming Webhook]
    D --> E[Zoom Team Chat]
    E -->|Başarılı gönderim| F[(SQLite)]
    C -->|Evet| G[Gönderimi atla]
    F --> I{Başka RSS kaydı var mı?}
    G --> I
    I -->|Evet| C
    I -->|Hayır| H[5 dakika bekle]
    H --> A
```

Veri kaynağı: [Infra Maps RSS Feed](https://feed.infra-maps.com/feed.xml)

## Gereksinimler

- Python 3 (3.10 veya üzeri önerilir)
- Python `lxml` kütüphanesi
- Zoom Team Chat kanalı ve yetkilendirilmiş Incoming Webhook bağlantısı
- RSS ve Zoom webhook adreslerine HTTPS erişimi

SQLite ve diğer Python bağımlılıkları standart kütüphane içerisindedir.

## Kurulum

Python dosyasının bulunduğu dizinde terminal aç ve gerekli paketi yükle:

```bash
python3 -m pip install lxml
```

Windows'ta `python3` kullanılamıyorsa aynı komutlarda `python.exe` kullanabilirsin. Kütüphaneyi hangi Python yorumlayıcısıyla yüklediysen botu da aynı yorumlayıcıyla çalıştır.

### Zoom bağlantı ayarları

Zoom Incoming Webhook uygulamasını ekledikten sonra bildirimlerin gönderileceği kanala gir ve bağlantıyı oluştur:

```text
/inc connect security_news
```

Bot, özel mesaj üzerinden Endpoint ve Verification Token bilgilerini iletir. Python dosyasının başındaki değerleri varsa yeni bağlantıya göre düzenle:

```python
ZOOM_WEBHOOK_URL = "https://integrations.zoom.us/chat/webhooks/incomingwebhook/ENDPOINT_ID"
ZOOM_WEBHOOK_TOKEN = "VERIFICATION_TOKEN"
```

Mevcut özel sürümde bu bilgiler doğrudan kodda tanımlıdır. Ek ortam değişkeni ayarlamaya gerek yoktur.

> **Güvenlik:** Gerçek webhook adresini ve token'ı GitLab/GitHub deposuna ekleme, README içinde paylaşma veya loglama. Kurumsal/üretim kullanımında bunları ortam değişkenine veya secret manager'a taşı. Token paylaşılmışsa Zoom üzerinden yenile.

## Kullanım

### Botu başlat

```bash
python3 zoom_security_bot_live.py --interval 300
```

İlk çalıştırmada feed'deki mevcut kayıtlar eskiden yeniye doğru gönderilir. Her başarılı gönderim veritabanına kaydedilir. Her mesajın ardından bir saniyelik bekleme uygulanır.

İlk gönderim tamamlandığında bot her kontrol döngüsünün ardından 300 saniye (5 dakika) bekler ve RSS feed'ini yeniden kontrol eder. `--interval 300` parametresi her başlatmada verilmelidir; parametre verilmezse kodun varsayılanı 30 saniye olarak kalır. Daha önce gönderilmemiş CVE tespit edilirse Zoom kanalına gönderilir.

Uygulama canlı çalıştığı sürece bildirim üretir; terminal kapatılırsa veya bilgisayar uyku moduna girerse kontroller durur. Durdurmak için **Ctrl+C** kullan.

### Diğer komutlar

| Komut | Açıklama |
| --- | --- |
| `python3 zoom_security_bot_live.py --ping` | Yalnızca Zoom webhook bağlantısını test eder. |
| `python3 zoom_security_bot_live.py --test` | En güncel CVE'yi deneme amaçlı gönderir. |
| `python3 zoom_security_bot_live.py --preview` | En güncel CVE'nin JSON mesajını gösterir; Zoom'a göndermez. |
| `python3 zoom_security_bot_live.py --watch --interval 300` | Sürekli kontrol modunda 5 dakikada bir kontrol eder. |
| `python3 zoom_security_bot_live.py --interval 300` | RSS kontrol aralığını 300 saniye (5 dakika) yapar. |
| `python3 zoom_security_bot_live.py --feed-file feed.xml --preview` | Yerel bir RSS örneğini ağ erişimi olmadan ayrıştırır ve önizler. |
| `python3 zoom_security_bot_live.py --help` | Komut satırı seçeneklerini gösterir. |

Kontrol aralığı saniye cinsinden CLI üzerinden verilir (minimum 10 saniye). Önerilen aralık 300 saniyedir; Python kodunda değişiklik gerekmez. `--test` ve `--ping` gönderimleri CVE geçmişine kaydedilmez. Bu nedenle test edilen CVE ilk normal çalıştırmada tekrar gönderilebilir.

## Örnek Zoom bildirimi

| Alan | Değer |
| --- | --- |
| 🚨 Vulnerability | CVE-2026-153047: Improper authorization in OVN network configuration in LXD |
| Severity | 🔴 CRITICAL |
| Published (TR) | 18.12.2026 18:22 (TR) |
| Details | https://feed.infra-maps.com/cve/CVE-2026-153047 |

### Severity gösterimi

| Severity | Görünüm |
| --- | --- |
| Critical | 🔴 CRITICAL |
| High | 🟠 HIGH |
| Medium | 🟡 MEDIUM |
| Low | 🟢 LOW |
| Unknown / diğer | ⚪ (feed'deki değer) |

## Dosya yapısı

```text
zoom-security-rss-bot/
├── README.md
├── zoom_security_bot_live.py
└── sent_cves_live.sqlite3       # İlk normal çalıştırmada otomatik oluşur
```

### Tekrarlı bildirimlerin engellenmesi

`sent_cves_live.sqlite3` dosyasında başarılı gönderimlerin CVE kimlikleri tutulur. CVE kimliği bulunamazsa RSS kaydının GUID veya bağlantısı kullanılır.

- Başarılı gönderim: kimlik veritabanına kaydedilir.
- Başarısız gönderim: kimlik kaydedilmez; kayıt sonraki RSS kontrolünde hâlâ mevcutsa yeniden denenir.
- Yeniden başlatma: mevcut veritabanı kullanılır.
- Veritabanının silinmesi: bot tüm mevcut RSS kayıtlarını yeni kabul eder ve yeniden gönderir.

Aynı CVE'nin başlığı/severity değeri değişse bile mevcut sürüm onu yeni CVE saymaz. Veritabanını koru ve aynı kanal için aynı anda tek bot örneği çalıştır.

## Sorun giderme

| Hata / durum | Çözüm |
| --- | --- |
| `ModuleNotFoundError: No module named 'lxml'` | Botu çalıştıran Python ile `python3 -m pip install lxml` komutunu kullan. |
| Eski sürüm ortam değişkeni istiyor | Doğru dosyanın (`zoom_security_bot_live.py`) çalıştırıldığını kontrol et. |
| Zoom HTTP 401 / 403 | Endpoint, Verification Token ve uygulama yetkilerini kontrol et. |
| Zoom HTTP 429 | Mesaj gönderim sınırına ulaşılmış olabilir; sonraki kontrolü bekle. |
| Yeni bildirim gelmiyor | `--ping` ile Zoom'u, `--preview` ile RSS ayrıştırmasını kontrol et. Feed'de yeni CVE yoksa bildirim gelmemesi normaldir. |
| RSS erişim veya XML hatası | Kaynağın erişilebilirliğini ve geçerli RSS içeriği sunduğunu kontrol et. Bot sonraki döngüde tekrar dener. |

## Bilinen sınırlamalar

- RSS push yerine polling kullanılır. 5 dakikalık sorgu aralığında yeni CVE'lerin bir sonraki sorguda alınması beklenir; kaynak güncellemesi, ağ ve mesaj gönderim süreleri ek gecikme oluşturabilir.
- İlk toplu gönderim yalnızca o anda RSS feed'inde yer alan kayıtları kapsar; kaynağın tüm geçmiş arşivini kapsamaz.
- Bot kapalıyken feed'den eklenip kaldırılan kayıtlar kaçırılabilir.
- Bir mesaj Zoom'a ulaştıktan hemen sonra veritabanına kaydedilmeden önce uygulama kapanırsa aynı mesaj sonraki çalıştırmada tekrar gönderilebilir.
- Mevcut sürüm dosya içi webhook bilgisi kullanır; paylaşılan veya üretim ortamlarında güvenli secret yönetimi uygulanmalıdır.

## Teknolojiler

Python · lxml · SQLite · RSS/XML · HTTPS · Zoom Incoming Webhook
