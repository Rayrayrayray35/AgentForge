from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Header, HTTPException, Request

from app.services.auth import (
    DEMO_USERS,
    ROLE_LABELS,
    ROLE_PERMISSIONS,
    login,
    logout,
    public_user,
    user_for_token,
)

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login")
def auth_login(payload: dict[str, Any]) -> dict[str, Any]:
    username = str(payload.get("username", "")).strip()
    password = str(payload.get("password", ""))
    try:
        token, user = login(username, password)
    except ValueError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    return {"token": token, "user": user}


@router.get("/me")
def auth_me(request: Request, x_auth_token: str | None = Header(default=None)) -> dict[str, Any]:
    user = getattr(request.state, "user", None)
    if user is None:
        user = user_for_token(x_auth_token)
    if user is None:
        raise HTTPException(status_code=401, detail="未登录或会话已失效")
    return {"user": user}


@router.post("/logout")
def auth_logout(x_auth_token: str | None = Header(default=None)) -> dict[str, str]:
    logout(x_auth_token)
    return {"status": "logged_out"}


@router.get("/users")
def auth_users() -> dict[str, Any]:
    return {
        "roles": {
            key: {"label": label, "permissions": sorted(ROLE_PERMISSIONS[key])}
            for key, label in ROLE_LABELS.items()
        },
        "demo_users": [
            {"username": username, "name": item["name"], "role": item["role"]}
            for username, item in DEMO_USERS.items()
        ],
    }
