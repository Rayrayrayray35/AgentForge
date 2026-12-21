from fastapi import FastAPI

from app.api.routes import approvals, health, runs, specs

app = FastAPI(title="AgentForge API", version="0.1.0")

app.include_router(health.router)
app.include_router(specs.router, prefix="/api")
app.include_router(runs.router, prefix="/api")
app.include_router(approvals.router, prefix="/api")
