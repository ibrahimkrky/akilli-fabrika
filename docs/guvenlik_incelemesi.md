# Güvenlik gözden geçirmesi

Rapor §3.8.1, Sprint 5: "güvenlik gözden geçirmesi". Tarih: 9 Aralık 2026. Kapsam: bu depodaki bütün servisler, yani simülatör, MQTT aracısı, veri alma, analiz, API, arayüz, veritabanı ve üretim dağıtımı (`docker-compose.prod.yml`, Caddy).

## Yöntem

- OWASP Top 10 (2021): Her başlık için ilgili kod ve yapılandırma okundu (ayrıntılar aşağıdaki tabloda).
- Yetki taraması: API'nin bütün uçları programla listelendi ve oturum gerektirmeyenler ayıklandı.
- Bağımlılık taraması: Python için `pip-audit` (PyPI/OSV), arayüz için `npm audit` çalıştırıldı.
- Davranış denemesi: Bulguların düzeltmeleri çalışan sistemde geçici bir test kullanıcısıyla denendi. Kullanıcı deneme bitince silindi.
- Yerel üretim denemesi: Üretim yapılandırması bu bilgisayarda `ALAN_ADI=localhost` ile denendi (README, "Parça 2 doğrulama sonuçları"). Sonuçlar:
  - Dışarıya yalnızca 80/443 açıldı.
  - HTTP istekleri HTTPS'e yönlendi.
  - `/docs` 404 döndü.
  - Güvenlik başlıkları geldi.

## Bulgular

| No | Önem | Bulgu | Durum |
|---|---|---|---|
| G-01 | Orta | Çıkışta ve parola değişikliğinde oturum belirteci (JWT) geçersiz olmuyordu; çalınmış bir çerez 8 saat kullanılabilirdi | Düzeltildi |
| G-02 | Orta | Giriş deneme sınırı yalnızca adrese göreydi; farklı adreslerden tek bir hesaba sınırsız deneme yapılabilirdi | Düzeltildi |
| G-03 | Orta | Bağımlılıklarda bilinen açıklar vardı: Starlette 0.41.3 (FastAPI), PyJWT 2.10.1, react-router 6.30, esbuild (Vite geliştirme sunucusu) | Düzeltildi |
| G-04 | Düşük | İçerik güvenlik politikası (CSP) başlığı yoktu; geliştirme sunucusu (nginx) hiç güvenlik başlığı göndermiyordu | Düzeltildi |
| G-05 | Düşük | Başarısız girişler günlüğe yazılmıyordu; kaba kuvvet denemesi fark edilemezdi | Düzeltildi |
| G-06 | Düşük | Giriş sınırlayıcısı, her farklı adres için boş bir kayıt bırakıyordu; çok sayıda adresle bellek büyütülebilirdi | Düzeltildi |
| G-07 | Bilgi | Geliştirme ortamında API (127.0.0.1:8000) `X-Forwarded-For` başlığına güvenir; aynı bilgisayardaki biri adres başına sınırı aşabilir | Kabul edildi |
| G-08 | Bilgi | MQTT trafiği şifresiz (1883) | Kabul edildi (gerekçeli) |

### G-01 Oturum iptali

Sorun: Belirteç durumsuzdu. "Çıkış yap" yalnızca tarayıcıdaki çerezi siliyordu. Parola değişince ya da yönetici parolayı sıfırlayınca eski belirteçler süreleri dolana kadar (8 saat) geçerli kalıyordu.

Düzeltme (göç `0006_oturum_iptali.sql`, `services/api/api/auth.py`):
- Her belirtecin tekil bir kimliği (`jti`) vardır. Çıkışta bu kimlik, belirtecin süresi dolana kadar `revoked_tokens` tablosunda tutulur. Yalnızca o oturum kapanır, kullanıcının diğer cihazları etkilenmez. Süresi dolan kayıtlar her çıkışta silinir.
- Parola değişince ve yönetici parolayı sıfırlayınca `users.sessions_valid_after` güncellenir. Bu andan önce verilmiş bütün belirteçler reddedilir. Parolasını kendisi değiştiren kullanıcının o anki oturumu yeni bir belirteçle sürer.
- Kontrol, her istekte zaten yapılan kullanıcı sorgusunun içindedir; ek bir veritabanı gidiş-dönüşü yoktur.

Deneme sonuçları:

| Adım | Beklenen | Sonuç |
|---|---|---|
| A ve B iki ayrı oturum açar | 200 / 200 | 200 / 200 |
| A çıkış yapar; A'nın çerezinin önceden alınmış kopyası kullanılır | 401 | 401 |
| B'nin oturumu (çıkış yapmadı) | 200 | 200 |
| B parolasını değiştirir; B'nin eski çerezi / yeni çerezi | 401 / 200 | 401 / 200 |
| Eski parolayla / yeni parolayla giriş | 401 / 200 | 401 / 200 |

### G-02 Hesap başına deneme sınırı

Sorun: Sınır yalnızca istemci adresine göreydi (5 dakikada 5 hata). Dağıtık bir saldırgan her adresten 4 deneme yaparak tek bir hesabın parolasını sınırsız deneyebilirdi.

Düzeltme: Adres sınırına ek olarak hesap başına bir sınır eklendi: 15 dakikada 10 hata. Hesap kilidi geçicidir; pencere dolunca kendiliğinden kalkar. Kilit yalnızca o hesabı etkiler.

Deneme: On farklı adresten yapılan 10 hatalı denemeden sonra 11. deneme yeni bir adresten bile 429 aldı. Başka bir hesap etkilenmedi (401).

### G-03 Bağımlılık açıkları

| Paket | Eski | Yeni | Açık sayısı / not |
|---|---|---|---|
| starlette (FastAPI üzerinden) | 0.41.3 | 1.10.0 (FastAPI 0.115.6 → 0.166.0) | 14; istek ayrıştırma ve hizmet reddi açıkları |
| PyJWT | 2.10.1 | 2.15.1 | 22 |
| react-router-dom | 6.30.6 | 7.18.7 | 4; yönlendirme ve ReDoS |
| vite / esbuild | 5.4 / 0.24 | 8.4 | Yalnızca geliştirme sunucusunu etkiler; üretim derlemesinde yoktur |

PyJWT için not: Açıkların çoğu bu projede kullanılmayan özelliklerde (JWKS istemcisi, asimetrik anahtarlar, `crit` başlığı). Bu projede `jwt.decode` tek algoritmayla (`HS256`) ve zorunlu alanlarla çağrılır. Yine de sürüm yükseltildi.

Yükseltmeden sonra:
- 141 birim testi temiz bir konteynerde geçti.
- Arayüzün bütün sayfaları tarayıcıda denendi.
- `npm audit`: 0 açık.
- `pip-audit`: analiz, veri alma ve simülatör servislerinde açık yok.

### G-04 Güvenlik başlıkları

Hem nginx'e (geliştirme) hem Caddy'ye (üretim) aynı politika eklendi. Satır içi stile izin verilmesinin nedeni, grafik kütüphanesinin (Recharts) satır içi stil kullanmasıdır. Betik (`script-src`) yalnızca kendi kaynağımızdan yüklenir.

```
Content-Security-Policy: default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'; object-src 'none'
```

nginx'e ayrıca `X-Content-Type-Options`, `X-Frame-Options` ve `Referrer-Policy` başlıkları eklendi ve sürüm bilgisi gizlendi (`server_tokens off`). Caddy'ye `Permissions-Policy` eklendi.

Deneme: Politika açıkken bütün sayfalar ve canlı veri bağlantısı (WebSocket) çalıştı; tarayıcı konsolunda CSP ihlali görülmedi.

### G-05 ve G-06

- G-05: Başarısız girişler artık API günlüğüne `Başarısız giriş: adres=… hesap=…` biçiminde yazılır. Parola günlüğe yazılmaz.
- G-06: Sınırlayıcı, penceresi dolan kayıtları bellekten siler (birim testi: `test_giris_siniri_bos_kayitlari_siler`).

### G-07 Geliştirme ortamında `X-Forwarded-For`

API `--forwarded-allow-ips "*"` ile çalışır, çünkü önündeki nginx ya da Caddy'nin iç ağ adresi sabit değildir.

- Geliştirme ortamı: API portu yalnızca 127.0.0.1'e açıktır. Bu başlığı taklit edebilmek için aynı bilgisayarda olmak gerekir.
- Üretim: API portu dışarıya hiç açılmaz. Caddy, istemcinin gönderdiği başlığı yok sayıp kendi gördüğü adresi yazar; bu yerel üretim denemesinde doğrulandı.

Hesap başına sınır (G-02): Adres taklit edilse bile hesap başına sınır yine çalışır.

Öneri: Proxy'lere sabit iç adres verilirse `--forwarded-allow-ips` yalnızca o adresle sınırlanabilir.

### G-08 MQTT şifrelemesi (NFR-04)

- Erişim denetimi: Aracı anonim bağlantıyı kabul etmez (`allow_anonymous false`). Her servisin kendi kullanıcısı ve konu bazında yetkisi vardır (`mosquitto/acl`).
- Geliştirme ortamı: 1883 yalnızca 127.0.0.1'e açıktır.
- Üretim: MQTT dışarıya hiç açılmaz; trafik yalnızca Docker iç ağındadır.
- Tarayıcı trafiği: Üretimde HTTPS (TLS 1.2+/1.3, HTTP/3) ile şifrelenir.

Gerçek sahadaki ölçerler bağlanacaksa MQTT 8883 portundan TLS ile açılmalı ve cihaz başına kullanıcı ve ACL tanımlanmalıdır (README, "Bulut dağıtımı"). Bu, projenin kapsamındaki simülatör için gerekli değildir.

## Sorunsuz bulunan denetimler

| OWASP 2021 | Denetim | Sonuç |
|---|---|---|
| A01 Erişim denetimi | API uçları programla listelendi | Oturum gerektirmeyenler yalnızca `health`, `login`, `logout` ve Swagger. Swagger üretimde kapalıdır. `/ws/live` oturumsuz bağlantıyı 4401 koduyla kapatır |
| A01 Erişim denetimi | Rol denetimi | Her yazma ucu `require(yetki)` ile korunur. Rol ve etkinlik her istekte veritabanından okunur; pasifleştirilen kullanıcı hemen erişimini kaybeder. Son sistem yöneticisi kendini pasifleştiremez |
| A02 Kriptografi | Parola saklama | Argon2id (OWASP önerisi). Kullanıcı bulunamasa da aynı sürede yanıt verilir (kullanıcı adı tahmini zorlaşır) |
| A02 Kriptografi | Belirteç | HS256 sabit algoritma ve zorunlu alanlar (`sub`, `exp`, `iat`). `JWT_SECRET` 32 karakterden kısaysa API açılmaz. Kurulum betiği 64 karakterlik rastgele değer üretir |
| A02 Kriptografi | Çerez | `HttpOnly`, `SameSite=Strict`; üretimde `Secure`. Belirteç yanıt gövdesinde dönmez |
| A03 Enjeksiyon | SQL | Bütün sorgular parametreli. f-string ile kurulan sorgularda yalnızca koddaki sabit sütun listeleri kullanılır |
| A03 Enjeksiyon | CSV | `=`, `+`, `-`, `@` ile başlayan metin hücreleri `'` ile etkisizleştirilir (formül enjeksiyonu) |
| A03 Enjeksiyon | Excel | Metin hücreleri her zaman metin türüyle yazılır; `=` ile başlasa da formül olarak çalışmaz. XML'de geçersiz denetim karakterleri silinir |
| A03 Enjeksiyon | PDF | Metinler ReportLab'a verilmeden önce kaçışlanır |
| A03 Enjeksiyon | XSS | React varsayılan olarak kaçışlar; `dangerouslySetInnerHTML` kullanılmaz. CSP ek bir katman sağlar |
| A03 Enjeksiyon | Mesajlar | MQTT mesajları Pydantic şemasıyla doğrulanır; geçersizler `rejected_messages` tablosuna yazılır (FR-03) |
| A04 Tasarım | Kontrol konuları | Simülatöre komut gönderebilen tek kullanıcı API'dir (ACL); API'de yetki `senaryo_baslat` |
| A05 Yapılandırma | Konteynerler | Python servisleri root olmayan `fabrika` kullanıcısıyla çalışır |
| A05 Yapılandırma | Portlar | Geliştirmede yalnızca 127.0.0.1'e, üretimde yalnızca Caddy'nin 80/443 portlarına açılır |
| A05 Yapılandırma | Gizli değerler | `.env` dosyası git dışındadır; kurulum betiği rastgele değerler üretir; CI kendi rastgele değerlerini oluşturur |
| A07 Kimlik doğrulama | Parola kuralı | En az 10 karakter, harf ve rakam/simge. Parola değişikliğinde eski parola istenir |
| A08 Bütünlük | Değişiklik kaydı | Makine, hat, kullanıcı, kural, tarife, vardiya ve senaryo işlemleri öncesi/sonrası değerleriyle kaydedilir |
| A09 Günlük | Kayıtlar | Girişler değişiklik kaydına, başarısız girişler API günlüğüne yazılır |
| A10 SSRF | Dış istekler | Sunucu kullanıcı girdisiyle dış adrese istek yapmaz (tek dış bağlantı yapılandırılmış SMTP sunucusudur) |

## Bundan sonrası için öneriler

1. Sürekli bağımlılık taraması: `.github/workflows/test.yml` her değişiklikte testleri çalıştırır. GitHub'ın Dependabot uyarıları açılırsa yeni açıklar kendiliğinden bildirilir.
2. Yedeklerin şifrelenmesi: Yedekler başka bir yere kopyalanacaksa `deploy/yedek.sh` çıktısı şifrelenmelidir (ör. `age` ya da `gpg`).
3. İki adımlı doğrulama: Sistem yöneticisi hesabı için iki adımlı doğrulama, kapsam dışı bir iyileştirmedir.
