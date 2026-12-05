# Akıllı Fabrika İçin IoT Tabanlı Enerji ve Üretim İzleme Sistemi

İstanbul Arel Üniversitesi — Disiplinler Arası Proje. Tasarım: vize raporu (Kasım 2026).

Bu depo, raporda tasarlanan sistemin uygulamasıdır. Proje iki parçada geliştiriliyor:

| Parça | Kapsam | Durum |
|---|---|---|
| **1 (Sprint 1–3)** | Docker iskeleti, mesaj sözleşmesi, veritabanı şeması, simülatör, MQTT, veri alma servisi, analiz servisi (OEE, kWh/adet), REST API + WebSocket, arayüz (genel bakış, makine detayı, enerji, OEE) | ✅ Tamamlandı |
| **2 (Sprint 4–6)** | ✅ Giriş (JWT) ve roller, Yönetim sayfası: makine/hat/kullanıcı CRUD'u ve değişiklik kaydı, dinamik makine kataloğu<br>✅ Alarm motoru (AR-01…05, histerezis, onay), kritik alarm e-postası, Alarmlar sayfası, kural eşiklerinin arayüzden yönetimi<br>✅ Tarife ve maliyet (fiyat sürümleri, dilim bazında maliyet, Enerji ve maliyet sayfası)<br>✅ Raporlar: enerji-maliyet, güç ölçümleri, üretim-OEE, alarm; ekranda önizleme, CSV ve PDF<br>⏳ Vardiya takvimi, arayüzden senaryo başlatma, yük/gecikme/kullanılabilirlik testleri, bulut dağıtımı | 🔄 Sürüyor |

## Hızlı başlangıç

Gerekenler: Docker Desktop.

```bash
cp .env.example .env          # parolaları değiştirin
docker compose up -d --build  # tek komutla kurulum (NFR-05)
```

- Arayüz: http://localhost:8080
- API belgeleri (Swagger): http://localhost:8000/docs
- Veritabanı: `localhost:5432` (bilgiler `.env` dosyasında)
- Gönderilen alarm e-postaları (geliştirme, Mailpit): http://localhost:8025

İlk açılışta `.env` dosyasındaki `ILK_YONETICI_EMAIL` / `ILK_YONETICI_PAROLA` ile bir sistem yöneticisi oluşturulur (yalnızca hiç yönetici yoksa). Giriş yaptıktan sonra parolayı sol alttaki **Parola** bağlantısından değiştirin. `JWT_SECRET` en az 32 karakter olmalıdır; örnek dosyadaki değerle API başlamaz. Üretim için:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"   # JWT_SECRET
```

HTTPS arkasında çalışırken `COOKIE_SECURE=true` yapın.

Durdurmak için `docker compose down`, verileri de silmek için `docker compose down -v` komutunu kullanın.

### Senaryo başlatma (Rapor Tablo 3.8)

```bash
pip install paho-mqtt
python scripts/senaryo.py asiri_yuk --makine PRS-01          # AR-01: güç > %115, 120 sn
python scripts/senaryo.py ariza --makine ENJ-01 --sure 300   # AR-02
python scripts/senaryo.py uzun_bekleme --makine CNC-02       # AR-04: 35 dk beklemede
python scripts/senaryo.py dusuk_guc_faktoru --makine TSL-01  # AR-03: cos φ ≈ 0,80, 7 dk
python scripts/senaryo.py veri_kaybi --makine ROB-01         # AR-05: 60 sn mesaj yok
python scripts/senaryo.py bozuk_mesaj --makine CNC-01        # FR-03: reddedilen_mesaj tablosu
python scripts/senaryo.py bakim --makine PKT-01              # planlı bakım (OEE planlı süreden düşülür)
python scripts/senaryo.py normal                              # tüm senaryoları temizle
```

### Testler

```bash
pip install pytest tzdata -r services/api/requirements.txt
python -m pytest tests
```

99 birim testi şunları kapsar:
- OEE hesabı, Rapor Tablo 3.9 örneğinin elle hesapla tutması (H3)
- Hat düzeyinde OEE toplaması
- Mesaj sözleşmesi doğrulaması
- Simülatörün fiziksel tutarlılığı (Denklem 3.1–3.3, aşırı yükte AR-01 eşiğinin aşılması)
- Vardiya ve saat dilimi dönüşümleri
- Kod kataloğu ile veritabanı tohum verisinin aynı olması
- Parola özeti (Argon2id), JWT süre ve imza kontrolü, rol yetkileri, giriş deneme sınırı
- Dinamik katalog: yeni makinenin kabulü, pasif makinenin reddi, simülatörün sayaçları koruyarak katalog güncellemesi
- Tarife: rapordaki dilimlerin sınır saatleri, 24 saati kapsamayan / çakışan dilimlerin reddi, Denklem 3.8 örneği ve fiyatı tanımlanmamış enerjinin maliyete katılmaması
- Raporlar: Türkçe sayı ve süre biçimi, Excel (`;`, ondalık virgül, BOM) ve standart CSV, CSV formül enjeksiyonuna karşı koruma, PDF üretimi (çok sayfalı dahil), vardiya pencereleri, çözünürlüğe göre aralık sınırları, rapor yetkisi
- Alarm kuralları: her kuralın süresi, kısa düşüşte sayacın sıfırlanması, histerezis bandı, AR-03'ün yalnızca çalışırken değerlendirilmesi, veri kaybı süresinin koşula sayılmaması, kural/makine pasifleştirme, yeniden başlatmada eski örneklerin açık alarmı kapatmaması; API'de geçersiz eşiklerin reddi; e-posta içeriği

## Mimari

```
Simülatör ──1 MQTT QoS1──▶ Mosquitto ──2 kalıcı oturum──▶ Veri alma ──3──▶ PostgreSQL + TimescaleDB
 (Python)   fabrika/#                                     (doğrulama,            ▲         │
                                │◀── dogrulanmis/# ───────  tekilleştirme)       │5        │6 SQL
                                │         4 (canlı yol)                     Analiz servisi │
                                ▼                                           (OEE, kWh/adet)│
                           API (FastAPI) ◀─────────────────────────────────────────────────┘
                                │ 7 REST + WebSocket
                                ▼
                         Arayüz (React + Vite, nginx)
```

| Klasör | İçerik |
|---|---|
| `common/fabrika_common/` | Ortak modüller: makine kataloğu, mesaj sözleşmesi (pydantic), vardiya/saat dilimi, OEE formülleri, ortak SQL |
| `services/simulator/` | Durum makinesi ve güç modeli (`model.py`), MQTT yayıncısı ve senaryo motoru (`main.py`) |
| `services/ingestion/` | Doğrulama, kayıt, tekilleştirme, reddedilen mesajlar, canlı yola yeniden yayın |
| `services/analysis/` | Vardiya OEE'si ve enerji göstergeleri → `kpi_current`, `kpi_history` |
| `services/api/` | REST uçları ve `/ws/live`; `auth.py` (giriş, roller), `admin.py` (Yönetim CRUD'u, değişiklik kaydı) |
| `frontend/` | React arayüzü (geliştirme için `npm install && npm run dev`, adres http://localhost:5173) |
| `db/migrations/` | Sıralı şema göçleri. API açılışta uygular (`schema_migrations` tablosu, danışma kilidi) |
| `db/init/` | Şema (hypertable'lar, sürekli toplulaştırma, sıkıştırma/saklama) ve tohum verisi |
| `mosquitto/` | Broker ayarları, kullanıcılar ve konu bazlı yetkiler (ACL) |

### Mesaj sözleşmesi (v1)

Konu kalıbı: `fabrika/{hat}/{makine}/{enerji|uretim|ortam}`. Yardımcı sistemler için hat adı `yardimci` olur (ör. `fabrika/yardimci/kmp01/enerji`).

```json
{"v": 1, "ts": "2026-11-02T09:15:04.123Z", "seq": 4812,
 "voltaj_v": 398.4, "akim_a": 38.0, "guc_kw": 24.1, "reaktif_kvar": 10.3, "guc_faktoru": 0.92, "enerji_kwh": 1532.4}
```

Ayrıntılı alan kuralları `common/fabrika_common/schemas.py` dosyasında. Bu kurallara uymayan mesaj reddedilir ve `rejected_messages` tablosuna yazılır.

## Roller ve Yönetim sayfası

Ölçüm yapılandırması (makine, hat, kullanıcı) arayüzdeki **Yönetim** sayfasından yapılır. Her değişiklik eski ve yeni değerleriyle `audit_log` tablosuna yazılır ve **Değişiklik kaydı** sekmesinde görünür.

| Rol | Ekranlar | Raporlar | Alarm onayı | Alarm kuralları | Tarife | Makine CRUD'u | Hat CRUD'u | Kullanıcı CRUD'u | Değişiklik kaydı |
|---|---|---|---|---|---|---|---|---|---|
| Operatör | Tümü (okuma), Raporlar hariç | — | ✔ | — | — | — | — | — | — |
| İşletme yöneticisi | Tümü (okuma) | ✔ | — | — | ✔ | — | — | — | — |
| Makine mühendisi | Tümü | ✔ | ✔ | ✔ | — | ✔ | — | — | ✔ |
| Sistem yöneticisi | Tümü | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ |

Kurallar:
- **Kayıtlar silinmez, pasifleştirilir.** Geçmiş ölçümler ve OEE geçmişi kalır; pasif makinenin yeni mesajları reddedilir. Bir kod (pasif kayıtlar dahil) bir kez kullanılabilir.
- Makine kodu `PRS-02` biçimindedir; MQTT konusundaki karşılığı `prs02` olur. Üretim makinesi için ideal çevrim süresi zorunludur. Makine üretim hattı ile yardımcı sistemler arasında taşınamaz, çünkü OEE geçmişi anlamsızlaşır.
- **Hat sırası önemlidir:** hattın çıktısı en büyük sıradaki makinenin iyi adedidir (sapma 7).
- Etkin makinesi olan hat pasifleştirilemez. Son etkin sistem yöneticisi pasifleştirilemez ve rolü düşürülemez.
- Oturum `httpOnly`, `SameSite=Strict` çerezde tutulur ve 8 saat geçerlidir. Rol ve hesap durumu her istekte veritabanından okunur, bu yüzden pasifleştirilen kullanıcının oturumu hemen geçersizleşir. Aynı adresten 5 dakikada 5 hatalı girişten sonra giriş geçici olarak engellenir.

**Dinamik katalog:** veritabanı makine listesinin tek kaynağıdır.
- Veri alma servisi kataloğu her 30 saniyede bir veritabanından okur. Bilinmeyen bir cihazdan mesaj gelirse hemen yeniden okur.
- Simülatör veritabanına bağlanmaz. API, kataloğu `kontrol/katalog` konusuna kalıcı (retained) MQTT mesajı olarak yayınlar; bu, gerçek bir uç cihazın yapılandırma alma biçimidir.
- Yönetim sayfasından eklenen bir makine yaklaşık 1 saniye içinde simülatörde, 3 saniye içinde veritabanında ve ekranda görünür (doğrulandı).

## Alarmlar (Rapor 3.6.3, Tablo 3.10, FR-09)

| Kod | Koşul (açılma) | Süre | Kapanma | Önem |
|---|---|---|---|---|
| AR-01 | P > %115 P_nom | 60 sn | P < %105 P_nom | Uyarı |
| AR-02 | Durum "arıza" | anında | durum değişir | Kritik (e-posta) |
| AR-03 | cos φ < 0,85, yalnızca çalışırken | 5 dk | cos φ ≥ 0,88 | Uyarı |
| AR-04 | Durum "beklemede" | 30 dk | durum değişir | Bilgi |
| AR-05 | Makineden mesaj yok | 30 sn | mesaj yeniden gelir | Uyarı |

Eşik, süre, önem ve etkinlik **Yönetim → Alarm kuralları** sekmesinden değiştirilir (makine mühendisi ve sistem yöneticisi). Değişiklik ~5 sn içinde uygulanır ve değişiklik kaydına yazılır. Devre dışı bırakılan kuralın açık alarmları kapanır.

**Nasıl çalışır:**
- Motor (`services/analysis/analysis/alarms.py`) analiz servisinde, 2 sn periyotla ayrı bir iş parçacığında çalışır. Veritabanına yeni yazılan ölçümleri mesaj zamanına göre sırayla işler. Süre, koşulun kesintisiz sağlandığı ardışık örneklerin arasındaki zaman toplanarak ölçülür; iki örnek arasındaki boşluk en fazla 5 sn (üretim mesajında 15 sn) sayılır, yani veri kaybı süresi "koşul sürdü" kabul edilmez.
- Açılma zamanı, koşulun sağlandığı ölçümün zamanıdır (AR-05'te son mesaj + 30 sn).
- Olay yazımı ve `pg_notify('alarm', …)` aynı işlemdedir. API bu kanalı dinler (`LISTEN`) ve olayı WebSocket'e `{"tip": "alarm", …}` olarak iletir. Arayüzde bildirim çıkar; kenar çubuğu rozeti, genel bakış göstergesi ve makine kartları güncellenir.
- Aynı kural ve makine için aynı anda tek açık alarm olabilir (veritabanında tekil indeks).
- Servis yeniden başlarken açık alarmları yükler ve son 31 dakikanın ölçümlerini yeniden işleyerek süre sayaçlarını ısıtır. Önceki çalışmada işlenmiş zamana (`alarm_engine_state`) ait olaylar ikinci kez yazılmaz.

**Yaşam döngüsü:** `acik` → (onay) `onaylandi` → (koşul biter) `kapandi`. Onay alarmı kapatmaz, sorumlunun alarmı gördüğünü kaydeder (kim, ne zaman). Koşul onaydan önce biterse alarm `kapandi` olur ve Geçmiş sekmesinden yine onaylanabilir.

**E-posta:** Kritik alarm açıldığında `ALARM_EPOSTA_ROLLERI` rollerindeki etkin kullanıcılara ve `ALARM_EPOSTA_EK_ALICILAR` adreslerine gönderilir. Gönderim motoru bekletmez; 3 kez yeniden denenir. Sonuç alarm kaydında (`notified_at`, `notify_error`) ve Alarmlar sayfasında görünür. Geliştirmede Mailpit kullanılır; gerçek sunucu için `.env` dosyasındaki `SMTP_*` değerlerini ayarlayın.

## Tarife ve enerji maliyeti (Rapor 3.6.2, Denklem 3.8, FR-08)

Maliyet = Σ_d E_d · c_d. Varsayılan dilimler rapordaki üç zamanlı tarifedir: Gündüz 06–17, Puant 17–22, Gece 22–06 (yerel saat).

- **Birim fiyatlar** Yönetim → Tarife sekmesinden girilir (işletme yöneticisi ve sistem yöneticisi). Kurulumda fiyat yoktur; fiyat girilene kadar maliyet "tanımlanmamış" görünür ve 0 TL sayılmaz.
- **Fiyatlar geçerlilik tarihli sürümlerdir** (`tariff_prices`). Zam yeni bir sürüm olarak eklenir; önceki dönemlerin maliyeti eski fiyatla hesaplanmaya devam eder. İleri tarihli (planlı) ve geriye dönük (ör. fatura düzeltmesi) sürüm girilebilir. Hatalı sürüm silinebilir. Her işlem değişiklik kaydına yazılır.
- **Dilim saatleri** aynı sekmeden değiştirilebilir. Dilimler 24 saati boşluksuz ve çakışmasız kapsamalıdır. Saatler sürümlenmez: değişiklik geçmiş maliyetleri de etkiler.
- **Hesap:** dakikalık enerji (`telemetry_1m` sayaç farkı) dakikanın yerel saatine göre dilime, o anda geçerli fiyata eşlenir (`common/fabrika_common/queries.py`, `COST_BUCKETED`). Dilim sınırı veya zam saatin ortasında olsa da enerji doğru bölünür.
- **Ekranlar:** Enerji ve maliyet sayfası (Bugün / Dün / Son 7 gün / Bu ay; hat, makine veya dilim bazında kWh ya da TL). Genel bakışta bugünkü maliyet, vardiya maliyeti ve birim ürün başına maliyet (vardiya maliyeti / hat çıktısı).

## Raporlar (FR-11)

**Raporlar** sayfasında rapor türü, tarih aralığı (hazır aralıklar: Bugün, Dün, Son 7 gün, Bu ay, Geçen ay) ve çözünürlük seçilir. **Sorgula** raporu ekranda gösterir; **CSV indir** ve **PDF indir** dosyayı indirir. Raporu işletme yöneticisi, makine mühendisi ve sistem yöneticisi alabilir.

| Rapor | Çözünürlük (en uzun aralık) | İçerik |
|---|---|---|
| Enerji ve maliyet | 15 dk (31 gün), saat, gün (93 gün) | Toplam kWh ve TL, ortalama birim fiyat; tarife dilimi, hat ve makine bazında dağılım; zaman serisi. Makine filtresi var |
| Güç ölçümleri | 1 dk (2 gün), 15 dk (31 gün), saat, gün (93 gün) | Makine bazında ortalama ve tepe güç, enerji ve **veri oranı** (saniyede bir beklenen ölçümlerin veritabanına ulaşan kısmı). Makine filtresi var |
| Üretim ve OEE | Vardiya, gün (31 gün) | Tesis, hat ve makine bazında planlı süre, çalışma, duruş, iyi/fire, A·P·Q, OEE, enerji, kWh/adet |
| Alarm | Kayıt bazında (93 gün) | Kural ve makine bazında adet ve süreler, ortalama onay süresi; alarm listesi (açılış, kapanış, onaylayan, kapanış nedeni, e-posta durumu). Makine filtresi var |

- **CSV**, ayrıntı tablosunu içerir (her satır bir kayıt). Varsayılan **Excel (Türkçe)** biçimi `;` ayraç, ondalık virgül ve UTF-8 BOM kullanır. Bu ayarlar Türkçe Excel'de dosyanın doğrudan sütunlara ayrılması ve Türkçe karakterlerin doğru görünmesi içindir. **Standart** biçim programlar içindir: `,` ayraç, ondalık nokta. Zamanlar fabrika saat dilimindedir (`2026-12-05 14:00`). Süreler dakika, oranlar yüzde cinsindendir. `=`, `+`, `-` veya `@` ile başlayan metin hücreleri formül olarak çalışmasın diye başına `'` eklenir.
- **PDF** yatay A4'tür. Özet göstergeleri, bir grafiği ve özet tablolarını içerir; alarm raporunda alarm listesi de vardır. Bir tabloda en fazla 400 satır yer alır; tamamı CSV'dedir. Türkçe karakterler için DejaVu Sans yazı tipi kullanılır.
- **Hesaplar ekranla aynıdır.** Enerji ve maliyet raporu `COST_BUCKETED` sorgusunu, OEE raporu analiz servisinin `build_kpis` fonksiyonunu kullanır (`common/fabrika_common/kpi.py`). OEE her vardiya için ham üretim mesajlarından yeniden hesaplanır. Vardiyalar bütün olarak alınır, çünkü sayaçlar vardiya başında sıfırlanır. Aralığın OEE'si, vardiya OEE'lerinin ortalaması değil, toplam süre ve adetlerden hesaplanır. Pasif makineler OEE ve çıktı hesabına katılmaz; rapor bunları notta adıyla belirtir, enerjileri ise enerji raporunda yer alır.
- Rapor bir okuma işlemidir. Değişiklik kaydına değil, API günlüğüne yazılır (tür, aralık, satır sayısı, kullanıcı).

### REST API

Tüm uçlar (`/api/v1/health` dışında) oturum ister. Swagger'da önce `/api/v1/auth/login` çalıştırılır; çerez sonraki isteklere kendiliğinden eklenir.

| Metot | Uç | İşlev |
|---|---|---|
| GET | `/api/v1/machines` | Makineler, anlık durum ve güç, vardiya OEE'si |
| GET | `/api/v1/machines/{id}` | Tek makine |
| GET | `/api/v1/machines/{id}/telemetry?from&to` | Güç geçmişi (çözünürlük otomatik: ham, 1 dk veya 1 sa) |
| GET | `/api/v1/machines/{id}/production?from&to` | Durum zaman çizelgesi ve sayaçlar |
| GET | `/api/v1/kpi/oee?scope=tesis\|hat\|makine\|yardimci&ref=` | OEE (A·P·Q), enerji, kWh/adet |
| GET | `/api/v1/kpi/summary` | Genel bakış özet göstergeleri |
| GET | `/api/v1/energy/hourly?from&to` | Makine bazında saatlik kWh |
| GET | `/api/v1/power/plant?minutes=` | Tesis toplam gücü (5 sn) |
| GET | `/api/v1/ambient/latest` | Ortam ölçümleri (FR-14) |
| GET | `/api/v1/rejected` | Reddedilen mesajlar (FR-03) |
| GET | `/api/v1/shift` | Güncel vardiya |
| WS | `/ws/live` | Doğrulanmış ölçümlerin canlı akışı (FR-05). Oturumsuz bağlantı 4401 koduyla kapatılır |
| POST | `/api/v1/auth/login`, `/logout`, `/password` · GET `/me` | Giriş, çıkış, parola değiştirme, oturumdaki kullanıcı |
| GET/POST | `/api/v1/admin/machines` | Makine listesi (pasifler dahil) / yeni makine |
| PUT/DELETE | `/api/v1/admin/machines/{id}` · POST `…/activate` | Güncelle / pasifleştir / yeniden etkinleştir |
| GET/POST/PUT/DELETE | `/api/v1/admin/lines…` | Hatlar (aynı kalıp) |
| GET/POST/PUT | `/api/v1/admin/users…` · POST `…/{id}/password` · GET `/admin/roles` | Kullanıcılar, parola sıfırlama, roller |
| GET | `/api/v1/admin/audit?entity&entity_id` | Değişiklik kaydı |
| GET | `/api/v1/alarms?durum=acik\|gecmis\|tumu&onaylanmamis&machine_id&rule_id&from&to` | Açık ve geçmiş alarmlar (Rapor Tablo 3.5) |
| GET | `/api/v1/alarms/summary` | Açık alarm sayıları, makine başına en yüksek önem |
| POST | `/api/v1/alarms/{id}/ack` | Alarm onayı (operatör, mühendis, sistem yöneticisi) |
| GET/PUT | `/api/v1/alarms/rules`, `/rules/{id}` | Alarm kuralları; değiştirme yalnızca mühendis ve sistem yöneticisi |
| GET | `/api/v1/cost?from&to&bucket=saat\|gun` | Makine ve tarife dilimi bazında kWh ve TL; toplamlar, fiyatlanamayan enerji |
| GET | `/api/v1/tariff` | Dilimler, güncel fiyatlar, fiyat geçmişi |
| POST/DELETE | `/api/v1/tariff/prices`, `/prices/{id}` | Fiyat sürümü ekle (`valid_from` isteğe bağlı) / sil |
| PUT | `/api/v1/tariff/periods` | Dilim saatleri (24 saat kapsama denetimiyle) |
| GET | `/api/v1/reports` | Rapor türleri, çözünürlükler ve en uzun aralıklar |
| GET | `/api/v1/reports/{enerji\|olcum\|oee\|alarm}?from&to&cozunurluk&makine&bicim=json\|csv\|pdf&csv_bicimi=excel\|standart` | Rapor (FR-11): JSON önizleme, CSV veya PDF dosyası. İşletme yöneticisi, mühendis ve sistem yöneticisi |

## Rapordan bilinçli sapmalar

Final raporunda "tasarım güncellemeleri" başlığıyla anlatılmalıdır.

| # | Raporda | Uygulamada | Gerekçe |
|---|---|---|---|
| 1 | `ts` saniye hassasiyetinde | Milisaniye hassasiyeti ve `seq` sıra numarası | Saniyelik zaman damgası, aynı saniyeye düşen iki mesajı tekrar sayıp siler. Ayrıca 2 saniyenin altındaki gecikme (H1) ±1 sn hassasiyetle ölçülemez. `seq` ile kayıp ve tekrar sayılabilir. |
| 2 | Tekilleştirme anahtarı §2.4'te (makine, zaman) | (makine, mesaj tipi, zaman) | §3.4.2 ile tutarlı. Enerji ve üretim mesajları aynı anda gelebilir. |
| 3 | 4 durum | 5. durum olarak `kapali` (vardiya dışı, P = 0) | Gece "beklemede" kalan 8 makine her gece AR-04 alarmı üretir ve boşa ≈334 kWh tüketirdi. |
| 4 | Aşırı yükte y > 1,15 | y = 1,30 | P_boşta = 0,3·P_nom iken y = 1,15 yalnızca P = 1,105·P_nom verir ve AR-01'in %115 eşiği aşılmaz. y = 1,30 için P ≈ 1,21·P_nom (testle doğrulandı). |
| 5 | cos φ her durumda 0,85–0,95 | Çalışırken 0,88–0,95, beklemede 0,72–0,80 | Normal aralığın alt sınırı AR-03 eşiğine eşitti. Boşta çalışan motorun güç faktörü düşüktür; AR-03 yalnızca çalışırken değerlendirilecek (Parça 2). |
| 6 | Arıza "rastgele" | Üstel dağılım (MTBF), onarım süresi düzgün dağılım (MTTR) | Parametreler `.env` dosyasından ayarlanır. Makine mühendisi doğrulamalı. |
| 7 | Hat kWh/adet tanımsız | Pay: hat enerjisi. Payda: hattın son makinesinin iyi adedi | Seri hatta iyi adetler toplanırsa aynı parça 4 kez sayılır. |
| 8 | Hat OEE'si için "aynı formüller" | P = Σ min(t_ideal·N, T_çalışma) / Σ T_çalışma | Makinelerin ideal çevrim süreleri farklı. |
| 9 | Şekil 3.1, ok 4 (mekanizması belirsiz) | Veri alma servisi doğrulanmış veriyi `dogrulanmis/#` konusuna yayınlar, API abone olup WebSocket'e iletir | Ek bir bileşen gerektirmez. Ekrana yalnızca doğrulanmış veri gider. |
| 10 | Şekil 3.1, ok 6 "REST" | SQL | API ile veritabanı arasında REST yok. |
| 11 | — | Mosquitto'da `persistence true`, `max_queued_messages 500000`, kimlik doğrulama ve ACL; PUBACK yalnızca veritabanı yazımından sonra gönderilir | NFR-03 ve NFR-04. Varsayılan kuyruk (1000 mesaj) yalnızca ~83 sn kesintiyi kaldırır. Test: veri alma servisi 25 sn durduruldu, 10 akışın hiçbirinde kayıp olmadı. |
| 12 | Vardiya saatleri (yerel) ile mesaj saati (UTC) arasındaki dönüşüm belirtilmemiş | Bütün dönüşümler `shifts.py`'de (`FABRIKA_TZ=Europe/Istanbul`) | |
| 13 | 2 vardiya | `.env` dosyasında `VARDIYALAR`; varsayılan 3 vardiya (demo) | Gece de veri görmek için. Rapordaki takvim için `08:00-16:00,16:00-24:00` yazılır. |
| 14 | Kullanıcı tablosu tanımlı, yönetim akışı yok | Silme yerine pasifleştirme, değişiklik kaydı (`audit_log`), ilk yöneticinin `.env` dosyasından oluşturulması | Silinen makine, geçmiş ölçümlerini ve OEE geçmişini anlamsız bırakır. Kimin neyi değiştirdiği izlenebilir olmalıdır. |
| 15 | Makine listesi sabit | Veritabanı tek kaynak; servisler kataloğu çalışırken yeniler (simülatör `kontrol/katalog` MQTT konusundan) | Yönetim sayfasından eklenen makine, yeniden başlatma gerektirmeden veri göndermeye başlar. |
| 16 | AR-03 "yalnızca çalışırken" | Makine çalışmıyorken gelen örnekler yok sayılır: süre sıfırlanmaz, ilerlemez, alarm kapanmaz. Durum göndermeyen yardımcı sistemler sürekli çalışıyor kabul edilir | Beklemedeki motorun cos φ'si doğal olarak düşüktür (sapma 5). Kısa bir bekleme, süren bir kompanzasyon arızasını sıfırlamamalı. |
| 17 | Üretim mesajı 5 sn'de bir | 5 sn'de bir ve durum değiştiği anda | Arıza en geç 5 sn sonra bilinirdi. H4 (5 sn) bu gecikmeyle tutturulamazdı. |
| 18 | Alarm iletim yolu belirtilmemiş | PostgreSQL `LISTEN/NOTIFY` (analiz → API → WebSocket) | Ekrana yalnızca veritabanına yazılmış alarm gider; ek bir broker kullanıcısı veya bileşen gerekmez. |
| 19 | Onaylanmadan kapanan alarm belirtilmemiş | `kapandi` durumuna geçer, onay bilgisi ayrı tutulur ve sonradan onaylanabilir | Kısa süren bir arıza da sorumlunun gözünden kaçmamalı. |
| 20 | Birim fiyat tek değer (`tariff_periods.price_per_kwh`) | Geçerlilik tarihli fiyat sürümleri (`tariff_prices`); fiyat girilmemiş enerji maliyete 0 diye eklenmez | Tek değer güncellenince geçmiş aylardaki maliyet de değişirdi. Fiyatsız enerjiyi 0 TL saymak maliyeti olduğundan düşük gösterir. |
| 21 | Maliyeti analiz servisi hesaplar (Şekil 3.1 ok 5) | Maliyet API'de, istek anında SQL ile hesaplanır | Herhangi bir tarih aralığı ve geriye dönük fiyat düzeltmesi için önceden hesaplanmış değer yetmez. 31 günlük sorgu sürekli toplulaştırma tablosundan okunur. |
| 22 | Rapor alma aktörü: yönetici (FR-11) | İşletme yöneticisi, makine mühendisi ve sistem yöneticisi; operatör rapor alamaz | Mühendis duruş ve enerji analizini dışa aktardığı veriyle yapar. Operatörün işi anlık izleme ve alarm onayıdır. |
| 23 | Geçmiş OEE `kpi_history` tablosundan okunur (Şekil 3.1) | OEE raporu her vardiya için ham üretim mesajlarından, analiz servisinin fonksiyonuyla yeniden hesaplanır. İdeal çevrim süresi ve hat sırası güncel makine tanımlarından alınır; pasif makineler hesaba katılmaz | `kpi_history` dakikada bir kayıt tutar; vardiyanın son dakikası ve analiz servisinin kapalı olduğu süreler eksik kalırdı. Pasif bir makine hattın "son makinesi" sayılırsa hat çıktısı yanlış çıkar (geliştirme ortamında görüldü: 873 yerine 703 adet). |

## Parça 1 doğrulama sonuçları (geliştirme ortamı)

- Uçtan uca gecikme (yayın → ekran): p95 ≈ 60–100 ms (H1 hedefi < 2000 ms)
- Aşırı yük senaryosu: P/P_nom = 1,19–1,23 (> 1,15)
- Veri alma servisi 25 sn kesinti: 0 mesaj kaybı, tekrarlar tekilleştirildi
- Bozuk mesaj reddedildi ve kaydedildi; veri kaybı senaryosu 41 sn boşluk üretti
- Kaynak kullanımı: toplam ~210 MB bellek, CPU < %2

Bunlar ilk ölçümlerdir. Resmî yük ve gecikme testleri (H1, H2) Parça 2'de yapılacak.

## Parça 2 doğrulama sonuçları (geliştirme ortamı)

- **H4 (alarm 5 sn içinde ekranda):** Koşulun sağlandığı an ile WebSocket olayının istemciye ulaşması arasında geçen süre 17 açılma/kapanma olayında 0,26–1,36 sn (ölçüm betiğinin kendisinden kaynaklanan geçersiz bir ölçüm hariç). Senaryolar: arıza (AR-02), veri kaybı (AR-05), aşırı yük (AR-01, 60 sn sonra açıldı, %92'ye inince kapandı), düşük güç faktörü (AR-03, kısaltılmış süreyle; cos φ 0,94'e çıkınca kapandı). Gecikmenin üst sınırı ≈ motor periyodu (2 sn) + kayıt (~0,1 sn).
- Kritik alarmların her biri için bir e-posta gönderildi (Mailpit). Analiz servisi yeniden başlatıldı: çift kayıt yok, açık alarm geri yüklendi, e-posta tekrar gönderilmedi.
- Kural devre dışı bırakılınca açık alarm "Kural devre dışı bırakıldı" nedeniyle kapandı. Yeniden etkinleştirilince, hâlâ arızada olan makine için yeni alarm açıldı.
- **Maliyet doğruluğu:** API'nin maliyet sonucu, ham dakika verisinden Python ile bağımsız hesaplanan değerle kuruşu kuruşuna aynı çıktı (547,6516 TL). Bu testte dilim saatleri geçici olarak verinin ortasından bölündü ve gece dilimine 10 dk önce geçerli olan bir zam eklendi; böylece üç dilim ve aynı dilimde iki fiyat sürümü birlikte sınandı.
- **Rapor tutarlılığı:** Aynı aralıkta üretim-OEE raporu ile Genel bakış ekranı aynı sonucu verdi: OEE %80,4, çıktı 873 adet, 0,1682 kWh/adet; kalan farklar iki isteğin birkaç saniye arayla yapılmasından kaynaklanıyor. Enerji raporu ile Enerji ve maliyet sayfası da aynı sonucu verdi (217,7 kWh, 544,22 TL). PDF üretim süresi 0,04–0,19 sn, JSON yanıt süresi 20–70 ms (1 günlük aralık, 11 makine).
- Yönetim sayfasından eklenen makine 0,6 sn içinde simülatörde, 3 sn içinde veritabanındaydı. Oturumsuz istek 401, operatörün yönetim isteği 403 aldı.
