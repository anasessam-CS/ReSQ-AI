"""Run an isolated real HTTP benchmark; the live operation database is never opened."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
import math
import os
from pathlib import Path
import socket
import statistics
import sys
from tempfile import TemporaryDirectory
from threading import Barrier, Thread
from time import perf_counter, sleep

import httpx
import uvicorn

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def measure():
    os.environ.update(GOOGLE_API_KEY="", RESQ_ALLOW_KEY_SAVE="0", RESQ_PERSIST_STATE="0")
    import operation_store
    from web_api import app

    requests = 20
    with TemporaryDirectory(prefix="resq-load-") as directory, socket.socket() as listener:
        operation_store.STATE_FILE = Path(directory) / "operations.sqlite3"
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        url = f"http://127.0.0.1:{listener.getsockname()[1]}"
        server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False))
        thread = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            deadline = perf_counter() + 10
            while not server.started:
                if not thread.is_alive() or perf_counter() > deadline:
                    raise RuntimeError("Isolated HTTP server did not start.")
                sleep(.02)
            with httpx.Client(base_url=url, timeout=45, trust_env=False) as client:
                initial = client.get("/api/operations").raise_for_status().json()
                barrier = Barrier(requests)
                payloads = [
                    {
                        "report": f"بلاغ حمل {num}، حريق في المعادي وفيه أربعة مصابين واتنين محاصرين",
                        "location": "المعادي", "pin": [29.9602 + num / 10000, 31.2569],
                        "type": "Fire", "injured": 4, "trapped": 2, "deaths": 0,
                        "revision": initial["revision"], "idempotency_key": f"case-load-v1-{num:04d}",
                    }
                    for num in range(requests)
                ]

                def send(payload):
                    barrier.wait(timeout=10)
                    start = perf_counter()
                    response = client.post("/api/reports", json=payload)
                    latency = (perf_counter() - start) * 1000
                    return response.status_code, response.json().get("saved_incident_id"), latency

                start = perf_counter()
                with ThreadPoolExecutor(max_workers=requests) as pool:
                    first = list(pool.map(send, payloads))
                wall = (perf_counter() - start) * 1000
                with ThreadPoolExecutor(max_workers=requests) as pool:
                    replays = list(pool.map(send, payloads))
                final = client.get("/api/operations").raise_for_status().json()
            created_ids = [item[1] for item in first]
            statuses = dict(Counter(item[0] for item in first))
            assigned = [assignment["unit_id"] for plan in final["plan"] for assignment in plan["assignments"]]
            latencies = sorted(item[2] for item in first)
            result = {
                "environment": "one Uvicorn process, localhost TCP, fresh temporary SQLite, Gemini disabled for registration",
                "concurrent_requests": requests, "initial_demo_reports": len(initial["incidents"]),
                "status_counts": statuses,
                "new_unique_reports": len(final["incidents"]) - len(initial["incidents"]),
                "successful_replays": sum(a[0] == 200 and a[1] == b[1] for a, b in zip(replays, first)),
                "duplicate_unit_assignments": len(assigned) - len(set(assigned)),
                "resource_shortages": len(final["audit"]["shortages"]),
                "wall_ms": round(wall, 1), "p50_ms": round(statistics.median(latencies), 1),
                "p95_ms": round(latencies[math.ceil(.95 * requests) - 1], 1), "max_ms": round(max(latencies), 1),
            }
            assert statuses == {201: requests}, result
            assert len(set(created_ids)) == result["new_unique_reports"] == result["successful_replays"] == requests, result
            assert final["audit"]["passed"] and not result["duplicate_unit_assignments"] and not result["resource_shortages"], result
            return result
        finally:
            server.should_exit = True
            thread.join(timeout=15)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path)
    options = parser.parse_args()
    rendered = json.dumps(measure(), ensure_ascii=False, indent=2) + "\n"
    if options.output:
        options.output.write_text(rendered, encoding="utf-8")
    print(rendered, end="")
