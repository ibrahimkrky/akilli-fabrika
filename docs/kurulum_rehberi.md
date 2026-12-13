# Kurulum rehberi

Bu rehber, sistemi kendi bilgisayarınızda (Windows, macOS veya Linux) sıfırdan çalıştırmak içindir. Programlama bilgisi gerekmez; komutları olduğu gibi kopyalayıp yapıştırmanız yeterlidir. Bir sunucuya (bulut) kurulum README'deki "Bulut dağıtımı" bölümündedir.

Kurulum bittiğinde tarayıcıda http://localhost:8080 adresini açıp giriş yapacak, simülatörün ürettiği 10 makinenin canlı verisini göreceksiniz. Gerçek bir cihaz ya da sensör gerekmez.

## İçindekiler

1. [Kısaca ne kuruyoruz?](#1-kısaca-ne-kuruyoruz)
2. [Bilgisayar gereksinimleri](#2-bilgisayar-gereksinimleri)
3. [Docker'ı kurun](#3-dockerı-kurun)
4. [Proje dosyalarını indirin](#4-proje-dosyalarını-indirin)
5. [Ayar dosyasını (.env) hazırlayın](#5-ayar-dosyasını-env-hazırlayın)
6. [Sistemi başlatın](#6-sistemi-başlatın)
7. [Çalıştığını kontrol edin](#7-çalıştığını-kontrol-edin)
8. [İlk giriş ve ilk ayarlar](#8-ilk-giriş-ve-ilk-ayarlar)
9. [Günlük kullanım: durdurma, başlatma, güncelleme](#9-günlük-kullanım-durdurma-başlatma-güncelleme)
10. [Sorun giderme](#10-sorun-giderme)
11. [Sık sorulan sorular](#11-sık-sorulan-sorular)
12. [Tamamen kaldırma](#12-tamamen-kaldırma)

## 1. Kısaca ne kuruyoruz?

Sistem, birbiriyle konuşan 8 küçük programdan oluşur. Her biri Docker ile kendi "konteynerinde" çalışır; bu yüzden bilgisayarınıza Python, Node.js veya PostgreSQL kurmanız gerekmez. Docker hepsini indirir ve tek komutla başlatır.

| Konteyner | Ne yapar | Adres |
|---|---|---|
| fabrika-frontend | Tarayıcıda açtığınız arayüz | http://localhost:8080 |
| fabrika-api | Arayüzün veri aldığı sunucu, API belgeleri | http://localhost:8000/docs |
| fabrika-db | Veritabanı (PostgreSQL + TimescaleDB) | localhost:5432 |
| fabrika-mosquitto | Makinelerden gelen mesajların dağıtıcısı (MQTT) | localhost:1883 |
| fabrika-simulator | 10 makineyi taklit eder, saniyede bir ölçüm gönderir | — |
| fabrika-ingestion | Gelen ölçümleri doğrulayıp veritabanına yazar | — |
| fabrika-analysis | OEE, enerji ve alarmları hesaplar, e-posta gönderir | — |
| fabrika-mailpit | Gönderilen alarm e-postalarını yakalayıp gösterir (gerçekten göndermez) | http://localhost:8025 |

Bütün adresler yalnızca sizin bilgisayarınızdan açılır; aynı ağdaki başka cihazlar erişemez (bkz. [SSS](#11-sık-sorulan-sorular)).

## 2. Bilgisayar gereksinimleri

| | En az | Önerilen |
|---|---|---|
| İşletim sistemi | Windows 10 (22H2) veya 11, 64 bit; macOS 13 veya üstü (Intel ya da Apple Silicon); güncel bir Linux | |
| Bellek (RAM) | 8 GB | 16 GB |
| Boş disk | 15 GB | 25 GB |
| İnternet | Yalnızca ilk kurulumda (yaklaşık 1–1,5 GB indirme) | |

Neden bu kadar disk: Docker'ın kendisi birkaç GB yer kaplar, projenin imajları toplam 4 GB civarındadır (bunun 2,7 GB'ı veritabanı imajıdır). Çalışırken sistemin kendisi yaklaşık 500 MB bellek kullanır; geri kalan Docker ve işletim sistemi içindir. Veritabanı her gün yaklaşık 200 MB büyür; eski ham veriler 7 gün sonra sıkıştırılır, 180 gün sonra silinir.

Windows'ta ek olarak BIOS/UEFI ayarlarında sanallaştırmanın (Intel VT-x ya da AMD-V/SVM) açık olması gerekir. Çoğu bilgisayarda zaten açıktır. Kontrol etmek için: Görev Yöneticisi → Performans → CPU sekmesinde "Sanallaştırma: Etkin" yazmalıdır.

## 3. Docker'ı kurun

Docker zaten kuruluysa bu adımı atlayıp yalnızca sondaki kontrol komutlarını çalıştırın.

### Windows

1. https://www.docker.com/products/docker-desktop/ adresinden "Docker Desktop for Windows" kurulum dosyasını indirin ve çalıştırın.
2. Kurulumda "Use WSL 2 instead of Hyper-V" seçeneği işaretli kalsın.
3. Kurulum bitince bilgisayarı yeniden başlatın.
4. Docker Desktop'ı açın. Kullanım koşullarını kabul edin; hesap açmanız ya da giriş yapmanız gerekmez ("Skip" / "Continue without signing in").
5. Docker Desktop "WSL güncellemesi gerekiyor" derse, PowerShell'i yönetici olarak açıp şunu çalıştırın, ardından bilgisayarı yeniden başlatın:

   ```powershell
   wsl --update
   ```

6. Pencerenin sol altında "Engine running" (yeşil) yazana kadar bekleyin.

### macOS

1. https://www.docker.com/products/docker-desktop/ adresinden işlemcinize uygun sürümü indirin: Apple menüsü → Bu Mac Hakkında'da "Apple M1/M2/M3…" yazıyorsa "Apple Silicon", "Intel" yazıyorsa "Intel chip".
2. İndirilen `.dmg` dosyasını açın, Docker simgesini Uygulamalar klasörüne sürükleyin.
3. Docker'ı Uygulamalar'dan açın, istenen izinleri verin. Hesap açmanız gerekmez.
4. Menü çubuğundaki balina simgesi sabitlenene kadar bekleyin.

### Linux (Ubuntu / Debian)

Docker Engine ve Compose eklentisini Docker'ın resmi deposundan kurun (https://docs.docker.com/engine/install/ubuntu/). Ardından komutları `sudo` olmadan çalıştırabilmek için kullanıcınızı `docker` grubuna ekleyin ve oturumu kapatıp yeniden açın:

```bash
sudo usermod -aG docker $USER
```

### Kontrol

Bir terminal açın (Windows'ta Başlat menüsünden "PowerShell", macOS'ta "Terminal") ve şunları çalıştırın:

```bash
docker --version
docker compose version
```

İki komut da bir sürüm numarası yazmalıdır. `docker compose version` 2.20 veya üstü olmalıdır. "komut bulunamadı" ya da "cannot connect to the Docker daemon" görürseniz Docker Desktop açık değildir ya da henüz başlamamıştır; birkaç saniye bekleyip yeniden deneyin.

Not: Eski kurulumlarda `docker-compose` (tireli) komutu vardır. Bu rehberde her yerde boşluklu `docker compose` kullanılır.

## 4. Proje dosyalarını indirin

İki yol vardır. Git biliyorsanız birinci yolu seçin; güncellemeleri tek komutla almanızı sağlar.

### Yol A: Git ile (önerilen)

Git yüklü değilse https://git-scm.com/downloads adresinden kurun (Windows'ta tüm seçenekleri varsayılan bırakabilirsiniz). Sonra:

```bash
git clone https://github.com/ibrahimkrky/akilli-fabrika.git
cd akilli-fabrika
```

### Yol B: ZIP olarak

1. https://github.com/ibrahimkrky/akilli-fabrika adresinde yeşil "Code" düğmesine, ardından "Download ZIP"e tıklayın.
2. ZIP'i kolay bulacağınız bir yere çıkarın, örneğin `Belgeler\akilli-fabrika`.
3. Terminalde o klasöre geçin. Windows'ta en kolayı: klasörü Dosya Gezgini'nde açın, adres çubuğuna `powershell` yazıp Enter'a basın.

Klasör yolunda Türkçe karakter ya da boşluk olması sorun çıkarmaz, ancak OneDrive/iCloud ile eşitlenen klasörler (Masaüstü ve Belgeler çoğu zaman öyledir) dosya kilitlenmelerine yol açabilir. Mümkünse `C:\projeler\akilli-fabrika` gibi eşitlenmeyen bir klasör kullanın.

Bundan sonraki bütün komutlar bu klasörün içindeyken çalıştırılır. Doğru yerde olduğunuzu anlamak için `ls` yazın: `docker-compose.yml`, `README.md` ve `.env.example` dosyalarını görmelisiniz (`.env.example` gizli dosyadır; macOS/Linux'ta `ls -a` ile görünür).

## 5. Ayar dosyasını (.env) hazırlayın

Sistem parolalarını ve ayarlarını `.env` adlı bir dosyadan okur. Hazır bir örnek (`.env.example`) gelir; onu kopyalayıp bir değeri değiştirmeniz yeterlidir.

### 5.1 Kopyalayın

Windows (PowerShell):

```powershell
Copy-Item .env.example .env
```

macOS / Linux:

```bash
cp .env.example .env
```

### 5.2 JWT_SECRET değerini değiştirin (zorunlu)

`JWT_SECRET`, oturumları imzalayan gizli anahtardır. Örnek dosyadaki değer kasıtlı olarak geçersizdir: değiştirmezseniz API başlamaz ve giriş yapamazsınız.

Rastgele bir değer üretmek için (Python gerekmez, Docker yeterlidir):

```bash
docker run --rm python:3.12-slim python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Ekrana yazılan 64 karakterlik değeri kopyalayın. Sonra `.env` dosyasını bir metin düzenleyiciyle açın:

- Windows: `notepad .env`
- macOS: `open -e .env`
- Linux: `nano .env`

ve şu satırı:

```
JWT_SECRET=BUNU_DEGISTIRIN_en_az_32_karakterlik_rastgele_bir_deger
```

ürettiğiniz değerle değiştirin (eşittir işaretinden sonra boşluk ve tırnak olmadan):

```
JWT_SECRET=Kq3v...ürettiğiniz_değer...9xZ
```

Windows'ta dikkat: Not Defteri bazen dosyayı `.env.txt` adıyla kaydeder ve Windows uzantıyı gizlediği için fark edilmez. Kaydederken "Farklı kaydet" penceresinde "Kayıt türü"nü "Tüm dosyalar" yapın, dosya adını `.env` olarak bırakın. Emin olmak için PowerShell'de `Get-ChildItem -Force .env*` yazın; listede `.env` ve `.env.example` görünmeli, `.env.txt` görünmemelidir.

### 5.3 İlk yönetici hesabı (isteğe bağlı)

Sistem ilk açılışta, henüz hiç kullanıcı yoksa, şu bilgilerle bir sistem yöneticisi oluşturur:

```
ILK_YONETICI_EMAIL=admin@fabrika.local
ILK_YONETICI_PAROLA=Yonetici2026!
```

Bunları ilk başlatmadan önce kendi bilgilerinizle değiştirebilirsiniz. Parola en az 10 karakter olmalı ve yalnızca harften ya da yalnızca rakamdan oluşmamalıdır. E-posta gerçek bir adres olmak zorunda değildir; giriş için kullanıcı adı yerine geçer.

Önemli: Bu iki satır yalnızca ilk başlatmada okunur. Sistem bir kez çalıştıktan sonra bunları değiştirmek mevcut yöneticinin parolasını değiştirmez. Parolayı arayüzden değiştirin ya da [unuttuysanız](#parolamı-unuttum) komutla sıfırlayın.

### 5.4 Diğer ayarlar

Geri kalan değerler bilgisayarınızda denemek için olduğu gibi kalabilir. Bilmeniz gerekenler:

| Ayar | Ne işe yarar | Ne zaman değiştirilir |
|---|---|---|
| `POSTGRES_PASSWORD`, `MQTT_*_PASS` | Servislerin birbirine bağlanırken kullandığı parolalar | Yalnızca kendi bilgisayarınızda çalışıyorsanız gerekmez. Değiştirecekseniz ilk başlatmadan önce değiştirin (aşağıdaki nota bakın). |
| `VARDIYALAR` | Yalnızca ilk kurulumdaki vardiya planı | İlk kurulumdan sonra vardiyalar arayüzden (Yönetim → Vardiya takvimi) yönetilir. |
| `FABRIKA_TZ` | Fabrikanın saat dilimi | Türkiye dışında kullanılacaksa. |
| `SIM_*` | Simülatörün arıza, bekleme ve fire sıklığı | Demo sırasında daha sık ya da seyrek olay görmek için. |
| `SMTP_*` | Alarm e-postasının gönderileceği sunucu | Gerçek e-posta göndermek istiyorsanız (bkz. [SSS](#11-sık-sorulan-sorular)). Varsayılan olarak e-postalar Mailpit'te görünür, kimseye gitmez. |
| `OTURUM_SURESI_SAAT` | Giriş yaptıktan kaç saat sonra yeniden giriş istenir | İsteğe bağlı. |
| `COOKIE_SECURE` | Çerezin yalnızca HTTPS'te gönderilmesi | Yerel kurulumda `false` kalmalı; `true` yaparsanız http://localhost üzerinden giriş yapamazsınız. |
| `ALAN_ADI`, `ACME_EPOSTA` | Yalnızca bulut dağıtımı için | Yerel kurulumda boş kalır. |

Not: Veritabanı parolası (`POSTGRES_PASSWORD`) veritabanı ilk oluşturulurken kaydedilir. Sistemi bir kez başlattıktan sonra `.env` içinde değiştirirseniz servisler veritabanına bağlanamaz. Böyle bir durumda ya eski değere dönün ya da verileri silerek baştan kurun (`docker compose down -v`, ardından yeniden başlatma).

## 6. Sistemi başlatın

Proje klasöründeyken:

```bash
docker compose up -d --build
```

Bu komut ilk seferde:

1. Gerekli imajları internetten indirir (yaklaşık 1–1,5 GB),
2. Projenin kendi programlarını derler,
3. Veritabanını oluşturur ve 8 konteyneri başlatır.

İnternet hızına ve bilgisayara göre ilk kurulum genellikle 5 ile 15 dakika sürer. Ekranda çok sayıda satır akması normaldir. Komut, sonunda her konteyner için `Started` ya da `Healthy` yazarak biter ve terminali size geri verir. `-d` sayesinde sistem arka planda çalışmaya devam eder; terminali kapatabilirsiniz.

Sonraki başlatmalar indirme ve derleme olmadığı için birkaç saniye sürer.

## 7. Çalıştığını kontrol edin

```bash
docker compose ps
```

8 satır görmelisiniz. `STATUS` sütununda hepsinde `Up` yazmalı, veritabanında `Up (healthy)`. Bir konteyner `Restarting` ya da `Exited` gösteriyorsa [Sorun giderme](#10-sorun-giderme) bölümüne bakın.

Ardından tarayıcıda http://localhost:8080 adresini açın. Giriş ekranı gelmelidir.

Veriler hemen akmaya başlar, ancak bazı ekranlar dolmak için biraz zaman ister:

| Ne görürsünüz | Ne zaman |
|---|---|
| Anlık güç, makine durumları, canlı grafik | İlk 10–20 saniye içinde |
| Enerji ve maliyet toplamları | İlk dakikadan itibaren, zamanla artar |
| OEE değerleri | İlk birkaç dakika içinde; vardiya ilerledikçe anlamlı hâle gelir |
| Anomali skoru | Makine aynı durumda (ör. çalışıyor) yaklaşık 25–30 dakika veri biriktirdikten sonra |
| Alarmlar | Simülatör arada bir arıza ve bekleme üretir; hemen görmek için Yönetim → Senaryolar'dan bir senaryo başlatın |

## 8. İlk giriş ve ilk ayarlar

1. http://localhost:8080 adresinde `.env` dosyasındaki `ILK_YONETICI_EMAIL` ve `ILK_YONETICI_PAROLA` ile giriş yapın.
2. Sağ üstteki adınıza tıklayıp "Parolamı değiştir" ile parolayı değiştirin.
3. Yönetim → Kullanıcılar'dan ekip üyeleri için hesap açın. Dört rol vardır: Operatör, Makine mühendisi, İşletme yöneticisi, Sistem yöneticisi. Rollerin neler yapabildiği [kullanım kılavuzunda](kullanim_kilavuzu.md) anlatılır.
4. Yönetim → Tarife'de elektrik birim fiyatlarını kendi tarifenize göre girin (örnek fiyatlarla gelir).
5. Yönetim → Vardiya takvimi'nde vardiya saatlerini ayarlayın.

Sağ üstteki güneş/ay düğmesiyle açık ve koyu tema arasında geçiş yapabilirsiniz; seçim tarayıcıda hatırlanır.

## 9. Günlük kullanım: durdurma, başlatma, güncelleme

Bütün komutlar proje klasöründe çalıştırılır.

| Ne yapmak istiyorsunuz | Komut | Veriler |
|---|---|---|
| Sistemi durdurmak | `docker compose stop` | Korunur |
| Yeniden başlatmak | `docker compose start` | Korunur |
| Konteynerleri kaldırıp sonra yeniden kurmak | `docker compose down`, ardından `docker compose up -d` | Korunur |
| Her şeyi silip sıfırdan başlamak | `docker compose down -v`, ardından `docker compose up -d --build` | Silinir (kullanıcılar, ölçümler, ayarlar dahil) |

Bilgisayarı kapatıp açtığınızda: Docker Desktop açıldığında sistem kendiliğinden yeniden başlar (konteynerler `restart: unless-stopped` ile tanımlıdır). Docker Desktop'ın bilgisayar açılışında başlaması için Docker Desktop → Settings → General → "Start Docker Desktop when you sign in" seçeneğini işaretleyin. `docker compose stop` ile durdurduysanız `docker compose start` ile siz başlatmalısınız.

Güncelleme (projenin yeni sürümünü almak):

```bash
git pull
docker compose up -d --build
```

ZIP ile indirdiyseniz yeni ZIP'i indirip eski klasörün üzerine çıkarın; `.env` dosyanız ZIP'te olmadığı için korunur. Ardından `docker compose up -d --build` çalıştırın. Veritabanı şemasındaki değişiklikler API açılırken kendiliğinden uygulanır; verileriniz silinmez.

Durum ve günlükler:

```bash
docker compose ps                     # hangi konteyner çalışıyor
docker compose logs api --tail 50     # API'nin son 50 satırlık günlüğü
docker compose logs -f analysis       # analiz servisini canlı izle (çıkmak için Ctrl+C)
```

## 10. Sorun giderme

Önce şu ikisine bakın; sorunların çoğu burada görünür:

```bash
docker compose ps
docker compose logs api --tail 30
```

### Tarayıcıda "Bu siteye ulaşılamıyor" / "Connection refused"

- `docker compose ps` çıktısında `fabrika-frontend` yoksa ya da `Up` değilse sistem başlamamıştır: `docker compose up -d` çalıştırın.
- Adresi `https://` değil `http://localhost:8080` olarak yazın.
- İlk başlatmadan hemen sonraysa 10–20 saniye bekleyip sayfayı yenileyin.

### Sayfa "Yükleniyor…" yazısında kalıyor ya da girişte "502 Bad Gateway" hatası çıkıyor

API çalışmıyordur. Arayüz API'yi bekler ve 2 saniyede bir yeniden dener; API açılınca sayfa kendiliğinden gelir. Bir dakikadan uzun sürüyorsa `docker compose logs api --tail 30` çıktısında:

- `JWT_SECRET en az 32 karakterlik rastgele bir değer olmalı` görüyorsanız [5.2](#52-jwt_secret-değerini-değiştirin-zorunlu) adımını yapmamışsınızdır ya da `.env` yerine `.env.txt` kaydedilmiştir. Düzeltip `docker compose up -d` çalıştırın.
- `password authentication failed for user "fabrika"` görüyorsanız `.env` içindeki `POSTGRES_PASSWORD` ilk kurulumdakinden farklıdır (bkz. [5.4](#54-diğer-ayarlar) sonundaki not).

### "E-posta veya parola hatalı"

- Büyük/küçük harf ve klavye dilini (Türkçe Q / İngilizce) kontrol edin; `İ` ve `ı` sık karışır.
- `.env`'deki ilk yönetici bilgilerini ilk başlatmadan sonra değiştirdiyseniz sistem hâlâ eski bilgileri kullanır (bkz. [5.3](#53-ilk-yönetici-hesabı-isteğe-bağlı)).
- Aynı bilgisayardan 5 dakika içinde 5 yanlış denemeden sonra giriş geçici olarak engellenir (aynı hesap için 15 dakikada 10 deneme). Engel, süre dolunca kendiliğinden kalkar.
- Hâlâ olmuyorsa parolayı [sıfırlayın](#parolamı-unuttum).

### "port is already allocated" / "address already in use"

Bilgisayarınızda aynı bağlantı noktasını kullanan başka bir program var. En sık görülenler: yerel PostgreSQL (5432), başka bir web sunucusu (8080), başka bir MQTT aracı (1883).

Ya o programı kapatın ya da projedeki bağlantı noktasını değiştirin. `docker-compose.yml` dosyasında ilgili satırın iki nokta üst üsteden önceki kısmını değiştirin. Örneğin arayüzü 8081'de açmak için:

```yaml
    ports:
      - "127.0.0.1:8081:80"     # eskisi: "127.0.0.1:8080:80"
```

Sonra `docker compose up -d` çalıştırın ve http://localhost:8081 adresini kullanın. Arayüzün adresini değiştirdiyseniz `.env` içindeki `UYGULAMA_ADRESI` değerini de güncelleyin (alarm e-postalarındaki bağlantı buradan gelir). Hangi programın bağlantı noktasını tuttuğunu görmek için Windows'ta `netstat -ano | findstr :8080`, macOS/Linux'ta `lsof -i :8080` kullanabilirsiniz.

### Bir konteyner sürekli "Restarting" durumunda

```bash
docker compose logs <konteyner-adı> --tail 50
```

Örneğin `docker compose logs mosquitto --tail 50`. Günlüğün son satırları nedenini söyler. En sık neden `.env` dosyasında eksik ya da yanlış bir değerdir; `.env.example` ile karşılaştırın.

### "exec /entrypoint.sh: no such file or directory" (Windows)

Proje dosyalarının satır sonları Windows biçimine çevrilmiştir. Bu, dosyalar Git dışında bir araçla kopyalandığında ya da düzenlendiğinde olabilir. Git ile indirdiyseniz klasörde şunu çalıştırıp yeniden başlatın. Dikkat: proje dosyalarında (ör. `docker-compose.yml`) yaptığınız değişiklikler geri alınır:

```bash
git rm --cached -r -q . && git reset --hard
docker compose up -d --build
```

Bu komut `.env` dosyanıza dokunmaz; o dosya Git tarafından izlenmez. ZIP ile indirdiyseniz ZIP'i yeniden indirip çıkarın.

### İlk kurulum çok uzun sürüyor ya da indirme yarıda kesiliyor

İnternet bağlantısını kontrol edip aynı komutu yeniden çalıştırın; inen parçalar korunur, kaldığı yerden devam eder. Şirket ağındaysanız güvenlik duvarı Docker Hub'ı (`registry-1.docker.io`) engelliyor olabilir; Docker Desktop → Settings → Resources → Proxies'ten vekil sunucu tanımlayın ya da başka bir ağ deneyin.

### "no space left on device"

Disk dolmuştur. Docker'ın kullanılmayan dosyalarını temizlemek için:

```bash
docker system prune
```

Bu komut çalışmayan konteynerleri ve kullanılmayan imajları siler; bu projenin verilerine (`docker compose down -v` yapmadıkça) dokunmaz. Windows ve macOS'ta Docker Desktop → Settings → Resources'tan Docker'a ayrılan disk alanını da artırabilirsiniz.

### Bilgisayar yavaşladı

Docker Desktop → Settings → Resources'tan Docker'a ayrılan belleği sınırlayabilirsiniz; bu proje için 3–4 GB yeterlidir. Kullanmadığınızda `docker compose stop` ile durdurun.

### Ekranda veri yok, makineler "Veri yok" gösteriyor

- `docker compose ps` ile `fabrika-simulator` ve `fabrika-ingestion` konteynerlerinin çalıştığını kontrol edin.
- Bir senaryo (ör. "Veri kaybı") başlatılmış olabilir: Yönetim → Senaryolar'da "Normale dön" düğmesine basın.
- Makine Yönetim → Makineler'de pasifleştirilmiş olabilir.

### Alarm e-postası gelmiyor

Varsayılan kurulumda e-postalar dışarıya gönderilmez; http://localhost:8025 adresindeki Mailpit'te görünür. Yalnızca kritik alarmlar e-posta gönderir ve alıcılar Makine mühendisi ile Sistem yöneticisi rolündeki etkin kullanıcılardır.

### Parolamı unuttum

Başka bir sistem yöneticisi varsa Yönetim → Kullanıcılar'dan "Parola sıfırla" ile yeni parola verebilir. Tek yönetici sizseniz proje klasöründe şunu çalıştırın (e-postayı kendinizinkiyle değiştirin):

```bash
docker exec -it fabrika-api python -m api.parola_sifirla admin@fabrika.local
```

Yeni parola iki kez sorulur ve yazarken ekranda görünmez; bu normaldir. Kullanıcı pasifse etkinleştirilir, açık oturumları kapatılır ve işlem değişiklik kaydına yazılır. E-postayı hatırlamıyorsanız komutu herhangi bir adresle çalıştırın; kayıtlı kullanıcıları listeler.

### Hiçbiri işe yaramadı

Sorunu bildirirken şu iki komutun çıktısını ekleyin (çıktılarda parola bulunmaz):

```bash
docker compose ps
docker compose logs --tail 100 > gunluk.txt
```

`gunluk.txt` dosyası proje klasöründe oluşur.

## 11. Sık sorulan sorular

**Gerçek makine ya da sensör gerekiyor mu?**
Hayır. Simülatör 2 üretim hattındaki 8 makineyi ve 2 yardımcı sistemi taklit eder: saniyede bir enerji ölçümü, her çevrimde üretim bilgisi gönderir, arada bir arıza ve bekleme üretir. Gerçek ölçerlerin bağlanması README'deki "Mesaj sözleşmesi" ve "Bulut dağıtımı" bölümlerinde anlatılır.

**İnternet bağlantısı olmadan çalışır mı?**
İlk kurulumdan sonra evet. İnternet yalnızca imajları indirmek ve güncellemek için gerekir.

**Aynı ağdaki başka bir bilgisayardan ya da telefondan açabilir miyim?**
Varsayılan olarak hayır; güvenlik için bütün bağlantı noktaları yalnızca `127.0.0.1` (bu bilgisayar) üzerinde açılır. Kısa bir sunum için arayüzü yerel ağa açmak isterseniz `docker-compose.yml` içinde frontend'in satırını `"8080:80"` yapın, `docker compose up -d` çalıştırın ve diğer cihazdan `http://<bu-bilgisayarın-IP-adresi>:8080` adresini açın. Windows güvenlik duvarı izin isteyebilir. Bu durumda bağlantı şifresizdir; kalıcı kullanım ya da internete açma için README'deki HTTPS'li bulut dağıtımını kullanın.

**Veriler nerede saklanıyor? Bilgisayarı kapatınca kaybolur mu?**
Kaybolmaz. Veriler Docker'ın `akilli-fabrika_db-data` adlı biriminde (volume) tutulur ve yalnızca `docker compose down -v` ile silinir. Proje klasörünü silmek verileri silmez.

**Verileri yedekleyebilir miyim?**
Evet:

```bash
docker exec fabrika-db pg_dump -U fabrika -d fabrika -Fc -f /tmp/yedek.dump
docker cp fabrika-db:/tmp/yedek.dump ./yedek.dump
```

`pg_dump` "circular foreign-key constraints" uyarısı verebilir; TimescaleDB'de normaldir, yedek yine alınır.

Geri yükleme adımları README'deki "Bulut dağıtımı" bölümündedir.

**Veritabanına başka bir programla (DBeaver, pgAdmin, Excel) bağlanabilir miyim?**
Evet: sunucu `localhost`, bağlantı noktası `5432`, veritabanı, kullanıcı ve parola `.env` dosyasındaki `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`. Raporlar için çoğu zaman Raporlar sayfasındaki "Excel indir" daha kolaydır.

**Gerçek e-posta göndermesini nasıl sağlarım?**
`.env` içinde `SMTP_*` satırlarını e-posta sağlayıcınızın bilgileriyle doldurun. Örneğin bir kurumsal sunucu için:

```
SMTP_HOST=smtp.ornek.com
SMTP_PORT=587
SMTP_STARTTLS=true
SMTP_KULLANICI=alarm@ornek.com
SMTP_PAROLA=uygulama_parolasi
SMTP_GONDEREN=alarm@ornek.com
```

Gmail ve Outlook normal hesap parolasını kabul etmez; hesap ayarlarından bir "uygulama parolası" oluşturmanız gerekir. Parolada `$` karakteri varsa değeri tek tırnak içine alın (`SMTP_PAROLA='ab$cd'`). Değişiklikten sonra `docker compose up -d` çalıştırın.

**Apple Silicon (M1/M2/M3) Mac'te çalışır mı?**
Evet, kullanılan bütün imajların ARM sürümü vardır.

**Kurulum için yönetici (administrator) yetkisi gerekir mi?**
Docker Desktop'ı kurarken gerekir. Projeyi çalıştırmak için gerekmez.

**Docker Desktop ücretli mi?**
Kişisel kullanım, eğitim ve küçük işletmeler için ücretsizdir. Büyük şirketlerde lisans gerekebilir; ayrıntılar Docker'ın sitesindedir. Linux'ta Docker Engine her durumda ücretsizdir.

**Testleri çalıştırmak istiyorum.**
Python kurmadan, Docker ile:

```bash
docker run --rm -v "${PWD}:/src:ro" -w /src -e JWT_SECRET=test-secret-0123456789abcdefghijklmnopqrstuvwxyz -e TZ=UTC python:3.12-slim sh -c "pip install -q pytest==8.3.4 tzdata -r services/api/requirements.txt -r services/analysis/requirements.txt -r services/ingestion/requirements.txt -r services/simulator/requirements.txt && python -m pytest tests -q"
```

Bu komut PowerShell'de ve macOS/Linux terminalinde aynı şekilde çalışır. Windows'ta Git Bash kullanıyorsanız başına `MSYS_NO_PATHCONV=1 ` ekleyin.

## 12. Tamamen kaldırma

1. Proje klasöründe sistemi ve bütün verilerini silin:

   ```bash
   docker compose down -v --rmi all
   ```

2. Proje klasörünü silin.
3. Docker'ı da kaldırmak isterseniz: Windows'ta Ayarlar → Uygulamalar'dan "Docker Desktop"ı, macOS'ta Uygulamalar'dan Docker'ı kaldırın.
