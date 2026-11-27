"""Read-only verification of the autonomous GPT1/GPT2 delivery run.

Reads the durable chain, assignment, dispatch, capability and command rows of
one admitted chain and proves that every delivery was made by the runtime's
own chain coordinator. Nothing is started, sent, granted or changed here.
Only the scoped task results and their digests leave the host.
"""
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
from contextlib import closing
from hashlib import sha256

CORE = "0e04af007375d82daf8f7d3b36c71abb0c784e0b"
VERSION = "0.3.71a0"
ROOT = Path("/opt/ai-agent-engine")
APP = ROOT / "web18-mcp"
STATE = Path("/var/lib/ai-agent-engine/web18-mcp")
OWNER_ID = "vl-ktk"
PROJECT_ID = "ai-agent-engine"
EXCERPT = 600


def rows(query, params=()):
    with closing(sqlite3.connect((STATE / "tasks.sqlite").resolve().as_uri() +
                                 "?mode=ro", uri=True, timeout=5)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        if db.execute("PRAGMA quick_check").fetchone() != ("ok",):
            raise RuntimeError("OWNER_DB_INTEGRITY_HOLD")
        return db.execute(query, params).fetchall()


def excerpt(value):
    if type(value) is not str:
        return ""
    text = " ".join(value.split())
    return text[:EXCERPT] + ("..." if len(text) > EXCERPT else "")


def main():
    request = os.environ.get("AE_REQUEST_ID", "")
    if (os.geteuid() != 0 or not re.fullmatch("[0-9a-f]{40}",
            os.environ.get("AE_EXPECTED_CURRENT", ""))
            or not re.fullmatch("[0-9a-f]{32}", request)):
        raise RuntimeError("OWNER_ADMIN_REQUEST_REQUIRED")
    if os.readlink(ROOT / "current") != "releases/" + CORE:
        raise RuntimeError("CORE_CHANGED_HOLD")
    chain_id = os.environ.get("AE_CHAIN_ID", "")
    if not re.fullmatch("chain_[0-9a-f]{32}", chain_id):
        # The chain id is derived from the acceptance request id. The owner
        # administrative request carries no parameters, so the newest chain
        # admitted for exactly this planner/executor scope is selected.
        candidates = rows("SELECT chain_id,spec_json FROM ae_task_chains "
                          "WHERE owner_id=? AND project_id=? ORDER BY rowid DESC",
                          (OWNER_ID, PROJECT_ID))
        for candidate, spec_json in candidates:
            spec = json.loads(spec_json)
            if (spec.get("planner_id") == "gpt1"
                    and spec.get("executor_id") == "gpt2"
                    and spec.get("max_cycles") == 3):
                chain_id = candidate
                break
        if not re.fullmatch("chain_[0-9a-f]{32}", chain_id):
            raise RuntimeError("CHAIN_NOT_FOUND")
    record = rows("SELECT spec_json,spec_sha256 FROM ae_task_chains "
                  "WHERE owner_id=? AND project_id=? AND chain_id=?",
                  (OWNER_ID, PROJECT_ID, chain_id))
    if not record:
        raise RuntimeError("CHAIN_NOT_FOUND")
    spec_json, spec_sha256 = record[0]
    spec = json.loads(spec_json)
    if spec["max_cycles"] != 3:
        raise RuntimeError("CHAIN_CYCLE_COUNT_HOLD")
    assignments = rows("SELECT task_id,sender_id,recipient_id,request_id "
                       "FROM ae_task_assignments WHERE owner_id=? AND project_id=? "
                       "AND request_id LIKE ?",
                       (OWNER_ID, PROJECT_ID, chain_id + "-%"))
    if not assignments:
        raise RuntimeError("CHAIN_ASSIGNMENTS_MISSING")
    # The owner mandate records the browser task that owns the dispatch
    # journal. The command log is keyed by that browser task, not by a chain task.
    mandate = json.loads((STATE / "chain-delivery-approval.json").read_text(
        encoding="utf-8"))
    browser_task_id = mandate["browser_task_id"]
    journal = {row[0]: row for row in rows(
        "SELECT operation_id,command,outcome FROM web18_commands WHERE task_id=? "
        "AND command='_dispatch_capability_task'", (browser_task_id,))}
    cycles = []
    automatic = 0
    manual = 0
    for task_id, sender, recipient, request_id in assignments:
        dispatch = rows("SELECT recipient_id,route_revision,generation,status "
                        "FROM ae_capability_dispatch WHERE owner_id=? AND project_id=? "
                        "AND task_id=?", (OWNER_ID, PROJECT_ID, task_id))
        capability = rows("SELECT agent_id,result_kind,result_body,completed_at "
                          "FROM ae_task_capabilities WHERE owner_id=? AND project_id=? "
                          "AND task_id=?", (OWNER_ID, PROJECT_ID, task_id))
        expected = "chain_" + sha256((chain_id + ":" + task_id).encode()).hexdigest()
        entry = journal.get(expected)
        chain_driven = entry is not None and entry[2] == "returned"
        if chain_driven:
            automatic += 1
        elif dispatch:
            manual += 1
        cycles.append({
            "step": request_id.split("-")[-1].upper(),
            "task_id": task_id,
            "from_agent": sender,
            "to_agent": recipient,
            "dispatched": bool(dispatch),
            "dispatch_status": dispatch[0][3] if dispatch else None,
            "route_revision": dispatch[0][1] if dispatch else None,
            "result_kind": capability[0][1] if capability else None,
            "result_sha256": sha256(capability[0][2].encode()).hexdigest() if capability and capability[0][2] else None,
            "result_excerpt": excerpt(capability[0][2]) if capability else "",
            "chain_driven_operation": chain_driven,
        })
    order = {"PLANNING": 0, "EXECUTION": 1, "REVIEW": 2}
    cycles.sort(key=lambda item: (order.get(item["step"], 9), item["task_id"]))
    executions = [item for item in cycles if item["step"] == "EXECUTION"]
    reviews = [item for item in cycles if item["step"] == "REVIEW"]
    report = {
        "status": "VERIFIED",
        "chain_id": chain_id,
        "planner": spec["planner_id"],
        "executor": spec["executor_id"],
        "max_cycles": spec["max_cycles"],
        "chain_expires_at": float(spec["expires_at"]),
        "assignment_count": len(cycles),
        "execution_count": len(executions),
        "review_count": len(reviews),
        "automatic_dispatches": automatic,
        "non_chain_dispatches": manual,
        "cycles": cycles,
    }
    if automatic == 0 or manual != 0:
        report["status"] = "NOT_AUTOMATIC"
    if len(executions) < 3:
        report["status"] = "CYCLES_INCOMPLETE"
    evidence = Path(os.environ["AE_EVIDENCE"]) / "autonomous-verification.json"
    evidence.write_text(json.dumps(report, sort_keys=True))
    print("AUTONOMOUS_DELIVERY_VERIFY " + json.dumps(report, sort_keys=True),
          flush=True)
    if report["status"] != "VERIFIED":
        raise SystemExit(1)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        code = str(exc)
        print("AUTONOMOUS_DELIVERY_VERIFY HOLD_" + (
            code if re.fullmatch("[A-Z0-9_]{1,120}", code) else type(exc).__name__),
            flush=True)
        raise SystemExit(1) from None
