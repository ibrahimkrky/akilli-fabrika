"""Unutulan parolayı komut satırından sıfırlar (arayüze giremeyen tek yönetici için).

Kullanım (API konteynerinin içinde):
    docker exec -it fabrika-api python -m api.parola_sifirla admin@fabrika.local

Yeni parola ekrana yazılmadan iki kez sorulur. Kullanıcı pasifse etkinleştirilir, açık oturumları kapatılır
ve işlem değişiklik kaydına yazılır.
"""
import getpass
import json
import sys

import psycopg

from fabrika_common.config import db_dsn

from .security import hash_password, validate_password


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("Kullanım: python -m api.parola_sifirla <e-posta>")
        return 2
    email = argv[1].strip()
    with psycopg.connect(db_dsn(), autocommit=True) as conn:
        row = conn.execute("SELECT id, full_name, is_active FROM users WHERE lower(email) = lower(%s)", (email,)).fetchone()
        if not row:
            users = [r[0] for r in conn.execute("SELECT email FROM users ORDER BY email").fetchall()]
            print(f"{email} adresli kullanıcı yok. Kayıtlı kullanıcılar: {', '.join(users) or '(hiç yok)'}")
            return 1
        user_id, name, active = row
        password = getpass.getpass("Yeni parola: ")
        try:
            validate_password(password)
        except ValueError as e:
            print(e)
            return 1
        if getpass.getpass("Yeni parola (tekrar): ") != password:
            print("Parolalar aynı değil; değişiklik yapılmadı.")
            return 1
        with conn.transaction():
            conn.execute("UPDATE users SET password_hash = %s, is_active = true, sessions_valid_after = now() WHERE id = %s",
                         (hash_password(password), user_id))
            conn.execute("INSERT INTO audit_log (user_email, action, entity, entity_id, before, after) "
                         "VALUES (NULL, 'parola_sifirla', 'kullanici', %s, NULL, %s)",
                         (str(user_id), json.dumps({"email": email, "kaynak": "komut satırı"}, ensure_ascii=False)))
    print(f"{name} ({email}) için parola değiştirildi{'' if active else ' ve kullanıcı etkinleştirildi'}.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
