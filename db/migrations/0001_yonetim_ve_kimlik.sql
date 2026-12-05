-- Parça 2 / Adım 1: Yönetim (CRUD) ve kimlik doğrulama için şema değişiklikleri.
-- API servisi açılışta henüz uygulanmamış göçleri sırayla uygular (schema_migrations tablosu).

-- Makineler ve hatlar silinmez, pasifleştirilir: geçmiş telemetri onlara bağlıdır.
ALTER TABLE machines ADD COLUMN is_active  BOOLEAN NOT NULL DEFAULT TRUE;
ALTER TABLE machines ADD COLUMN created_at TIMESTAMPTZ NOT NULL DEFAULT now();
ALTER TABLE machines ADD COLUMN updated_at TIMESTAMPTZ NOT NULL DEFAULT now();
ALTER TABLE lines    ADD COLUMN is_active  BOOLEAN NOT NULL DEFAULT TRUE;
ALTER TABLE ambient_stations ADD COLUMN is_active BOOLEAN NOT NULL DEFAULT TRUE;

-- Makine kodu biçimi: 'PRS-01'. Konu adındaki karşılığı ('prs01') da benzersiz olmalı.
ALTER TABLE machines ADD CONSTRAINT machines_code_format CHECK (id ~ '^[A-Z]{2,5}-[0-9]{2,3}$');
CREATE UNIQUE INDEX machines_topic_code_idx ON machines (lower(replace(id, '-', '')));
ALTER TABLE lines ADD CONSTRAINT lines_code_format CHECK (id ~ '^[a-z][a-z0-9_]{1,19}$');

-- Üretim makinesinin ideal çevrim süresi ve hat sırası olmalı; yardımcı sistemin olmamalı.
ALTER TABLE machines ADD CONSTRAINT machines_production_fields CHECK (
    (is_production AND ideal_cycle_s IS NOT NULL AND line_order IS NOT NULL)
    OR (NOT is_production AND ideal_cycle_s IS NULL)
);

ALTER TABLE users ADD COLUMN last_login_at TIMESTAMPTZ;
CREATE UNIQUE INDEX users_email_lower_idx ON users (lower(email));

-- Değişiklik kaydı: kim, ne zaman, neyi, öncesi/sonrası (parametre değişiklikleri OEE'yi etkiler)
CREATE TABLE audit_log (
    id          BIGSERIAL PRIMARY KEY,
    time        TIMESTAMPTZ NOT NULL DEFAULT now(),
    user_id     INTEGER REFERENCES users(id),
    user_email  TEXT,
    action      VARCHAR(20) NOT NULL,      -- olustur | guncelle | pasiflestir | etkinlestir | giris
    entity      VARCHAR(30) NOT NULL,      -- makine | hat | kullanici
    entity_id   TEXT NOT NULL,
    before      JSONB,
    after       JSONB
);
CREATE INDEX audit_log_time_idx ON audit_log (time DESC);
CREATE INDEX audit_log_entity_idx ON audit_log (entity, entity_id, time DESC);
