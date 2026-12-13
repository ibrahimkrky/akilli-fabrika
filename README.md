# Akıllı Fabrika İçin IoT Tabanlı Enerji ve Üretim İzleme Sistemi

İstanbul Arel Üniversitesi — Disiplinler Arası Proje. Tasarım: vize raporu (Kasım 2026).

Bu depo, raporda tasarlanan sistemin uygulamasıdır. Proje iki parçada geliştiriliyor:

| Parça | Kapsam | Durum |
|---|---|---|
| 1 (Sprint 1–3) | Docker iskeleti, mesaj sözleşmesi, veritabanı şeması, simülatör, MQTT, veri alma servisi, analiz servisi (OEE, kWh/adet), REST API + WebSocket, arayüz (genel bakış, makine detayı, enerji, OEE) | Tamamlandı |
| 2 (Sprint 4–6) | Giriş (JWT) ve roller, Yönetim sayfası: makine/hat/kullanıcı CRUD'u ve değişiklik kaydı, dinamik makine kataloğu<br>Alarm motoru (AR-01…05, histerezis, onay), kritik alarm e-postası, Alarmlar sayfası, kural eşiklerinin arayüzden yönetimi<br>Tarife ve maliyet (fiyat sürümleri, dilim bazında maliyet, Enerji ve maliyet sayfası)<br>Raporlar: enerji-maliyet, güç ölçümleri, üretim-OEE, alarm; ekranda önizleme, Excel ve PDF<br>Vardiya takvimi: haftanın günlerine göre plan, plan sürümleri, çalışılmayan günler<br>Arayüzden senaryo başlatma (Yönetim → Senaryolar), süren senaryoların izlenmesi<br>Yük ve gecikme testi (H1, H2): 1000 ölçüm noktasına kadar, yalıtılmış test ortamında<br>Kullanılabilirlik denemesi (H5) protokolü, sonuç şablonu ve hesap betiği — katılımcılarla oturumlar yapılmalı<br>Bulut dağıtımı: üretim compose dosyası (HTTPS, Caddy), kurulum ve yedek betikleri (yerelde denendi; gerçek bulut sunucusunda denenmedi)<br>Anomali skoru (FR-13, opsiyonel) ve ML kararı<br>Sürekli entegrasyon: her değişiklikte testler, arayüz derlemesi ve uçtan uca duman testi (GitHub Actions)<br>Güvenlik gözden geçirmesi ([docs/guvenlik_incelemesi.md](docs/guvenlik_incelemesi.md))<br>Kullanım kılavuzu ([docs/kullanim_kilavuzu.md](docs/kullanim_kilavuzu.md)) ve kurulum rehberi ([docs/kurulum_rehberi.md](docs/kurulum_rehberi.md)) | Tamamlandı (H5 oturumları bekliyor) |

## Hızlı başlangıç

Gerekenler: Docker Desktop. Docker'ın kurulumundan ilk girişe kadar her adım, Windows/macOS/Linux komutları, sorun giderme ve sık sorulan sorular için: [docs/kurulum_rehberi.md](docs/kurulum_rehberi.md).

```bash
cp .env.example .env          # parolaları değiştirin
docker compose up -d --build  # tek komutla kurulum (NFR-05)
```

- Arayüz: http://localhost:8080
- API belgeleri (Swagger): http://localhost:8000/docs
- Veritabanı: `localhost:5432` (bilgiler `.env` dosyasında)
- Gönderilen alarm e-postaları (geliştirme, Mailpit): http://localhost:8025
- Ekranların rollere göre kullanımı: [docs/kullanim_kilavuzu.md](docs/kullanim_kilavuzu.md)

İlk açılışta `.env` dosyasındaki `ILK_YONETICI_EMAIL` / `ILK_YONETICI_PAROLA` ile bir sistem yöneticisi oluşturulur (yalnızca hiç kullanıcı yoksa). Giriş yaptıktan sonra parolayı sağ üstteki kullanıcı menüsünden (Parolamı değiştir) değiştirin. Parola unutulursa: `docker exec -it fabrika-api python -m api.parola_sifirla <e-posta>`. `JWT_SECRET` en az 32 karakter olmalıdır; örnek dosyadaki değerle API başlamaz. Üretim için:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"   # JWT_SECRET
```

HTTPS arkasında çalışırken `COOKIE_SECURE=true` yapın.

Durdurmak için `docker compose down`, verileri de silmek için `docker compose down -v` komutunu kullanın.

### Senaryo başlatma (Rapor Tablo 3.8)

Senaryolar arayüzde Yönetim → Senaryolar sekmesinden başlatılır (makine mühendisi ve sistem yöneticisi). Sekme senaryoları, tetikledikleri alarmı, süren senaryoları kalan süreleriyle ve son başlatılanları gösterir. Tüm makinelerde alarm üreten bir senaryo onay ister. Her başlatma değişiklik kaydına yazılır. Simülatör süren senaryoları `kontrol/simulator/durum` konusuna 5 sn'de bir kalıcı mesaj olarak yayınlar.

Aynı komutlar betikle de gönderilebilir:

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

Testler her `push` ve çekme isteğinde GitHub Actions'ta kendiliğinden çalışır (`.github/workflows/test.yml`, Rapor §3.8.5). İş akışı üç adımdan oluşur:
- Birim testleri.
- Arayüz derlemesi.
- Uçtan uca duman testi: sistem tek komutla kurulur, simülatörden veritabanına veri aktığı denetlenir. Rastgele parolalarla, gerçek `.env` olmadan çalışır.

Depo henüz GitHub'a gönderilmediği için iş akışı GitHub'da çalıştırılmadı. Birim testi adımı, iş akışındaki komutlarla temiz bir `python:3.12-slim` konteynerinde denendi ve geçti; YAML sözdizimi de denetlendi.

148 birim testi şunları kapsar:
- OEE hesabı, Rapor Tablo 3.9 örneğinin elle hesapla tutması (H3)
- Hat düzeyinde OEE toplaması
- Mesaj sözleşmesi doğrulaması
- Simülatörün fiziksel tutarlılığı (Denklem 3.1–3.3, aşırı yükte AR-01 eşiğinin aşılması); "normal" senaryosunun zorla başlatılan arızayı ve beklemeyi hemen bitirmesi
- Vardiya ve saat dilimi dönüşümleri; vardiya takvimi: haftanın günleri, gece yarısını geçen vardiyanın başladığı güne ait olması, çalışılmayan günler, plan sürümlerinin geçerlilik tarihi, çakışma denetimi (Pazar gecesinden Pazartesiye taşma dahil), MQTT ve veritabanı dönüşümü
- Kod kataloğu ile veritabanı tohum verisinin aynı olması
- Parola özeti (Argon2id), JWT süre ve imza kontrolü, rol yetkileri, giriş deneme sınırı
- Dinamik katalog: yeni makinenin kabulü, pasif makinenin reddi, simülatörün sayaçları koruyarak katalog güncellemesi
- Tarife: rapordaki dilimlerin sınır saatleri, 24 saati kapsamayan / çakışan dilimlerin reddi, Denklem 3.8 örneği ve fiyatı tanımlanmamış enerjinin maliyete katılmaması
- Raporlar: Türkçe sayı ve süre biçimi, Excel (xlsx) dosyasının sayfaları ve hücre biçimleri, Excel ve standart CSV, Excel ve CSV'de formül enjeksiyonuna karşı koruma, PDF üretimi (çok sayfalı dahil), vardiya pencereleri, çözünürlüğe göre aralık sınırları, rapor yetkisi
- Senaryolar: API kataloğunun simülatörün varsayılan süreleriyle aynı olması, girdi doğrulaması, yetki. H5 sonuç hesabı (eşikler, eksik katılımcı, CSV biçimleri)
- Anomali skoru: olağan değerde düşük skor, aşırı yük ve düşük gücün işaretlenmesi, tabanın yalnızca aynı durumdaki dakikalardan oluşması, durum değişen dakikanın dışarıda kalması, uç değerlere ve tekrarlayan sapmaya dayanıklılık, geniş yayılımlı güçte aşırı yük
- Oturum güvenliği: belirteçte iptal için tekil kimlik, deneme sınırının boş kayıtları silmesi
- Kalıcı silme: makine kodu taşıyan her tablonun silme listesinde olması (şemaya karşı denetim)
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

Arayüzün açık ve koyu teması var; üst çubuktaki güneş/ay düğmesiyle seçilir, seçim tarayıcıda saklanır (seçim yoksa işletim sisteminin tercihi kullanılır). Koyu tema ve renk paleti, Nickelfox Design'ın Figma Community'de paylaştığı [Sales Management Dashboard](https://www.figma.com/community/file/1116262005816244863/sales-management-dashboard) tasarımından alındı (CC BY 4.0). Renkler `frontend/src/styles.css` dosyasının başındaki değişkenlerde tanımlı.

### Mesaj sözleşmesi (v1)

Konu kalıbı: `fabrika/{hat}/{makine}/{enerji|uretim|ortam}`. Yardımcı sistemler için hat adı `yardimci` olur (ör. `fabrika/yardimci/kmp01/enerji`).

```json
{"v": 1, "ts": "2026-11-02T09:15:04.123Z", "seq": 4812,
 "voltaj_v": 398.4, "akim_a": 38.0, "guc_kw": 24.1, "reaktif_kvar": 10.3, "guc_faktoru": 0.92, "enerji_kwh": 1532.4}
```

Ayrıntılı alan kuralları `common/fabrika_common/schemas.py` dosyasında. Bu kurallara uymayan mesaj reddedilir ve `rejected_messages` tablosuna yazılır.

## Roller ve Yönetim sayfası

Ölçüm yapılandırması (makine, hat, kullanıcı) arayüzdeki Yönetim sayfasından yapılır. Her değişiklik eski ve yeni değerleriyle `audit_log` tablosuna yazılır ve Değişiklik kaydı sekmesinde görünür.

| Rol | Ekranlar | Raporlar | Vardiya takvimi | Senaryo başlatma | Alarm onayı | Alarm kuralları | Tarife | Makine CRUD'u | Hat CRUD'u | Kullanıcı CRUD'u | Değişiklik kaydı |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Operatör | Tümü (okuma), Raporlar hariç | — | — | — | ✔ | — | — | — | — | — | — |
| İşletme yöneticisi | Tümü (okuma) | ✔ | ✔ | — | — | — | ✔ | — | — | — | — |
| Makine mühendisi | Tümü | ✔ | okuma | ✔ | ✔ | ✔ | — | ✔ | — | — | ✔ |
| Sistem yöneticisi | Tümü | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ |

Kurallar:
- Kullanımdan kalkan kayıt pasifleştirilir. Geçmiş ölçümler ve OEE geçmişi kalır; pasif makinenin yeni mesajları reddedilir. Pasif kaydın kodu yeniden kullanılamaz.
- Yanlışlıkla eklenen kayıt kalıcı olarak silinebilir. Bunun için kayıt önce pasifleştirilmelidir.
  - Makine silinince ölçümleri, alarmları, anomali skorları ve OEE kayıtları da silinir. Dakikalık özet yenilenir, böylece kod yeniden kullanılabilir.
  - En eski verisi 7 günden eski olan makine silinemez. Bu veriler raporlarda ve hat toplamlarında kullanılmış sayılır; 7 gün aynı zamanda sıkıştırma sınırıdır.
  - Hat yalnızca kayıtlı makinesi (pasifler dahil) ve ortam istasyonu yoksa silinebilir.
  - Silme işlemi değişiklik kaydında kalır.
- Makine kodu `PRS-02` biçimindedir; MQTT konusundaki karşılığı `prs02` olur. Üretim makinesi için ideal çevrim süresi zorunludur. Makine üretim hattı ile yardımcı sistemler arasında taşınamaz, çünkü OEE geçmişi anlamsızlaşır.
- Hat sırası önemlidir: hattın çıktısı en büyük sıradaki makinenin iyi adedidir (sapma 7).
- Etkin makinesi olan hat pasifleştirilemez. Son etkin sistem yöneticisi pasifleştirilemez ve rolü düşürülemez.
- Oturum `httpOnly`, `SameSite=Strict` çerezde tutulur ve 8 saat geçerlidir (`OTURUM_SURESI_SAAT`). Rol ve hesap durumu her istekte veritabanından okunur, bu yüzden pasifleştirilen kullanıcının oturumu hemen geçersizleşir. Aynı adresten 5 dakikada 5 hatalı girişten sonra giriş geçici olarak engellenir.

Dinamik katalog: veritabanı makine listesinin tek kaynağıdır.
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

Eşik, süre, önem ve etkinlik Yönetim → Alarm kuralları sekmesinden değiştirilir (makine mühendisi ve sistem yöneticisi). Değişiklik ~5 sn içinde uygulanır ve değişiklik kaydına yazılır. Devre dışı bırakılan kuralın açık alarmları kapanır.

Nasıl çalışır:
- Motor (`services/analysis/analysis/alarms.py`) analiz servisinde, 2 sn periyotla ayrı bir iş parçacığında çalışır. Veritabanına yeni yazılan ölçümleri mesaj zamanına göre sırayla işler. Süre, koşulun kesintisiz sağlandığı ardışık örneklerin arasındaki zaman toplanarak ölçülür; iki örnek arasındaki boşluk en fazla 5 sn (üretim mesajında 15 sn) sayılır, yani veri kaybı süresi "koşul sürdü" kabul edilmez.
- Açılma zamanı, koşulun sağlandığı ölçümün zamanıdır (AR-05'te son mesaj + 30 sn).
- Olay yazımı ve `pg_notify('alarm', …)` aynı işlemdedir. API bu kanalı dinler (`LISTEN`) ve olayı WebSocket'e `{"tip": "alarm", …}` olarak iletir. Arayüzde bildirim çıkar; kenar çubuğu rozeti, genel bakış göstergesi ve makine kartları güncellenir.
- Aynı kural ve makine için aynı anda tek açık alarm olabilir (veritabanında tekil indeks).
- Servis yeniden başlarken açık alarmları yükler ve son 31 dakikanın ölçümlerini yeniden işleyerek süre sayaçlarını ısıtır. Önceki çalışmada işlenmiş zamana (`alarm_engine_state`) ait olaylar ikinci kez yazılmaz.

Yaşam döngüsü: `acik` → (onay) `onaylandi` → (koşul biter) `kapandi`. Onay alarmı kapatmaz, sorumlunun alarmı gördüğünü kaydeder (kim, ne zaman). Koşul onaydan önce biterse alarm `kapandi` olur ve Geçmiş sekmesinden yine onaylanabilir.

E-posta: Kritik alarm açıldığında `ALARM_EPOSTA_ROLLERI` rollerindeki etkin kullanıcılara ve `ALARM_EPOSTA_EK_ALICILAR` adreslerine gönderilir. Gönderim motoru bekletmez; 3 kez yeniden denenir. Sonuç alarm kaydında (`notified_at`, `notify_error`) ve Alarmlar sayfasında görünür. Geliştirmede Mailpit kullanılır; gerçek sunucu için `.env` dosyasındaki `SMTP_*` değerlerini ayarlayın.

## Tarife ve enerji maliyeti (Rapor 3.6.2, Denklem 3.8, FR-08)

Maliyet = Σ_d E_d · c_d. Varsayılan dilimler rapordaki üç zamanlı tarifedir: Gündüz 06–17, Puant 17–22, Gece 22–06 (yerel saat).

- Birim fiyatlar Yönetim → Tarife sekmesinden girilir (işletme yöneticisi ve sistem yöneticisi). Kurulumda fiyat yoktur; fiyat girilene kadar maliyet "tanımlanmamış" görünür ve 0 TL sayılmaz.
- Fiyatlar geçerlilik tarihli sürümlerdir (`tariff_prices`). Zam yeni bir sürüm olarak eklenir; önceki dönemlerin maliyeti eski fiyatla hesaplanmaya devam eder. İleri tarihli (planlı) ve geriye dönük (ör. fatura düzeltmesi) sürüm girilebilir. Hatalı sürüm silinebilir. Her işlem değişiklik kaydına yazılır.
- Dilim saatleri aynı sekmeden değiştirilebilir. Dilimler 24 saati boşluksuz ve çakışmasız kapsamalıdır. Saatler sürümlenmez: değişiklik geçmiş maliyetleri de etkiler.
- Hesap: dakikalık enerji (`telemetry_1m` sayaç farkı) dakikanın yerel saatine göre dilime, o anda geçerli fiyata eşlenir (`common/fabrika_common/queries.py`, `COST_BUCKETED`). Dilim sınırı veya zam saatin ortasında olsa da enerji doğru bölünür.
- Ekranlar: Enerji ve maliyet sayfası (Bugün / Dün / Son 7 gün / Bu ay; hat, makine veya dilim bazında kWh ya da TL). Genel bakışta bugünkü maliyet, vardiya maliyeti ve birim ürün başına maliyet (vardiya maliyeti / hat çıktısı).

## Vardiya takvimi

Vardiyalar OEE'nin planlı süresini, üretim sayaçlarının sıfırlandığı anı, "vardiya içinde" alarmlarını (AR-04) ve vardiya bazlı raporları belirler. Takvim Yönetim → Vardiya takvimi sekmesinden yönetilir: işletme yöneticisi ve sistem yöneticisi değiştirir, makine mühendisi görür.

- Haftalık plan: her vardiyanın adı, başlangıç ve bitiş saati (yerel) ve çalıştığı günler vardır (ör. Sabah 08:00–16:00 hafta içi). Bitiş başlangıçtan küçükse vardiya ertesi gün biter; gün, vardiyanın başladığı gündür (Cuma 22:00–06:00 vardiyası Cumartesi sabahı biter). Aynı anda iki vardiya olamaz; Pazar gecesinden Pazartesiye taşan vardiya da denetlenir.
- Plan sürümleri: plan değişikliği, bugünden ya da ileri bir tarihten geçerli yeni bir sürüm olarak eklenir. Geçmiş günler eski planla kalır, bu yüzden geçmiş vardiya raporları değişmez. Henüz başlamamış sürüm silinebilir. Geçmişe dönük sürüm eklenemez, çünkü geçmiş vardiyaların göstergeleri (`kpi_history`) o planla kaydedildi.
- Çalışılmayan günler (resmî tatil, planlı duruş): o gün başlayan vardiya olmaz; önceki günden taşan gece vardiyası tamamlanır. Vardiya dışındaki makineler `kapali` durumuna geçer ve AR-04 üretmez.
- İlk kurulum: takvim boşsa API, `.env` dosyasındaki `VARDIYALAR` değerinden her gün geçerli bir ilk sürüm oluşturur (adlar başlangıç saatine göre Gece/Sabah/Akşam). Sonrasında `VARDIYALAR` yalnızca veritabanına erişilemeyen durumda yedek olarak kullanılır.
- Servislere iletim: analiz servisi takvimi 30 saniyede bir veritabanından okur; API 10 saniyelik önbellek kullanır ve değişiklikte önbelleği hemen boşaltır. Simülatör veritabanına bağlanmadığı için API takvimi `kontrol/vardiya` konusuna kalıcı MQTT mesajı olarak yayınlar (katalogla aynı yol). Değişiklikler değişiklik kaydına (`vardiya`) yazılır.
- Sekmede geçerli plan haftalık şerit olarak, önümüzdeki 7 günün vardiyaları ve plan sürümleri listelenir. Üst çubuktaki vardiya etiketi vardiyanın adını da gösterir.

## Raporlar (FR-11)

Raporlar sayfasında rapor türü, tarih aralığı (hazır aralıklar: Bugün, Dün, Son 7 gün, Bu ay, Geçen ay) ve çözünürlük seçilir. Sorgula raporu ekranda gösterir; Excel indir ve PDF indir dosyayı indirir. Raporu işletme yöneticisi, makine mühendisi ve sistem yöneticisi alabilir.

| Rapor | Çözünürlük (en uzun aralık) | İçerik |
|---|---|---|
| Enerji ve maliyet | 15 dk (31 gün), saat, gün (93 gün) | Toplam kWh ve TL, ortalama birim fiyat; tarife dilimi, hat ve makine bazında dağılım; zaman serisi. Makine filtresi var |
| Güç ölçümleri | 1 dk (2 gün), 15 dk (31 gün), saat, gün (93 gün) | Makine bazında ortalama ve tepe güç, enerji ve veri oranı (saniyede bir beklenen ölçümlerin veritabanına ulaşan kısmı). Makine filtresi var |
| Üretim ve OEE | Vardiya, gün (31 gün) | Tesis, hat ve makine bazında planlı süre, çalışma, duruş, iyi/fire, A·P·Q, OEE, enerji, kWh/adet |
| Alarm | Kayıt bazında (93 gün) | Kural ve makine bazında adet ve süreler, ortalama onay süresi; alarm listesi (açılış, kapanış, onaylayan, kapanış nedeni, e-posta durumu). Makine filtresi var |

- Excel (xlsx) dosyası iki sayfalıdır. Özet sayfasında dönem, filtreler, oluşturan, özet göstergeler, özet tabloları ve notlar; Ayrıntı sayfasında her satır bir kayıt vardır. Sayılar ve zamanlar hücreye metin olarak değil gerçek sayı ve tarih olarak yazılır: Excel'de doğrudan toplanır, sıralanır ve süzülür; ondalık ayracı Excel'in dil ayarından gelir. Zamanlar fabrika saat dilimindedir, süreler dakika, oranlar yüzde biçimindedir, maliyet TL biçimindedir. Başlık satırı sabittir ve süzgeç açıktır. Metin hücreleri `=` ile başlasa bile formül olarak değil metin olarak saklanır.
- CSV, API'den (`bicim=csv`) programlar için alınabilir; arayüzde düğmesi yoktur. Ayrıntı tablosunu içerir (her satır bir kayıt). Varsayılan Excel (Türkçe) biçimi `;` ayraç, ondalık virgül ve UTF-8 BOM kullanır. Bu ayarlar Türkçe Excel'de dosyanın doğrudan sütunlara ayrılması ve Türkçe karakterlerin doğru görünmesi içindir. Standart biçim programlar içindir: `,` ayraç, ondalık nokta. Zamanlar fabrika saat dilimindedir (`2026-12-05 14:00`). Süreler dakika, oranlar yüzde cinsindendir. `=`, `+`, `-` veya `@` ile başlayan metin hücreleri formül olarak çalışmasın diye başına `'` eklenir.
- PDF yatay A4'tür. Özet göstergeleri, bir grafiği ve özet tablolarını içerir; alarm raporunda alarm listesi de vardır. Bir tabloda en fazla 400 satır yer alır; tamamı Excel dosyasındadır. Türkçe karakterler için DejaVu Sans yazı tipi kullanılır.
- Hesaplar ekranla aynıdır. Enerji ve maliyet raporu `COST_BUCKETED` sorgusunu, OEE raporu analiz servisinin `build_kpis` fonksiyonunu kullanır (`common/fabrika_common/kpi.py`). OEE her vardiya için ham üretim mesajlarından yeniden hesaplanır. Vardiyalar bütün olarak alınır, çünkü sayaçlar vardiya başında sıfırlanır. Aralığın OEE'si, vardiya OEE'lerinin ortalaması değil, toplam süre ve adetlerden hesaplanır. Pasif makineler OEE ve çıktı hesabına katılmaz; rapor bunları notta adıyla belirtir, enerjileri ise enerji raporunda yer alır.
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
| GET | `/api/v1/anomaly` | Her makinenin son anomali skoru (FR-13) |
| GET | `/api/v1/machines/{id}/anomaly?from&to` | Dakikalık anomali skoru geçmişi, taban medyanı ve işaret |
| WS | `/ws/live` | Doğrulanmış ölçümlerin canlı akışı (FR-05). Oturumsuz bağlantı 4401 koduyla kapatılır |
| POST | `/api/v1/auth/login`, `/logout`, `/password` · GET `/me` | Giriş, çıkış (belirteç iptal edilir), parola değiştirme (diğer oturumlar kapanır), oturumdaki kullanıcı |
| GET/POST | `/api/v1/admin/machines` | Makine listesi (pasifler dahil) / yeni makine |
| PUT/DELETE | `/api/v1/admin/machines/{id}` · POST `…/activate` | Güncelle / pasifleştir / yeniden etkinleştir |
| DELETE | `/api/v1/admin/machines/{id}/purge`, `/api/v1/admin/lines/{id}/purge` | Pasif makineyi ya da hattı kalıcı olarak sil (yanlışlıkla eklenen kayıtlar için; koşullar yukarıda) |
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
| GET | `/api/v1/shifts/calendar` | Vardiya planı sürümleri, çalışılmayan günler, önümüzdeki 7 günün vardiyaları |
| POST/DELETE | `/api/v1/shifts/calendar`, `/calendar/{id}` | Yeni plan sürümü (bugün ya da ileri tarihli) / planlı sürümü sil. İşletme yöneticisi ve sistem yöneticisi |
| POST/DELETE | `/api/v1/shifts/holidays`, `/holidays/{gün}` | Çalışılmayan gün ekle / sil |
| GET | `/api/v1/scenarios` | Senaryo kataloğu, simülatör bağlantısı, süren senaryolar, son başlatılanlar |
| POST | `/api/v1/scenarios` | Senaryo başlat (`senaryo`, `makine`, `sure_s`). Makine mühendisi ve sistem yöneticisi |
| GET | `/api/v1/reports` | Rapor türleri, çözünürlükler ve en uzun aralıklar |
| GET | `/api/v1/reports/{enerji\|olcum\|oee\|alarm}?from&to&cozunurluk&makine&bicim=json\|xlsx\|csv\|pdf&csv_bicimi=excel\|standart` | Rapor (FR-11): JSON önizleme, Excel, CSV veya PDF dosyası. İşletme yöneticisi, mühendis ve sistem yöneticisi |

## Anomali skoru (FR-13)

Rapor anomali tespitini opsiyonel kapsamda (Could) tutar ve yol haritası Sprint 4 için bir "ML kararı" öngörür. Karar: makine öğrenmesi modeli yerine istatistiksel bir sapma skoru (gerekçe: sapma 28).

Yöntem (`common/fabrika_common/anomaly.py`; analiz servisi dakikada bir hesaplar ve `anomaly_scores` tablosuna yazar):
1. Her makinenin son tamamlanmış dakikadaki ortalama gücü (x) alınır.
2. Bu değer, makinenin aynı durumdaki (çalışıyor ya da beklemede) son 2 saatteki dakikalarıyla karşılaştırılır. Son 5 dakika tabana katılmaz, sürmekte olan bir sapma tabanı kirletmesin diye.
3. Skor: x medyanın üstündeyse `(x − medyan) / (P90 − medyan)`, altındaysa `(x − medyan) / (medyan − P10)`. ±1, son 2 saatteki dakikaların %80'inin kaldığı aralığın sınırıdır. |skor| > 2 olan dakika olağan dışı işaretlenir.
4. Şu dakikalar skorlanmaz ve tabana da girmez:
   - Arıza, bakım ya da kapalı dakikalar.
   - Durumun dakika içinde değiştiği dakikalar (ortalama iki durumu karıştırır).
   - 30'dan az ölçüm içeren dakikalar.
   - Aynı durumda 20 dakikadan az geçmişi olan makinenin dakikaları.

Skor alarm üretmez. Makine detayında grafikle, genel bakışta makine kartındaki ◆ Olağan dışı güç işaretiyle gösterilir.

Değerlendirme (`python scripts/anomali_degerlendirme.py [--aralik 60]`):

Betik, simülatörün kendi modeliyle makine başına 24 saatlik dakikalık veri üretir. Düzenli aralıklarla 4 dakikalık bölümler ekler:
- Üretim makinelerinde aşırı yük (simülatörün aşırı yük senaryosu, P ≈ 1,21·P_nom).
- Bütün makinelerde "düşük güçte çalışma" (çalışırken gücün %55'e düşmesi, ör. kayış kayması ya da körelmiş takım).

Ardından analiz servisinin kullandığı fonksiyonu her dakika için çalıştırır.

| Yöntem | Bölüm aralığı | Yanlış işaret (olağan dakika) | Aşırı yük dakikası yakalama | Düşük güç dakikası yakalama | Bölüm yakalama |
|---|---|---:|---:|---:|---:|
| Yüzdelik sapma (P10/P90, eşik 2) | 150 dk | %0,0 (0 / 11 298) | %100 | %81,1 | 69 / 77 |
| Yüzdelik sapma (P10/P90, eşik 2) | 60 dk (2 saatlik tabanda iki bölüm) | %0,0 (0 / 10 698) | %100 | %79,8 | 187 / 210 |
| Değiştirilmiş z-skoru (medyan/MAD, eşik 3,5) | 150 dk | %0,9 | %34,2 | %35,6 | 33 / 77 |
| Değiştirilmiş z-skoru | 60 dk | %0,5 | %23,8 | %35,4 | 78 / 210 |

Değerlendirmeden çıkan sonuçlar:
- Yöntem seçimi: İlk sürüm, ders kitaplarındaki değiştirilmiş z-skoruydu (Iglewicz ve Hoaglin). Ancak makinelerin çalışırken çektiği güç dar bir çan eğrisi değildir; yük oranı nominalin %50–100'ü arasında sürekli gezinir. Bu yüzden canlı sistemde PRS-01'in %121'lik aşırı yükü bile z = 2,7'de kaldı ve işaretlenmedi.
- P90'ın seçilmesi: P97,5 de denendi. Bölümler seyrekken aynı sonucu verdi, ama son 2 saatte iki bölüm olduğunda aşırı yük yakalama %73'e düştü. P90 ise sapmalar tabanın %10'una kadar tekrarlansa da sınırı yükseltmez.
- Durum geçişleri: İlk canlı denemede PKT-01, çalışıyor → beklemede geçişinin yaşandığı dakikada yanlışlıkla işaretlendi. Bu dakikanın ortalaması iki durumu karıştırıyordu. Geçiş dakikaları dışarıda bırakılınca yanlış işaretlerin tamamı ortadan kalktı.

Sınırlamalar:
- Dolu/boş çalışan makineler: Kompresör (KMP-01) gibi makinelerde dakikalık ortalama zaten boşta ile tam yük arasında gezinir. Bu yüzden düşük güç sapmaları onun normal aralığında kalır ve yakalanmaz (0/8). Bu tür makineler için yükleme oranı (görev çevrimi) gibi ayrı bir gösterge gerekir.
- Uzun süren sapmalar: Taban 2 saatlik kayan bir penceredir. Bir sapma uzun sürerse ya da 2 saat içinde toplam ~12 dakikadan fazla tekrarlarsa yeni olağan düzey sayılır. Kalıcı bir sorun kural tabanlı alarmlarla (AR-01, AR-03) ya da raporlardaki eğilimle izlenmelidir.
- Veri kaynağı: Değerlendirme simülatör verisiyle yapıldı. Gerçek makinelerde eşik, sahadaki yanlış işaret oranına göre yeniden ayarlanmalıdır (`THRESHOLD`, `QUANTILE`).

## Yük ve gecikme testi (H1, H2)

```bash
python loadtest/run.py                      # 100, 250, 500, 1000 ölçüm noktası; adım başına 120 sn (~12 dk)
python loadtest/run.py --adimlar 100,1000 --sure 60
```

Betik sistemin bir kopyasını ayrı bir Docker projesinde (`fabrika-yuk`, kendi veritabanı ve MQTT verisiyle; dışarıya port açılmaz) kurar, yük üretecini çalıştırır, `docker stats` ile CPU ve belleği örnekler, sonuçları `loadtest/sonuclar/` altına Markdown ve JSON olarak yazar ve test ortamını siler. Ana sistem çalışmaya devam eder.

- Ölçüm noktası: enerji ölçeri olan bir makine. Her nokta simülatörle aynı sıklıkta yayın yapar: saniyede bir enerji, 5 saniyede bir üretim mesajı (nokta başına 1,2 mesaj/sn). Noktalar test veritabanına `yuk` hattında eklenir (`YKA-001` … `YKJ-100`). Simülatörün 10 makinesi de çalışır.
- Gecikme (H1): mesajın `ts` alanı (yayın anı) ile aynı mesajın API'nin WebSocket'inden (`/ws/live`, ekrana giden yol) alındığı an arasındaki fark. Üreteç ve sistem aynı makinede çalıştığından saat farkı yoktur. Tarayıcının çizim süresi dahil değildir.
- Kalıcılık: adımda yayınlanan mesajların veritabanına yazılan oranı; tekrar veya kayıp olmadığını gösterir.

Sonuç (geliştirme bilgisayarı: 12 çekirdek, 16 GB; Docker Desktop/WSL2; `loadtest/sonuclar/yuk_20261209_1941.md`):

| Nokta | Mesaj/sn | Gecikme p50 | p95 | p99 | Maks | Veritabanına yazılan | Ekrana ulaşan | CPU (toplam, ort.) | Bellek (toplam) | H1 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|:-:|
| 100 | 120 | 60 ms | 81 ms | 102 ms | 132 ms | %100 | 14 400 / 14 400 | %12 | 208 MiB | ✔ |
| 250 | 300 | 113 ms | 152 ms | 163 ms | 182 ms | %100 | 36 000 / 36 000 | %27 | 220 MiB | ✔ |
| 500 | 600 | 226 ms | 279 ms | 309 ms | 360 ms | %100 | 72 000 / 72 000 | %45 | 238 MiB | ✔ |
| 1000 | 1 200 | 397 ms | 534 ms | 592 ms | 702 ms | %100 | 144 000 / 144 000 | %101 | 275 MiB | ✔ |

CPU yüzdesi tek çekirdeğe göredir. 1000 noktada en çok yük veri alma servisinde (%37), veritabanında (%26) ve API'de (%31, WebSocket yayını) oluşur; bellek 300 MiB'ın altında kalır.

- H1 karşılandı: 1000 noktada bile p95 gecikme 534 ms (hedef < 2000 ms).
- H2 karşılandı: 100 noktadan sürekli veri ve 1000 noktaya kadar yük testi; hiçbir adımda mesaj kaybı ya da tekrarı yok.
- İlk ölçüm ve düzeltme: İlk çalıştırmada veri alma servisi her mesajı ayrı veritabanı işlemiyle yazıyordu ve saniyede ~350 mesajda tıkandı: 500 noktada p95 73 sn, 1000 noktada 164 sn; ölçüm penceresinde verinin yalnızca %40'ı (500) ve ~%0'ı (1000) yazılabildi (`loadtest/sonuclar/onceki/`). Mesajlar gruplar hâlinde yazılınca (sapma 25) 1000 nokta toplam ~1 çekirdekle karşılandı; 100 noktada p95 237 ms'den 81 ms'ye indi.
- Sınırlar: Yük üreteci de aynı makinede çalışır. Gecikme WebSocket'e kadar ölçülür; 1000 noktalık canlı akışı (1200 mesaj/sn) bir tarayıcının çizmesi ayrıca denenmedi. Ekranlar makine kartlarını gösterdiği için bu ölçekte arayüzün sayfalama/filtreleme gerektireceği açıktır.

## Kullanılabilirlik denemesi (H5)

H5, operatör rolündeki bir kullanıcının temel görevleri yardımsız tamamlamasıdır; rapor bunu en az beş katılımcıyla görev tabanlı bir denemeyle ölçer. Deneme gerçek kişilerle yapılmalıdır. Protokol, görev kartları, yönerge ve kayıt biçimi `docs/kullanilabilirlik_testi.md` dosyasındadır:

- Beş görev: arızalı makineyi bulma, dünkü enerji maliyetini bulma, alarm onaylama, bir makinenin son bir saatteki tepe gücünü bulma, bu vardiyada OEE'si en düşük hattı bulma. G1 ve G3 için arıza Yönetim → Senaryolar sekmesinden başlatılır.
- Her görev için sonuç (yardımsız / yardımlı / başarısız), süre, hata sayısı ve kolaylık puanı (SEQ, 1–7) kaydedilir: `docs/h5_sonuclar_sablon.csv`.
- `python scripts/h5_sonuc.py docs/h5_sonuclar.csv --cikti docs/h5_rapor.md` görev bazında tabloyu ve H5 kararını üretir.
- Başarı ölçütü (rapor eşik vermediği için bu projenin tanımı): en az 5 katılımcı; her görevde ve genelde yardımsız tamamlanma ≥ %80.

Durum: malzemeler hazır; katılımcı oturumları henüz yapılmadı.

## Bulut dağıtımı

Sistem herhangi bir bulut sağlayıcısındaki tek bir Linux sanal makinesine (Ubuntu 22.04/24.04; ör. AWS EC2, Azure VM, Google Compute Engine, Hetzner, DigitalOcean) aynı Docker Compose dosyalarıyla kurulur. Sağlayıcıya özgü bir hizmet kullanılmaz; böylece yerel kurulum ile bulut kurulumu aynı kalır (Rapor §3.9: yerel kurulumla çalışabilen açık kaynaklı yapı).

`docker-compose.prod.yml`, geliştirme dosyasının üzerine şunları ekler:

- Caddy ters vekil sunucusu: alan adı için Let's Encrypt sertifikasını kendisi alır ve yeniler (HTTPS, HTTP/3), HSTS ve güvenlik başlıklarını ekler (`deploy/Caddyfile`). `/api` ve `/ws` istekleri doğrudan API'ye gider; giriş deneme sınırı istemcinin gerçek adresine göre çalışır. Swagger (`/docs`) dışarıya kapalıdır.
- Dışarıya yalnızca 80 ve 443 açılır. Veritabanı, MQTT, API ve ön yüz yalnızca Docker iç ağındadır.
- Güvenli çerez (`COOKIE_SECURE=true`), gerçek SMTP sunucusu (Mailpit kapalı), boyutu sınırlanmış konteyner günlükleri ve bellek sınırları.

Kurulum (sunucuda, depo klasörünün içinde):

```bash
git clone <depo-adresi> akilli-fabrika && cd akilli-fabrika
sudo ALAN_ADI=fabrika.ornek.com ACME_EPOSTA=it@ornek.com ILK_YONETICI_EMAIL=ad.soyad@ornek.com      SMTP_HOST=smtp.ornek.com SMTP_PORT=587 SMTP_STARTTLS=true SMTP_KULLANICI=... SMTP_PAROLA=...      bash deploy/kurulum.sh
```

`deploy/kurulum.sh` Docker'ı Ubuntu deposundan kurar, güvenlik duvarında yalnızca 22/80/443'ü açar, `.env` dosyasını rastgele parolalar ve JWT anahtarıyla üretir (ilk yönetici parolasını bir kez ekrana yazar), sistemi başlatır ve her gece 03:00'te veritabanı yedeği alan cron görevini ekler. Önceden alan adının DNS A kaydı sunucunun IP adresini göstermeli ve sağlayıcının güvenlik grubunda 80/443 açık olmalıdır. Docker Compose 2.24 veya üstü gerekir (`!reset` etiketi). SMTP parolasında `$` karakteri varsa `.env` içinde değeri tek tırnağa alın.

Güncelleme: `git pull && docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build`. Şema göçleri API açılışında kendiliğinden uygulanır.

Yedek: `deploy/yedek.sh` sıkıştırılmış `pg_dump` alır (`/var/backups/fabrika`, 14 gün). Yedekler aynı sunucuda durduğu için sağlayıcının disk anlık görüntüsü (snapshot) ya da nesne depolamaya kopyalama da açılmalıdır.

Yedekten geri yükleme (TimescaleDB):

```bash
C="docker compose -f docker-compose.yml -f docker-compose.prod.yml"
$C stop api ingestion analysis simulator
docker exec -i fabrika-db psql -U fabrika -d postgres -c "DROP DATABASE fabrika" -c "CREATE DATABASE fabrika"
docker exec -i fabrika-db psql -U fabrika -d fabrika -c "CREATE EXTENSION timescaledb" -c "SELECT timescaledb_pre_restore()"
docker exec -i fabrika-db pg_restore -U fabrika -d fabrika < /var/backups/fabrika/<dosya>.dump
docker exec -i fabrika-db psql -U fabrika -d fabrika -c "SELECT timescaledb_post_restore()"
$C start api ingestion analysis simulator
```

Gerçek cihazlar: Bulutta simülatör demo için çalışır. Sahadaki ölçerler bağlanacaksa MQTT'nin dışarıya TLS ile (8883) açılması ve cihaz başına kullanıcı/ACL tanımlanması gerekir; bu kurulumda MQTT yalnızca iç ağdadır.

Boyutlandırma (yük testine göre): bu projenin ölçeği (10 makine, 4 istasyon) ve 100 ölçüm noktasına kadar 2 vCPU / 2 GB bellek ve 40 GB disk yeterlidir. 1000 noktaya kadar 4 vCPU / 4 GB önerilir (ölçülen yük ~1,2 çekirdek ve <300 MiB; sorgular, raporlar ve yedekleme için pay bırakılır). Disk: ölçülen ham veri satır başına ~212 bayt (indeksler dahil), yani ölçüm noktası başına günde ~22 MB (86 400 enerji + 17 280 üretim satırı). Ham veri 7 gün sıkıştırılmadan tutulur, sonra sıkıştırılır ve 180 günde silinir (`db/init/01_schema.sql`). Sıkıştırmasız 7 günlük pencere 10 nokta için ~1,5 GB, 1000 nokta için ~150 GB eder; sıkıştırma oranı bu ortamda henüz ölçülmedi (veri 7 günden genç). 1000 noktalık kurulumda disk, işlemciden önce belirleyici olur.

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
| 13 | 2 vardiya | İlk kurulumda `.env` dosyasındaki `VARDIYALAR`; varsayılan 3 vardiya (demo). Sonra Yönetim → Vardiya takvimi | Gece de veri görmek için. Rapordaki takvim için `08:00-16:00,16:00-24:00` yazılır ya da sekmeden yeni plan eklenir. |
| 14 | Kullanıcı tablosu tanımlı, yönetim akışı yok | Silme yerine pasifleştirme, değişiklik kaydı (`audit_log`), ilk yöneticinin `.env` dosyasından oluşturulması. Yanlışlıkla eklenen makine ve hat için kalıcı silme (yalnızca pasif ve 7 günden eski verisi olmayan kayıtlar) | Silinen makine, geçmiş ölçümlerini ve OEE geçmişini anlamsız bırakır. Kimin neyi değiştirdiği izlenebilir olmalıdır. |
| 15 | Makine listesi sabit | Veritabanı tek kaynak; servisler kataloğu çalışırken yeniler (simülatör `kontrol/katalog` MQTT konusundan) | Yönetim sayfasından eklenen makine, yeniden başlatma gerektirmeden veri göndermeye başlar. |
| 16 | AR-03 "yalnızca çalışırken" | Makine çalışmıyorken gelen örnekler yok sayılır: süre sıfırlanmaz, ilerlemez, alarm kapanmaz. Durum göndermeyen yardımcı sistemler sürekli çalışıyor kabul edilir | Beklemedeki motorun cos φ'si doğal olarak düşüktür (sapma 5). Kısa bir bekleme, süren bir kompanzasyon arızasını sıfırlamamalı. |
| 17 | Üretim mesajı 5 sn'de bir | 5 sn'de bir ve durum değiştiği anda | Arıza en geç 5 sn sonra bilinirdi. H4 (5 sn) bu gecikmeyle tutturulamazdı. |
| 18 | Alarm iletim yolu belirtilmemiş | PostgreSQL `LISTEN/NOTIFY` (analiz → API → WebSocket) | Ekrana yalnızca veritabanına yazılmış alarm gider; ek bir broker kullanıcısı veya bileşen gerekmez. |
| 19 | Onaylanmadan kapanan alarm belirtilmemiş | `kapandi` durumuna geçer, onay bilgisi ayrı tutulur ve sonradan onaylanabilir | Kısa süren bir arıza da sorumlunun gözünden kaçmamalı. |
| 20 | Birim fiyat tek değer (`tariff_periods.price_per_kwh`) | Geçerlilik tarihli fiyat sürümleri (`tariff_prices`); fiyat girilmemiş enerji maliyete 0 diye eklenmez | Tek değer güncellenince geçmiş aylardaki maliyet de değişirdi. Fiyatsız enerjiyi 0 TL saymak maliyeti olduğundan düşük gösterir. |
| 21 | Maliyeti analiz servisi hesaplar (Şekil 3.1 ok 5) | Maliyet API'de, istek anında SQL ile hesaplanır | Herhangi bir tarih aralığı ve geriye dönük fiyat düzeltmesi için önceden hesaplanmış değer yetmez. 31 günlük sorgu sürekli toplulaştırma tablosundan okunur. |
| 22 | Rapor alma aktörü: yönetici (FR-11) | İşletme yöneticisi, makine mühendisi ve sistem yöneticisi; operatör rapor alamaz | Mühendis duruş ve enerji analizini dışa aktardığı veriyle yapar. Operatörün işi anlık izleme ve alarm onayıdır. |
| 23 | Geçmiş OEE `kpi_history` tablosundan okunur (Şekil 3.1) | OEE raporu her vardiya için ham üretim mesajlarından, analiz servisinin fonksiyonuyla yeniden hesaplanır. İdeal çevrim süresi ve hat sırası güncel makine tanımlarından alınır; pasif makineler hesaba katılmaz | `kpi_history` dakikada bir kayıt tutar; vardiyanın son dakikası ve analiz servisinin kapalı olduğu süreler eksik kalırdı. Pasif bir makine hattın "son makinesi" sayılırsa hat çıktısı yanlış çıkar (geliştirme ortamında görüldü: 873 yerine 703 adet). |
| 24 | Vardiya takvimi her gün aynı iki vardiya | Haftanın günlerine göre plan, geçerlilik tarihli plan sürümleri ve çalışılmayan günler (`shift_calendars`, `shift_definitions`, `shift_holidays`); yönetimi işletme yöneticisi ve sistem yöneticisi yapar | Hafta sonu ve tatilde çalışmayan bir fabrikada planlı süre ve AR-04 yanlış olurdu. Plan değiştiğinde geçmiş vardiya raporları değişmemeli. |
| 25 | Veri alma servisi her mesajı yazar (§3.4.2) | Mesajlar 20 ms içinde gelenlerden oluşan gruplar hâlinde (en fazla 500) tek veritabanı işleminde yazılır; PUBACK grup yazımından sonra gönderilir. Mosquitto `max_inflight_messages` 100 → 1000 | İlk yük testinde mesaj başına ayrı işlem saniyede ~350 mesajda tıkandı: 500 noktada gecikme 73 sn'ye çıktı, verinin %60'ı ölçüm penceresinde yazılamadı. Teslim garantisi (NFR-03, NFR-04) aynı kalır. |
| 26 | H5 için başarı eşiği belirtilmemiş | En az 5 katılımcı; her görevde ve genelde yardımsız tamamlanma ≥ %80 | Ölçülebilir bir karar için eşik gerekir; %80 görev tabanlı kullanılabilirlik denemelerinde yaygın bir hedeftir. |
| 27 | Bulut ortamı belirtilmemiş | Sağlayıcıdan bağımsız tek sanal makine, aynı Compose dosyaları + `docker-compose.prod.yml` (Caddy ile HTTPS) | Yerel ve bulut kurulumu aynı kalır (Rapor §3.9); yönetilen hizmetlere bağımlılık yok. |
| 28 | FR-13 için makine öğrenmesi tabanlı anomali skoru (Could); Sprint 4'te "ML kararı" | Makine öğrenmesi modeli yerine istatistiksel, açıklanabilir bir sapma skoru: güç, makinenin aynı durumdaki son 2 saatiyle yüzdeliklere göre karşılaştırılır; skor alarm üretmez | Gerekçeler: (1) Simülatör verisinde etiketli arıza örneği yok; bir model ne eğitilebilir ne de başarısı ölçülebilir. (2) Kayan taban, her makinenin kendi düzeyine eğitim gerektirmeden uyum sağlar; yeni eklenen makine yaklaşık 25 dakika sonra skorlanır. (3) Operatör skorun nedenini görebilir ("çalışırken olağan düzey 25 kW, şu an 36 kW"). (4) Hesap dakikada bir, tek sorguyla yapılır; ek servis ya da bağımlılık gerekmez. Makine öğrenmesi (enerji tahmini, kestirimci bakım) rapordaki gelecek çalışmalar arasında kalır; gerçek arıza kayıtları biriktiğinde bu skor bir modelin girdisi olabilir. Yöntem seçimi ve değerlendirme: [Anomali skoru](#anomali-skoru-fr-13). |

## Parça 1 doğrulama sonuçları (geliştirme ortamı)

- Uçtan uca gecikme (yayın → ekran): p95 ≈ 60–100 ms (H1 hedefi < 2000 ms)
- Aşırı yük senaryosu: P/P_nom = 1,19–1,23 (> 1,15)
- Veri alma servisi 25 sn kesinti: 0 mesaj kaybı, tekrarlar tekilleştirildi
- Bozuk mesaj reddedildi ve kaydedildi; veri kaybı senaryosu 41 sn boşluk üretti
- Kaynak kullanımı: toplam ~210 MB bellek, CPU < %2

Bunlar ilk ölçümlerdir. Resmî yük ve gecikme testi (H1, H2) için bkz. [Yük ve gecikme testi](#yük-ve-gecikme-testi-h1-h2).

## Parça 2 doğrulama sonuçları (geliştirme ortamı)

- H4 (alarm 5 sn içinde ekranda): Koşulun sağlandığı an ile WebSocket olayının istemciye ulaşması arasında geçen süre 17 açılma/kapanma olayında 0,26–1,36 sn (ölçüm betiğinin kendisinden kaynaklanan geçersiz bir ölçüm hariç). Senaryolar: arıza (AR-02), veri kaybı (AR-05), aşırı yük (AR-01, 60 sn sonra açıldı, %92'ye inince kapandı), düşük güç faktörü (AR-03, kısaltılmış süreyle; cos φ 0,94'e çıkınca kapandı). Gecikmenin üst sınırı ≈ motor periyodu (2 sn) + kayıt (~0,1 sn).
- Kritik alarmların her biri için bir e-posta gönderildi (Mailpit). Analiz servisi yeniden başlatıldı: çift kayıt yok, açık alarm geri yüklendi, e-posta tekrar gönderilmedi.
- Kural devre dışı bırakılınca açık alarm "Kural devre dışı bırakıldı" nedeniyle kapandı. Yeniden etkinleştirilince, hâlâ arızada olan makine için yeni alarm açıldı.
- Maliyet doğruluğu: API'nin maliyet sonucu, ham dakika verisinden Python ile bağımsız hesaplanan değerle kuruşu kuruşuna aynı çıktı (547,6516 TL). Bu testte dilim saatleri geçici olarak verinin ortasından bölündü ve gece dilimine 10 dk önce geçerli olan bir zam eklendi; böylece üç dilim ve aynı dilimde iki fiyat sürümü birlikte sınandı.
- Rapor tutarlılığı: Aynı aralıkta üretim-OEE raporu ile Genel bakış ekranı aynı sonucu verdi: OEE %80,4, çıktı 873 adet, 0,1682 kWh/adet; kalan farklar iki isteğin birkaç saniye arayla yapılmasından kaynaklanıyor. Enerji raporu ile Enerji ve maliyet sayfası da aynı sonucu verdi (217,7 kWh, 544,22 TL). PDF üretim süresi 0,04–0,19 sn, JSON yanıt süresi 20–70 ms (1 günlük aralık, 11 makine).
- Vardiya takvimi: Kurulumda `VARDIYALAR`'dan ilk plan oluştu, simülatör takvimi ve sonraki her değişikliği MQTT'den aldı. 14.12'den geçerli hafta içi planı (Pazar–Perşembe gece 22:00–06:00) ve 15.12 çalışılmayan günü eklenince önümüzdeki günler listesi değişti; Pazar gecesi vardiyası Pazartesi 00:00–06:00'ı kapladı. Çakışan plan ("Sabah ile Gece çakışıyor (Pazartesi 07:00)") ve geçmiş tarihli plan (422) reddedildi. Planlı sürüm ve çalışılmayan gün silindi; dört işlem de değişiklik kaydında. OEE raporu vardiyaları adlarıyla gösterdi.
- Senaryolar sekmesi: TSL-01'de arayüzden başlatılan veri kaybı senaryosu 29 sn sonra AR-05 alarmını açtı; senaryo "Süren senaryolar" tablosunda kalan süresiyle göründü ve değişiklik kaydına yazıldı. Tüm makinelerde arıza başlatmak onay istedi.
- Toplu yazımda teslim garantisi (NFR-03, NFR-04): Veri alma servisi 25 sn durduruldu. Servis geri gelince aradaki mesajların hepsi yazıldı: 63 sn'lik pencerede 630 enerji ve 96 üretim satırı, `seq` numaralarında boşluk ve tekrar yok.
- Üretim yapılandırması (`docker-compose.prod.yml`, `ALAN_ADI=localhost` ile ayrı projede): dışarıya yalnızca Caddy açıldı (80/443; veritabanı, MQTT ve API kapalı, Mailpit çalışmadı). HTTP isteği HTTPS'e yönlendi (308), ana sayfa ve `/api` HTTPS üzerinden çalıştı, `/docs` 404, oturumsuz API isteği 401 döndü. HSTS, X-Frame-Options, X-Content-Type-Options ve Referrer-Policy başlıkları geldi. API, istemcinin gönderdiği sahte `X-Forwarded-For` başlığını yok saydı ve Caddy'nin değil istemcinin adresini gördü.
- Yedek ve geri yükleme: `deploy/yedek.sh` ile alınan yedek, README'deki adımlarla boş veritabanına geri yüklendi: telemetri, kullanıcılar, vardiya takvimi, şema göçleri, hiper tablolar, sürekli toplulaştırma ve zamanlanmış işler (sıkıştırma, saklama, yenileme) geri geldi; servisler yeniden başlatılınca veri yazımı sürdü. `deploy/kurulum.sh` Ubuntu sunucusunda denenmedi (söz dizimi denetlendi; `.env` yazan yardımcı işlev özel karakterli değerlerle sınandı).
- Anomali skoru (canlı): ENJ-01'de başlatılan aşırı yük (54 kW; çalışırken olağan düzey 39 kW) üç dakika boyunca skor 3,5–3,6 ile işaretlendi. Makine kartında "◆ Olağan dışı güç" göründü, makine detayında grafik ve açıklama göründü. Aynı denemede PKT-01'in durum geçişi dakikası yanlış işaretlendi; yöntem düzeltildi (yukarıda).
- Güvenlik gözden geçirmesi: Bulgular ve düzeltmeler [docs/guvenlik_incelemesi.md](docs/guvenlik_incelemesi.md) dosyasında. Geçici bir test kullanıcısıyla şunlar doğrulandı:
  - Çıkış yapılan oturumun çerez kopyası 401 aldı.
  - Parola değişince eski oturum 401 aldı, yeni oturum çalıştı.
  - On farklı adresten 10 hatalı denemeden sonra hesap geçici olarak kilitlendi.
  - Bağımlılıklar güncellendi: FastAPI 0.166 / Starlette 1.10, PyJWT 2.15, react-router 7, Vite 8. `npm audit` ve `pip-audit` temiz çıktı.
- Yönetim sayfasından eklenen makine 0,6 sn içinde simülatörde, 3 sn içinde veritabanındaydı. Oturumsuz istek 401, operatörün yönetim isteği 403 aldı.
