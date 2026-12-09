# H5 kullanılabilirlik denemesi (görev tabanlı)

**Hedef (Rapor H5):** Operatör rolündeki bir kullanıcının temel görevleri yardımsız tamamlaması. Rapor (§3.8)
en az beş katılımcıyla görev tabanlı bir deneme öngörür; ölçülen değer görevlerin **yardımsız tamamlanma oranıdır**.

**Başarı ölçütü** (rapor bir eşik vermez; bu projenin tanımı): en az 5 katılımcı; her görev katılımcıların en az
%80'i tarafından yardımsız tamamlanır ve tüm denemelerde yardımsız tamamlanma oranı en az %80'dir.

Bu deneme gerçek kişilerle yapılmalıdır; geliştiricinin kendi denemesi H5 kanıtı sayılmaz.

## Hazırlık (oturum başına ~5 dk)

1. Katılımcılar sistemi daha önce kullanmamış olmalı. Mümkünse en az biri fabrika/üretim ortamından olsun.
2. Her katılımcı için **operatör** rolünde bir hesap açın (Yönetim → Kullanıcılar), ör. `katilimci1@fabrika.local`.
   Deneme bitince hesabı pasifleştirin.
3. Sistemde en az bir günlük veri olmalı (G2 "dünkü maliyet" için) ve tarifede fiyat tanımlı olmalı.
4. Oturumdan hemen önce bir mühendis hesabıyla **Yönetim → Senaryolar** sekmesinden:
   * `ENJ-01` üzerinde **Arıza** (varsayılan 5 dk) başlatın → G1 için arızalı makine ve G3 için açık bir AR-02 alarmı oluşur.
   Önceki katılımcının onayladığı alarm kapanmış olmalı; her oturumda yeni bir arıza başlatın.
5. Katılımcının tarayıcısında operatör hesabıyla oturum açık, **Genel bakış** sayfası ekranda olsun.
6. Bir gözlemci süre tutar ve notları `docs/h5_sonuclar.csv` dosyasına girer (şablon: `docs/h5_sonuclar_sablon.csv`).

## Yönerge (katılımcıya okunur)

> "Bu bir fabrika izleme sistemi. Sizi değil, sistemi deniyoruz; zorlandığınız yer bizim için en değerli bilgi.
> Size beş görev vereceğim. Lütfen düşündüklerinizi sesli söyleyin. Görev sırasında yardım edemeyeceğim; bir
> görevi bırakmak isterseniz söylemeniz yeterli."

Gözlemci görevi kartla verir, yol göstermez. Katılımcı 3 dakikada tamamlayamaz ya da takılıp yardım isterse
gözlemci **bir** ipucu verebilir: bu durumda sonuç `yardimli` olur. İpucuyla da tamamlanamazsa `basarisiz`.

## Görevler

| Kod | Görev kartı | Başarı (gözlemci denetler) | Beklenen yol |
|---|---|---|---|
| G1 | "Şu anda arızalı olan makine hangisi?" | ENJ-01 söylenir | Genel bakış → durumu "Arıza" olan makine kartı |
| G2 | "Dün fabrikanın enerji maliyeti kaç TL tuttu?" | Enerji ve maliyet → Dün'deki toplam TL (±1 TL) söylenir | Enerji ve maliyet → Dün |
| G3 | "Arızayla ilgili alarmı gördüğünüzü sisteme bildirin." | AR-02 alarmı onaylanmış olur (Alarmlar sayfasında onaylayan: katılımcı) | Genel bakış → "Açık alarm" kutusu ya da Alarmlar sayfası → Onayla |
| G4 | "PRS-01 makinesi son bir saatte en fazla kaç kW çekti?" | Grafikteki tepe değer (±%10) söylenir | Genel bakış → PRS-01 kartı → Güç tüketimi grafiği → "1 saat" |
| G5 | "Bu vardiyada OEE'si en düşük olan hat hangisi?" | OEE ve üretim sayfasındaki en düşük hat söylenir | OEE ve üretim → "Hat ve tesis" tablosu |

Her görevden sonra **Tek Kolaylık Sorusu (SEQ)** sorulur: "Bu görev ne kadar kolaydı? 1 = çok zor, 7 = çok kolay."

## Kayıt

`docs/h5_sonuclar.csv` — her görev için bir satır:

| Sütun | Değer |
|---|---|
| katilimci | K1, K2, … (ad yazılmaz) |
| gorev | G1 … G5 |
| sonuc | `yardimsiz`, `yardimli` ya da `basarisiz` |
| sure_s | görev kartının verilmesinden tamamlanmaya kadar saniye |
| hata | yanlış sayfaya gidiş / geri dönüş sayısı |
| seq | 1–7 |

Gözlemci ayrıca takılınan yerleri ve katılımcının sözlerini serbest metin olarak not eder; bunlar final raporunda
"bulunan sorunlar ve yapılan düzeltmeler" olarak yer alır.

## Sonuçların hesaplanması

```
python scripts/h5_sonuc.py docs/h5_sonuclar.csv --cikti docs/h5_rapor.md
```

Betik görev bazında yardımsız/yardımlı/başarısız sayılarını, medyan süreyi, ortalama hata ve kolaylık puanını ve
H5 kararını yazar. Katılımcı kişisel verisi (ad, e-posta) CSV'ye yazılmaz.

## Etik ve gizlilik

Katılımcıya denemenin amacı, kaydedilen bilgiler (görev sonucu, süre, notlar; ses veya görüntü kaydı yok) ve
istediği an bırakabileceği söylenir; sözlü onay alınır. Sonuçlar yalnızca katılımcı koduyla saklanır.
