"""Stage the reusable owner-admitted chain delivery addon release.

The live addon, the sole writer, the tunnels, the configuration, the
credentials and the registered routes stay exactly as they are. A separate
owner-approved activation must pin this staged source SHA before anything on
the VPS changes. No chat, browser session, task, secret or approval file is
touched here.
"""
import importlib.util
import json
import os
from pathlib import Path
import re
import socket
import stat
import time
import urllib.error

CORE = "0e04af007375d82daf8f7d3b36c71abb0c784e0b"
OLD = "8ea0c666fc40115834307874a660b8d1a93cb82a"
VERSION = "0.3.77a0"
ROOT = Path("/opt/ai-agent-engine")
APP = ROOT / "web18-mcp"
STATE = Path("/var/lib/ai-agent-engine/web18-mcp")
RECEIPT = APP / "staged-reusable-delivery-release.json"


def helper(name):
    spec = importlib.util.spec_from_file_location(
        name, Path(__file__).with_name(name + ".py"))
    obj = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


def need(ok, code):
    if not ok:
        raise RuntimeError(code)


def checked_main(base, phase):
    # A temporary network failure must never count as a successful main check.
    for attempt in range(1, 4):
        try:
            base.compare_main()
            print("REUSABLE_STAGE_CHECK " + phase + " MAIN_PASS", flush=True)
            return
        except urllib.error.HTTPError as exc:
            print("REUSABLE_STAGE_CHECK " + phase + " HTTP_" + str(exc.code),
                  flush=True)
            raise
        except urllib.error.URLError as exc:
            reason = exc.reason
            transient = (isinstance(reason, (TimeoutError, ConnectionResetError,
                ConnectionRefusedError, ConnectionAbortedError)) or
                (isinstance(reason, socket.gaierror) and reason.errno == socket.EAI_AGAIN))
            print("REUSABLE_STAGE_CHECK " + phase + " NETWORK_" +
                  type(reason).__name__ + " ATTEMPT_" + str(attempt), flush=True)
            if not transient or attempt == 3:
                raise
            time.sleep(attempt * 2)


def receipt_state(receipt, *, current_release, version):
    """Classify a staging receipt left on the host.

    A receipt of an older release that is already the active addon is a stale
    marker of a finished staging: it is removed so that the new release can
    be staged. Any other receipt holds, so that a pending activation of a
    reviewed release is never lost.
    """
    if (type(receipt) is not dict
            or set(receipt) != {"source", "version", "old", "core"}
            or type(receipt["version"]) is not str
            or type(receipt["source"]) is not str
            or not re.fullmatch("[0-9a-f]{40}", receipt["source"])):
        return "HOLD"
    if receipt["version"] == version:
        return "HOLD"
    if receipt["source"] == current_release:
        return "STALE"
    return "HOLD"


def main():
    source = os.environ.get("AE_SOURCE_SHA", "")
    need(os.geteuid() == 0 and os.environ.get("AE_EXPECTED_CURRENT") == CORE
         and re.fullmatch("[0-9a-f]{40}", source)
         and re.fullmatch("[0-9a-f]{32}", os.environ.get("AE_REQUEST_ID", "")),
         "STAGE_REQUEST_HOLD")
    base = helper("web18_authorized_project_bind")
    auth = helper("stage2_12_activate_mailbox_auth")
    worker = helper("stage2_12_enable_task_connector")
    delivery = helper("stage2_12_autonomous_delivery_activate")
    rollout = helper("web18_mail_runtime_rollout")
    tunnel = helper("stage2_12_connect_agent_tunnels")
    import pwd
    owner = pwd.getpwnam("ae-runtime")
    read = lambda p: tunnel.private_file(p, owner, read=True)
    services = (*worker.KEEP, worker.UNIT, *worker.TUNNELS)
    before = {u: base.system_active(u) for u in services}
    need(all(before[u] for u in (*worker.KEEP[:3], worker.UNIT, *worker.TUNNELS)),
         "BASELINE_SERVICE_HOLD")
    raw = auth.unit_bytes(auth.UNIT_PATH)
    reusable = helper("stage2_12_reusable_delivery_activate")
    exec_lines = [s for s in raw.decode().splitlines()
                  if s.startswith("ExecStart=")]
    need(exec_lines in ([auth.AUTH_EXEC + worker.FLAG + delivery.APPROVAL_FLAG],
                        [auth.AUTH_EXEC + worker.FLAG + reusable.REUSABLE_FLAG]),
         "WORKER_UNIT_HOLD")
    configs = {p: read(p) for p in (STATE / "config.json",
              STATE / "tunnel/config.yaml", STATE / "tunnel-gpt1/config.yaml",
              worker.CONFIG)}
    routes = rollout.fingerprint()
    env = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8",
           "HOME": str(STATE)}

    def verify_live():
        need(os.readlink(ROOT / "current") == "releases/" + CORE
             and os.readlink(APP / "current") == "releases/" + OLD,
             "BASELINE_RELEASE_HOLD")
        need(auth.unit_bytes(auth.UNIT_PATH) == raw
             and all(read(p) == v for p, v in configs.items())
             and rollout.fingerprint() == routes
             and all(base.system_active(u) == before[u] for u in services),
             "LIVE_STATE_CHANGED")
        base.http_health()
        for port in (9382, 9383, 9384):
            tunnel.ready(port, attempts=5)

    checked_main(base, "PRECHECK")
    verify_live()
    print("REUSABLE_STAGE_CHECK LIVE_BASELINE_PASS", flush=True)
    if RECEIPT.exists() or RECEIPT.is_symlink():
        # A staging receipt of a release that is already active is a stale
        # marker of a finished staging and may be removed. Any other receipt
        # holds, so a pending activation is never lost.
        stale = None
        if RECEIPT.is_symlink():
            need(False, "STAGE_RECEIPT_EXISTS")
        fd = os.open(RECEIPT, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "r", encoding="utf-8") as f:
            info = os.fstat(f.fileno())
            need(stat.S_ISREG(info.st_mode) and info.st_uid == 0
                 and stat.S_IMODE(info.st_mode) == 0o600
                 and info.st_size <= 1024, "STAGE_RECEIPT_EXISTS")
            stale = json.load(f)
        current_release = os.readlink(APP / "current").split("/", 1)[1]
        need(receipt_state(stale, current_release=current_release,
                           version=VERSION) == "STALE", "STAGE_RECEIPT_EXISTS")
        RECEIPT.unlink()
        print("REUSABLE_STAGE_CHECK STALE_RECEIPT_REMOVED", flush=True)
    checked_main(base, "BEFORE_INSTALL")
    staged = base.stage_new_release(source)
    print("REUSABLE_STAGE_CHECK WHEEL_INSTALLED", flush=True)
    # The staged release must carry the reusable owner-admitted host, otherwise
    # activation would install a dead path.
    out = base.external([str(staged), "-I", "-c",
        "from importlib.metadata import version; "
        "from ai_agent_engine.reusable_chain_delivery import "
        "ReusableChainDeliveryHost; "
        "from ai_agent_engine.chatgpt_web_residual_draft import "
        "decide_residual_draft, dispatch_prompt, inspect_residual_draft; "
        "from ai_agent_engine.task_connector_http import TaskConnectorRouter; "
        "from ai_agent_engine.task_capability_owner_mcp import "
        "register_task_owner_tools; "
        "from ai_agent_engine.task_chain_delivery import "
        "AsyncChainDeliveryCoordinator, bind_scoped_browser_chain; "
        "assert callable(ReusableChainDeliveryHost.launch); "
        "assert callable(TaskConnectorRouter.offer_delivery); "
        "assert callable(AsyncChainDeliveryCoordinator.run_ready_async); "
        "assert callable(bind_scoped_browser_chain); "
        "assert callable(decide_residual_draft); "
        "assert callable(dispatch_prompt); "
        "assert callable(inspect_residual_draft); "
        "print(version('ai-agent-engine'))"], timeout=40)
    need(out.strip().decode() == VERSION, "STAGED_VERSION_HOLD")
    checked_main(base, "AFTER_INSTALL")
    verify_live()
    print("REUSABLE_STAGE_CHECK LIVE_UNCHANGED", flush=True)
    # Root-only receipt binds the later activation to this reviewed wheel SHA.
    fd = os.open(RECEIPT, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump({"source": source, "version": VERSION, "old": OLD,
                   "core": CORE}, f, sort_keys=True)
        f.flush()
        os.fsync(f.fileno())
    print("REUSABLE_STAGE " + json.dumps({
        "status": "STAGED_PASS", "version": VERSION, "source": source,
        "active_addon": OLD, "rollback": OLD, "activated": False,
        "config_changed": False, "credentials_changed": False,
        "routes_changed": False, "mandate_file_changed": False}, sort_keys=True),
        flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        code = str(exc)
        print("REUSABLE_STAGE HOLD_" + (
            code if re.fullmatch("[A-Z0-9_]{1,120}", code) else type(exc).__name__),
            flush=True)
        raise SystemExit(1) from None
