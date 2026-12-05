-- Akıllı Fabrika İzleme Sistemi — veritabanı şeması
-- PostgreSQL + TimescaleDB eklentisi (aynı veritabanında ilişkisel tablolar ve hypertable'lar)

CREATE EXTENSION IF NOT EXISTS timescaledb;

-- ============================================================
-- İlişkisel tablolar
-- ============================================================

CREATE TABLE lines (
    id          VARCHAR(20) PRIMARY KEY,          -- 'hat1', 'hat2', 'yardimci'
    name        TEXT NOT NULL,
    is_production BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE machines (
    id              VARCHAR(50) PRIMARY KEY,      -- 'PRS-01' (konu adında 'prs01')
    name            TEXT NOT NULL,
    line_id         VARCHAR(20) NOT NULL REFERENCES lines(id),
    line_order      SMALLINT,                     -- hat içindeki sıra; en büyük = hattın çıkışı
    nominal_kw      DOUBLE PRECISION NOT NULL CHECK (nominal_kw > 0),
    idle_ratio      DOUBLE PRECISION NOT NULL DEFAULT 0.30 CHECK (idle_ratio BETWEEN 0 AND 1),
    ideal_cycle_s   DOUBLE PRECISION CHECK (ideal_cycle_s > 0),  -- yardımcı sistemlerde NULL
    is_production   BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE ambient_stations (
    id      VARCHAR(20) PRIMARY KEY,              -- 'ist01'
    name    TEXT NOT NULL,
    line_id VARCHAR(20) NOT NULL REFERENCES lines(id)
);

-- Parça 2'de kullanılacak tablolar (şema şimdiden sabitlendi) ---------------

CREATE TABLE roles (
    id   VARCHAR(30) PRIMARY KEY,                 -- operator, isletme_yoneticisi, makine_muhendisi, sistem_yoneticisi
    name TEXT NOT NULL
);

CREATE TABLE users (
    id            SERIAL PRIMARY KEY,
    email         TEXT NOT NULL UNIQUE,
    full_name     TEXT NOT NULL,
    password_hash TEXT NOT NULL,                  -- argon2/bcrypt (NFR-04)
    role_id       VARCHAR(30) NOT NULL REFERENCES roles(id),
    is_active     BOOLEAN NOT NULL DEFAULT TRUE,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE tariff_periods (
    id          VARCHAR(20) PRIMARY KEY,          -- gunduz, puant, gece
    name        TEXT NOT NULL,
    start_local TIME NOT NULL,
    end_local   TIME NOT NULL,                    -- start > end ise gece yarısını geçer
    price_per_kwh NUMERIC(10,4) NOT NULL DEFAULT 0,
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE alarm_rules (
    id            VARCHAR(10) PRIMARY KEY,        -- AR-01 ...
    name          TEXT NOT NULL,
    severity      VARCHAR(10) NOT NULL CHECK (severity IN ('bilgi','uyari','kritik')),
    open_threshold  DOUBLE PRECISION,
    close_threshold DOUBLE PRECISION,             -- histerezis
    duration_s    INTEGER NOT NULL DEFAULT 0,
    enabled       BOOLEAN NOT NULL DEFAULT TRUE,
    description   TEXT
);

CREATE TABLE alarms (
    id          BIGSERIAL PRIMARY KEY,
    rule_id     VARCHAR(10) NOT NULL REFERENCES alarm_rules(id),
    machine_id  VARCHAR(50) NOT NULL REFERENCES machines(id),
    state       VARCHAR(12) NOT NULL CHECK (state IN ('acik','onaylandi','kapandi')),
    opened_at   TIMESTAMPTZ NOT NULL,
    acked_at    TIMESTAMPTZ,
    acked_by    INTEGER REFERENCES users(id),
    closed_at   TIMESTAMPTZ,
    value       DOUBLE PRECISION,
    message     TEXT
);
CREATE INDEX alarms_open_idx ON alarms (state, opened_at DESC);

-- ============================================================
-- Zaman serisi tabloları (hypertable)
-- ============================================================

-- Enerji (1 sn) ve üretim (5 sn) mesajları aynı tabloda; ilgisiz alanlar NULL.
CREATE TABLE telemetry (
    time            TIMESTAMPTZ NOT NULL,
    machine_id      VARCHAR(50) NOT NULL,
    msg_type        VARCHAR(10) NOT NULL CHECK (msg_type IN ('enerji','uretim')),
    seq             BIGINT,
    -- enerji
    voltage         DOUBLE PRECISION,
    current         DOUBLE PRECISION,
    active_power    DOUBLE PRECISION,
    reactive_power  DOUBLE PRECISION,
    power_factor    DOUBLE PRECISION,
    energy_kwh      DOUBLE PRECISION,
    -- üretim
    status          VARCHAR(20),
    good_parts      INTEGER,
    scrap_parts     INTEGER,
    cycle_time      DOUBLE PRECISION,
    received_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);
SELECT create_hypertable('telemetry', 'time', chunk_time_interval => INTERVAL '1 day');
-- Tekilleştirme (NFR-03): QoS 1 ile tekrar gelen mesaj tek kayıt olur.
CREATE UNIQUE INDEX telemetry_dedup_idx ON telemetry (machine_id, msg_type, time);

CREATE TABLE ambient (
    time        TIMESTAMPTZ NOT NULL,
    station_id  VARCHAR(20) NOT NULL,
    seq         BIGINT,
    temperature_c DOUBLE PRECISION,
    humidity_pct  DOUBLE PRECISION,
    co2_ppm       DOUBLE PRECISION,
    received_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
SELECT create_hypertable('ambient', 'time', chunk_time_interval => INTERVAL '7 days');
CREATE UNIQUE INDEX ambient_dedup_idx ON ambient (station_id, time);

-- Şemaya uymayan mesajlar (FR-03)
CREATE TABLE rejected_messages (
    id          BIGSERIAL PRIMARY KEY,
    received_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    topic       TEXT NOT NULL,
    raw_payload TEXT,
    error       TEXT NOT NULL
);
CREATE INDEX rejected_messages_time_idx ON rejected_messages (received_at DESC);

-- Analiz sonuçları ----------------------------------------------------------

-- Güncel vardiyanın son hesaplanan göstergeleri (scope: makine | hat | tesis | yardimci)
CREATE TABLE kpi_current (
    scope         VARCHAR(10) NOT NULL,
    ref           VARCHAR(50) NOT NULL,
    shift_start   TIMESTAMPTZ NOT NULL,
    shift_end     TIMESTAMPTZ NOT NULL,
    planned_s     DOUBLE PRECISION,
    run_s         DOUBLE PRECISION,
    down_s        DOUBLE PRECISION,
    availability  DOUBLE PRECISION,
    performance   DOUBLE PRECISION,
    quality       DOUBLE PRECISION,
    oee           DOUBLE PRECISION,
    good_parts    INTEGER,
    scrap_parts   INTEGER,
    output_parts  INTEGER,          -- birim enerji paydası (hat: son makinenin iyi adedi)
    energy_kwh    DOUBLE PRECISION,
    kwh_per_unit  DOUBLE PRECISION,
    computed_at   TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (scope, ref)
);

CREATE TABLE kpi_history (LIKE kpi_current);
ALTER TABLE kpi_history ALTER COLUMN computed_at SET NOT NULL;
SELECT create_hypertable('kpi_history', 'computed_at', chunk_time_interval => INTERVAL '7 days');
CREATE INDEX kpi_history_ref_idx ON kpi_history (scope, ref, computed_at DESC);

-- ============================================================
-- Sürekli toplulaştırma: dakikalık enerji/güç özeti
-- Enerji, kümülatif sayacın dakika sonu değerlerinin farkından hesaplanır
-- (mesaj kaybına dayanıklıdır). Gerçek zamanlı toplulaştırma açık.
-- ============================================================
CREATE MATERIALIZED VIEW telemetry_1m
WITH (timescaledb.continuous, timescaledb.materialized_only = false) AS
SELECT time_bucket(INTERVAL '1 minute', time) AS bucket,
       machine_id,
       avg(active_power)            AS avg_power,
       max(active_power)            AS max_power,
       last(energy_kwh, time)       AS energy_last,
       count(*)                     AS samples
FROM telemetry
WHERE msg_type = 'enerji'
GROUP BY bucket, machine_id
WITH NO DATA;

SELECT add_continuous_aggregate_policy('telemetry_1m',
    start_offset => INTERVAL '2 hours',
    end_offset   => INTERVAL '1 minute',
    schedule_interval => INTERVAL '1 minute');

-- ============================================================
-- Sıkıştırma ve saklama politikaları (depolama ~100-200 MB/gün ham veri)
-- ============================================================
ALTER TABLE telemetry SET (
    timescaledb.compress,
    timescaledb.compress_segmentby = 'machine_id, msg_type',
    timescaledb.compress_orderby = 'time DESC'
);
SELECT add_compression_policy('telemetry', INTERVAL '7 days');
SELECT add_retention_policy('telemetry', INTERVAL '180 days');
SELECT add_retention_policy('ambient', INTERVAL '180 days');
