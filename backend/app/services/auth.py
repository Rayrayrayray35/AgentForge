from __future__ import annotations

import os
import secrets
import threading
from typing import Any

ROLE_LABELS = {
    "owner": "普通用户",
    "approver": "审批人员",
    "admin": "系统管理员",
}

DEMO_USERS: dict[str, dict[str, str]] = {
    "owner": {"password": "owner123", "role": "owner", "name": "普通用户"},
    "approver": {"password": "approver123", "role": "approver", "name": "审批人员"},
    "admin": {"password": "admin123", "role": "admin", "name": "系统管理员"},
}

ROLE_PERMISSIONS: dict[str, set[str]] = {
    "owner": {"view", "spec:write", "run:create", "run:retry"},
    "approver": {"view", "approval:decide"},
    "admin": {
        "view",
        "spec:write",
        "run:create",
        "run:retry",
        "approval:decide",
        "system:admin",
        "model:admin",
        "schedule:admin",
    },
}

_sessions: dict[str, str] = {}
_lock = threading.Lock()


def auth_required() -> bool:
    return os.getenv("AGENTFORGE_REQUIRE_AUTH", "").strip().lower() in {"1", "true", "yes", "on"}


def public_user(username: str) -> dict[str, Any]:
    record = DEMO_USERS[username]
    role = record["role"]
    return {
        "username": username,
        "name": record["name"],
        "role": role,
        "role_label": ROLE_LABELS.get(role, role),
        "permissions": sorted(ROLE_PERMISSIONS.get(role, set())),
    }


def dev_user() -> dict[str, Any]:
    return public_user("admin") | {"dev": True}


def login(username: str, password: str) -> tuple[str, dict[str, Any]]:
    record = DEMO_USERS.get(username)
    if record is None or record["password"] != password:
        raise ValueError("用户名或密码错误")
    token = secrets.token_urlsafe(24)
    with _lock:
        _sessions[token] = username
    return token, public_user(username)


def logout(token: str | None) -> None:
    if not token:
        return
    with _lock:
        _sessions.pop(token, None)


def user_for_token(token: str | None) -> dict[str, Any] | None:
    if not token:
        return None
    with _lock:
        username = _sessions.get(token)
    if username is None:
        return None
    return public_user(username)


def has_permission(user: dict[str, Any], permission: str | None) -> bool:
    if permission is None:
        return True
    if user.get("role") == "admin":
        return True
    return permission in set(user.get("permissions", []))


def permission_for(method: str, path: str) -> str | None:
    """Map an API request to a permission; None means any authenticated role."""

    if path.startswith("/api/auth"):
        return None
    if path.startswith("/api/system"):
        if method in {"POST", "PUT", "PATCH", "DELETE"}:
            return "system:admin"
        return "view"
    if path.startswith("/api/model"):
        return "model:admin" if method in {"POST", "PUT", "PATCH", "DELETE"} else "view"
    if path == "/api/workspace/schedule" and method == "POST":
        return "schedule:admin"
    if path.startswith("/api/specs"):
        return "view" if method == "GET" else "spec:write"
    if path.startswith("/api/runs"):
        if method == "GET":
            return "view"
        if path.endswith("/retry"):
            return "run:retry"
        return "run:create"
    if path.startswith("/api/approvals"):
        if method == "GET":
            return "view"
        return "approval:decide"
    if path.startswith("/api/workspace"):
        return "view"
    return "view"
