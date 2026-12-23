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
- `app/services/orchestrator.py`: bounded run loop (8 steps / 6 tool calls / 2 retries / 180s)
- `app/services/scheduler.py`: cron scheduler, leader lock, slot idempotency, in-memory/Redis queue
- `app/services/policy.py`: outbound policy decision (autonomy, recipient, blocked domains, PII, budget)
- `app/services/audit.py`: append-only audit events, cost ledger and trace store
- `app/services/delivery.py`: single-use 24h approvals and exactly-once delivery with retries
- `app/services/worker.py`: queue consumer that updates run state and audit
- `app/services/runtime.py`: wires runtime components and exposes run/approval/trace operations
- `app/services/clock.py`: UTC clock helpers
- `app/tools/catalogue.py`: closed six-tool catalogue
- `app/tools/gateway.py`: typed tool gateway with validation, approval gate, rate limits and timeouts
- `app/tools/ssrf.py`: SSRF URL/DNS guard
- `app/tools/errors.py`: typed tool and policy errors

## Status

The desktop launcher enables single-process SQLite checkpoints. Plain uvicorn uses volatile stores. Authentication and external adapters remain future work. See ../docs/api-contract.md. The runtime workstream implements scheduling, bounded orchestration, the six-tool gateway, policy checks, approvals/delivery, and append-only audit/cost/trace records.

Run tests with `pytest -q` and lint with `ruff check app tests`.
