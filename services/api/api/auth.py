"""Kullanıcı girişi ve rol tabanlı yetkilendirme (FR-12, NFR-04).

Belirteç (JWT) tarayıcıda httpOnly + SameSite=Strict çerezde tutulur: JavaScript okuyamaz (XSS'e karşı),
başka sitelerden gelen isteklerle gönderilmez (CSRF'ye karşı) ve WebSocket bağlantısına kendiliğinden eklenir.
Swagger (/docs) aynı çerezi kullanır: önce /auth/login'i orada çalıştırmak yeterli.
Sunucudan sunucuya istemciler için 'Authorization: Bearer <belirteç>' başlığı da kabul edilir.
"""
from __future__ import annotations

import logging
import os

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, Response, WebSocket
from pydantic import BaseModel, Field

from .db import audit, fetch_one, pool
from .security import (COOKIE_NAME, PERMISSIONS, ROLES, TOKEN_TTL_S, LoginLimiter, allowed, create_token,
                       decode_token, hash_password, validate_password, verify_password)

log = logging.getLogger("api.auth")
router = APIRouter(prefix="/api/v1/auth", tags=["kimlik"])
limiter = LoginLimiter()
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "false").lower() == "true"   # HTTPS'te true olmalı

USER_SQL = "SELECT id, email, full_name, role_id, is_active, password_hash FROM users WHERE id = %s"


def public_user(u: dict) -> dict:
    return {"id": u["id"], "email": u["email"], "full_name": u["full_name"], "role": u["role_id"],
            "role_name": ROLES.get(u["role_id"], u["role_id"]),
            "permissions": [p for p in PERMISSIONS if allowed(u["role_id"], p)]}


def _token_from(headers, cookies) -> str | None:
    auth = headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return cookies.get(COOKIE_NAME)


async def _user_from_token(token: str | None) -> dict | None:
    if not token:
        return None
    try:
        claims = decode_token(token)
    except jwt.PyJWTError:
        return None
    # Rol ve etkinlik her istekte veritabanından okunur: pasifleştirilen kullanıcı hemen erişimini kaybeder.
    user = await fetch_one(USER_SQL, (int(claims["sub"]),))
    return user if user and user["is_active"] else None


async def current_user(request: Request) -> dict:
    user = await _user_from_token(_token_from(request.headers, request.cookies))
    if user is None:
        raise HTTPException(401, "Oturum açmanız gerekiyor", headers={"WWW-Authenticate": "Bearer"})
    return user


async def websocket_user(ws: WebSocket) -> dict | None:
    return await _user_from_token(_token_from(ws.headers, ws.cookies))


def require(permission: str):
    async def dependency(user: dict = Depends(current_user)) -> dict:
        if not allowed(user["role_id"], permission):
            raise HTTPException(403, "Bu işlem için yetkiniz yok")
        return user
    return dependency


# ------------------------------------------------------------------------------------ uçlar
class LoginIn(BaseModel):
    email: str = Field(min_length=3, max_length=200)
    password: str = Field(min_length=1, max_length=200)


class PasswordChangeIn(BaseModel):
    current_password: str
    new_password: str = Field(max_length=200)


@router.post("/login")
async def login(body: LoginIn, request: Request, response: Response):
    key = request.client.host if request.client else "?"
    if limiter.blocked(key):
        raise HTTPException(429, "Çok fazla başarısız deneme; birkaç dakika sonra tekrar deneyin")
    user = await fetch_one(
        "SELECT id, email, full_name, role_id, is_active, password_hash FROM users WHERE lower(email) = lower(%s)",
        (body.email.strip(),))
    ok = verify_password(body.password, user["password_hash"] if user else None)
    if not ok or not user["is_active"]:
        limiter.fail(key)
        raise HTTPException(401, "E-posta veya parola hatalı")
    limiter.reset(key)
    async with pool.connection() as conn, conn.transaction():
        await conn.execute("UPDATE users SET last_login_at = now() WHERE id = %s", (user["id"],))
        await audit(conn, user, "giris", "kullanici", str(user["id"]))
    token = create_token(user)
    response.set_cookie(COOKIE_NAME, token, max_age=TOKEN_TTL_S, httponly=True, samesite="strict",
                        secure=COOKIE_SECURE, path="/")
    # Belirteç gövdede döndürülmez (JavaScript'e açılmasın); tarayıcı ve Swagger çerezi kullanır.
    return {"user": public_user(user)}


@router.post("/logout")
async def logout(response: Response):
    response.delete_cookie(COOKIE_NAME, path="/")
    return {"durum": "cikis yapildi"}


@router.get("/me")
async def me(user: dict = Depends(current_user)):
    return public_user(user)


@router.post("/password")
async def change_password(body: PasswordChangeIn, user: dict = Depends(current_user)):
    if not verify_password(body.current_password, user["password_hash"]):
        raise HTTPException(400, "Mevcut parola hatalı")
    try:
        validate_password(body.new_password)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    async with pool.connection() as conn, conn.transaction():
        await conn.execute("UPDATE users SET password_hash = %s WHERE id = %s",
                           (hash_password(body.new_password), user["id"]))
        await audit(conn, user, "parola", "kullanici", str(user["id"]))
    return {"durum": "parola degistirildi"}


async def ensure_first_admin() -> None:
    """Hiç kullanıcı yoksa .env'deki bilgilerle ilk sistem yöneticisini oluşturur."""
    if await fetch_one("SELECT 1 AS x FROM users LIMIT 1"):
        return
    email, password = os.getenv("ILK_YONETICI_EMAIL"), os.getenv("ILK_YONETICI_PAROLA")
    if not email or not password:
        log.warning("Hiç kullanıcı yok ve ILK_YONETICI_EMAIL/ILK_YONETICI_PAROLA tanımlı değil: giriş yapılamaz")
        return
    validate_password(password)
    async with pool.connection() as conn, conn.transaction():
        await conn.execute(
            "INSERT INTO users (email, full_name, password_hash, role_id) VALUES (%s, %s, %s, 'sistem_yoneticisi')",
            (email, "Sistem Yöneticisi", hash_password(password)))
    log.info("İlk sistem yöneticisi oluşturuldu: %s", email)
