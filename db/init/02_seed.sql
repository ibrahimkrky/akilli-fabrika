-- Başlangıç verileri (Rapor Tablo 3.6, 3.10 ve Bölüm 3.6.2)
-- Makine listesi common/fabrika_common/catalog.py ile aynı olmalıdır (tests/test_catalog.py denetler).

INSERT INTO lines (id, name, is_production) VALUES
    ('hat1',     'Hat 1: metal işleme',        TRUE),
    ('hat2',     'Hat 2: plastik ve montaj',   TRUE),
    ('yardimci', 'Yardımcı sistemler',         FALSE);

INSERT INTO machines (id, name, line_id, line_order, nominal_kw, idle_ratio, ideal_cycle_s, is_production) VALUES
    ('CNC-01', 'CNC torna',                 'hat1', 1, 15,  0.30, 45,   TRUE),
    ('CNC-02', 'CNC freze',                 'hat1', 2, 22,  0.30, 60,   TRUE),
    ('PRS-01', 'Hidrolik pres',             'hat1', 3, 30,  0.30, 12,   TRUE),
    ('TSL-01', 'Taşlama makinesi',          'hat1', 4, 11,  0.30, 30,   TRUE),
    ('ENJ-01', 'Plastik enjeksiyon makinesi','hat2', 1, 45,  0.30, 25,   TRUE),
    ('ROB-01', 'Montaj robotu',             'hat2', 2, 7.5, 0.30, 15,   TRUE),
    ('CNV-01', 'Konveyör',                  'hat2', 3, 3,   0.30, 8,    TRUE),
    ('PKT-01', 'Paketleme makinesi',        'hat2', 4, 5.5, 0.30, 6,    TRUE),
    ('KMP-01', 'Hava kompresörü',           'yardimci', NULL, 37, 0.30, NULL, FALSE),
    ('HVC-01', 'İklimlendirme',             'yardimci', NULL, 25, 0.30, NULL, FALSE);

INSERT INTO ambient_stations (id, name, line_id) VALUES
    ('ist01', 'Hat 1 - giriş',  'hat1'),
    ('ist02', 'Hat 1 - çıkış',  'hat1'),
    ('ist03', 'Hat 2 - giriş',  'hat2'),
    ('ist04', 'Hat 2 - çıkış',  'hat2');

INSERT INTO roles (id, name) VALUES
    ('operator',           'Operatör'),
    ('isletme_yoneticisi', 'İşletme yöneticisi'),
    ('makine_muhendisi',   'Makine mühendisi'),
    ('sistem_yoneticisi',  'Sistem yöneticisi');

-- Türkiye üç zamanlı tarife; birim fiyatlar arayüzden girilecek (Parça 2)
INSERT INTO tariff_periods (id, name, start_local, end_local, price_per_kwh) VALUES
    ('gunduz', 'Gündüz', '06:00', '17:00', 0),
    ('puant',  'Puant',  '17:00', '22:00', 0),
    ('gece',   'Gece',   '22:00', '06:00', 0);

INSERT INTO alarm_rules (id, name, severity, open_threshold, close_threshold, duration_s, description) VALUES
    ('AR-01', 'Yüksek güç',               'uyari',  1.15, 1.05, 60,   'Güç / nominal güç oranı eşiği aşar'),
    ('AR-02', 'Arıza',                    'kritik', NULL, NULL, 0,    'Makine durumu "ariza"'),
    ('AR-03', 'Düşük güç faktörü',        'uyari',  0.85, 0.88, 300,  'Yalnızca "calisiyor" durumunda değerlendirilir'),
    ('AR-04', 'Uzun süreli boşta çalışma','bilgi',  NULL, NULL, 1800, 'Makine vardiya içinde "beklemede"'),
    ('AR-05', 'Veri yok',                 'uyari',  NULL, NULL, 30,   'Makineden mesaj alınamaması');
