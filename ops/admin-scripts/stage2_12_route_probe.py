"""Stage 2.12: read-only registered route/editor inspection under browser flock.

Runs the reviewed helper in an ephemeral ae-runtime child, without installing
source, restarting services, writing task SQLite or changing any browser page.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

CORE = "0e04af007375d82daf8f7d3b36c71abb0c784e0b"
ADDON = "582532f588e6d29dc087bbc30182fe59de70aa66"
ROOT = Path("/opt/ai-agent-engine")
STATE = Path("/var/lib/ai-agent-engine/web18-mcp")
MODULE_SHAS = {
    "chatgpt_web_routes": "157b2ecea57a30f3f4bb33867f379b6558dd92569b5e65f3be53a648f38043b0",
    "chatgpt_web_route_capture": "eb892240b5ab0213000e667c55ceae76e1723d784e72de4bd61456c4d11c3d9c",
}

CHILD = r"""
import dataclasses,hashlib,importlib,json,sqlite3,sys,threading,types
from pathlib import Path
stage="SOURCE"
try:
 data=json.loads(sys.stdin.read(60000))
 for name,digest in data["module_shas"].items():
  mod=importlib.import_module("ai_agent_engine."+name)
  if hashlib.sha256(Path(mod.__file__).read_bytes()).hexdigest()!=digest:
   raise RuntimeError("source")
 from ai_agent_engine.browser_runtime import private_file
 from ai_agent_engine.task_assignment import WorkspaceRoot
 from ai_agent_engine.chatgpt_web_routes import ChatGPTProjectRouteRegistry
 from playwright.sync_api import sync_playwright
 capture=types.ModuleType("ai_agent_engine.chatgpt_web_route_capture")
 capture.__package__="ai_agent_engine"
 sys.modules[capture.__name__]=capture
 exec(compile(data["capture"],"<reviewed-route-capture>","exec"),capture.__dict__)
 module=types.ModuleType("ai_agent_engine._stage2_readiness_probe")
 module.__package__="ai_agent_engine"
 sys.modules[module.__name__]=module
 exec(compile(data["helper"],"<reviewed-readiness-helper>","exec"),module.__dict__)
 stage="CONFIG"
 state=Path("/var/lib/ai-agent-engine/web18-mcp")
 cfg=json.loads(private_file(state/"config.json"))
 if (cfg.get("owner_id")!="vl-ktk" or cfg.get("project_id")!="ai-agent-engine"
     or cfg.get("worker_id")!="web18-browser"
     or cfg.get("cdp_endpoint")!="http://127.0.0.1:9222"
     or cfg.get("database")!=str(state/"tasks.sqlite")
     or cfg.get("browser_leases")!=str(state/"browser-leases")
     or "chatgpt.com" not in cfg.get("allowed_hosts",[])):
  raise RuntimeError("config")
 stage="LEASE"
 lease=WorkspaceRoot(Path(cfg["browser_leases"])).acquire("web18")
 try:
  stage="READONLY_ROUTES"
  with sqlite3.connect("file:"+str(state/"tasks.sqlite")+"?mode=ro",uri=True,timeout=5) as db:
   db.execute("PRAGMA query_only=ON")
   projects=db.execute("SELECT DISTINCT chatgpt_project_id FROM ae_chatgpt_routes WHERE owner_id=? AND project_id=?",
       ("vl-ktk","ai-agent-engine")).fetchall()
   if len(projects)!=1:
    raise RuntimeError("project")
   registry=ChatGPTProjectRouteRegistry(db,threading.RLock(),owner_id="vl-ktk",
       project_id="ai-agent-engine",chatgpt_project_id=projects[0][0],
       allowed_agents=frozenset({"gpt1","gpt2"}))
   before=tuple(registry.history(agent_id=a) for a in ("gpt1","gpt2"))
   for history in before:
    if not history or not any(history[-1].direct_url.startswith(p)
        for p in cfg.get("allowed_url_prefixes",[]) if type(p) is str):
     raise RuntimeError("scope")
   stage="CONNECT"
   with sync_playwright() as pw:
    browser=pw.chromium.connect_over_cdp(cfg["cdp_endpoint"],timeout=12000)
    stage="OBSERVE"
    results=module.inspect_registered_routes(registry,browser,agents=("gpt1","gpt2"))
    if before!=tuple(registry.history(agent_id=a) for a in ("gpt1","gpt2")) or db.total_changes:
     raise RuntimeError("drift")
    from ai_agent_engine.chatgpt_web_route_capture import _project_view,_page_ui_ready
    shape={"contexts":min(99,len(browser.contexts)),"project_tabs":0,
           "project_ui_ready":False,"chat_tabs":[0,0],"chat_ui_ready":[False,False],
           "recognized_editors":[0,0],"generic_editors":[0,0]}
    if len(browser.contexts)==1:
     pages=browser.contexts[0].pages
     projects=[p for p in pages if _project_view(p.url,registry.chatgpt_project_id)]
     shape["project_tabs"]=min(99,len(projects))
     shape["project_ui_ready"]=len(projects)==1 and _page_ui_ready(projects[0])
     for i,agent in enumerate(("gpt1","gpt2")):
      matches=[p for p in pages if p.url==registry.active(agent_id=agent).direct_url]
      shape["chat_tabs"][i]=min(99,len(matches))
      if len(matches)==1:
       shape["chat_ui_ready"][i]=_page_ui_ready(matches[0])
       shape["recognized_editors"][i]=min(99,matches[0].locator(module._EDITOR).count())
       shape["generic_editors"][i]=min(99,matches[0].locator('[contenteditable="true"], textarea, [role="textbox"]').count())
    output={"status":"OBSERVED","shape":shape,"routes":[dataclasses.asdict(r) for r in results],
            "sqlite_changes":0,"browser_mutations":False}
 finally:
  lease.close()
except Exception:
 output={"status":"HOLD","stage":stage}
print(json.dumps(output,sort_keys=True),flush=True)
"""


def baseline():
    if (os.geteuid() != 0
            or os.environ.get("AE_EXPECTED_CURRENT") != CORE
            or not re.fullmatch(r"[0-9a-f]{32}", os.environ.get("AE_REQUEST_ID", ""))
            or os.readlink(ROOT / "current") != "releases/" + CORE
            or os.readlink(ROOT / "web18-mcp/current") != "releases/" + ADDON):
        raise RuntimeError("STAGE2_12_RELEASE_HOLD")


def validate_result(raw):
    data = json.loads(raw)
    if data.get("status") == "HOLD" and set(data) == {"status", "stage"}:
        if data["stage"] in ("SOURCE", "CONFIG", "LEASE", "READONLY_ROUTES", "CONNECT", "OBSERVE"):
            return data
    if (set(data) != {"status", "shape", "routes", "sqlite_changes", "browser_mutations"}
            or data["status"] != "OBSERVED" or data["sqlite_changes"] != 0
            or data["browser_mutations"] is not False
            or type(data["routes"]) is not list or len(data["routes"]) != 2):
        raise ValueError("STAGE2_12_RESULT_HOLD")
    shape = data["shape"]
    if (type(shape) is not dict or set(shape) != {
            "contexts", "project_tabs", "project_ui_ready", "chat_tabs", "chat_ui_ready",
            "recognized_editors", "generic_editors"}):
        raise ValueError("STAGE2_12_SHAPE_HOLD")
    for key in ("contexts", "project_tabs"):
        if type(shape[key]) is not int or not 0 <= shape[key] <= 99:
            raise ValueError("STAGE2_12_SHAPE_HOLD")
    if type(shape["project_ui_ready"]) is not bool:
        raise ValueError("STAGE2_12_SHAPE_HOLD")
    for key in ("chat_tabs", "recognized_editors", "generic_editors", "chat_ui_ready"):
        values = shape[key]
        if type(values) is not list or len(values) != 2:
            raise ValueError("STAGE2_12_SHAPE_HOLD")
        if key == "chat_ui_ready":
            valid = all(type(v) is bool for v in values)
        else:
            valid = all(type(v) is int and 0 <= v <= 99 for v in values)
        if not valid:
            raise ValueError("STAGE2_12_SHAPE_HOLD")
    for route, agent in zip(data["routes"], ("gpt1", "gpt2")):
        if (set(route) != {"agent_id", "revision", "route_editor", "draft_text"}
                or route["agent_id"] != agent
                or not (route["revision"] is None or
                        type(route["revision"]) is int and route["revision"] >= 1)
                or route["route_editor"] not in ("OBSERVED", "UNVERIFIED")
                or route["draft_text"] not in ("PRESENT", "EMPTY_TEXT", "UNVERIFIED")):
            raise ValueError("STAGE2_12_RESULT_HOLD")
    return data


def main():
    baseline()
    helper = (Path(__file__).resolve().parents[2] /
              "ai_agent_engine/chatgpt_web_route_readiness.py").read_text(encoding="utf-8")
    result = subprocess.run(
        ["/usr/sbin/runuser", "-u", "ae-runtime", "--",
         str(ROOT / "web18-mcp/current/venv/bin/python"), "-I", "-c", CHILD],
        input=json.dumps({"helper": helper, "module_shas": MODULE_SHAS,
                          "capture": (Path(__file__).resolve().parents[2] /
                            "ai_agent_engine/chatgpt_web_route_capture.py").read_text(encoding="utf-8")}),
        text=True, capture_output=True, timeout=60,
        env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "HOME": str(STATE)})
    baseline()
    if result.returncode or len(result.stdout) > 4096:
        raise RuntimeError("STAGE2_12_CHILD_HOLD")
    print("STAGE2_12_ROUTES " + json.dumps(validate_result(result.stdout), sort_keys=True), flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        print("STAGE2_12_ROUTES_HOLD", flush=True)
        raise SystemExit(1)
