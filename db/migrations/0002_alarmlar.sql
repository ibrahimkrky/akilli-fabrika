-- Parça 2: alarm motoru (Rapor 3.6.3, Tablo 3.10, FR-09)

-- Alarm açıldığı andaki önem derecesi saklanır (kural sonradan değişse de geçmiş doğru kalır)
ALTER TABLE alarms ADD COLUMN severity VARCHAR(10);
UPDATE alarms a SET severity = r.severity FROM alarm_rules r WHERE r.id = a.rule_id;
ALTER TABLE alarms ALTER COLUMN severity SET NOT NULL;
ALTER TABLE alarms ADD CONSTRAINT alarms_severity_chk CHECK (severity IN ('bilgi','uyari','kritik'));

ALTER TABLE alarms
    ADD COLUMN close_value  DOUBLE PRECISION,
    ADD COLUMN close_reason TEXT,
    ADD COLUMN notified_at  TIMESTAMPTZ,      -- kritik alarm e-postası gönderildi
    ADD COLUMN notify_error TEXT;

-- Aynı kural ve makine için aynı anda tek açık alarm (motor yeniden başlasa da çift kayıt oluşmaz)
CREATE UNIQUE INDEX alarms_one_open_idx ON alarms (rule_id, machine_id) WHERE closed_at IS NULL;
CREATE INDEX alarms_machine_idx ON alarms (machine_id, opened_at DESC);
CREATE INDEX alarms_opened_idx ON alarms (opened_at DESC);

ALTER TABLE alarm_rules ADD COLUMN updated_at TIMESTAMPTZ NOT NULL DEFAULT now();

-- Motorun işlediği son ölçüm zamanı: yeniden başlarken aynı olaylar ikinci kez yazılmaz
CREATE TABLE alarm_engine_state (
    id              SMALLINT PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    processed_until TIMESTAMPTZ NOT NULL
);
