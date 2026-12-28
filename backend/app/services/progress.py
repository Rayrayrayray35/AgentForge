"""Short-lived progress owned by one authenticated request, never persisted."""

import threading
from contextvars import ContextVar
from time import monotonic

from fastapi import APIRouter, HTTPException, Request

router = APIRouter(prefix="/progress", tags=["progress"])


class Activity:
    def __init__(self):
        self.lock = threading.Lock()
        self.started = monotonic()
        self.steps = ["等待执行"]
        self.cancelled = False
        self.sealed = False

    def advance(self, label, *, seal=False):
        with self.lock:
            if self.cancelled:
                return False
            self.steps.append(label)
            self.sealed = seal
            return True

    def read(self, cancel=False):
        with self.lock:
            if cancel and not self.sealed:
                self.cancelled = True
            return {
                "steps": self.steps.copy(),
                "elapsed": round(monotonic() - self.started, 1),
                "cancelled": self.cancelled,
                "sealed": self.sealed,
            }


current: ContextVar[Activity | None] = ContextVar("activity", default=None)
active: dict[tuple[str, str], Activity] = {}


def key(request: Request, task: str):
    return request.headers.get("X-Auth-Token", ""), task


@router.get("/{task}")
@router.post("/{task}/cancel")
async def status(task: str, request: Request):
    activity = active.get(key(request, task))
    if not activity:
        raise HTTPException(404, "本次操作已结束或不存在")
    return activity.read(cancel=request.method == "POST")
