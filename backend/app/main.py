import asyncio
import logging
import uuid
from contextlib import asynccontextmanager
from datetime import timedelta

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, StrictBool

from app.api.routes import approvals, auth, health, model, runs, specs, system
from app.services import progress
from app.services.auth import (
    auth_required,
    dev_user,
    has_permission,
    permission_for,
    user_for_token,
)
from app.services.budget import monthly
from app.services.clock import utcnow
from app.services.runtime import get_runtime
from app.services.storage import Store

log = logging.getLogger("uvicorn.error")


def tick(store):
    rt = get_runtime()
    before = rt.audit.count()
    rt.last_tick = utcnow()
    rt.scheduler_error = None
    rt.refresh_approvals()
    slot = utcnow().replace(second=0, microsecond=0)
    if rt.schedule_enabled and getattr(rt, "last_slot", None) != slot:
        rt.tick(slot)
        rt.last_slot = slot
    if store and rt.audit.count() != before:
        store.save(rt)


async def schedule(app, stopping):
    while not stopping.is_set():
        async with app.state.lock:
            try:
                await asyncio.to_thread(tick, app.state.store)
                app.state.scheduler_error = False
                if app.state.store and (
                    app.state.last_auto_backup is None
                    or utcnow() - app.state.last_auto_backup >= timedelta(hours=24)
                ):
                    await asyncio.to_thread(app.state.store.backup, "auto")
                    app.state.last_auto_backup = utcnow()
            except Exception as exc:
                log.exception("Local scheduler failed")
                app.state.scheduler_error = True
                if app.state.store:
                    app.state.store.restore()
                get_runtime().scheduler_error = str(exc)
        try:
            await asyncio.wait_for(stopping.wait(), timeout=10)
        except TimeoutError:
            pass


@asynccontextmanager
async def lifespan(app):
    app.state.lock = asyncio.Lock()
    path = getattr(app.state, "db_path", None)
    store = Store(path) if path else None
    app.state.store = store
    if store:
        store.restore()
        store.backup("auto")
    app.state.last_auto_backup = utcnow()
    stopping = asyncio.Event()
    task = asyncio.create_task(schedule(app, stopping))
    try:
        yield
    finally:
        stopping.set()
        await task
        if store:
            store.db.close()
        app.state.store = None


app = FastAPI(title="AgentForge API", version="0.2.0", lifespan=lifespan)
app.state.store = None
app.state.session_id = uuid.uuid4().hex
app.state.scheduler_error = False
app.state.last_auto_backup = None
app.state.lock = asyncio.Lock()


@app.middleware("http")
async def serialize_workspace(request: Request, call_next):
    path = request.url.path
    if path.startswith("/api/") and path not in {"/api/auth/login", "/api/auth/users"}:
        token = request.headers.get("X-Auth-Token")
        user = user_for_token(token) if token else None
        if user is None:
            if auth_required() or token:
                return JSONResponse({"detail": "请先登录或重新登录"}, status_code=401)
            user = dev_user()
        request.state.user = user
        permission = permission_for(request.method, path)
        if not has_permission(user, permission):
            return JSONResponse(
                {"detail": f"当前角色（{user.get('role_label', user.get('role'))}）无权执行此操作"},
                status_code=403,
            )
    if not path.startswith("/api/"):
        return await call_next(request)
    if request.method in {"POST", "PUT", "PATCH", "DELETE"} and request.headers.get("sec-fetch-site") == "cross-site":
        return JSONResponse({"detail": "Cross-site changes are disabled"}, status_code=403)
    # Read only activity state outside the workspace lock. Cancellation is cooperative.
    if path.startswith("/api/progress/") or path in {
        "/api/system/schedule-preview",
        "/api/specs/interpret",
    }:
        return await call_next(request)
    task = request.headers.get("X-Activity")
    if task and request.method == "POST" and (path == "/api/runs" or path.endswith("/dry-run")):
        try:
            task = str(uuid.UUID(task))
        except ValueError:
            return JSONResponse({"detail": "无效进度标识"}, status_code=422)
        key = progress.key(request, task)
        if key in progress.active:
            return JSONResponse({"detail": "操作正在进行"}, status_code=409)
        activity = progress.active[key] = progress.Activity()
        token = progress.current.set(activity)
        try:
            return await locked_request(request, call_next)
        finally:
            progress.current.reset(token)
            progress.active.pop(key, None)
    return await locked_request(request, call_next)


async def locked_request(request, call_next):
    async with app.state.lock:
        store = app.state.store
        count = get_runtime().audit.count()
        try:
            response = await call_next(request)
            if store and (
                request.method in {"POST", "PUT", "PATCH", "DELETE"}
                or get_runtime().audit.count() != count
            ):
                await asyncio.to_thread(store.save, get_runtime())
            return response
        except Exception:
            if store:
                store.restore()
            raise


class ScheduleSetting(BaseModel):
    enabled: StrictBool


@app.get("/api/workspace")
def workspace():
    rt = get_runtime()
    return {
        "workspace_id": (
            uuid.uuid5(uuid.NAMESPACE_URL, app.state.store.path.resolve().as_uri()).hex
            if app.state.store else app.state.session_id
        ),
        "persistent": app.state.store is not None,
        "scheduled": rt.schedule_enabled,
        "scheduler_error": app.state.scheduler_error,
        "budget": monthly(rt.orchestrator, rt.runs, utcnow()),
    }


@app.post("/api/workspace/schedule")
def change_schedule(setting: ScheduleSetting):
    rt = get_runtime()
    rt.schedule_enabled = setting.enabled
    rt.audit.emit("workspace", "schedule.changed", enabled=setting.enabled)
    return workspace()


app.include_router(progress.router, prefix="/api")
app.include_router(health.router)
app.include_router(auth.router, prefix="/api")
app.include_router(specs.router, prefix="/api")
app.include_router(runs.router, prefix="/api")
app.include_router(approvals.router, prefix="/api")
app.include_router(model.router, prefix="/api")
app.include_router(system.router, prefix="/api")
