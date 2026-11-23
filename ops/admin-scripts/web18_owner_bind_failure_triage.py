"""WEB-18: sanitized read-only Netcup triage of first owner route bind HOLD.

The previous admin request failed at its unprivileged one-shot bind; this
observes installed-source imports, loopback CDP attach and editor shapes.
No second SQLite writer, browser navigation, Send, profile reads, private
URL export or service changes. Never repeat the previous mutation blindly.
"""
from __future__ import annotations

from contextlib import closing
import importlib.util
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import subprocess

HERE = Path(__file__).resolve().parent
ROOT = Path("/opt/ai-agent-engine")
APP = ROOT / "web18-mcp"
STATE = Path("/var/lib/ai-agent-engine/web18-mcp")
EXPECTED_CORE = "0e04af007375d82daf8f7d3b36c71abb0c784e0b"
OLD_ADDON = "58fb7bfd780040ed4448f668a3c45f48f46da2c4"
STAGED_SOURCE = "3c276f45674e70bd44b5d1b989136e5da82a1f84"

PROBE = r'''
import json,sys
payload=json.load(sys.stdin)
result={"python_installed":False,"cdp_attached":False,"one_context":False,
        "project_tab_unique":False,"chat_tab_unique":False,
        "project_editor_ready":False,"chat_editor_ready":False,
        "status":"UNINSPECTED"}
try:
 from playwright.sync_api import sync_playwright
 from ai_agent_engine.chatgpt_web_route_capture import _project_view, _page_ui_ready
 from ai_agent_engine.chatgpt_web_route_host import bind_existing_owner_project_chat
 result["python_installed"]=True
 with sync_playwright() as playwright:
  browser=playwright.chromium.connect_over_cdp("http://127.0.0.1:9222",timeout=10000)
  contexts=browser.contexts
  result["cdp_attached"]=True
  result["one_context"]=len(contexts)==1
  pages=contexts[0].pages if len(contexts)==1 else []
  project=[p for p in pages if _project_view(p.url,payload["project_id"])]
  chat=[p for p in pages if p.url==payload["chat_url"]]
  result["project_tab_unique"]=len(project)==1
  result["chat_tab_unique"]=len(chat)==1
  if len(project)==1:result["project_editor_ready"]=_page_ui_ready(project[0])
  if len(chat)==1:result["chat_editor_ready"]=_page_ui_ready(chat[0])
  result["status"]="CHROME_UI_READY" if all(result[k] for k in
    ("python_installed","cdp_attached","one_context","project_tab_unique",
     "chat_tab_unique","project_editor_ready","chat_editor_ready")) else "CHROME_UI_SHAPE_HOLD"
except ImportError:
 result["status"]="SOURCE_IMPORT_HOLD"
except Exception:
 result["status"]="CDP_OR_UI_UNAVAILABLE"
print("OWNER_BIND_READONLY_PROBE "+json.dumps(result,sort_keys=True,separators=(",",":")))
'''


def helper(name):
    spec = importlib.util.spec_from_file_location(name, HERE / (name + ".py"))
    if spec is None or spec.loader is None:
        raise RuntimeError("OWNER_DIAGNOSTIC_HELPER_HOLD")
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


def check_base():
    if (os.geteuid() != 0
            or os.environ.get("AE_EXPECTED_CURRENT") != EXPECTED_CORE
            or not re.fullmatch(r"[0-9a-f]{32}",
                                os.environ.get("AE_REQUEST_ID", ""))
            or os.readlink(ROOT / "current") != "releases/" + EXPECTED_CORE):
        raise RuntimeError("OWNER_BASELINE_HOLD")
    addon_link = os.readlink(APP / "current")
    if addon_link not in ("releases/" + OLD_ADDON,
                          "releases/" + STAGED_SOURCE):
        raise RuntimeError("OWNER_UNKNOWN_ADDON_HOLD")
    return addon_link


def inspect_database(chat_url):
    path = STATE / "tasks.sqlite"
    uri = "file:" + str(path) + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True, timeout=5)) as db:
        db.execute("PRAGMA query_only=ON")
        exists = db.execute("""SELECT count(*) FROM sqlite_master
                                WHERE name='ae_chatgpt_routes'""").fetchone()[0] == 1
        rows = db.execute("""SELECT agent_id,chatgpt_project_id,direct_url,revision
                             FROM ae_chatgpt_routes
                             WHERE owner_id=? AND project_id=?""",
                          ("vl-ktk", "ai-agent-engine")).fetchall() if exists else []
    return {"route_table_exists": exists,
            "expected_route_present": (len(rows)==1 and
                rows[0] == ("gpt1",
                "g-p-6afb16c6a7e4819188b93bda33bccf59",
                chat_url, 1)),
            "owner_route_count": len(rows)}


def main():
    active = check_base()
    urls = helper("web18_owner_route_preflight").pinned_ack()
    config = helper("web18_owner_route_preflight").owner_config()
    scope = ("chatgpt.com" in config.get("allowed_hosts", ())
             and any(p.startswith("https://chatgpt.com/g/g-p-6afb16c6a7e4819188b93bda33bccf59-ai-agent-engine/")
                     for p in config.get("allowed_url_prefixes", ())))
    staged = APP / "releases" / STAGED_SOURCE / "venv/bin/python"
    child = {"status": "NEW_RELEASE_NOT_STAGED"}
    if staged.is_file():
        data = json.dumps({
            "project_id": "g-p-6afb16c6a7e4819188b93bda33bccf59",
            "chat_url": urls[1],
        }).encode("utf-8")
        proc = subprocess.run(
            ["/usr/sbin/runuser", "-u", "ae-runtime", "--",
             str(staged), "-I", "-c", PROBE],
            input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            timeout=40, check=False,
            env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin",
                 "LANG":"C.UTF-8","HOME":str(STATE)},
        )
        if proc.returncode == 0:
            try:
                line = proc.stdout.decode().strip()
                if not line.startswith("OWNER_BIND_READONLY_PROBE "):
                    raise ValueError("unexpected output")
                child = json.loads(line.split(" ", 1)[1])
                if set(child) != {"python_installed","cdp_attached","one_context",
                                 "project_tab_unique","chat_tab_unique",
                                 "project_editor_ready","chat_editor_ready","status"}:
                    raise ValueError("invalid output shape")
                if any(type(v) is not bool for k,v in child.items() if k!="status"):
                    raise ValueError("invalid output type")
            except (UnicodeError, ValueError):
                child = {"status": "CHILD_OUTPUT_HOLD"}
        else:
            child = {"status": "CHILD_RUNTIME_HOLD"}

    result = {
        "status": "OWNER_BIND_READONLY_DIAGNOSIS",
        "addon_restored": active == "releases/" + OLD_ADDON,
        "policy_restored": not scope,
        "addon_active": helper("web18_owner_route_preflight").service_active("ae-web18-browser.service"),
        "tunnel_active": helper("web18_owner_route_preflight").service_active("ae-web18-tunnel.service"),
        "staged_source_present": staged.is_file(),
        "route": inspect_database(urls[1]),
        "browser": child,
        "browser_navigation": False,
        "browser_send": False,
        "sqlite_mutated": False,
        "private_urls_exported": False,
        "services_mutated": False,
    }
    print("WEB18_BIND_TRIAGE " + json.dumps(
        result, sort_keys=True, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    main()
