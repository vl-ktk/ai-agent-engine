"""Check WEB-18's real adapter against the existing ChatGPT tab, read-only.

The default adapter open_page deliberately opens/navigates a new tab; do NOT
invoke it for this checkpoint. Reuse only its constructor and _composer finder
on an already attached CDP Page. No send, model switch, page navigation,
credential access, conversation text, or private URLs are recorded.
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
PROJECT_ID = "g-p-6afb16c6a7e4819188b93bda33bccf59"
RESULT_KEYS = frozenset(("one_context", "owner_conversation_count",
                         "adapter_constructed", "editor_found",
                         "assistant_turn_count", "page_count"))

# Strictly bounded: no browser page creation, navigation, clicks or text read.
CHILD_PROBE = '''import json,re
from urllib.parse import urlsplit
from ai_agent_engine.chatgpt_web_cdp import CDPBrowserConfig,CDPBrowserPort
from ai_agent_engine.chatgpt_web_failures import WebPortFault
from ai_agent_engine.chatgpt_web_sessions import WebAgentProfile
from playwright.sync_api import sync_playwright
project="g-p-6afb16c6a7e4819188b93bda33bccf59"
def owned(url):
 try:
  parts=urlsplit(url)
 except ValueError:
  return False
 return (parts.scheme=="https" and parts.netloc=="chatgpt.com"
  and not parts.query and not parts.fragment
  and re.fullmatch(r"/g/"+project+r"(?:-[a-z0-9-]+)?/c/[0-9a-f-]{32,36}",parts.path) is not None)
flags={"one_context":False,"owner_conversation_count":0,"adapter_constructed":False,
 "editor_found":False,"assistant_turn_count":0,"page_count":0}
with sync_playwright() as p:
 browser=p.chromium.connect_over_cdp("http://127.0.0.1:9222",timeout=15000)
 flags["one_context"]=len(browser.contexts)==1
 if flags["one_context"]:
  pages=browser.contexts[0].pages
  flags["page_count"]=min(len(pages),99)
  if len(pages)<=8:
   targets=[page for page in pages if owned(page.url)]
   flags["owner_conversation_count"]=min(len(targets),99)
   if len(targets)==1:
    page=targets[0]
    cfg=CDPBrowserConfig(cdp_endpoint="http://127.0.0.1:9222",
      conversation_url=page.url,chatgpt_project_id=project,
      model_id="gpt-adapter-probe",reasoning_effort="unmeasured",
      project_label_selector="[data-web18-probe-project]",project_label="unmeasured",
      model_label_selector="[data-web18-probe-model]",model_label="unmeasured",
      effort_label_selector="[data-web18-probe-effort]",effort_label="unmeasured")
    profile=WebAgentProfile("owner","web18","readonly","probe-profile","probe-mailbox")
    adapter=CDPBrowserPort(profile,cfg)
    flags["adapter_constructed"]=True
    try:
     adapter._composer(page)
     flags["editor_found"]=True
    except WebPortFault:
     pass
    flags["assistant_turn_count"]=min(99,page.locator(
      '[data-message-author-role="assistant"]').count())
print("WEB18_CHILD " + json.dumps(flags,sort_keys=True,separators=(",",":")))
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
        raise RuntimeError("unexpected bounded browser result")
    result = json.loads(output.removeprefix("WEB18_CHILD "))
    if (type(result) is not dict or set(result) != RESULT_KEYS
            or any(type(result[key]) is not bool for key in
                   ("one_context", "adapter_constructed", "editor_found"))
            or any(type(result[key]) is not int or not 0 <= result[key] <= 99
                   for key in ("owner_conversation_count", "assistant_turn_count",
                               "page_count"))):
        raise RuntimeError("untrusted browser result shape")
    return result


def main() -> None:
    browser = module("web18_persistent_chromium")
    installer = module("web18_install_reboot_autostart")
    browser.baseline()
    if (os.geteuid() != 0
            or os.environ.get("AE_EXPECTED_CURRENT") != EXPECTED
            or not re.fullmatch(r"[0-9a-f]{32}", os.environ.get("AE_REQUEST_ID", ""))):
        raise RuntimeError("authenticated owner probe required")
    if not installer.current_browser_healthy():
        raise RuntimeError("owner Chromium no longer healthy; HOLD")
    runtime = ROOT / "web18-web-runtimes" / RUNTIME_SOURCE
    if runtime.is_symlink() or not runtime.is_dir():
        raise RuntimeError("pinned isolated runtime missing; HOLD")
    manifest = runtime / "web18-runtime-manifest.json"
    if manifest.is_symlink() or not manifest.is_file():
        raise RuntimeError("pinned isolated runtime manifest missing; HOLD")
    record = json.loads(manifest.read_text(encoding="utf-8"))
    if (record.get("source_commit") != RUNTIME_SOURCE
            or record.get("playwright") != "1.65.2"
            or record.get("greenlet") != "3.5.6"):
        raise RuntimeError("isolated runtime identity changed; HOLD")
    interpreter = runtime / "venv/bin/python"
    if not interpreter.is_file():
        raise RuntimeError("isolated Python missing; HOLD")
    child = subprocess.run(["/usr/sbin/runuser", "-u", "ae-runtime", "--",
                            str(interpreter), "-I", "-c", CHILD_PROBE],
                           stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.DEVNULL, timeout=65, text=True,
                           check=False)
    if child.returncode:
        raise RuntimeError("isolated adapter read-only probe failed; HOLD")
    flags = parse_result(child.stdout)
    browser.baseline()
    if not installer.current_browser_healthy():
        raise RuntimeError("owner Chromium changed during probe; HOLD")
    ready = (flags["one_context"] and flags["owner_conversation_count"] == 1
             and flags["adapter_constructed"] and flags["editor_found"])
    print("WEB18_LIVE_ADAPTER_READONLY " + json.dumps({
        "status": "ADAPTER_EXISTING_CHAT_RECOGNIZED" if ready else
                  "ADAPTER_READONLY_HOLD",
        **flags, "model_effort_labels_verified": False,
        "browser_send": False, "browser_navigation": False,
        "browser_profile_read": False, "conversation_text_read": False,
        "production_unchanged": True,
        "old_release_for_rollback": EXPECTED,
    }, sort_keys=True, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    main()
