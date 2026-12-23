"""Single-process desktop checkpoint, with separate append-only audit and cost rows."""

import json
import sqlite3
from pathlib import Path

from fastapi.encoders import jsonable_encoder

from app.api.routes import specs
from app.models.schemas import AgentSpec, Approval, Run, ToolName
from app.services.runtime import Runtime, set_runtime
from app.services.scheduler import QueueMessage


class Store:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS checkpoint (
                id INTEGER PRIMARY KEY CHECK (id=1), payload TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS audit (
                seq INTEGER PRIMARY KEY, trace_id TEXT, payload TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS ledger (
                seq INTEGER PRIMARY KEY, trace_id TEXT, payload TEXT NOT NULL);
        """)
        self.audit_count = self.cost_count = 0

    def save(self, rt: Runtime):
        payload = {
            "schema": 1,
            "current": specs._store,
            "versions": specs._versions,
            "runs": rt.runs,
            "approvals": rt.approvals._approvals,
            "contexts": rt.approvals._contexts,
            "traces": rt.trace_store._traces,
            "snapshots": rt.orchestrator._snapshots,
            "seen": list(rt.queue._seen),
            "pending": [m.to_json() for m in rt.queue._messages],
            "scheduled": rt.schedule_enabled,
            "model_config": rt.model_config,
        }
        events = rt.audit._events
        entries = rt.cost_ledger._entries
        with self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO checkpoint VALUES (1, ?)",
                (json.dumps(jsonable_encoder(payload), ensure_ascii=False),),
            )
            self.db.executemany(
                "INSERT INTO audit(trace_id,payload) VALUES (?,?)",
                [(e["trace_id"], json.dumps(e)) for e in events[self.audit_count :]],
            )
            self.db.executemany(
                "INSERT INTO ledger(trace_id,payload) VALUES (?,?)",
                [(e["trace_id"], json.dumps(e)) for e in entries[self.cost_count :]],
            )
        self.audit_count, self.cost_count = len(events), len(entries)

    def restore(self):
        rt = Runtime()
        row = self.db.execute("SELECT payload FROM checkpoint WHERE id=1").fetchone()
        specs.reset_spec_store()
        if row:
            data = json.loads(row[0])
            if data["schema"] != 1:
                raise ValueError("Unsupported local database version")
            specs._store.update(
                {k: AgentSpec.model_validate(v) for k, v in data["current"].items()}
            )
            specs._versions.update(
                {
                    k: [AgentSpec.model_validate(s) for s in versions]
                    for k, versions in data["versions"].items()
                }
            )
            rt.runs.update({k: Run.model_validate(v) for k, v in data["runs"].items()})
            rt.approvals._approvals.update(
                {k: Approval.model_validate(v) for k, v in data["approvals"].items()}
            )
            rt.approvals._contexts.update(data["contexts"])
            rt.trace_store._traces.update(data["traces"])
            rt.orchestrator._snapshots.update(data["snapshots"])
            rt.queue._seen.update(data["seen"])
            rt.queue._messages.extend(
                QueueMessage.from_dict(json.loads(m)) for m in data["pending"]
            )
            rt.schedule_enabled = data["scheduled"]
            rt.model_config.update(data.get("model_config") or {})
            for tid, trace in data["traces"].items():
                for call in trace["tool_calls"]:
                    rt.gateway.calls.append(call)
                    if call["status"] == "ok":
                        rt.gateway._counts[tid][ToolName(call["tool"])] += 1
            rt.audit._events.extend(
                json.loads(r[0]) for r in self.db.execute("SELECT payload FROM audit ORDER BY seq")
            )
            rt.cost_ledger._entries.extend(
                json.loads(r[0]) for r in self.db.execute("SELECT payload FROM ledger ORDER BY seq")
            )
        self.audit_count = len(rt.audit._events)
        self.cost_count = len(rt.cost_ledger._entries)
        set_runtime(rt)
        return rt
