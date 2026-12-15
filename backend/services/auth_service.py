"""Backend-managed authentication using Argon2id and HttpOnly opaque sessions."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
import secrets
import uuid

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from fastapi import Cookie, Depends, Header, HTTPException, Request, Response

from backend.core.config import get_settings
from backend.db.database import db_session
from backend.db.models import SavedRegionORM, UserORM, UserSessionORM

SESSION_COOKIE_NAME = "satquery_session"
CSRF_COOKIE_NAME = "satquery_csrf"
SESSION_TTL_DAYS = 7

_ph = PasswordHasher()


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def hash_password(password: str) -> str:
    return _ph.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _ph.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def _set_auth_cookies(response: Response, raw_token: str, csrf_token: str) -> None:
    cfg = get_settings()
    secure_cookie = cfg.environment == "production"
    max_age = SESSION_TTL_DAYS * 86400
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=raw_token,
        httponly=True,
        samesite="lax",
        secure=secure_cookie,
        max_age=max_age,
        path="/",
    )
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=csrf_token,
        httponly=False,
        samesite="lax",
        secure=secure_cookie,
        max_age=max_age,
        path="/",
    )


def clear_auth_cookies(response: Response) -> None:
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
    response.delete_cookie(key=CSRF_COOKIE_NAME, path="/")


def create_user_account(email: str, display_name: str, password: str) -> UserORM:
    norm_email = email.strip().lower()
    if len(password) < 8:
        raise ValueError("Password must be at least 8 characters.")
    if not norm_email or "@" not in norm_email:
        raise ValueError("A valid email address is required.")

    with db_session() as s:
        existing = s.query(UserORM).filter(UserORM.email == norm_email).first()
        if existing is not None:
            raise ValueError("An account with this email already exists.")
        user = UserORM(
            user_id=f"usr_{uuid.uuid4().hex[:12]}",
            email=norm_email,
            display_name=display_name.strip() or norm_email.split("@")[0],
            password_hash=hash_password(password),
            preferences_json=json.dumps({"default_mode": "explore", "default_basemap": "satellite"}),
            is_active=True,
        )
        s.add(user)
        return user


def authenticate_user(email: str, password: str) -> UserORM | None:
    norm_email = email.strip().lower()
    with db_session() as s:
        user = s.query(UserORM).filter(UserORM.email == norm_email, UserORM.is_active == True).first()  # noqa: E712
        if user is None or not verify_password(user.password_hash, password):
            return None
        if _ph.check_needs_rehash(user.password_hash):
            user.password_hash = hash_password(password)
        return user


def issue_session(response: Response, user_id: str) -> str:
    raw_token = secrets.token_urlsafe(32)
    csrf_token = secrets.token_urlsafe(24)
    now = _utcnow()
    with db_session() as s:
        sess = UserSessionORM(
            session_id=f"ses_{uuid.uuid4().hex[:12]}",
            user_id=user_id,
            token_hash=_hash_token(raw_token),
            csrf_token=csrf_token,
            expires_at=now + timedelta(days=SESSION_TTL_DAYS),
        )
        s.add(sess)
    _set_auth_cookies(response, raw_token, csrf_token)
    return csrf_token


def revoke_session(raw_token: str | None) -> None:
    if not raw_token:
        return
    th = _hash_token(raw_token)
    with db_session() as s:
        sess = s.query(UserSessionORM).filter(UserSessionORM.token_hash == th).first()
        if sess is not None and sess.revoked_at is None:
            sess.revoked_at = _utcnow()


def get_optional_user(
    satquery_session: str | None = Cookie(default=None),
) -> tuple[UserORM, UserSessionORM] | None:
    if not satquery_session:
        return None
    th = _hash_token(satquery_session)
    now = _utcnow()
    with db_session() as s:
        sess = (
            s.query(UserSessionORM)
            .filter(UserSessionORM.token_hash == th, UserSessionORM.revoked_at.is_(None))
            .first()
        )
        if sess is None:
            return None
        exp = sess.expires_at
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
        if exp <= now:
            return None
        user = (
            s.query(UserORM)
            .filter(UserORM.user_id == sess.user_id, UserORM.is_active == True)  # noqa: E712
            .first()
        )
        if user is None:
            return None
        return user, sess


def require_authenticated_user(
    auth: tuple[UserORM, UserSessionORM] | None = Depends(get_optional_user),
) -> tuple[UserORM, UserSessionORM]:
    if auth is None:
        raise HTTPException(status_code=401, detail="Authentication required.")
    return auth


def require_csrf(
    request: Request,
    x_csrf_token: str | None = Header(default=None),
    auth: tuple[UserORM, UserSessionORM] = Depends(require_authenticated_user),
) -> tuple[UserORM, UserSessionORM]:
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        _, sess = auth
        if not x_csrf_token or not secrets.compare_digest(x_csrf_token, sess.csrf_token):
            raise HTTPException(status_code=403, detail="Invalid or missing CSRF token.")
    return auth


def delete_user_account(user_id: str) -> None:
    with db_session() as s:
        s.query(SavedRegionORM).filter(SavedRegionORM.user_id == user_id).delete()
        s.query(UserSessionORM).filter(UserSessionORM.user_id == user_id).delete()
        s.query(UserORM).filter(UserORM.user_id == user_id).delete()
