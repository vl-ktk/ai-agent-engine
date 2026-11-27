"""Activate the reusable owner-admitted chain delivery addon.

The addon pointer and the service command line change together under a
stopped writer and a verified drain. The per-chain approval file path leaves
the reviewed command line: the reusable host uses the already authenticated
owner admission instead of a private host file. No credential, route, tunnel,
chat or task data is touched, and the previous addon release stays available
for rollback.
"""
import importlib.util
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import tempfile

CORE = "0e04af007375d82daf8f7d3b36c71abb0c784e0b"
VERSION = "0.3.73a0"
OLD = "5f4981211e28ae309f6ed24399ccc15f7e3019f8"
ROOT = Path("/opt/ai-agent-engine")
APP = ROOT / "web18-mcp"
STATE = Path("/var/lib/ai-agent-engine/web18-mcp")
RECEIPT = APP / "staged-reusable-delivery-release.json"
REUSABLE_FLAG = " --reusable-chain-delivery"


def helper(name):
    spec = importlib.util.spec_from_file_location(
        name, Path(__file__).with_name(name + ".py"))
    obj = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


def need(ok, code):
    if not ok:
        raise RuntimeError(code)


def run_control(argv, *, timeout=90, env=None):
    """Run a control command and name it when it fails.

    Only the command name and the exit code are published; no output of the
    command ever leaves the host.
    """
    result = subprocess.run(argv, capture_output=True, stdin=subprocess.DEVNULL,
                            timeout=timeout, check=False, env=env)
    if result.returncode:
        name = os.path.basename(argv[0]).replace(".", "_")[:40]
        print("REUSABLE_DELIVERY_ACTIVATE_CHECK COMMAND_FAILED " + name + "_" +
              str(result.returncode), flush=True)
        # Only the type of the failure is published; no text or trace.
        kinds = re.findall(rb"([A-Za-z_.]*(?:Error|Exception)): ",
                           result.stderr)
        if kinds:
            print("REUSABLE_DELIVERY_ACTIVATE_CHECK FAILURE_TYPE " +
                  kinds[-1].decode().replace(".", "_"), flush=True)
        raise RuntimeError("NETCUP_CONTROL_COMMAND_FAILED")
    return result.stdout


def load_receipt(path, *, old, core, version, uid=0):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "r", encoding="utf-8") as f:
        s = os.fstat(f.fileno())
        need(stat.S_ISREG(s.st_mode) and s.st_uid == uid
             and stat.S_IMODE(s.st_mode) == 0o600 and s.st_size <= 1024,
             "STAGED_RECEIPT_HOLD")
        receipt = json.load(f)
    need(type(receipt) is dict and set(receipt) == {"source", "version", "old", "core"}
         and receipt["old"] == old and receipt["core"] == core
         and receipt["version"] == version and type(receipt["source"]) is str
         and re.fullmatch("[0-9a-f]{40}", receipt["source"])
         and receipt["source"] not in (old, core), "STAGED_RECEIPT_HOLD")
    return receipt["source"]


def desired_unit(raw, exec_line, approval_flag):
    """Keep the reusable opt-in on the reviewed command line."""
    text = raw.decode("utf-8")
    lines = text.splitlines()
    current = [s for s in lines if s.startswith("ExecStart=")]
    need(current in ([exec_line + approval_flag], [exec_line + REUSABLE_FLAG]),
         "UNIT_DRIFT")
    if current == [exec_line + REUSABLE_FLAG]:
        # The reusable opt-in is already in place; nothing may be rewritten.
        return raw
    needle = (exec_line + approval_flag + "\n").encode()
    need(raw.count(needle) == 1, "UNIT_LINE_HOLD")
    return raw.replace(needle, (exec_line + REUSABLE_FLAG + "\n").encode(), 1)


def restored_unit(raw, exec_line, approval_flag):
    """Restore the exact previous command line for a rollback."""
    text = raw.decode("utf-8")
    lines = text.splitlines()
    need([s for s in lines if s.startswith("ExecStart=")]
         == [exec_line + REUSABLE_FLAG], "UNIT_DRIFT")
    needle = (exec_line + REUSABLE_FLAG + "\n").encode()
    need(raw.count(needle) == 1, "UNIT_LINE_HOLD")
    return raw.replace(needle, (exec_line + approval_flag + "\n").encode(), 1)


def replace_unit(auth, path, expected_raw, desired):
    """Atomically replace the root-owned unit and keep its exact ownership."""
    fd, temp = tempfile.mkstemp(prefix=".reusable-unit-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            os.fchmod(f.fileno(), 0o644)
            os.fchown(f.fileno(), 0, 0)
            f.write(desired)
            f.flush()
            os.fsync(f.fileno())
        need(auth.unit_bytes(path) == expected_raw, "UNIT_CHANGED")
        os.replace(temp, path)
    finally:
        Path(temp).unlink(missing_ok=True)


def main():
    stage = helper("stage2_12_reusable_delivery_stage")
    guard = helper("stage2_12_task_release_guard")
    base = helper("web18_authorized_project_bind")
    auth = helper("stage2_12_activate_mailbox_auth")
    worker = helper("stage2_12_enable_task_connector")
    delivery = helper("stage2_12_autonomous_delivery_activate")
    rollout = helper("web18_mail_runtime_rollout")
    tunnel = helper("stage2_12_connect_agent_tunnels")
    import pwd
    need(os.geteuid() == 0 and os.environ.get("AE_EXPECTED_CURRENT") == CORE
         and re.fullmatch("[0-9a-f]{32}", os.environ.get("AE_REQUEST_ID", "")),
         "ACTIVATION_REQUEST_HOLD")
    old = stage.OLD
    new = load_receipt(stage.RECEIPT, old=old, core=CORE, version=VERSION)
    owner = pwd.getpwnam("ae-runtime")
    read = lambda p: tunnel.private_file(p, owner, read=True)
    raw = auth.unit_bytes(auth.UNIT_PATH)
    exec_line = auth.AUTH_EXEC + worker.FLAG
    need([s for s in raw.decode().splitlines() if s.startswith("ExecStart=")]
         in ([exec_line + delivery.APPROVAL_FLAG], [exec_line + REUSABLE_FLAG]),
         "WORKER_UNIT_HOLD")
    desired = desired_unit(raw, exec_line, delivery.APPROVAL_FLAG)
    configs = {p: read(p) for p in (STATE / "config.json",
              STATE / "tunnel/config.yaml", STATE / "tunnel-gpt1/config.yaml",
              worker.CONFIG)}
    routes = rollout.fingerprint()
    services = (*worker.KEEP, worker.UNIT, *worker.TUNNELS)
    before = {u: base.system_active(u) for u in services}
    need(all(before[u] for u in (*worker.KEEP[:3], worker.UNIT, *worker.TUNNELS)),
         "BASELINE_SERVICE_HOLD")
    env = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8",
           "HOME": str(STATE)}
    ctl = lambda *args: run_control(["/usr/bin/systemctl", *args], timeout=90)
    probe = helper("stage2_12_chat_rotation_activate").new_probe(
        helper("stage2_12_registered_chat_activate").new_probe(
        helper("stage2_12_isolated_task_activate").new_probe(worker.PROBE)))
    probe = helper("stage2_12_owner_dispatch_activate").new_probe(probe)
    probe = helper("stage2_12_correlated_return_activate").new_probe(probe)
    probe = helper("stage2_12_agent_proposal_activate").new_probe(probe)
    probe = helper("stage2_12_exchange_state_activate").new_probe(probe)
    probe = helper("stage2_12_exchange_recovery_activate").new_probe(probe)
    probe = helper("stage2_12_task_chain_activate").new_probe(probe)
    probe = helper("stage2_12_native_ui_probe_activate").probe_with_ui(probe)
    probe = helper("stage2_12_panel_lifecycle_activate").probe_with_lifecycle(probe)
    probe = helper("stage2_12_panel_readback_activate").probe_with_readback(probe)

    def current():
        value = os.readlink(APP / "current")
        need(value in ("releases/" + old, "releases/" + new), "ADDON_POINTER_HOLD")
        return value.split("/", 1)[1]

    def unchanged():
        fields = run_control(["/usr/bin/systemctl", "show", worker.UNIT,
            "--no-pager", "--property=FragmentPath",
            "--property=DropInPaths"]).decode().splitlines()
        need(set(fields) == {"FragmentPath=" + str(auth.UNIT_PATH), "DropInPaths="}
             and auth.unit_bytes(auth.UNIT_PATH) in (raw, desired)
             and os.readlink(ROOT / "current") == "releases/" + CORE
             and all(read(p) == v for p, v in configs.items())
             and rollout.fingerprint() == routes
             and all(base.system_active(u) == before[u] for u in worker.KEEP),
             "LIVE_STATE_CHANGED")

    def stop():
        ctl("stop", *worker.TUNNELS)
        ctl("stop", worker.UNIT)

    def stopped_check():
        unchanged()
        need(not any(base.system_active(u) for u in (worker.UNIT, *worker.TUNNELS)),
             "WRITER_STOP_HOLD")

    def drain(direction):
        guard.check_drain(STATE / "tasks.sqlite", direction)

    def local(target):
        unchanged()
        need(current() == target and base.system_active(worker.UNIT), "LOCAL_RELEASE_HOLD")
        base.http_health()
        interpreter = APP / "releases" / target / "venv/bin/python"
        out = run_control(["/usr/sbin/runuser", "-u", "ae-runtime", "--",
            str(interpreter), "-I", "-c", probe], timeout=200, env=env)
        need(out.strip() == b"WORKER_LOCAL_ISOLATION_PASS", "LOCAL_PROBE_HOLD")

    def ingress(target):
        unchanged()
        need(current() == target and all(base.system_active(u) for u in worker.TUNNELS),
             "INGRESS_HOLD")
        for port in (9382, 9383, 9384):
            tunnel.ready(port, attempts=20)

    print("REUSABLE_DELIVERY_ACTIVATE_CHECK BASELINE_PASS", flush=True)
    need(current() == old, "BASELINE_ADDON_HOLD")
    release = APP / "releases" / new
    s = release.lstat()
    need(stat.S_ISDIR(s.st_mode) and s.st_uid == 0 and not s.st_mode & 0o022,
         "STAGED_RELEASE_HOLD")
    interpreter = release / "venv/bin/python"
    result = run_control([str(interpreter), "-I", "-c",
        "from importlib.metadata import version; "
        "from ai_agent_engine.reusable_chain_delivery import "
        "ReusableChainDeliveryHost; "
        "from ai_agent_engine.chatgpt_web_residual_draft import "
        "decide_residual_draft, dispatch_prompt, inspect_residual_draft; "
        "from ai_agent_engine.task_connector_http import TaskConnectorRouter; "
        "assert callable(ReusableChainDeliveryHost.launch); "
        "assert callable(TaskConnectorRouter.offer_delivery); "
        "assert callable(decide_residual_draft); "
        "assert callable(dispatch_prompt); "
        "assert callable(inspect_residual_draft); "
        "print(version('ai-agent-engine'))"], timeout=40)
    need(result.strip().decode() == VERSION, "STAGED_VERSION_HOLD")
    print("REUSABLE_DELIVERY_ACTIVATE_CHECK STAGED_RELEASE_PASS", flush=True)
    base.compare_main()

    def swap(target):
        if target == new:
            base.compare_main()
            need(current() == old, "ADDON_DRIFT")
            if desired != raw:
                replace_unit(auth, auth.UNIT_PATH, raw, desired)
            ctl("daemon-reload")
            rollout.swap(target)
        else:
            need(current() == new, "ADDON_DRIFT")
            rollout.swap(target)
            replace_unit(auth, auth.UNIT_PATH, desired,
                restored_unit(desired, exec_line, delivery.APPROVAL_FLAG))
            ctl("daemon-reload")

    base.compare_main()
    print("REUSABLE_DELIVERY_ACTIVATE_CHECK SWITCH_START", flush=True)
    local(old)
    print("REUSABLE_DELIVERY_ACTIVATE_CHECK LOCAL_OLD_PASS", flush=True)
    guard.switch(old=old, new=new, stop=stop,
        start_local=lambda: ctl("start", worker.UNIT),
        start_ingress=lambda: ctl("start", *worker.TUNNELS),
        current=current, swap=swap, stopped_check=stopped_check, drain=drain,
        verify_local=local, verify_ingress=ingress)
    print("REUSABLE_DELIVERY_ACTIVATE_CHECK SWITCH_DONE", flush=True)
    print("REUSABLE_DELIVERY_ACTIVATE " + json.dumps({
        "status": "ACTIVATED_PASS", "version": VERSION, "addon": new,
        "rollback": old, "core": CORE, "worker_connector_enabled": True,
        "reusable_chain_delivery_enabled": True,
        "approval_file_path_removed": True,
        "routes_preserved": True, "config_changed": False,
        "credentials_changed": False, "browser_grants_changed": False},
        sort_keys=True), flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        code = str(exc)
        if re.fullmatch("[A-Z0-9_]{1,120}", code):
            print("REUSABLE_DELIVERY_ACTIVATE HOLD_" + code, flush=True)
        elif isinstance(exc, KeyError) and re.fullmatch("[A-Za-z0-9_.:-]{1,80}", str(exc)):
            print("REUSABLE_DELIVERY_ACTIVATE HOLD_MISSING_KEY_" +
                  str(exc).strip("'"), flush=True)
        else:
            print("REUSABLE_DELIVERY_ACTIVATE HOLD_" + type(exc).__name__,
                  flush=True)
        raise SystemExit(1) from None
