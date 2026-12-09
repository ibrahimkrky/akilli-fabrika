-- Vardiya takvimi (Rapor §3.7 Yönetim sayfası; Parça 2): .env'deki VARDIYALAR veritabanına taşınır.
-- Haftalık plan geçerlilik tarihli sürümlerdir: plan değişince yeni sürüm eklenir, geçmiş günler eski planla
-- değerlendirilir. İlk sürüm API açılışında VARDIYALAR'dan oluşturulur (2000-01-01'den geçerli).

CREATE TABLE shift_calendars (
    id          SERIAL PRIMARY KEY,
    valid_from  DATE NOT NULL UNIQUE,              -- yerel tarih (FABRIKA_TZ)
    note        TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    created_by  INTEGER REFERENCES users(id)
);

CREATE TABLE shift_definitions (
    id           SERIAL PRIMARY KEY,
    calendar_id  INTEGER NOT NULL REFERENCES shift_calendars(id) ON DELETE CASCADE,
    name         VARCHAR(40) NOT NULL,
    start_local  TIME NOT NULL,
    end_minutes  SMALLINT NOT NULL CHECK (end_minutes BETWEEN 0 AND 1440),   -- 1440 = 24:00
    weekdays     SMALLINT[] NOT NULL                                         -- ISO: 1 = Pazartesi … 7 = Pazar
                 CHECK (cardinality(weekdays) > 0 AND weekdays <@ ARRAY[1,2,3,4,5,6,7]::smallint[]),
    UNIQUE (calendar_id, name)
);

-- Çalışılmayan günler (resmî tatil, bakım duruşu): o gün başlayan vardiya yoktur
CREATE TABLE shift_holidays (
    day         DATE PRIMARY KEY,
    name        VARCHAR(80) NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    created_by  INTEGER REFERENCES users(id)
);
