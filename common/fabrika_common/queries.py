"""Analiz servisi ve API'nin ortak kullandığı SQL sorguları (psycopg %(ad)s parametreleri)."""

# Bir zaman aralığında makine başına tüketilen enerji (kWh).
# Kümülatif sayacın dakika sonu değerlerinin farkından hesaplanır: mesaj kaybına dayanıklıdır.
# Sayaç geri giderse (yayıncı yeniden başladı) yeni değer artış kabul edilir.
ENERGY_BETWEEN = """
WITH b AS (
    SELECT machine_id, bucket, energy_last,
           energy_last - lag(energy_last) OVER (PARTITION BY machine_id ORDER BY bucket) AS d
    FROM telemetry_1m
    WHERE bucket >= %(start)s - INTERVAL '1 minute' AND bucket < %(end)s
)
SELECT machine_id,
       COALESCE(SUM(CASE WHEN d IS NULL THEN 0 WHEN d < 0 THEN energy_last ELSE d END), 0) AS energy_kwh
FROM b
WHERE bucket >= %(start)s
GROUP BY machine_id
"""

# Aynı hesap, makine ve zaman kovası (ör. 1 saat) bazında
ENERGY_BUCKETED = """
WITH b AS (
    SELECT machine_id, bucket, energy_last,
           energy_last - lag(energy_last) OVER (PARTITION BY machine_id ORDER BY bucket) AS d
    FROM telemetry_1m
    WHERE bucket >= %(start)s - INTERVAL '1 minute' AND bucket < %(end)s
)
SELECT time_bucket(%(bucket)s::interval, bucket, %(tz)s) AS bucket, machine_id,
       SUM(CASE WHEN d IS NULL THEN 0 WHEN d < 0 THEN energy_last ELSE d END) AS energy_kwh
FROM b
WHERE bucket >= %(start)s
GROUP BY 1, 2
ORDER BY 1, 2
"""

# Vardiya içinde makine başına durum süreleri ve üretim adetleri.
# Her üretim mesajı, bir sonrakine kadar geçen süreyi (en fazla %(gap)s sn) kendi durumuna yazar;
# daha uzun boşluklar 'veri yok' sayılır ve hiçbir duruma eklenmez.
# Sayaçlar vardiya başında sıfırlandığı için ilk mesajın değeri o ana kadarki üretimdir.
PRODUCTION_AGG = """
WITH p AS (
    SELECT machine_id, time, status, good_parts, scrap_parts,
           LEAST(EXTRACT(EPOCH FROM (COALESCE(lead(time) OVER w, %(end)s) - time)), %(gap)s) AS dur_s,
           good_parts  - lag(good_parts)  OVER w AS dg,
           scrap_parts - lag(scrap_parts) OVER w AS ds,
           row_number() OVER w AS rn
    FROM telemetry
    WHERE msg_type = 'uretim' AND time >= %(start)s AND time < %(end)s
    WINDOW w AS (PARTITION BY machine_id ORDER BY time)
)
SELECT machine_id,
       COALESCE(SUM(dur_s) FILTER (WHERE status = 'calisiyor'), 0)               AS run_s,
       COALESCE(SUM(dur_s) FILTER (WHERE status IN ('beklemede', 'ariza')), 0)   AS down_s,
       COALESCE(SUM(dur_s) FILTER (WHERE status = 'ariza'), 0)                   AS fault_s,
       COALESCE(SUM(dur_s) FILTER (WHERE status = 'bakim'), 0)                   AS maint_s,
       COALESCE(SUM(CASE WHEN rn = 1 OR dg < 0 THEN good_parts  ELSE dg END), 0) AS good,
       COALESCE(SUM(CASE WHEN rn = 1 OR ds < 0 THEN scrap_parts ELSE ds END), 0) AS scrap
FROM p
GROUP BY machine_id
"""

# Enerji maliyeti (Rapor Denklem 3.8): Maliyet = Σ_d E_d · c_d
# Dakikalık enerji, dakikanın yerel saatine göre tarife dilimine ve o anda geçerli birim fiyata eşlenir;
# böylece fiyat değişikliği geçmiş maliyetleri etkilemez ve dilim sınırı saatin ortasında olsa da doğru bölünür.
# Fiyatı tanımlanmamış dönemin enerjisi 'unpriced_kwh' olarak ayrıca döner (maliyete 0 diye eklenmez).
COST_BUCKETED = """
WITH b AS (
    SELECT machine_id, bucket, energy_last,
           energy_last - lag(energy_last) OVER (PARTITION BY machine_id ORDER BY bucket) AS d
    FROM telemetry_1m
    WHERE bucket >= %(start)s - INTERVAL '1 minute' AND bucket < %(end)s
), e AS (
    SELECT machine_id, bucket, (bucket AT TIME ZONE %(tz)s)::time AS lt,
           CASE WHEN d IS NULL THEN 0 WHEN d < 0 THEN energy_last ELSE d END AS kwh
    FROM b WHERE bucket >= %(start)s
), prices AS (
    SELECT period_id, valid_from, price_per_kwh::float8 AS price,
           COALESCE(lead(valid_from) OVER (PARTITION BY period_id ORDER BY valid_from), 'infinity') AS valid_to
    FROM tariff_prices
)
SELECT time_bucket(%(bucket)s::interval, e.bucket, %(tz)s) AS bucket, e.machine_id, tp.id AS period,
       SUM(e.kwh) AS energy_kwh,
       SUM(e.kwh * pr.price) AS cost,
       COALESCE(SUM(e.kwh) FILTER (WHERE pr.price IS NULL), 0) AS unpriced_kwh
FROM e
JOIN tariff_periods tp ON CASE WHEN tp.start_local < tp.end_local
                               THEN e.lt >= tp.start_local AND e.lt < tp.end_local
                               ELSE e.lt >= tp.start_local OR e.lt < tp.end_local END
LEFT JOIN prices pr ON pr.period_id = tp.id AND e.bucket >= pr.valid_from AND e.bucket < pr.valid_to
GROUP BY 1, 2, 3
ORDER BY 1, 2, 3
"""

# Vardiya takvimi (shifts.calendar_from_rows ile birleştirilir)
SHIFT_VERSIONS = "SELECT id, valid_from FROM shift_calendars ORDER BY valid_from"
SHIFT_DEFINITIONS = """SELECT calendar_id, name, start_local, end_minutes, weekdays
FROM shift_definitions ORDER BY calendar_id, start_local"""
SHIFT_HOLIDAYS = "SELECT day FROM shift_holidays ORDER BY day"
