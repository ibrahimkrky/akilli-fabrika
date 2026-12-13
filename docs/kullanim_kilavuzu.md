# Kullanım kılavuzu

Akıllı Fabrika İzleme Sistemi ekranlarının rollere göre kullanımı (Rapor §3.8.1, Sprint 6: "kullanım ve API belgeleri"). Kurulum ve geliştirici bilgileri README'de; API belgesi geliştirme ortamında http://localhost:8000/docs adresindedir.

## İçindekiler

1. [Giriş ve roller](#1-giriş-ve-roller)
2. [Ekranın düzeni](#2-ekranın-düzeni)
3. [Genel bakış](#3-genel-bakış)
4. [Makine detayı](#4-makine-detayı)
5. [Enerji ve maliyet](#5-enerji-ve-maliyet)
6. [OEE ve üretim](#6-oee-ve-üretim)
7. [Alarmlar](#7-alarmlar)
8. [Raporlar](#8-raporlar)
9. [Yönetim](#9-yönetim)
10. [Sık sorulanlar](#10-sık-sorulanlar)

## 1. Giriş ve roller

Tarayıcıda sistemin adresini açın; geliştirme ortamında bu adres http://localhost:8080 olur. E-posta adresinizle ve parolanızla giriş yapın. Hesabı sistem yöneticisi açar.

- Oturum süresi: Oturum 8 saat (bir vardiya) açık kalır. Süre dolunca yeniden giriş istenir.
- Çıkış: Sol menünün altındaki Çıkış yap oturumu kapatır. Ortak kullanılan bilgisayarlarda vardiya sonunda çıkış yapın.
- Parola: Sağ üstte adınıza tıklayınca açılan menüdeki "Parolamı değiştir" ile değiştirilir. Parola en az 10 karakter olmalı, harf ve rakam ya da simge içermelidir. Parolanızı değiştirince başka cihazlarda açık kalan oturumlarınız kapanır.
- Hatalı denemeler: Aynı adresten 5 dakikada 5 hatalı deneme yapılırsa ya da bir hesaba 15 dakikada 10 hatalı deneme yapılırsa giriş geçici olarak durur. Birkaç dakika sonra yeniden deneyin.

Her rol yalnızca kendi işine gereken ekranları görür:

| Ekran / işlem | Operatör | İşletme yöneticisi | Makine mühendisi | Sistem yöneticisi |
|---|:-:|:-:|:-:|:-:|
| Genel bakış, makine detayı, enerji, OEE | ✔ | ✔ | ✔ | ✔ |
| Alarmları görme | ✔ | ✔ | ✔ | ✔ |
| Alarm onaylama | ✔ | – | ✔ | ✔ |
| Raporlar (Excel, PDF) | – | ✔ | ✔ | ✔ |
| Makine ve alarm kuralı yönetimi, senaryolar | – | – | ✔ | ✔ |
| Tarife fiyatları, vardiya takvimi | – | ✔ | – | ✔ |
| Hat ve kullanıcı yönetimi | – | – | – | ✔ |
| Değişiklik kaydı | – | – | ✔ | ✔ |

Makine mühendisi vardiya takvimini ve senaryoları yalnızca görüntüleyebilir.

## 2. Ekranın düzeni

- Sol menü: Sayfalar buradadır. Alarmlar bağlantısının yanındaki sayı açık alarmların sayısıdır. Kritik alarm varsa kırmızı, yoksa turuncu görünür. Dar ekranlarda (telefon, tablet) menü gizlenir; sol üstteki ☰ düğmesiyle açılır.
- Üst şerit:
  - Canlı / Bağlantı yok: Canlı veri bağlantısının durumu. Bağlantı koparsa sistem kendiliğinden yeniden bağlanır.
  - Gecikme p95: Son ölçümlerin ekrana ulaşma süresi (hedef 2 saniyenin altı).
  - Vardiya: O anki vardiya.
  - Güneş/ay düğmesi: Açık ve koyu tema arasında geçiş. Seçim tarayıcıda hatırlanır.
  - Zil: Alarmlar sayfasına gider; açık alarm varsa üzerinde nokta görünür.
  - Adınız: Tıklayınca "Parolamı değiştir" ve "Çıkış yap" seçenekleri açılır.
- İşlem bildirimleri: Kaydetme, silme gibi işlemlerin sonucu sol altta kısa bir bildirimle gösterilir.
- Sayı biçimi: Sayılar Türkçe biçimdedir (ondalık virgül). Saatler fabrikanın yerel saatidir.

## 3. Genel bakış

Fabrikanın anlık durumu bu sayfada görülür. Canlı veriyle saniyede bir güncellenir.

- Üst kutular:
  - Anlık toplam güç ve kaç varlığın veri gönderdiği
  - Bugünkü enerji
  - Tesisin vardiya OEE'si (A · P · Q)
  - Birim ürün başına enerji
  - Bugünkü enerji maliyeti
  - Açık alarm sayısı. Bu kutuya tıklayınca Alarmlar sayfası açılır.
- Tesis toplam gücü: Son 10 dakikanın grafiği.
- Hat kartları: Her hattın başlığında o vardiyanın OEE'si, enerjisi ve kWh/adet değeri yazar. Hattın altında makine kartları yer alır.
- Makine kartı:
  - Durum: Çalışıyor, Beklemede, Arıza, Bakım ya da Kapalı.
  - Anlık güç ve nominal güce oranı (çubuk; nominalin %105'ini aşınca kırmızı).
  - cos φ, iyi/fire adet ve OEE.
  - ⚠ Uyarı alarm / ⚠ Kritik alarm: Makinede açık bir alarm vardır.
  - ◆ Olağan dışı güç: Makinenin son dakikadaki gücü kendi olağan düzeyinden belirgin biçimde farklıdır (bkz. [Anomali skoru](#anomali-skoru)). Alarm değildir; dikkat çekmek içindir.
  - Karta tıklayınca makine detayı açılır.
- Ortam ölçümleri: İstasyonların sıcaklık, nem ve CO₂ değerleri.

## 4. Makine detayı

- Üst kutular: Anlık güç, güç faktörü, vardiya enerjisi, birim enerji ve son çevrim süresi.
- Güç tüketimi:
  - Aralık sekmeleri: 15 dk, 1 saat, 8 saat, 24 saat.
  - 15 dakikalık görünüm saniyelik ve canlıdır. Uzun aralıklar dakikalık ya da saatlik özetlerden çizilir ve en yüksek değer açık renkli ikinci bir çizgiyle gösterilir.
  - Kesikli çizgiler nominal gücü ve AR-01 alarm eşiğini (%115) gösterir.
- Anomali skoru: Aşağıya bakın.
- OEE (güncel vardiya): Kullanılabilirlik, performans ve kalite çubukları.
- Durum geçmişi: Son bir saatte makinenin hangi durumda kaldığını renkli bir şeritle gösterir.
- Alarmlar: Makinenin son 7 gündeki alarmları.

### Anomali skoru

Kural tabanlı alarmları tamamlayan deneysel bir göstergedir (FR-13). Nasıl hesaplanır:

1. Her dakika, makinenin o dakikadaki ortalama gücü alınır.
2. Bu değer, makinenin aynı durumdaki (çalışıyor ya da beklemede) son 2 saatiyle karşılaştırılır.
3. Skor 0 ise güç olağan düzeydedir. ±1 sınırı, son 2 saatteki dakikaların %80'inin kaldığı aralığın ucudur.
4. Skor ±2'yi aşarsa dakika olağan dışı sayılır. Bu durumda grafikteki kırmızı bölgeye girer ve genel bakıştaki makine kartında ◆ Olağan dışı güç yazar.

Skoru nasıl okuyacağınız:

- Pozitif skor: Makine olağandan fazla güç çekiyordur. Olası nedenler: aşırı yük, sıkışma, yağlama eksikliği.
- Negatif skor: Makine çalışıyor göründüğü hâlde olağandan az güç çekiyordur. Olası nedenler: boşta dönme, kayış kayması, körelmiş takım.

Skor alarm üretmez, e-posta göndermez ve onay gerektirmez. Şu durumlarda hesaplanmaz; kartta nedeni yazar:

- Makine arızada, bakımda ya da kapalıysa.
- Makinenin durumu o dakika içinde değiştiyse (ör. çalışıyor → beklemede). Bu dakikanın ortalaması iki durumu karıştırır.
- Aynı durumda en az 20 dakikalık geçmiş yoksa.

## 5. Enerji ve maliyet

- Dönem: Bugün, Dün, Son 7 gün ya da Bu ay seçilir.
- Üst kutular: Toplam enerji ve maliyet, ortalama birim fiyat ve tarife dilimlerine (Gündüz, Puant, Gece) göre dağılım.
- Saatlik tüketim:
  - Hat / Makine / Tarife dilimi: Grafiğin neye göre renklendirileceğini seçer.
  - kWh / TL: Grafiğin enerji mi maliyet mi göstereceğini seçer.
  - Maliyet, her dakikanın enerjisinin o andaki dilim fiyatıyla çarpılmasıyla hesaplanır.
- Makine bazında dağılım: Her makinenin enerjisi, maliyeti ve toplamdaki payı.

## 6. OEE ve üretim

Güncel vardiyanın verimlilik göstergeleri:

- Tesis OEE: Kullanılabilirlik (A), performans (P), kalite (Q) ve yardımcı sistemlerin enerjisi.
- Hat ve tesis tablosu:
  - Planlı süre, duruş, A, P, Q, OEE, iyi ve fire adet, kWh ve kWh/adet.
  - Hat OEE'si makinelerin ortalaması değildir; toplam süre ve adetlerden hesaplanır.
  - Hattın birim enerjisi, hattın son makinesinin çıktısına göre hesaplanır.
- Makineler tablosu: Aynı göstergeler makine bazında. Makine koduna tıklayınca detayı açılır.

Geçmiş vardiyaların OEE'si Raporlar → Üretim ve OEE raporundan alınır.

## 7. Alarmlar

- Açık sekmesi: Süren alarmlar. Geçmiş sekmesi: Kapanmış alarmlar.
- Tablo sütunları: Önem (Bilgi, Uyarı, Kritik), kural, makine, açılış zamanı, süre ve ayrıntı.
- Onayla: Alarmı gördüğünüzü kaydeder; alarmı kapatmaz. Alarm, koşul ortadan kalkınca kendiliğinden kapanır.
  - Kapanmış ama onaylanmamış alarmlar Geçmiş sekmesinde de onaylanabilir.
  - Onaylayan kişi ve zaman kayıtlıdır.
- E-posta: Kritik alarmlar (ör. AR-02 Arıza) ilgili rollere e-postayla da bildirilir.

| Kod | Kural | Önem | Ne zaman açılır |
|---|---|---|---|
| AR-01 | Yüksek güç | Uyarı | Güç, nominal gücün %115'ini 1 dakikadan uzun süre aşarsa (%105'in altına inince kapanır) |
| AR-02 | Arıza | Kritik | Makine "arıza" durumuna geçince |
| AR-03 | Düşük güç faktörü | Uyarı | Çalışırken cos φ 5 dakikadan uzun süre 0,85'in altında kalırsa (0,88'e çıkınca kapanır) |
| AR-04 | Uzun süreli boşta çalışma | Bilgi | Vardiya içinde 30 dakikadan uzun süre beklemede kalırsa |
| AR-05 | Veri yok | Uyarı | Makineden 30 saniyedir ölçüm gelmezse |

Tablodaki değerler kurulumdaki varsayılanlardır. Eşikler, süreler ve önem dereceleri Yönetim → Alarm kuralları sekmesinden değiştirilebilir; güncel değerler oradadır.

## 8. Raporlar

1. Rapor türünü seçin:
   - Enerji ve maliyet: Makine, hat ve dilim bazında kWh ve TL.
   - Güç ölçümleri: Ortalama ve tepe güç, enerji ve veri oranı.
   - Üretim ve OEE: Vardiya ya da gün bazında A, P, Q, OEE ve kWh/adet.
   - Alarm: Aralıkta açılan alarmlar, süreleri ve onay bilgileri.
2. Aralığı seçin. Hazır aralıklar: Bugün, Dün, Son 7 gün, Bu ay, Geçen ay. Başlangıç ve bitiş tarihi de girilebilir; bitiş günü dahildir. En fazla 93 gün seçilebilir.
3. Çözünürlüğü (15 dakika, 1 saat, 1 gün) ve isterseniz tek bir makineyi seçin.
4. Sorgula raporu ekranda gösterir. Excel indir, PDF indir ise dosyayı indirir.

Excel dosyası iki sayfalıdır:
- Özet: Dönem, filtreler, özet göstergeler ve özet tabloları.
- Ayrıntı: Her satır bir kayıt. Sayılar ve tarihler gerçek değer olarak yazılır; Excel'de doğrudan toplanabilir, sıralanabilir ve süzülebilir. Başlık satırı sabittir, süzgeç açıktır.

PDF; özet göstergeleri, grafiği ve tabloları içerir; yazdırmak ve paylaşmak içindir.

## 9. Yönetim

Sekmeler role göre görünür. Her değişiklik, kimin neyi ne zaman değiştirdiği ve değişiklikten önceki ve sonraki değerlerle birlikte Değişiklik kaydı sekmesine yazılır.

| Sekme | Ne yapılır |
|---|---|
| Makineler | Makine ekleme ve düzenleme. Düzenlenebilen alanlar: kod, ad, hat, hattaki sıra, nominal güç, boşta güç oranı, ideal çevrim süresi. Pasifleştirilen makine ekranlardan ve hesaplardan çıkar, geçmiş verisi korunur. Yanlışlıkla eklenen makine pasifleştirildikten sonra Kalıcı sil ile tüm verisiyle silinebilir; 7 günden eski verisi olan makine silinmez. Yeni makine birkaç saniye içinde simülatörde ve veri alma servisinde tanınır |
| Hatlar | Hat ekleme, yeniden adlandırma, pasifleştirme (yalnızca sistem yöneticisi). Pasif ve boş (makinesi olmayan) hat Kalıcı sil ile silinebilir |
| Tarife | Dilimlerin birim fiyatları (TL/kWh, vergiler dahil). Yeni fiyat girildiği andan itibaren geçerlidir; geçmiş maliyetler eski fiyatla kalır |
| Vardiya takvimi | Vardiya saatleri ve hangi günler çalışıldığı. Yeni plan ileri bir tarihten geçerli olacak şekilde girilir; çakışan vardiyalar kabul edilmez. Çalışılmayan gün ile tatil eklenir. Takvim OEE'yi, raporları ve "vardiya içinde" alarmlarını belirler |
| Alarm kuralları | Eşik, süre, önem ve kuralın etkin olup olmadığı. Değişiklik birkaç saniye içinde uygulanır |
| Senaryolar | Simülatörde arıza, aşırı yük, uzun bekleme, düşük güç faktörü, veri kaybı ya da bakım başlatır (eğitim ve deneme için). Tüm makinelerde alarm üreten senaryolar onay ister. Süren senaryolar ve geçmiş aynı sekmede görünür |
| Kullanıcılar | Kullanıcı ekleme, rol atama, pasifleştirme ve parola sıfırlama. Parola sıfırlanınca kullanıcının açık oturumları kapanır. Son sistem yöneticisi kendini pasifleştiremez |
| Değişiklik kaydı | Bütün yönetim işlemleri. Türe göre süzülebilir (makine, hat, kullanıcı, alarm kuralı, tarife, vardiya, senaryo) |

## 10. Sık sorulanlar

Ekranda "Bağlantı yok" yazıyor.
Canlı bağlantı kopmuştur; sistem birkaç saniye içinde kendiliğinden yeniden bağlanır. Sürerse sayfayı yenileyin. Yine düzelmezse sistem yöneticisine haber verin.

Bir makine kartı gri ve değerler değişmiyor.
Makine vardiya dışında (Kapalı) olabilir. Ölçüm gelmiyorsa 30 saniye sonra AR-05 alarmı açılır.

Alarmı onayladım ama hâlâ açık görünüyor.
Onay alarmı kapatmaz. Alarm, koşul ortadan kalkınca kendiliğinden kapanır; ayrıntı sütununda kapanış nedeni yazar.

OEE neden %100'ü geçmiyor ya da beklediğimden düşük?
OEE = A × P × Q'dur. Arıza ve bekleme kullanılabilirliği, ideal süreden uzun çevrimler performansı, fire ise kaliteyi düşürür. Hangi bileşenin düşük olduğu OEE sayfasındaki tablolarda görülür.

"Olağan dışı güç" işareti ne kadar güvenilir?
Simülatör modeliyle yapılan 24 saatlik değerlendirmede 11 298 olağan dakikanın hiçbiri yanlışlıkla işaretlenmedi. Aşırı yük dakikalarının tamamı, düşük güç dakikalarının %81'i yakalandı. İşaret bir inceleme ipucudur, arıza kararı değildir. Sık sık dolu/boş çalışan kompresör gibi makinelerde düşük güç sapmalarını yakalayamaz. Ayrıntılar README'de (sapma 28).
