-- Güvenlik gözden geçirmesi (docs/guvenlik_incelemesi.md, G-01): oturum belirteçlerinin iptali
-- Parola değişince / sıfırlanınca kullanıcının bu andan önce verilmiş bütün belirteçleri geçersiz olur
ALTER TABLE users ADD COLUMN sessions_valid_after TIMESTAMPTZ;

-- Çıkış yapılan belirteçler süreleri dolana kadar burada tutulur (yalnızca o oturum kapanır)
CREATE TABLE revoked_tokens (
    jti         TEXT PRIMARY KEY,
    expires_at  TIMESTAMPTZ NOT NULL
);
CREATE INDEX revoked_tokens_expires_idx ON revoked_tokens (expires_at);
