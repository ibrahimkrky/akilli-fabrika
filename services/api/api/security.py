"""Parola özeti, JWT ve rol tanımları (NFR-04). FastAPI'ye bağlı olmayan saf yardımcılar — birim test edilebilir."""
from __future__ import annotations

import os
import secrets
import time
from collections import defaultdict, deque

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

ROLES: dict[str, str] = {
    "operator": "Operatör",
    "isletme_yoneticisi": "İşletme yöneticisi",
    "makine_muhendisi": "Makine mühendisi",
    "sistem_yoneticisi": "Sistem yöneticisi",
}

# Yetki → izin verilen roller (sistem yöneticisi her yönetim işlemini yapabilir)
PERMISSIONS: dict[str, tuple[str, ...]] = {
    "makine_yonet": ("makine_muhendisi", "sistem_yoneticisi"),
    "hat_yonet": ("sistem_yoneticisi",),
    "kullanici_yonet": ("sistem_yoneticisi",),
    "degisiklik_kaydi": ("makine_muhendisi", "sistem_yoneticisi"),
    "alarm_onayla": ("operator", "makine_muhendisi", "sistem_yoneticisi"),   # FR-09: operatör, mühendis
    "alarm_kurali": ("makine_muhendisi", "sistem_yoneticisi"),               # FR-10: eşikleri mühendis belirler
    "tarife_yonet": ("isletme_yoneticisi", "sistem_yoneticisi"),             # FR-08: fiyatları yönetici tanımlar
    # FR-11: rapor yöneticinin işi; mühendis de duruş/enerji analizi için veri dışa aktarır
    "senaryo_baslat": ("makine_muhendisi", "sistem_yoneticisi"),             # senaryolar alarm ve e-posta üretir
    "vardiya_yonet": ("isletme_yoneticisi", "sistem_yoneticisi"),            # vardiya planı yönetimin işi
    "rapor_al": ("isletme_yoneticisi", "makine_muhendisi", "sistem_yoneticisi"),
}

MIN_PASSWORD_LEN = 10
TOKEN_TTL_S = int(os.getenv("OTURUM_SURESI_SAAT", "8")) * 3600   # bir vardiya
COOKIE_NAME = "fabrika_oturum"

# Argon2id (OWASP önerisi); varsayılan parametreler
_hasher = PasswordHasher()
_DUMMY_HASH = _hasher.hash("zamanlama-esitleme-icin-sahte-parola")


def _secret() -> str:
    secret = os.getenv("JWT_SECRET", "")
    if len(secret) < 32 or secret.startswith("BUNU_DEGISTIRIN"):
        raise RuntimeError("JWT_SECRET en az 32 karakterlik rastgele bir değer olmalı (.env dosyasına bakın)")
    return secret


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    """Kullanıcı bulunamasa da aynı sürede yanıt verir (kullanıcı adı tahminini zorlaştırır)."""
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerificationError, InvalidHashError):
        return False


def validate_password(password: str) -> None:
    if len(password) < MIN_PASSWORD_LEN:
        raise ValueError(f"Parola en az {MIN_PASSWORD_LEN} karakter olmalı")
    if password.isdigit() or password.isalpha():
        raise ValueError("Parola harf ve rakam/sembol içermeli")


def create_token(user: dict, now: float | None = None) -> str:
    now = now or time.time()
    claims = {"sub": str(user["id"]), "email": user["email"], "role": user["role_id"],
              "iat": int(now), "exp": int(now + TOKEN_TTL_S), "jti": secrets.token_hex(8)}
    return jwt.encode(claims, _secret(), algorithm="HS256")


def decode_token(token: str) -> dict:
    """Geçersiz veya süresi dolmuş belirteçte jwt.PyJWTError fırlatır."""
    return jwt.decode(token, _secret(), algorithms=["HS256"], options={"require": ["sub", "exp", "iat"]})


def allowed(role: str, permission: str) -> bool:
    return role in PERMISSIONS[permission]


class LoginLimiter:
    """Pencere içinde en fazla `max_failures` başarısız deneme (anahtar: adres ya da hesap)."""

    def __init__(self, max_failures: int = 5, window_s: float = 300) -> None:
        self.max_failures, self.window_s = max_failures, window_s
        self._failures: dict[str, deque[float]] = defaultdict(deque)

    def _prune(self, key: str, now: float) -> deque[float]:
        q = self._failures.get(key)
        if q is None:
            return deque()
        while q and now - q[0] > self.window_s:
            q.popleft()
        if not q:                       # boş kayıtlar silinir: bellek, farklı adres sayısıyla büyümez
            del self._failures[key]
        return q

    def __len__(self) -> int:
        return len(self._failures)

    def blocked(self, key: str, now: float | None = None) -> bool:
        return len(self._prune(key, time.monotonic() if now is None else now)) >= self.max_failures

    def fail(self, key: str, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        self._prune(key, now)
        self._failures[key].append(now)

    def reset(self, key: str) -> None:
        self._failures.pop(key, None)
