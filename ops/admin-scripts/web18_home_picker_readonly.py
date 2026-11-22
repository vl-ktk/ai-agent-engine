"""Inspect the unified model picker on the blank owner home page only.

Never clicks the protected project page. No navigation, page creation, model
selection, input, Send, draft export, credentials or profile access.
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
MODES = ("Instant", "Medium", "High", "Extra High", "Pro Standard",
         "Pro Extended")
BOOL_FIELDS = frozenset(("one_context", "exact_original_tabs",
                         "project_draft_before", "project_draft_after",
                         "home_editor_empty_before", "home_editor_empty_after",
                         "trigger_unique_closed", "trigger_clicked",
                         "escape_sent", "popup_seen", "popup_closed",
                         "model_label_stable", "original_urls_preserved",
                         "original_tabs_preserved"))
COUNT_FIELDS = frozenset(("before_count", "after_count", "popup_count",
                          "item_count"))


CHILD_PROBE = r'''import json
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright
project="g-p-6afb16c6a7e4819188b93bda33bccf59"
allowed=("Instant","Medium","High","Extra High","Pro Standard","Pro Extended")
out={"one_context":False,"exact_original_tabs":False,
 "project_draft_before":False,"project_draft_after":False,
 "home_editor_empty_before":False,"home_editor_empty_after":False,
 "trigger_unique_closed":False,"trigger_clicked":False,
 "escape_sent":False,"popup_seen":False,"popup_closed":False,
 "model_label_stable":False,"original_urls_preserved":False,
 "original_tabs_preserved":False,"before_count":0,"after_count":0,
 "popup_count":0,"item_count":0,"modes":[]}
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
def menu_count(page):
 return page.evaluate("""() => [...document.querySelectorAll(
  '[role="menu"],[role="listbox"]')].filter(e=>
  e.getClientRects().length>0 &&
  getComputedStyle(e).visibility!=='hidden').length""")
def inspect_menu(page):
 return page.evaluate("""() => {
  const shown=e=>!!e && e.getClientRects().length>0 &&
    getComputedStyle(e).visibility!=='hidden';
  const roots=[...document.querySelectorAll('[role="menu"],[role="listbox"]')]
    .filter(shown);
  const items=[...document.querySelectorAll(
    '[role="menuitem"],[role="menuitemradio"],[role="option"],'+
    '[data-radix-collection-item]')].filter(shown);
  const allowed=['Instant','Medium','High','Extra High','Pro Standard',
    'Pro Extended'];
  const modes=allowed.filter(mode=>roots.some(root=>
    [...root.querySelectorAll('*')].some(el=>shown(el) &&
      el.children.length===0 && (el.textContent||'').trim()===mode)));
  return {popup_count:Math.min(99,roots.length),
    item_count:Math.min(99,items.length),modes};
}""")
with sync_playwright() as p:
 browser=p.chromium.connect_over_cdp("http://127.0.0.1:9222",timeout=15000)
 out["one_context"]=len(browser.contexts)==1
 if out["one_context"]:
  context=browser.contexts[0]
  pages=list(context.pages)
  original_urls=[page.url for page in pages]
  out["before_count"]=min(99,len(pages))
  homes=[page for page in pages if is_home(page.url)]
  projects=[page for page in pages if is_project(page.url)]
  out["exact_original_tabs"]=(len(pages)==2 and len(homes)==1
   and len(projects)==1 and homes[0] is not projects[0])
  if out["exact_original_tabs"]:
   home=homes[0]
   original=projects[0]
   project_editor=original.locator('[contenteditable="true"][role="textbox"]')
   home_editor=home.locator('[contenteditable="true"][role="textbox"]')
   trigger=home.locator('button[aria-label="Select ChatGPT model"]')
   try:
    out["project_draft_before"]=(project_editor.count()==1 and
     project_editor.evaluate("e => !!(e.textContent||'').trim()") is True)
    out["home_editor_empty_before"]=(home_editor.count()==1 and
     home_editor.evaluate("e => !(e.textContent||'').trim()") is True)
    closed_before=menu_count(home)==0
    label_before=trigger.inner_text(timeout=1500).strip()
    out["trigger_unique_closed"]=(trigger.count()==1 and
     trigger.is_visible() and label_before=="Instant" and
     trigger.get_attribute("aria-haspopup") in ("menu","listbox","true")
     and trigger.get_attribute("aria-expanded") in (None,"false")
     and closed_before)
    if (out["project_draft_before"] and out["home_editor_empty_before"]
        and out["trigger_unique_closed"]):
     try:
      trigger.click(timeout=3500)
      out["trigger_clicked"]=True
      home.wait_for_timeout(350)
      out.update(inspect_menu(home))
      out["popup_seen"]=out["popup_count"]>=1
     finally:
      home.keyboard.press("Escape",timeout=3500)
      out["escape_sent"]=True
      out["popup_closed"]=menu_count(home)==0
    out["model_label_stable"]=(trigger.inner_text(timeout=1500).strip()
     ==label_before)
    out["home_editor_empty_after"]=(home_editor.count()==1 and
     home_editor.evaluate("e => !(e.textContent||'').trim()") is True)
    out["project_draft_after"]=(project_editor.count()==1 and
     project_editor.evaluate("e => !!(e.textContent||'').trim()") is True)
   except Exception:
    # No click retry. Unknown UI or exception => HOLD.
    pass
  current=list(context.pages)
  out["after_count"]=min(99,len(current))
  out["original_tabs_preserved"]=(len(current)==len(pages) and
   all(any(page is old for page in current) for old in pages))
  out["original_urls_preserved"]=(out["original_tabs_preserved"] and
   all(current_page.url==old_url for current_page,old_url in
    zip(pages,original_urls)))
print("WEB18_HOME_PICKER_CHILD "+json.dumps(
 out,sort_keys=True,separators=(",",":")))
'''


def module(name: str):
    spec = importlib.util.spec_from_file_location(name, HERE / (name + ".py"))
    assert spec and spec.loader
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


def parse_child(value: str) -> dict:
    marker = "WEB18_HOME_PICKER_CHILD "
    if (type(value) is not str or not value.startswith(marker)
            or len(value) > 1100 or value.count("\n") > 1):
        raise RuntimeError("untrusted home picker output; HOLD")
    doc = json.loads(value.removeprefix(marker))
    if (type(doc) is not dict or set(doc) != BOOL_FIELDS | COUNT_FIELDS | {"modes"}
            or any(type(doc[key]) is not bool for key in BOOL_FIELDS)
            or any(type(doc[key]) is not int or not 0 <= doc[key] <= 99
                   for key in COUNT_FIELDS)
            or type(doc["modes"]) is not list
            or doc["modes"] != [mode for mode in MODES if mode in doc["modes"]]):
        raise RuntimeError("unsafe home picker result; HOLD")
    return doc


def main() -> None:
    browser = module("web18_persistent_chromium")
    installer = module("web18_install_reboot_autostart")
    browser.baseline()
    if (os.geteuid() != 0 or os.environ.get("AE_EXPECTED_CURRENT") != EXPECTED
            or not re.fullmatch(r"[0-9a-f]{32}", os.environ.get("AE_REQUEST_ID", ""))):
        raise RuntimeError("authenticated owner picker inventory required")
    if not installer.current_browser_healthy():
        raise RuntimeError("existing Chromium unhealthy; HOLD")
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
        raise RuntimeError("home picker child failed; HOLD")
    result = parse_child(child.stdout)
    browser.baseline()
    if not installer.current_browser_healthy():
        raise RuntimeError("Chromium changed during home picker check; HOLD")
    ready = (all(result[key] for key in BOOL_FIELDS)
             and result["before_count"] == 2 and result["after_count"] == 2
             and "Instant" in result["modes"] and len(result["modes"]) >= 2)
    print("WEB18_HOME_PICKER_READONLY " + json.dumps({
        "status": "HOME_PICKER_OPENED_CLOSED" if ready else "HOME_PICKER_HOLD",
        **result, "model_or_effort_selected": False, "browser_send": False,
        "private_draft_exported": False, "production_unchanged": True,
    }, sort_keys=True, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    main()
