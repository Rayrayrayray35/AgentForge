"""Run from docs/sad with the backend environment. No user data or live providers."""

import csv
import json
import math
import statistics
import sys
import tempfile
from pathlib import Path
from time import perf_counter

from fastapi.testclient import TestClient

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "backend"))
from app.main import app


def post(client, path, payload=None):
    start = perf_counter()
    response = client.post("/api/" + path, json=payload or {})
    elapsed = round((perf_counter() - start) * 1000, 3)
    response.raise_for_status()
    return response.json(), elapsed


def sample(client, n):
    draft, gen = post(client, "specs/draft", {"prompt": f"Daily news topic {n}"})
    # Stable fixture with one billed read, a free diff and a billed delivery.
    draft["tools"] = ["search_web", "diff_snapshot", "send_digest"]
    spec, _ = post(client, "specs", draft)
    path = "specs/" + spec["id"]
    check, _ = post(client, path + "/validate")
    assert check["valid"]
    post(client, path + "/publish")
    run, run_ms = post(client, "runs", {"spec_id": spec["id"], "spec_version": 1})
    assert run["state"] == "awaiting_approval"
    start = perf_counter()
    approvals = client.get("/api/approvals").json()
    url = "/api/runs/" + run["id"] + "/trace"
    trace = client.get(url).json()
    preview_ms = round((perf_counter() - start) * 1000, 3)
    assert trace["approval"]["preview"] and trace["policy"]["allowed"]
    assert trace["approval"]["id"] == approvals[-1]["id"] == run["approval_id"]
    assert all(t["tool"] != "send_digest" for t in trace["tool_calls"])
    _, approve_ms = post(client, "approvals/" + run["approval_id"] + "/approve")
    final = client.get(url).json()
    assert final["state"] == "delivered" and final["delivery"]["receipt"]["message_id"]
    assert sum(t["tool"] == "send_digest" for t in final["tool_calls"]) == 1
    actual = final["cost_usd"]
    assert actual == round(sum(e["amount_usd"] for e in final["cost_entries"]), 6)
    return {
        "sample": n,
        "draft_ms": gen,
        "run_ms": run_ms,
        "preview_ms": preview_ms,
        "approve_ms": approve_ms,
        "estimate_usd": check["estimated_cost_usd"],
        "actual_usd": actual,
    }


def run():
    with tempfile.TemporaryDirectory() as folder:
        app.state.db_path = Path(folder) / "benchmark.sqlite3"
        with TestClient(app) as client:
            rows = [sample(client, n) for n in range(1, 51)]
            assert len(client.get("/api/runs").json()) == 50
            assert client.get("/api/workspace").json()["budget"]["spent"] == 1.25
    with (HERE / "evidence" / "samples.csv").open(
        "w", newline="", encoding="utf-8"
    ) as out:
        writer = csv.DictWriter(out, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
    for col in list(rows[0])[1:]:
        v = sorted(r[col] for r in rows)
        print(
            col,
            json.dumps(
                {
                    "mean": round(statistics.mean(v), 4),
                    "p95": v[math.ceil(0.95 * len(v)) - 1],
                    "p99": v[math.ceil(0.99 * len(v)) - 1],
                }
            ),
        )
    print("exact cost matches", sum(r["estimate_usd"] == r["actual_usd"] for r in rows))


if __name__ == "__main__":
    run()
