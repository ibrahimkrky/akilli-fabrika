-- Parça 2: tarife ve maliyet (Rapor 3.6.2, Denklem 3.8, FR-08)
--
-- Birim fiyatlar geçerlilik tarihli sürümler olarak saklanır: fiyat değişince geçmiş maliyetler, o
-- dönemde geçerli olan fiyatla hesaplanmaya devam eder. Dilim saatleri (tariff_periods) sürümlenmez.

CREATE TABLE tariff_prices (
    id            BIGSERIAL PRIMARY KEY,
    period_id     VARCHAR(20) NOT NULL REFERENCES tariff_periods(id),
    valid_from    TIMESTAMPTZ NOT NULL,
    price_per_kwh NUMERIC(10,4) NOT NULL CHECK (price_per_kwh > 0 AND price_per_kwh < 1000),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    created_by    INTEGER REFERENCES users(id),
    UNIQUE (period_id, valid_from)
);
CREATE INDEX tariff_prices_lookup_idx ON tariff_prices (period_id, valid_from DESC);

-- Tohum verisindeki 0 fiyat "tanımlanmamış" anlamındaydı; sıfırdan büyük fiyat varsa ilk sürüm olur.
INSERT INTO tariff_prices (period_id, valid_from, price_per_kwh)
SELECT id, '2000-01-01T00:00:00Z', price_per_kwh FROM tariff_periods WHERE price_per_kwh > 0;

-- Tek kaynak tariff_prices: eski sütun kaldırılır
ALTER TABLE tariff_periods DROP COLUMN price_per_kwh;
