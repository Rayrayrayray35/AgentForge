# AgentForge Backend

FastAPI / Python 3.12 skeleton for the AgentForge studio.

## Run

```bash
python -m venv .venv
. .venv/bin/activate
pip install -e ".[dev]"
uvicorn app.main:app --reload
```

Open `http://127.0.0.1:8000/docs`.

## Layout

- `app/api/routes/`: HTTP surface (`specs`, `runs`, `approvals`, `health`)
- `app/models/schemas.py`: Pydantic schemas and enums
- `app/services/builder.py`: design-time spec drafting
- `app/services/validator.py`: spec validation
- `app/services/orchestrator.py`: bounded run loop
- `app/services/scheduler.py`: scheduler / idempotency key
- `app/services/policy.py`: outbound policy decision
- `app/services/audit.py`: append-only audit event interface
- `app/tools/catalogue.py`: closed six-tool catalogue
- `app/tools/gateway.py`: typed tool gateway

## Status

This is a framework, not a complete implementation. Routes use in-memory stores for now; persistence, auth, queue and real tool adapters are tracked in Issues.
