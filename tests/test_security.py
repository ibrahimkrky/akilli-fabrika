import time

import jwt
import pytest

from api import security as sec

USER = {"id": 7, "email": "muhendis@fabrika.local", "role_id": "makine_muhendisi"}


@pytest.fixture(autouse=True)
def secret(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "x" * 48)


def test_parola_ozeti_dogrulama():
    h = sec.hash_password("Dogru-parola-1")
    assert h.startswith("$argon2id$") and "Dogru-parola-1" not in h
    assert sec.verify_password("Dogru-parola-1", h)
    assert not sec.verify_password("yanlis-parola-1", h)
    assert not sec.verify_password("herhangi", None)          # kullanıcı yok
    assert not sec.verify_password("herhangi", "bozuk-ozet")


@pytest.mark.parametrize("pw", ["kisa1", "sadeceharflerden", "1234567890123"])
def test_zayif_parola_reddedilir(pw):
    with pytest.raises(ValueError):
        sec.validate_password(pw)


def test_jwt_gidis_donus_ve_rol():
    claims = sec.decode_token(sec.create_token(USER))
    assert claims["sub"] == "7" and claims["role"] == "makine_muhendisi"


def test_suresi_dolan_ve_degistirilen_belirtec_reddedilir():
    old = sec.create_token(USER, now=time.time() - sec.TOKEN_TTL_S - 10)
    with pytest.raises(jwt.ExpiredSignatureError):
        sec.decode_token(old)
    token = sec.create_token(USER)
    head, body, sig = token.split(".")
    with pytest.raises(jwt.PyJWTError):
        sec.decode_token(f"{head}.{body}.{sig[::-1]}")
    forged = jwt.encode({"sub": "1", "role": "sistem_yoneticisi", "iat": 1, "exp": 9e9}, "baska-anahtar" * 4)
    with pytest.raises(jwt.PyJWTError):
        sec.decode_token(forged)


def test_varsayilan_anahtarla_calismaz(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "BUNU_DEGISTIRIN_en_az_32_karakterlik_rastgele_bir_deger")
    with pytest.raises(RuntimeError):
        sec.create_token(USER)


def test_rol_yetkileri():
    assert sec.allowed("makine_muhendisi", "makine_yonet")
    assert not sec.allowed("makine_muhendisi", "kullanici_yonet")
    assert not sec.allowed("operator", "makine_yonet")
    assert not sec.allowed("isletme_yoneticisi", "makine_yonet")
    assert all(sec.allowed("sistem_yoneticisi", p) for p in sec.PERMISSIONS)


def test_giris_deneme_siniri():
    lim = sec.LoginLimiter(max_failures=3, window_s=60)
    for t in range(3):
        assert not lim.blocked("1.2.3.4", now=t)
        lim.fail("1.2.3.4", now=t)
    assert lim.blocked("1.2.3.4", now=10)
    assert not lim.blocked("5.6.7.8", now=10)
    assert not lim.blocked("1.2.3.4", now=100)   # pencere doldu


def test_alarm_yetkileri():
    # FR-09: operatör ve mühendis onaylar; FR-10: eşikleri mühendis belirler
    assert sec.allowed("operator", "alarm_onayla") and not sec.allowed("operator", "alarm_kurali")
    assert sec.allowed("makine_muhendisi", "alarm_kurali")
    assert not sec.allowed("isletme_yoneticisi", "alarm_onayla")


def test_giris_siniri_bos_kayitlari_siler():
    # Farklı adreslerden gelen tek tük hatalar pencere dolunca bellekten silinir
    lim = sec.LoginLimiter(max_failures=3, window_s=60)
    for i in range(100):
        lim.fail(f"10.0.0.{i}", now=0)
    assert len(lim) == 100
    for i in range(100):
        assert not lim.blocked(f"10.0.0.{i}", now=120)
    assert len(lim) == 0
    lim.fail("10.0.0.1", now=130)
    assert len(lim) == 1 and not lim.blocked("10.0.0.1", now=130)


def test_belirtecte_iptal_icin_jti_ve_iat_var():
    import time
    now = int(time.time())
    claims = sec.decode_token(sec.create_token({"id": 7, "email": "a@b.c", "role_id": "operator"}, now=now))
    assert claims["iat"] == now and len(claims["jti"]) == 16
    other = sec.decode_token(sec.create_token({"id": 7, "email": "a@b.c", "role_id": "operator"}, now=now))
    assert other["jti"] != claims["jti"]                  # çıkışta yalnızca o oturum iptal edilir
