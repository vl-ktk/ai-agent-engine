"""Release the stale owner browser session of an interrupted acceptance run.

An acceptance run that was cut by the external limit of the owner admin job
leaves the owner browser task running. The next activation refuses that state,
because the isolation probe expects an idle owner session. This script ends
exactly that owner session through the stock owner MCP and verifies that the
session is idle again.

No grant is created, extended or revoked, no capability is issued, no chat is
written, no message is sent and no configuration is changed. Only the owner
session of the interrupted run is released.
"""
import json
import os
from pathlib import Path
import re
import subprocess

CORE = "0e04af007375d82daf8f7d3b36c71abb0c784e0b"
VERSION = "0.3.73a0"
# The session may be released before or after the new release is activated.
ALLOWED_VERSIONS = ("0.3.72a0", "0.3.73a0", "0.3.74a0", "0.3.75a0", "0.3.76a0", "0.3.77a0")
ROOT = Path("/opt/ai-agent-engine")
APP = ROOT / "web18-mcp"
STATE = Path("/var/lib/ai-agent-engine/web18-mcp")
UNIT = "ae-web18-browser.service"

CHILD = r'''
import asyncio, json, os
from pathlib import Path
import httpx2 as httpx
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from ai_agent_engine.browser_runtime import private_file

STATE = Path("/var/lib/ai-agent-engine/web18-mcp")
ORIGIN = "http://127.0.0.1:9381"


async def main():
    owner_token = private_file(STATE/"owner-token").decode("ascii").strip()
    headers = {"Authorization": "Bearer " + owner_token}
    report = {"released": False}
    async with httpx.AsyncClient(headers=headers, timeout=60) as http:
        async with Client(streamable_http_client(ORIGIN+"/mcp",
                                                 http_client=http)) as client:
            async def call(name, /, **arguments):
                result = await client.call_tool(name, arguments)
                if result.is_error:
                    raise RuntimeError("OWNER_TOOL_FAILED_" + name)
                text = next((x.text for x in result.content if x.type == "text"),
                            None)
                return json.loads(text) if text else None
            state = await call("browser_task_status")
            report["before"] = {key: state.get(key) for key in
                                ("status", "task_id", "task_state",
                                 "unknown_operations")}
            if state.get("status") in ("RUNNING", "HOLD"):
                if state.get("unknown_operations"):
                    # An uncertain delivery must never lose its evidence.
                    raise RuntimeError("UNKNOWN_OPERATIONS_HOLD")
                await call("browser_task_end")
                report["released"] = True
            after = await call("browser_task_status")
            report["after"] = {key: after.get(key) for key in
                               ("status", "task_id", "task_state",
                                "unknown_operations")}
            print("OWNER_SESSION_STATE " + json.dumps(report, sort_keys=True),
                  flush=True)
            if after.get("status") != "IDLE" or after.get("task_id") is not None:
                raise RuntimeError("OWNER_SESSION_NOT_RELEASED")
    report["owner_session_idle"] = True
    print("OWNER_SESSION_RELEASED " + json.dumps(report, sort_keys=True))
asyncio.run(main())
'''


def main():
    request = os.environ.get("AE_REQUEST_ID", "")
    if (os.geteuid() != 0 or not re.fullmatch("[0-9a-f]{40}",
            os.environ.get("AE_EXPECTED_CURRENT", ""))
            or not re.fullmatch("[0-9a-f]{32}", request)):
        raise RuntimeError("OWNER_ADMIN_REQUEST_REQUIRED")
    if os.readlink(ROOT / "current") != "releases/" + CORE:
        raise RuntimeError("CORE_CHANGED_HOLD")
    interpreter = APP / "current" / "venv/bin/python"
    version = subprocess.run([str(interpreter), "-I", "-c",
        "from importlib.metadata import version; print(version('ai-agent-engine'))"],
        capture_output=True, timeout=60, check=True).stdout.decode().strip()
    if version not in ALLOWED_VERSIONS:
        raise RuntimeError("ADDON_VERSION_HOLD")
    unit = subprocess.run(["/usr/bin/systemctl", "show", UNIT, "--no-pager",
        "--property=ActiveState"], capture_output=True, text=True,
        timeout=20, check=True).stdout
    fields = dict(line.split("=", 1) for line in unit.splitlines() if "=" in line)
    if fields.get("ActiveState") != "active":
        raise RuntimeError("BROWSER_SERVICE_HOLD")
    env = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8",
           "HOME": str(STATE), "AE_REQUEST_ID": request}
    result = subprocess.run(["/usr/sbin/runuser", "-u", "ae-runtime", "--",
        str(interpreter), "-I", "-c", CHILD], env=env, capture_output=True,
        timeout=300)
    (Path(os.environ["AE_EVIDENCE"]) / "owner-session-stderr").write_bytes(
        result.stderr)
    if result.returncode:
        codes = re.findall(rb"RuntimeError: ([A-Za-z_]{5,120})", result.stderr)
        print("OWNER_SESSION HOLD_" + (codes[-1].decode() if codes
              else "CHILD_FAILED"), flush=True)
        for line in result.stdout.decode().splitlines():
            if line.startswith("OWNER_SESSION_STATE "):
                print(line, flush=True)
        raise SystemExit(1)
    line = next((x for x in result.stdout.decode().splitlines()
                 if x.startswith("OWNER_SESSION_RELEASED ")), None)
    if line is None:
        raise RuntimeError("LIVE_RECEIPT_MISSING")
    print(line, flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        code = str(exc)
        print("OWNER_SESSION HOLD_" + (
            code if re.fullmatch("[A-Z0-9_]{1,120}", code) else type(exc).__name__),
            flush=True)
        raise SystemExit(1) from None
