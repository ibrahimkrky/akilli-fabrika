-- FR-13 (opsiyonel): makine gücü için anomali skoru (yüzdelik tabanlı sapma), dakikada bir
CREATE TABLE anomaly_scores (
    time        TIMESTAMPTZ NOT NULL,          -- skorlanan dakika (başlangıcı)
    machine_id  VARCHAR(50) NOT NULL,
    state       VARCHAR(12),
    power_kw    DOUBLE PRECISION,
    median_kw   DOUBLE PRECISION,
    scale_kw    DOUBLE PRECISION,              -- medyandan P97,5 (ya da P2,5) uzaklığı
    n_baseline  INTEGER NOT NULL,
    score       DOUBLE PRECISION,              -- NULL: hesaplanamadı (reason)
    flagged     BOOLEAN NOT NULL,
    reason      TEXT,
    PRIMARY KEY (machine_id, time)
);
SELECT create_hypertable('anomaly_scores', 'time', chunk_time_interval => INTERVAL '7 days');
SELECT add_retention_policy('anomaly_scores', INTERVAL '90 days');
