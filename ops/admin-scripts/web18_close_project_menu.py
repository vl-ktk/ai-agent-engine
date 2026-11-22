"""Close only the project model menu left open by the previous owner probe.

The prior probe called keyboard.press with an unsupported timeout keyword.
This bounded repair presses only Escape (if that exact menu is open). It never
clicks, selects, types, sends, creates/closes tabs or exports draft contents.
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
BOOL_FIELDS = frozenset(("one_context", "exact_owner_tabs",
                         "home_draft_before", "project_draft_before",
                         "instant_button_unique", "popup_has_instant_option",
                         "menu_already_closed",
                         "escape_sent", "project_popup_closed_after",
                         "home_draft_after", "project_draft_after",
                         "instant_label_stable", "tabs_preserved",
                         "urls_preserved"))
COUNT_FIELDS = frozenset(("before_count", "after_count",
                          "project_popup_before", "project_popup_after"))


CHILD_PROBE = r'''import json
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright
project="g-p-6afb16c6a7e4819188b93bda33bccf59"
out={"one_context":False,"exact_owner_tabs":False,
 "home_draft_before":False,"project_draft_before":False,
 "instant_button_unique":False,"popup_has_instant_option":False,
 "menu_already_closed":False,
 "escape_sent":False,"project_popup_closed_after":False,
 "home_draft_after":False,"project_draft_after":False,
 "instant_label_stable":False,"tabs_preserved":False,
 "urls_preserved":False,"before_count":0,"after_count":0,
 "project_popup_before":0,"project_popup_after":0}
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
def popup_has_instant(page):
 return page.evaluate("""() => {
  const shown=e=>!!e && e.getClientRects().length>0 &&
    getComputedStyle(e).visibility!=='hidden';
  const roots=[...document.querySelectorAll('[role="menu"],[role="listbox"]')]
    .filter(shown);
  return roots.length===1 && [...roots[0].querySelectorAll('*')].some(el=>
    shown(el) && el.children.length===0 &&
    (el.textContent||'').trim()==='Instant');
}""")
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
  out["exact_owner_tabs"]=(len(pages)==2 and len(homes)==1
   and len(projects)==1 and homes[0] is not projects[0])
  if out["exact_owner_tabs"]:
   home=homes[0]
   page=projects[0]
   home_editor=home.locator('[contenteditable="true"][role="textbox"]')
   project_editor=page.locator('[contenteditable="true"][role="textbox"]')
   trigger=page.locator('button[aria-label="Select ChatGPT model"]')
   try:
    out["home_draft_before"]=(home_editor.count()==1 and
     home_editor.evaluate("e => !!(e.textContent||'').trim()") is True)
    out["project_draft_before"]=(project_editor.count()==1 and
     project_editor.evaluate("e => !!(e.textContent||'').trim()") is True)
    out["instant_button_unique"]=(trigger.count()==1 and
     trigger.is_visible() and trigger.inner_text(timeout=1500).strip()
     =="Instant" and trigger.get_attribute("aria-haspopup") in
     ("menu","listbox","true"))
    count=popup_count(page)
    out["project_popup_before"]=min(99,count)
    out["menu_already_closed"]=count==0
    out["popup_has_instant_option"]=(count==1 and
     popup_has_instant(page) is True)
    if (out["home_draft_before"] and out["project_draft_before"]
        and out["popup_has_instant_option"] and count==1):
     page.keyboard.press("Escape")
     out["escape_sent"]=True
     page.wait_for_timeout(300)
    after=popup_count(page)
    out["project_popup_after"]=min(99,after)
    out["project_popup_closed_after"]=after==0
    out["instant_label_stable"]=(trigger.inner_text(timeout=1500).strip()
     =="Instant")
    out["home_draft_after"]=(home_editor.count()==1 and
     home_editor.evaluate("e => !!(e.textContent||'').trim()") is True)
    out["project_draft_after"]=(project_editor.count()==1 and
     project_editor.evaluate("e => !!(e.textContent||'').trim()") is True)
   except Exception:
    pass
  current=list(context.pages)
  out["after_count"]=min(99,len(current))
  out["tabs_preserved"]=(len(current)==len(pages) and
   all(any(item is page for item in current) for page in pages))
  out["urls_preserved"]=(out["tabs_preserved"] and
   all(page.url==url for page,url in zip(pages,urls)))
print("WEB18_CLOSE_MODEL_MENU_CHILD "+json.dumps(
 out,sort_keys=True,separators=(",",":")))
'''


def module(name: str):
    spec = importlib.util.spec_from_file_location(name, HERE / (name + ".py"))
    assert spec and spec.loader
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


def parse_child(value: str) -> dict:
    marker = "WEB18_CLOSE_MODEL_MENU_CHILD "
    if (type(value) is not str or not value.startswith(marker)
            or len(value) > 1100 or value.count("\n") > 1):
        raise RuntimeError("untrusted menu cleanup output; HOLD")
    doc = json.loads(value.removeprefix(marker))
    if (type(doc) is not dict or set(doc) != BOOL_FIELDS | COUNT_FIELDS
            or any(type(doc[key]) is not bool for key in BOOL_FIELDS)
            or any(type(doc[key]) is not int or not 0 <= doc[key] <= 99
                   for key in COUNT_FIELDS)):
        raise RuntimeError("unsafe menu cleanup result; HOLD")
    return doc


def main() -> None:
    browser = module("web18_persistent_chromium")
    installer = module("web18_install_reboot_autostart")
    browser.baseline()
    if (os.geteuid() != 0 or os.environ.get("AE_EXPECTED_CURRENT") != EXPECTED
            or not re.fullmatch(r"[0-9a-f]{32}", os.environ.get("AE_REQUEST_ID", ""))):
        raise RuntimeError("authenticated owner menu cleanup required")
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
                           timeout=45)
    if child.returncode:
        raise RuntimeError("menu cleanup child failed; HOLD")
    result = parse_child(child.stdout)
    browser.baseline()
    if not installer.current_browser_healthy():
        raise RuntimeError("Chromium changed during cleanup; HOLD")
    fixed = (result["exact_owner_tabs"] and result["one_context"]
             and result["home_draft_before"] and result["project_draft_before"]
             and result["popup_has_instant_option"]
             and result["project_popup_before"] == 1
             and result["escape_sent"] and result["project_popup_after"] == 0
             and result["project_popup_closed_after"]
             and result["instant_label_stable"] and result["home_draft_after"]
             and result["project_draft_after"] and result["tabs_preserved"]
             and result["urls_preserved"] and result["after_count"] == 2)
    already = (result["exact_owner_tabs"] and result["one_context"]
               and result["home_draft_before"] and result["project_draft_before"]
               and result["instant_button_unique"]
               and result["menu_already_closed"] and not result["escape_sent"]
               and not result["popup_has_instant_option"]
               and result["project_popup_before"] == 0
               and result["project_popup_closed_after"]
               and result["project_popup_after"] == 0
               and result["instant_label_stable"] and result["home_draft_after"]
               and result["project_draft_after"] and result["tabs_preserved"]
               and result["urls_preserved"] and result["after_count"] == 2)
    print("WEB18_CLOSE_PROJECT_MENU " + json.dumps({
        "status": ("PROJECT_MENU_CLOSED" if fixed else
                   "PROJECT_MENU_ALREADY_CLOSED" if already else "MENU_CLEANUP_HOLD"),
        **result, "model_or_effort_selected": False, "browser_send": False,
        "draft_content_exported": False, "production_unchanged": True,
    }, sort_keys=True, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    main()
