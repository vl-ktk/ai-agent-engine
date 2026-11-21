"""Exercise the real CDPBrowserPort composer finder on the existing project tab.

The adapter is constructed with an intentionally unusable send-page opener.
This is NOT a model/effort authorization, conversation URL pin, or live send.
No page creation, navigation, typing, clicking, text or credential access.
"""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess


HERE = Path(__file__).resolve().parent
ROOT = Path("/opt/ai-agent-engine")
EXPECTED = "0e04af007375d82daf8f7d3b36c71abb0c784e0b"
RUNTIME_SOURCE = "cd5d47a3428f0d4da3c0ed2b45b7a95d95ecd40d"
RESULT_KEYS = frozenset(("one_context", "page_count", "project_tab_count",
                         "home_tab_count", "adapter_constructed",
                         "adapter_editor_found", "editor_role_count",
                         "model_control_count"))

# Only URL classification, DOM locator counts and visibility are inspected.
# The dummy conversation URL is never opened: never_open() rejects any attempt.
CHILD_PROBE = '''import json,re
from urllib.parse import urlsplit
from ai_agent_engine.chatgpt_web_cdp import CDPBrowserConfig,CDPBrowserPort
from ai_agent_engine.chatgpt_web_failures import WebPortFault
from ai_agent_engine.chatgpt_web_sessions import WebAgentProfile
from playwright.sync_api import sync_playwright
project="g-p-6afb16c6a7e4819188b93bda33bccf59"
def owner_project(url):
 try:
  p=urlsplit(url)
 except ValueError:
  return False
 parts=p.path.split("/")
 slug=parts[2] if len(parts)>2 and parts[1]=="g" else ""
 return (p.scheme=="https" and p.netloc=="chatgpt.com"
  and (slug==project or slug.startswith(project+"-"))
  and re.search(r"/c/[0-9a-f-]{32,36}/?$",p.path) is None)
def home(url):
 try:
  p=urlsplit(url)
  return p.scheme=="https" and p.netloc=="chatgpt.com" and p.path=="/"
 except ValueError:
  return False
def never_open(_):
 raise RuntimeError("read-only adapter gate: no browser page opener")
out={"one_context":False,"page_count":0,"project_tab_count":0,
 "home_tab_count":0,"adapter_constructed":False,"adapter_editor_found":False,
 "editor_role_count":0,"model_control_count":0}
with sync_playwright() as p:
 browser=p.chromium.connect_over_cdp("http://127.0.0.1:9222",timeout=15000)
 out["one_context"]=len(browser.contexts)==1
 if out["one_context"]:
  pages=browser.contexts[0].pages
  out["page_count"]=min(99,len(pages))
  if len(pages)<=8:
   targets=[page for page in pages if owner_project(page.url)]
   out["project_tab_count"]=min(99,len(targets))
   out["home_tab_count"]=min(99,sum(home(page.url) for page in pages))
   if len(targets)==1 and out["home_tab_count"]==1:
    page=targets[0]
    cfg=CDPBrowserConfig(cdp_endpoint="http://127.0.0.1:9222",
      conversation_url="https://chatgpt.com/g/"+project+
       "/c/00000000-0000-0000-0000-000000000000",
      chatgpt_project_id=project,model_id="gpt-readonly-probe",
      reasoning_effort="UNVERIFIED",
      project_label_selector="[data-probe-project]",project_label="UNVERIFIED",
      model_label_selector="[data-probe-model]",model_label="UNVERIFIED",
      effort_label_selector="[data-probe-effort]",effort_label="UNVERIFIED")
    profile=WebAgentProfile("owner","web18","readonly","probe-profile","probe-mailbox")
    adapter=CDPBrowserPort(profile,cfg,open_page=never_open)
    out["adapter_constructed"]=True
    try:
     adapter._composer(page)
     out["adapter_editor_found"]=True
    except WebPortFault:
     pass
    out["editor_role_count"]=min(99,page.locator(
      '[contenteditable="true"][role="textbox"]').count())
    out["model_control_count"]=min(99,page.locator(
      'button[data-testid*="model"], button[aria-label*="model"]').count())
print("WEB18_CHILD " + json.dumps(out,sort_keys=True,separators=(",",":")))
'''


def module(name: str):
    spec = importlib.util.spec_from_file_location(name, HERE / (name + ".py"))
    assert spec and spec.loader
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


def parse_result(output: str) -> dict:
    if (not output.startswith("WEB18_CHILD ") or len(output) > 350
            or output.count("\n") > 1):
        raise RuntimeError("unexpected unprivileged CDP result")
    result = json.loads(output.removeprefix("WEB18_CHILD "))
    booleans = {"one_context", "adapter_constructed", "adapter_editor_found"}
    counts = RESULT_KEYS - booleans
    if (type(result) is not dict or set(result) != RESULT_KEYS
            or any(type(result[key]) is not bool for key in booleans)
            or any(type(result[key]) is not int or not 0 <= result[key] <= 99
                   for key in counts)):
        raise RuntimeError("unexpected private browser result shape")
    return result


def main() -> None:
    browser = module("web18_persistent_chromium")
    installer = module("web18_install_reboot_autostart")
    browser.baseline()
    if (os.geteuid() != 0 or os.environ.get("AE_EXPECTED_CURRENT") != EXPECTED
            or not re.fullmatch(r"[0-9a-f]{32}", os.environ.get("AE_REQUEST_ID", ""))):
        raise RuntimeError("authenticated owner adapter probe required")
    if not installer.current_browser_healthy():
        raise RuntimeError("existing GUI Chromium unhealthy; HOLD")
    runtime = ROOT / "web18-web-runtimes" / RUNTIME_SOURCE
    manifest = runtime / "web18-runtime-manifest.json"
    if (runtime.is_symlink() or not runtime.is_dir() or manifest.is_symlink()
            or not manifest.is_file()):
        raise RuntimeError("immutable WEB-18 runtime missing; HOLD")
    data = json.loads(manifest.read_text(encoding="utf-8"))
    if (data.get("source_commit") != RUNTIME_SOURCE
            or data.get("playwright") != "1.65.2"):
        raise RuntimeError("isolated runtime identity changed; HOLD")
    python = runtime / "venv/bin/python"
    if not python.is_file():
        raise RuntimeError("isolated Python missing; HOLD")
    child = subprocess.run(["/usr/sbin/runuser", "-u", "ae-runtime", "--",
                            str(python), "-I", "-c", CHILD_PROBE],
                           stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.DEVNULL, text=True,
                           check=False, timeout=65)
    if child.returncode:
        raise RuntimeError("unprivileged read-only project adapter failed; HOLD")
    result = parse_result(child.stdout)
    browser.baseline()
    if not installer.current_browser_healthy():
        raise RuntimeError("browser changed during read-only adapter check; HOLD")
    ready = (result["one_context"] and result["project_tab_count"] == 1
             and result["home_tab_count"] == 1
             and result["adapter_constructed"] and result["adapter_editor_found"])
    print("WEB18_PROJECT_ADAPTER_READONLY " + json.dumps({
        "status": "PROJECT_ADAPTER_EDITOR_RECOGNIZED" if ready else
                  "PROJECT_ADAPTER_EDITOR_HOLD",
        **result, "model_and_effort_verified": False,
        "conversation_pin_verified": False, "browser_send": False,
        "browser_navigation": False, "conversation_text_read": False,
        "browser_profile_read": False, "production_unchanged": True,
    }, sort_keys=True, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    main()
