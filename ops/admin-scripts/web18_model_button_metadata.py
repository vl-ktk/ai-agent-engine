"""Read bounded model-button state on the two existing owner pages only.

No clicks, navigation, typing, chat text export, credentials or tab changes.
Reports whitelisted structural booleans and bounded counts, never labels other
than whether the known 'Instant' model is already displayed.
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
BOOL_FIELDS = frozenset(("one_context", "exact_original_tabs",
                         "home_draft_nonempty", "project_draft_nonempty",
                         "home_button_visible", "project_button_visible",
                         "home_instant_label", "project_instant_label",
                         "home_has_popup", "project_has_popup",
                         "home_popup_closed", "project_popup_closed",
                         "home_button_collapsed", "project_button_collapsed",
                         "tabs_preserved", "urls_preserved"))
COUNT_FIELDS = frozenset(("before_count", "after_count",
                          "home_button_count", "project_button_count",
                          "home_editor_count", "project_editor_count",
                          "home_popup_count", "project_popup_count"))


CHILD_PROBE = r'''import json
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright
project="g-p-6afb16c6a7e4819188b93bda33bccf59"
out={"one_context":False,"exact_original_tabs":False,
 "home_draft_nonempty":False,"project_draft_nonempty":False,
 "home_button_visible":False,"project_button_visible":False,
 "home_instant_label":False,"project_instant_label":False,
 "home_has_popup":False,"project_has_popup":False,
 "home_popup_closed":False,"project_popup_closed":False,
 "home_button_collapsed":False,"project_button_collapsed":False,
 "tabs_preserved":False,"urls_preserved":False,
 "before_count":0,"after_count":0,"home_button_count":0,
 "project_button_count":0,"home_editor_count":0,"project_editor_count":0,
 "home_popup_count":0,"project_popup_count":0}
def is_home(address):
 try:
  u=urlsplit(address)
  return (u.scheme=="https" and u.netloc=="chatgpt.com" and
   u.path=="/" and not u.query and not u.fragment)
 except ValueError:
  return False
def is_project(address):
 try:
  u=urlsplit(address)
  parts=u.path.split("/")
  slug=parts[2] if len(parts)>2 and parts[1]=="g" else ""
  return (u.scheme=="https" and u.netloc=="chatgpt.com"
   and not u.query and not u.fragment
   and (slug==project or slug.startswith(project+"-"))
   and "/c/" not in u.path)
 except ValueError:
  return False
def popup_count(page):
 return page.evaluate("""() => [...document.querySelectorAll(
  '[role="menu"],[role="listbox"]')].filter(e=>
  e.getClientRects().length>0 &&
  getComputedStyle(e).visibility!=='hidden').length""")
def inspect(page,prefix):
 trigger=page.locator('button[aria-label="Select ChatGPT model"]')
 editor=page.locator('[contenteditable="true"][role="textbox"]')
 out[prefix+"_button_count"]=min(99,trigger.count())
 out[prefix+"_editor_count"]=min(99,editor.count())
 if out[prefix+"_editor_count"]==1:
  out[prefix+"_draft_nonempty"]=editor.evaluate(
   "e => !!(e.textContent||'').trim()") is True
 if out[prefix+"_button_count"]==1:
  out[prefix+"_button_visible"]=trigger.is_visible()
  out[prefix+"_instant_label"]=(trigger.inner_text(timeout=1500).strip()
   =="Instant")
  out[prefix+"_has_popup"]=(trigger.get_attribute("aria-haspopup") in
   ("menu","listbox","true"))
  out[prefix+"_button_collapsed"]=(trigger.get_attribute("aria-expanded")
   in (None,"false"))
 count=popup_count(page)
 out[prefix+"_popup_count"]=min(99,count)
 out[prefix+"_popup_closed"]=count==0
with sync_playwright() as p:
 browser=p.chromium.connect_over_cdp("http://127.0.0.1:9222",timeout=15000)
 out["one_context"]=len(browser.contexts)==1
 if out["one_context"]:
  context=browser.contexts[0]
  pages=list(context.pages)
  urls=[page.url for page in pages]
  out["before_count"]=min(99,len(pages))
  homes=[page for page in pages if is_home(page.url)]
  projects=[page for page in pages if is_project(page.url)]
  out["exact_original_tabs"]=(len(pages)==2 and len(homes)==1
   and len(projects)==1 and homes[0] is not projects[0])
  if out["exact_original_tabs"]:
   try:
    inspect(homes[0],"home")
    inspect(projects[0],"project")
   except Exception:
    # A missing UI field is an explicit hold, never a reason to click.
    pass
  current=list(context.pages)
  out["after_count"]=min(99,len(current))
  out["tabs_preserved"]=(len(current)==len(pages) and
   all(any(item is page for item in current) for page in pages))
  out["urls_preserved"]=(out["tabs_preserved"] and
   all(page.url==url for page,url in zip(pages,urls)))
print("WEB18_MODEL_BUTTON_CHILD "+json.dumps(
 out,sort_keys=True,separators=(",",":")))
'''


def module(name: str):
    spec = importlib.util.spec_from_file_location(name, HERE / (name + ".py"))
    assert spec and spec.loader
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


def parse_child(value: str) -> dict:
    marker = "WEB18_MODEL_BUTTON_CHILD "
    if (type(value) is not str or not value.startswith(marker)
            or len(value) > 1100 or value.count("\n") > 1):
        raise RuntimeError("untrusted button metadata; HOLD")
    doc = json.loads(value.removeprefix(marker))
    if (type(doc) is not dict or set(doc) != BOOL_FIELDS | COUNT_FIELDS
            or any(type(doc[key]) is not bool for key in BOOL_FIELDS)
            or any(type(doc[key]) is not int or not 0 <= doc[key] <= 99
                   for key in COUNT_FIELDS)):
        raise RuntimeError("unsafe button metadata; HOLD")
    return doc


def main() -> None:
    browser = module("web18_persistent_chromium")
    installer = module("web18_install_reboot_autostart")
    browser.baseline()
    if (os.geteuid() != 0 or os.environ.get("AE_EXPECTED_CURRENT") != EXPECTED
            or not re.fullmatch(r"[0-9a-f]{32}", os.environ.get("AE_REQUEST_ID", ""))):
        raise RuntimeError("authenticated owner read-only probe required")
    if not installer.current_browser_healthy():
        raise RuntimeError("owner Chromium unhealthy; HOLD")
    runtime = ROOT / "web18-web-runtimes" / RUNTIME_SOURCE
    manifest = runtime / "web18-runtime-manifest.json"
    if (runtime.is_symlink() or not runtime.is_dir() or manifest.is_symlink()
            or not manifest.is_file()):
        raise RuntimeError("isolated Playwright runtime missing; HOLD")
    record = json.loads(manifest.read_text(encoding="utf-8"))
    if (record.get("source_commit") != RUNTIME_SOURCE
            or record.get("playwright") != "1.65.2"):
        raise RuntimeError("unexpected Playwright runtime identity; HOLD")
    python = runtime / "venv/bin/python"
    if not python.is_file():
        raise RuntimeError("isolated Playwright interpreter missing; HOLD")
    child = subprocess.run(["/usr/sbin/runuser", "-u", "ae-runtime", "--",
                            str(python), "-I", "-c", CHILD_PROBE],
                           stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.DEVNULL, text=True, check=False,
                           timeout=60)
    if child.returncode:
        raise RuntimeError("button metadata child failed; HOLD")
    result = parse_child(child.stdout)
    browser.baseline()
    if not installer.current_browser_healthy():
        raise RuntimeError("owner Chromium changed during probe; HOLD")
    verified = (all(result[key] for key in BOOL_FIELDS)
                and result["before_count"] == 2
                and result["after_count"] == 2
                and result["home_button_count"] == 1
                and result["project_button_count"] == 1
                and result["home_editor_count"] == 1
                and result["project_editor_count"] == 1)
    print("WEB18_MODEL_BUTTON_METADATA " + json.dumps({
        "status": "BOTH_BUTTONS_VERIFIED_NO_CLICK" if verified else
                  "MODEL_BUTTON_HOLD", **result, "browser_send": False,
        "browser_click": False, "draft_content_exported": False,
        "production_unchanged": True,
    }, sort_keys=True, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    main()
