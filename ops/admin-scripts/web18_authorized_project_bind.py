"""WEB-18 / 7.11: owner-authorized, single-project Netcup route activation.

Deploy only the reviewed owner browser MCP addon wheel, append one exact
ChatGPT Project URL prefix to the existing private browser policy, and bind
the already owner-verified ordinary ChatGPT conversation. Never touch the
main controller release, Chromium process/profile, private chat contents,
other projects, or any browser Send operation.

Runs via the immutable, owner-pinned GitHub administrative channel, not MCP.
The existing addon MUST be idle and stopped before a temporary trusted host
takes over its SINGLE TaskInbox SQLite writer. Rollback preserves every row.
"""
from __future__ import annotations

import asyncio
from contextlib import closing
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import pwd
import re
import shutil
import sqlite3
import stat
import subprocess
import time
import urllib.error
import urllib.request

ROOT = Path("/opt/ai-agent-engine")
APP = ROOT / "web18-mcp"
STATE = Path("/var/lib/ai-agent-engine/web18-mcp")
UNIT = "ae-web18-browser.service"
TUNNEL = "ae-web18-tunnel.service"
EXPECTED_CORE = "0e04af007375d82daf8f7d3b36c71abb0c784e0b"
PREVIOUS_ADDON = "58fb7bfd780040ed4448f668a3c45f48f46da2c4"
PROJECT_ID = "g-p-6afb16c6a7e4819188b93bda33bccf59"
PROJECT_SLUG = PROJECT_ID + "-ai-agent-engine"
PROJECT_PREFIX = "https://chatgpt.com/g/" + PROJECT_SLUG + "/"
CONFIG = STATE / "config.json"
UNIT_PATH = Path("/etc/systemd/system") / UNIT

MCP_PROBE = r'''
import asyncio, json
from pathlib import Path
import httpx2 as httpx
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
state = Path("/var/lib/ai-agent-engine/web18-mcp")
async def main():
 async with httpx.AsyncClient(headers={"Authorization":"Bearer "+(state/"owner-token").read_text().strip()},timeout=25) as http:
  async with Client(streamable_http_client("http://127.0.0.1:9381/mcp",http_client=http)) as client:
   names={item.name for item in (await client.list_tools()).tools}
   assert len(names)==27
   assert {"browser_task_status","message_send","message_receive","message_ack","message_status"} <= names
   response=await client.call_tool("browser_task_status",{})
   assert not response.is_error
   status=json.loads(next(x.text for x in response.content if x.type=="text"))
   assert status["status"]=="IDLE" and status["task_id"] is None
   print("MCP_IDLE_27")
asyncio.run(main())
'''

ONE_SHOT_BIND = r'''
import asyncio,json
from pathlib import Path
from ai_agent_engine.browser_runtime import OwnerBrowserRuntime, private_file
from ai_agent_engine.browser_operator import BrowserPolicy
from ai_agent_engine.chatgpt_web_route_host import bind_private_owner_project_chat
from ai_agent_engine.task_api import OwnerScope,TaskInbox
from ai_agent_engine.task_assignment import WorkspaceRoot
from ai_agent_engine.task_storage import SQLiteTaskStore

state=Path("/var/lib/ai-agent-engine/web18-mcp")
config=json.loads(private_file(state/"config.json"))
scope=OwnerScope(config["owner_id"],frozenset({config["project_id"]}))
inbox=TaskInbox(store=SQLiteTaskStore(config["database"]),
  workspace_root=WorkspaceRoot(Path(config["workspaces"])))
runtime=OwnerBrowserRuntime(inbox,scope,project_id=config["project_id"],
  worker_id=config["worker_id"],
  policy=BrowserPolicy(tuple(config["allowed_hosts"]),
    allowed_url_prefixes=tuple(config["allowed_url_prefixes"]),
    cdp_endpoint=config["cdp_endpoint"]),
  browser_lock_root=WorkspaceRoot(Path(config["browser_leases"])),
  browser_lock_name="web18",grant_seconds=config["grant_seconds"])
try:
  pin=state/("owner-route-"+__import__("os").environ["AE_PRIVATE_ROUTE_REQ"]+".json")
  route=bind_private_owner_project_chat(runtime,pin)
  assert route.agent_id=="gpt1" and route.revision==1
  print("OWNER_ROUTE_BOUND")
finally:
  asyncio.run(runtime.aclose())
'''


def external(argv, *, timeout=120, env=None):
    result = subprocess.run(
        argv, capture_output=True, stdin=subprocess.DEVNULL,
        timeout=timeout, check=False, env=env,
    )
    if result.returncode:
        raise RuntimeError("NETCUP_CONTROL_COMMAND_FAILED")
    return result.stdout


def system_active(unit):
    return subprocess.run(
        ["/usr/bin/systemctl", "is-active", "--quiet", unit],
        capture_output=True, stdin=subprocess.DEVNULL,
        timeout=10, check=False,
    ).returncode == 0


def baseline():
    if (os.geteuid() != 0
            or os.environ.get("AE_EXPECTED_CURRENT") != EXPECTED_CORE
            or not re.fullmatch(r"[0-9a-f]{40}",
                                os.environ.get("AE_SOURCE_SHA", ""))
            or not re.fullmatch(r"[0-9a-f]{32}",
                                os.environ.get("AE_REQUEST_ID", ""))
            or os.readlink(ROOT / "current") != "releases/" + EXPECTED_CORE
            or os.readlink(APP / "current") != "releases/" + PREVIOUS_ADDON):
        raise RuntimeError("OWNER_RELEASE_BASELINE_HOLD")
    if not all(system_active(x) for x in (
            "ae-controller.service", "ae-backup.timer",
            UNIT, TUNNEL)):
        raise RuntimeError("OWNER_SERVICE_BASELINE_HOLD")


def import_helper(name):
    script = Path(__file__).resolve().parent / (name + ".py")
    spec = importlib.util.spec_from_file_location(name, script)
    if spec is None or spec.loader is None:
        raise RuntimeError("OWNER_HELPER_MISSING")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def private_config():
    info = CONFIG.lstat()
    owner = pwd.getpwnam("ae-runtime")
    if (not stat.S_ISREG(info.st_mode)
            or info.st_uid != owner.pw_uid
            or info.st_gid != owner.pw_gid
            or stat.S_IMODE(info.st_mode) != 0o600
            or info.st_nlink != 1
            or not 0 < info.st_size <= 65536):
        raise RuntimeError("OWNER_PRIVATE_CONFIG_HOLD")
    raw = CONFIG.read_bytes()
    data = json.loads(raw)
    expected = {
        "database", "workspaces", "browser_leases",
        "owner_id", "project_id", "worker_id",
        "allowed_hosts", "allowed_url_prefixes", "cdp_endpoint",
        "port", "grant_seconds",
    }
    if (type(data) is not dict or set(data) != expected
            or data["owner_id"] != "vl-ktk"
            or data["project_id"] != "ai-agent-engine"
            or data["worker_id"] != "web18-browser"
            or data["cdp_endpoint"] != "http://127.0.0.1:9222"
            or data["port"] != 9381
            or data["database"] != str(STATE / "tasks.sqlite")
            or type(data["allowed_hosts"]) is not list
            or type(data["allowed_url_prefixes"]) is not list):
        raise RuntimeError("OWNER_CONFIG_SCOPE_HOLD")
    if ("chatgpt.com" in data["allowed_hosts"]
            or any("chatgpt.com" in prefix
                   for prefix in data["allowed_url_prefixes"])):
        raise RuntimeError("OWNER_CONFIG_ALREADY_CHANGED_HOLD")
    if not set(("example.com", "www.iana.org", "github.com")).issubset(
            set(data["allowed_hosts"])):
        raise RuntimeError("OWNER_ORIGINAL_POLICY_CHANGED_HOLD")
    return raw, data, owner


def scoped_config(config, chat_url):
    """Append only the one approved Project route; retain all old sites."""
    if (not isinstance(chat_url, str)
            or not chat_url.startswith(PROJECT_PREFIX)
            or type(config) is not dict):
        raise RuntimeError("OWNER_URL_SCOPE_HOLD")
    new = {**config,
           "allowed_hosts": [*config["allowed_hosts"], "chatgpt.com"],
           "allowed_url_prefixes": [
               *config["allowed_url_prefixes"], PROJECT_PREFIX,
           ]}
    # This administrative Python runs with -I (source tree excluded from
    # sys.path). The upgraded *installed* runtime validates BrowserPolicy
    # again on startup; here only verify the exact approved delta.
    if (new["allowed_hosts"][:-1] != config["allowed_hosts"]
            or new["allowed_url_prefixes"][:-1] != config["allowed_url_prefixes"]
            or new["allowed_url_prefixes"][-1] != PROJECT_PREFIX
            or new["allowed_hosts"][-1] != "chatgpt.com"):
        raise RuntimeError("OWNER_POLICY_DELTA_HOLD")
    return new


def private_write(path, payload, owner):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                 0o600)
    try:
        with os.fdopen(fd, "wb") as file:
            os.fchown(file.fileno(), owner.pw_uid, owner.pw_gid)
            file.write(payload)
            file.flush()
            os.fsync(file.fileno())
    except BaseException:
        path.unlink(missing_ok=True)
        raise


def compare_main():
    request = urllib.request.Request(
        "https://api.github.com/repos/vl-ktk/ai-agent-engine/git/ref/heads/main",
        headers={"User-Agent": "ai-agent-engine-web18-owner"},
    )
    with urllib.request.urlopen(request, timeout=18) as response:
        actual = json.load(response)["object"]["sha"]
    if actual != os.environ["AE_REQUEST_SHA"]:
        raise RuntimeError("OWNER_GIT_MAIN_CHANGED_HOLD")


def mcp_idle(interpreter):
    env = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin",
           "LANG": "C.UTF-8", "HOME": str(STATE)}
    value = external([
        "/usr/sbin/runuser", "-u", "ae-runtime", "--",
        str(interpreter), "-I", "-c", MCP_PROBE,
    ], timeout=75, env=env)
    if value.strip() != b"MCP_IDLE_27":
        raise RuntimeError("OWNER_MCP_IDLE_HOLD")


def http_health():
    for _ in range(30):
        try:
            urllib.request.urlopen("http://127.0.0.1:9381/mcp", timeout=2)
        except urllib.error.HTTPError as exc:
            if exc.code == 401:
                return
        except OSError:
            pass
        time.sleep(.5)
    raise RuntimeError("OWNER_MCP_HTTP_HEALTH_HOLD")


def routes_verified(chat_url):
    """Read from the only live writer's DB without exporting the pinned URL."""
    with closing(sqlite3.connect(
        "file:" + str(STATE / "tasks.sqlite") + "?mode=ro",
        uri=True, timeout=5,
    )) as db:
        db.execute("PRAGMA query_only=ON")
        rows = db.execute(
            """SELECT agent_id, chatgpt_project_id, direct_url, revision
               FROM ae_chatgpt_routes
               WHERE owner_id=? AND project_id=?""",
            ("vl-ktk", "ai-agent-engine"),
        ).fetchall()
    return (len(rows) == 1 and rows[0] ==
            ("gpt1", PROJECT_ID, chat_url, 1))


def verify_owner_ui(urls):
    """Require the already observed Project+chat editors, not any new tab."""
    helper = import_helper("web18_owner_route_preflight")
    checker = import_helper("web18_verify_owner_chat_url")
    pages = import_helper("web18_verify_browser_session").local_pages()
    initial = helper.evaluate(private_config()[1], urls, pages, checker)
    if not all(initial[k] for k in (
            "project_tab_ready", "chat_tab_ready",
            "pinned_ack_verified", "addon_active", "tunnel_active")):
        raise RuntimeError("OWNER_BROWSER_UI_HOLD")
    if initial["chatgpt_policy_ready"]:
        raise RuntimeError("OWNER_POLICY_ALREADY_ENABLED_HOLD")


def stage_new_release(source):
    promotion = import_helper_promotion()
    wheel, manifest = promotion.verified_bundle(Path.cwd() / "bundle", source)
    if manifest["source_commit"] != source:
        raise RuntimeError("OWNER_WHEEL_SOURCE_MISMATCH")
    if shutil.disk_usage(APP).free < 1024 * 1024 * 1024:
        raise RuntimeError("OWNER_DISK_SPACE_HOLD")
    release = APP / "releases" / source
    release.mkdir(mode=0o755, exist_ok=False)
    external(["/usr/bin/python3", "-m", "venv", str(release / "venv")], timeout=120)
    interpreter = release / "venv/bin/python"
    external([
        str(interpreter), "-m", "pip", "install",
        "--disable-pip-version-check",
        str(wheel), "mcp==2.3.0", "playwright==1.62.0",
    ], timeout=300)
    external([
        str(interpreter), "-I", "-c",
        "import ai_agent_engine.chatgpt_web_route_host, "
        "ai_agent_engine.browser_runtime, mcp, playwright, uvicorn",
    ], timeout=40)
    for folder, _dirs, files in os.walk(release, followlinks=False):
        os.chmod(folder, 0o755)
        for name in files:
            p = Path(folder) / name
            if not p.is_symlink():
                os.chmod(p, 0o755 if p.stat().st_mode & 0o111 else 0o644)
    return interpreter


def import_helper_promotion():
    path = Path("infra/deploy/promotion.py").resolve()
    spec = importlib.util.spec_from_file_location("web18_promotion", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("OWNER_PROMOTION_MISSING")
    p = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(p)
    return p


def swap_release(target):
    temporary = APP / ("next-owner-route-" + os.environ["AE_REQUEST_ID"])
    os.symlink("releases/" + target, temporary)
    os.replace(temporary, APP / "current")


def bind_once(interpreter, pin_file):
    env = {
        "PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8",
        "HOME": str(STATE),
        "AE_PRIVATE_ROUTE_REQ": os.environ["AE_REQUEST_ID"],
    }
    output = external([
        "/usr/sbin/runuser", "-u", "ae-runtime", "--",
        str(interpreter), "-I", "-c", ONE_SHOT_BIND,
    ], timeout=90, env=env)
    if output.strip() != b"OWNER_ROUTE_BOUND":
        raise RuntimeError("OWNER_ROUTE_BIND_NO_RECEIPT")


def main():
    baseline()
    if not UNIT_PATH.is_file() or UNIT_PATH.is_symlink():
        raise RuntimeError("OWNER_UNIT_HOLD")
    unit = UNIT_PATH.read_text(encoding="utf-8")
    if (("--config " + str(CONFIG)) not in unit
            or " --token-file " + str(STATE / "owner-token") not in unit
            or "--owner-pinned-chat-file" in unit
            or "ExecStart=" + str(APP / "current/venv/bin/python") not in unit):
        raise RuntimeError("OWNER_UNIT_CHANGED_HOLD")
    source = os.environ["AE_SOURCE_SHA"]
    urls = import_helper("web18_owner_route_preflight").pinned_ack()
    raw_config, initial, owner = private_config()
    verify_owner_ui(urls)
    new_config = scoped_config(initial, urls[1])
    previous_interpreter = APP / "releases" / PREVIOUS_ADDON / "venv/bin/python"
    mcp_idle(previous_interpreter)
    interpreter = stage_new_release(source)
    evidence = Path(os.environ["AE_EVIDENCE"])
    (evidence / "original-config.json").write_bytes(raw_config)
    (evidence / "original-config.json").chmod(0o600)
    pin_path = STATE / ("owner-route-" + os.environ["AE_REQUEST_ID"] + ".json")
    temp_config = STATE / ("policy-next-" + os.environ["AE_REQUEST_ID"] + ".json")
    private_write(pin_path, (json.dumps({
        "agent_id": "gpt1", "chatgpt_project_id": PROJECT_ID,
        "direct_url": urls[1],
    }, ensure_ascii=True) + "\n").encode("utf-8"), owner)

    stopped, policy_switched, release_switched = False, False, False
    try:
        # Exact baseline must still hold immediately before any live mutation.
        baseline()
        compare_main()
        mcp_idle(previous_interpreter)
        external(["/usr/bin/systemctl", "stop", UNIT], timeout=40)
        stopped = True
        # No second writer can now hold the TaskInbox database.
        import_helper("web18_owner_route_preflight").baseline()
        with closing(sqlite3.connect(
            "file:" + str(STATE / "tasks.sqlite") + "?mode=ro",
            uri=True, timeout=6,
        )) as db, closing(sqlite3.connect(str(evidence / "tasks-before.sqlite"))) as backup:
            db.backup(backup)
        (evidence / "tasks-before.sqlite").chmod(0o600)

        private_write(temp_config,
                      (json.dumps(new_config, sort_keys=True) + "\n").encode(),
                      owner)
        os.replace(temp_config, CONFIG)
        policy_switched = True
        swap_release(source)
        release_switched = True
        bind_once(interpreter, pin_path)
        if not routes_verified(urls[1]):
            raise RuntimeError("OWNER_ROUTE_READBACK_HOLD")
        external(["/usr/bin/systemctl", "start", UNIT], timeout=45)
        http_health()
        mcp_idle(interpreter)
        if not routes_verified(urls[1]):
            raise RuntimeError("OWNER_ROUTE_AFTER_START_HOLD")
        external(["/usr/bin/systemctl", "restart", UNIT], timeout=60)
        http_health()
        mcp_idle(interpreter)
        if not routes_verified(urls[1]):
            raise RuntimeError("OWNER_ROUTE_AFTER_RESTART_HOLD")
        if not system_active(TUNNEL):
            raise RuntimeError("OWNER_TUNNEL_UNHEALTHY_HOLD")
        if os.readlink(ROOT / "current") != "releases/" + EXPECTED_CORE:
            raise RuntimeError("OWNER_CORE_CHANGED_HOLD")
        print("WEB18_OWNER_ROUTE_BIND " + json.dumps({
            "status": "OWNER_ROUTE_REGISTERED_AND_RESTART_VERIFIED",
            "addon_release": source,
            "addon_rollback": PREVIOUS_ADDON,
            "core_unchanged": True,
            "mcp_tools": 27,
            "project_scope_exact": True,
            "pinned_chat_record_persistent": True,
            "service_restarted": True,
            "tunnel_active": True,
            "browser_send": False,
            "browser_navigation": False,
            "private_urls_exported": False,
            "browser_profile_untouched": True,
            "existing_task_rows_preserved": True,
        }, sort_keys=True, separators=(",", ":")), flush=True)
    except BaseException:
        # Only revert this request's source/config. Do not erase route/message
        # rows written to the existing single-writer DB.
        if stopped:
            external(["/usr/bin/systemctl", "stop", UNIT], timeout=45)
            if release_switched:
                swap_release(PREVIOUS_ADDON)
            if policy_switched:
                recovery = STATE / ("policy-rollback-" + os.environ["AE_REQUEST_ID"] + ".json")
                private_write(recovery, raw_config, owner)
                os.replace(recovery, CONFIG)
            external(["/usr/bin/systemctl", "start", UNIT], timeout=45)
            http_health()
            if not system_active(TUNNEL):
                external(["/usr/bin/systemctl", "restart", TUNNEL], timeout=40)
        raise
    finally:
        # The only owner-private temporary file created here: no public URL.
        pin_path.unlink(missing_ok=True)
        temp_config.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
