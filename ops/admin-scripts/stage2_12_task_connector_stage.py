"""Stage a reviewed addon release without enabling any new connection.

No current symlink switch, restart, credential/ACL change, message write,
browser interaction, new tunnel, or production activation. Verify exact
baseline, stage the immutable wheel using the existing owner runner and
recheck working service state. Activation is a separate reviewed operation.
"""
import importlib.util
import json
import os
from pathlib import Path
import re

CORE = "0e04af007375d82daf8f7d3b36c71abb0c784e0b"
OLD = "0aaa709b60173dc752951143badb7617ebab4245"
VERSION = "0.3.54a0"
ROOT = Path("/opt/ai-agent-engine")
APP = ROOT / "web18-mcp"
STATE = Path("/var/lib/ai-agent-engine/web18-mcp")
UNIT = "ae-web18-browser.service"
KEEP = ("ae-controller.service", "ae-backup.timer", "ae-host-check.timer",
        UNIT, "ae-web18-chromium.service", "ae-web18-tunnel.service",
        "ae-web18-tunnel-gpt1.service", "ae-web18-tunnel-gpt2.service")
TUNNELS = KEEP[-3:]


def need(ok, code):
    if not ok:
        raise RuntimeError(code)


def helper(name):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(name + ".py"))
    obj = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


def main():
    source = os.environ.get("AE_SOURCE_SHA", "")
    need(os.geteuid() == 0 and os.environ.get("AE_EXPECTED_CURRENT") == CORE
         and re.fullmatch("[0-9a-f]{40}", source)
         and re.fullmatch("[0-9a-f]{32}", os.environ.get("AE_REQUEST_ID", "")),
         "STAGE_REQUEST_HOLD")
    base = helper("web18_authorized_project_bind")
    auth = helper("stage2_12_activate_mailbox_auth")
    rollout = helper("web18_mail_runtime_rollout")
    tunnel = helper("stage2_12_connect_agent_tunnels")
    before = {u: base.system_active(u) for u in KEEP}
    need(all(before[u] for u in (*KEEP[:4], *TUNNELS)), "STAGE_BASELINE_SERVICES_HOLD")
    raw = auth.unit_bytes(auth.UNIT_PATH)
    need([x for x in raw.decode().splitlines() if x.startswith("ExecStart=")] == [auth.AUTH_EXEC],
         "STAGE_BASELINE_UNIT_HOLD")
    routes = rollout.fingerprint()
    def check_live():
        need(os.readlink(ROOT / "current") == "releases/" + CORE and
             os.readlink(APP / "current") == "releases/" + OLD,
             "STAGE_RELEASE_CHANGED")
        need(auth.unit_bytes(auth.UNIT_PATH) == raw and
             rollout.fingerprint() == routes and all(base.system_active(u) == before[u] for u in KEEP),
             "STAGE_LIVE_STATE_CHANGED")
        base.http_health()
        base.mcp_idle(APP / "current/venv/bin/python")
        for port in (9382, 9383, 9384):
            tunnel.ready(port, attempts=5)
    base.compare_main()
    check_live()
    print("TASK_ADDON_STAGE BASELINE_PASS", flush=True)
    interpreter = base.stage_new_release(source)
    out = base.external([str(interpreter), "-I", "-c",
        "from importlib.metadata import version; "
        "from ai_agent_engine.task_capabilities import TaskCapabilityStore; "
        "from ai_agent_engine.task_connector_http import attach_task_connector; "
        "from ai_agent_engine.task_capability_owner_mcp import register_task_owner_tools; "
        "print(version('ai-agent-engine'))"], timeout=40).decode().strip()
    need(out == VERSION, "STAGE_VERSION_HOLD")
    out = base.external([str(interpreter), "-I", "-m",
        "ai_agent_engine.browser_runtime", "--help"], timeout=40)
    need(b"--task-connector-token-file" in out, "STAGE_CLI_HOLD")
    base.compare_main()
    check_live()
    print("TASK_ADDON_STAGE " + json.dumps({
        "status": "STAGED_PASS", "version": VERSION, "source": source,
        "core": CORE, "active_addon": OLD, "rollback": OLD,
        "activated": False, "worker_connector_enabled": False,
        "tunnels_preserved": True, "routes_preserved": True,
        "live_configuration_changed": False}, sort_keys=True), flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        code = str(exc)
        print("TASK_ADDON_STAGE HOLD_" + (code if re.fullmatch("[A-Z0-9_]{1,120}", code)
            else type(exc).__name__), flush=True)
        raise SystemExit(1) from None
