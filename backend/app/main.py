import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, StrictBool

from app.api.routes import approvals, health, model, runs, specs
from app.services.budget import monthly
from app.services.clock import utcnow
from app.services.runtime import get_runtime
from app.services.storage import Store

log = logging.getLogger("uvicorn.error")


def tick(store):
    rt = get_runtime()
    before = rt.audit.count()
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
            except Exception:
                log.exception("Local scheduler failed")
                app.state.scheduler_error = True
                if app.state.store:
                    app.state.store.restore()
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
app.state.scheduler_error = False
app.state.lock = asyncio.Lock()


@app.middleware("http")
async def serialize_workspace(request: Request, call_next):
    if not request.url.path.startswith("/api/"):
        return await call_next(request)
    if request.method in {"POST", "PUT", "PATCH", "DELETE"} and request.headers.get("sec-fetch-site") == "cross-site":
        return JSONResponse({"detail": "Cross-site changes are disabled"}, status_code=403)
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


app.include_router(health.router)
app.include_router(specs.router, prefix="/api")
app.include_router(runs.router, prefix="/api")
app.include_router(approvals.router, prefix="/api")
app.include_router(model.router, prefix="/api")
