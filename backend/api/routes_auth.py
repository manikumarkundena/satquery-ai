"""Authentication, session management, preferences, and account deletion routes."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Cookie, Depends, HTTPException, Response
from pydantic import BaseModel, Field

from backend.db.database import db_session
from backend.db.models import UserORM, UserSessionORM
from backend.services.repository import claim_anonymous_analyses
from backend.services.auth_service import (
    _hash_token,
    authenticate_user,
    clear_auth_cookies,
    create_user_account,
    delete_user_account,
    get_optional_user,
    issue_session,
    require_authenticated_user,
    require_csrf,
    revoke_session,
    verify_password,
)

router = APIRouter(prefix="/auth", tags=["auth"])


class RegisterRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=255)
    display_name: str = Field(default="", max_length=120)
    password: str = Field(..., min_length=8, max_length=128)


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=255)
    password: str = Field(..., min_length=1, max_length=128)


class PreferencesUpdateRequest(BaseModel):
    display_name: str | None = Field(default=None, max_length=120)
    preferences: dict[str, Any] = Field(default_factory=dict)


class DeleteAccountRequest(BaseModel):
    password: str = Field(..., min_length=1, max_length=128)


class ClaimWorkRequest(BaseModel):
    analysis_ids: list[str] = Field(default_factory=list, max_length=50)


def _user_payload(user: UserORM, csrf_token: str | None = None) -> dict[str, Any]:
    try:
        prefs = json.loads(user.preferences_json or "{}")
    except Exception:
        prefs = {}
    return {
        "authenticated": True,
        "user_id": user.user_id,
        "email": user.email,
        "display_name": user.display_name,
        "preferences": prefs,
        "csrf_token": csrf_token,
        "created_at": user.created_at.isoformat() if user.created_at else None,
    }


@router.post("/register", status_code=201)
def register(
    request: RegisterRequest,
    response: Response,
    satquery_session: str | None = Cookie(default=None),
) -> dict[str, Any]:
    if satquery_session:
        revoke_session(satquery_session)
    try:
        user = create_user_account(request.email, request.display_name, request.password)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    csrf = issue_session(response, user.user_id)
    return _user_payload(user, csrf)


@router.post("/login")
def login(
    request: LoginRequest,
    response: Response,
    satquery_session: str | None = Cookie(default=None),
) -> dict[str, Any]:
    user = authenticate_user(request.email, request.password)
    if user is None:
        raise HTTPException(status_code=401, detail="Invalid email or password.")
    if satquery_session:
        revoke_session(satquery_session)
    csrf = issue_session(response, user.user_id)
    return _user_payload(user, csrf)


@router.post("/claim-work")
def claim_anonymous_work(
    body: ClaimWorkRequest,
    satquery_anon_sid: str | None = Cookie(default=None),
    auth: tuple[UserORM, UserSessionORM] = Depends(require_authenticated_user),
    _: None = Depends(require_csrf),
) -> dict[str, Any]:
    """Transfer eligible anonymous analyses created by this browser's anonymous session."""
    if not satquery_anon_sid:
        raise HTTPException(
            status_code=403,
            detail="Anonymous session cookie required to claim anonymous work.",
        )
    user, _ = auth
    anon_hash = _hash_token(satquery_anon_sid)
    claimed_count = claim_anonymous_analyses(body.analysis_ids, user.user_id, anon_hash)
    return {"claimed_count": claimed_count}


@router.post("/logout")
def logout(
    response: Response,
    satquery_session: str | None = Cookie(default=None),
) -> dict[str, Any]:
    revoke_session(satquery_session)
    clear_auth_cookies(response)
    return {"authenticated": False, "logged_out": True}


@router.get("/me")
def get_me(
    auth: tuple[UserORM, UserSessionORM] | None = Depends(get_optional_user),
) -> dict[str, Any]:
    if auth is None:
        return {"authenticated": False}
    user, sess = auth
    return _user_payload(user, sess.csrf_token)


@router.patch("/preferences")
def update_preferences(
    request: PreferencesUpdateRequest,
    auth: tuple[UserORM, UserSessionORM] = Depends(require_csrf),
) -> dict[str, Any]:
    user, sess = auth
    with db_session() as s:
        u = s.query(UserORM).filter(UserORM.user_id == user.user_id).first()
        if u is None:
            raise HTTPException(status_code=404, detail="User not found.")
        if request.display_name is not None and request.display_name.strip():
            u.display_name = request.display_name.strip()
        try:
            cur = json.loads(u.preferences_json or "{}")
        except Exception:
            cur = {}
        cur.update(request.preferences)
        u.preferences_json = json.dumps(cur)
        return _user_payload(u, sess.csrf_token)


@router.delete("/account")
def delete_account(
    request: DeleteAccountRequest,
    response: Response,
    auth: tuple[UserORM, UserSessionORM] = Depends(require_csrf),
) -> dict[str, Any]:
    user, _ = auth
    if not verify_password(user.password_hash, request.password):
        raise HTTPException(status_code=403, detail="Password confirmation failed.")
    delete_user_account(user.user_id)
    clear_auth_cookies(response)
    return {"deleted": True}
