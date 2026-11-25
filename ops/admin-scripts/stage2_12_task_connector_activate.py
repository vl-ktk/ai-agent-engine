"""Switch only the previously staged, tested addon; worker opt-in stays off.

No credential or access changes, no new tunnel, no message creation, no
browser actions. Preserve the active unit/config and all three tunnels.
Rollback to the exact previous addon if any live check fails.
"""
import json
import os
import re
from pathlib import Path
import importlib.util

CORE = "0e04af007375d82daf8f7d3b36c71abb0c784e0b"
OLD = "0aaa709b60173dc752951143badb7617ebab4245"
NEW = "d5e41e4ed45e4e5809b9116144762e961abc68f7"
VERSION = "0.3.54a0"
ROOT = Path("/opt/ai-agent-engine")
APP = ROOT / "web18-mcp"
STATE = Path("/var/lib/ai-agent-engine/web18-mcp")
UNIT = "ae-web18-browser.service"
TUNNELS = ("ae-web18-tunnel.service", "ae-web18-tunnel-gpt1.service", "ae-web18-tunnel-gpt2.service")
KEEP = ("ae-controller.service", "ae-backup.timer", "ae-host-check.timer", "ae-web18-chromium.service")


def need(ok, code):
    if not ok:
        raise RuntimeError(code)


def helper(name):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(name + ".py"))
    obj = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


def switch(ctl, swap, check_stopped, verify):
    try:
        ctl("stop", *TUNNELS)
        ctl("stop", UNIT)
        check_stopped()
        swap(NEW)
        ctl("start", UNIT)
        ctl("start", *TUNNELS)
        verify(NEW)
    except BaseException:
        ctl("stop", *TUNNELS)
        ctl("stop", UNIT)
        check_stopped()
        swap(OLD)
        ctl("start", UNIT)
        ctl("start", *TUNNELS)
        verify(OLD)
        print("TASK_ADDON_ACTIVATE ROLLBACK_PASS", flush=True)
        raise


def main():
    need(os.geteuid() == 0 and os.environ.get("AE_EXPECTED_CURRENT") == CORE
         and re.fullmatch("[0-9a-f]{32}", os.environ.get("AE_REQUEST_ID", "")),
         "ACTIVATION_REQUEST_HOLD")
    base = helper("web18_authorized_project_bind")
    auth = helper("stage2_12_activate_mailbox_auth")
    rollout = helper("web18_mail_runtime_rollout")
    tunnel = helper("stage2_12_connect_agent_tunnels")
    before = {u: base.system_active(u) for u in KEEP}
    need(all(before[u] for u in KEEP[:3]), "BASELINE_SERVICE_HOLD")
    raw = auth.unit_bytes(auth.UNIT_PATH)
    need([line for line in raw.decode().splitlines() if line.startswith("ExecStart=")]
         == [auth.AUTH_EXEC], "BASELINE_UNIT_HOLD")
    fields = base.external(["/usr/bin/systemctl","show",UNIT,"--no-pager",
        "--property=FragmentPath","--property=DropInPaths"]).decode().splitlines()
    need(set(fields) == {"FragmentPath="+str(auth.UNIT_PATH),"DropInPaths="},
         "EFFECTIVE_UNIT_HOLD")
    routes = rollout.fingerprint()
    cfg = (STATE / "config.json").read_bytes()
    ctl = lambda *args: base.external(["/usr/bin/systemctl",*args],timeout=90)
    def check_stopped():
        need(not any(base.system_active(u) for u in (UNIT,*TUNNELS)), "WRITER_STOP_HOLD")
        need(auth.unit_bytes(auth.UNIT_PATH)==raw and
             os.readlink(ROOT/"current")=="releases/"+CORE and
             rollout.fingerprint()==routes and (STATE/"config.json").read_bytes()==cfg,
             "STOPPED_STATE_CHANGED")
    def verify(target):
        need(os.readlink(ROOT/"current")=="releases/"+CORE and
             os.readlink(APP/"current")=="releases/"+target, "RELEASE_CHANGED")
        need(auth.unit_bytes(auth.UNIT_PATH)==raw and (STATE/"config.json").read_bytes()==cfg
             and rollout.fingerprint()==routes and all(base.system_active(u)==before[u] for u in KEEP)
             and all(base.system_active(u) for u in (UNIT,*TUNNELS)), "LIVE_STATE_CHANGED")
        base.http_health()
        interpreter = APP/"releases"/target/"venv/bin/python"
        base.mcp_idle(interpreter)
        out = base.external(["/usr/sbin/runuser","-u","ae-runtime","--",str(interpreter),
            "-I","-c",auth.PROBE],timeout=100,
            env={"PATH":"/usr/sbin:/usr/bin:/sbin:/bin","LANG":"C.UTF-8","HOME":str(STATE)})
        need(out.strip()==b"MAILBOX_AUTH_LOCAL_3_PASS", "LEGACY_CONNECTOR_HOLD")
        for port in (9382,9383,9384):
            tunnel.ready(port, attempts=20)
    base.compare_main()
    verify(OLD)
    interpreter = APP/"releases"/NEW/"venv/bin/python"
    out = base.external([str(interpreter),"-I","-c",
        "from importlib.metadata import version; "
        "from ai_agent_engine.task_connector_http import attach_task_connector; "
        "print(version('ai-agent-engine'))"],timeout=40)
    need(out.strip().decode()==VERSION, "STAGED_VERSION_HOLD")
    base.compare_main()
    verify(OLD)
    base.compare_main()
    print("TASK_ADDON_ACTIVATE BASELINE_PASS", flush=True)
    switch(ctl,rollout.swap,check_stopped,verify)
    print("TASK_ADDON_ACTIVATE "+json.dumps({
        "status":"ACTIVATED_PASS","core":CORE,"addon":NEW,"rollback":OLD,
        "version":VERSION,"worker_connector_enabled":False,"owner_preserved":True,
        "routes_preserved":True,"tunnels_preserved":True,
        "credentials_changed":False,"config_changed":False},sort_keys=True),flush=True)


if __name__=="__main__":
    try:
        main()
    except Exception as exc:
        code=str(exc)
        print("TASK_ADDON_ACTIVATE HOLD_"+(code if re.fullmatch("[A-Z0-9_]{1,120}",code)
            else type(exc).__name__),flush=True)
        raise SystemExit(1) from None
