"""Inspect a ChatGPT model menu in one disposable project tab only.

Preserves the owner's existing home/project tabs and any private draft.
Creates exactly one new page, navigates to the fixed owner project URL,
clicks only its closed model-menu trigger, presses Escape, then closes only
the disposable page. No Send, model selection, cookies, profile or raw text.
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
BOOL_FIELDS = frozenset(("one_context", "original_tabs_verified",
                         "temporary_created", "temporary_closed",
                         "temporary_project_loaded", "temporary_editor_empty",
                         "picker_unique", "picker_clicked", "escape_sent",
                         "popup_seen", "popup_closed", "label_stable",
                         "no_conversation_route", "original_tabs_preserved",
                         "original_draft_still_present"))
COUNT_FIELDS = frozenset(("original_page_count", "remaining_page_count",
                          "popup_count", "menu_item_count"))


# The source-reviewed child is executed as ae-runtime in the isolated venv.
# It never reads or exports original draft text, even when preserving its page.
CHILD_PROBE = r'''import json
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright
project="g-p-6afb16c6a7e4819188b93bda33bccf59"
url="https://chatgpt.com/g/"+project
allowed=("Instant","Medium","High","Extra High","Pro Standard","Pro Extended")
out={"one_context":False,"original_tabs_verified":False,
 "temporary_created":False,"temporary_closed":False,
 "temporary_project_loaded":False,"temporary_editor_empty":False,
 "picker_unique":False,"picker_clicked":False,"escape_sent":False,
 "popup_seen":False,"popup_closed":False,"label_stable":False,
 "no_conversation_route":False,"original_tabs_preserved":False,
 "original_draft_still_present":False,"original_page_count":0,
 "remaining_page_count":0,"popup_count":0,"menu_item_count":0,"modes":[]}
def is_owner_project(address):
 try:
  u=urlsplit(address)
  parts=u.path.split("/")
  slug=parts[2] if len(parts)>2 and parts[1]=="g" else ""
  return (u.scheme=="https" and u.netloc=="chatgpt.com"
   and not u.query and not u.fragment and
   (slug==project or slug.startswith(project+"-"))
   and "/c/" not in u.path)
 except ValueError:
  return False
def is_home(address):
 try:
  u=urlsplit(address)
  return u.scheme=="https" and u.netloc=="chatgpt.com" and u.path=="/"
 except ValueError:
  return False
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
  const names=allowed.filter(mode=>roots.some(root=>
    [...root.querySelectorAll('*')].some(el=>shown(el) &&
      el.children.length===0 && (el.textContent||'').trim()===mode)));
  return {popup_count:Math.min(99,roots.length),
    menu_item_count:Math.min(99,items.length),modes:names};
}""")
with sync_playwright() as p:
 browser=p.chromium.connect_over_cdp("http://127.0.0.1:9222",timeout=15000)
 out["one_context"]=len(browser.contexts)==1
 if out["one_context"]:
  context=browser.contexts[0]
  existing=list(context.pages)
  out["original_page_count"]=min(99,len(existing))
  original_urls=[page.url for page in existing]
  homes=[page for page in existing if is_home(page.url)]
  projects=[page for page in existing if is_owner_project(page.url)]
  out["original_tabs_verified"]=(len(existing)==2 and len(homes)==1
   and len(projects)==1 and homes[0] is not projects[0])
  if out["original_tabs_verified"]:
   original=projects[0]
   try:
    editor=original.locator('[contenteditable="true"][role="textbox"]')
    draft_before=editor.count()==1 and editor.evaluate(
     "e => !!(e.textContent||'').trim()") is True
   except Exception:
    draft_before=False
   temp=None
   try:
    if draft_before:
     temp=context.new_page()
     out["temporary_created"]=True
     temp.goto(url,wait_until="domcontentloaded",timeout=20000)
     trigger=temp.locator('button[aria-label="Select ChatGPT model"]')
     trigger.wait_for(state="visible",timeout=12000)
     out["temporary_project_loaded"]=is_owner_project(temp.url)
     out["no_conversation_route"]="/c/" not in urlsplit(temp.url).path
     input_box=temp.locator('[contenteditable="true"][role="textbox"]')
     input_box.wait_for(state="visible",timeout=12000)
     out["temporary_editor_empty"]=(input_box.count()==1 and
      input_box.evaluate("e => !(e.textContent||'').trim()") is True)
     out["picker_unique"]=(trigger.count()==1 and trigger.is_visible() and
      trigger.inner_text(timeout=1500).strip()=="Instant" and
      trigger.get_attribute("aria-haspopup") in ("menu","listbox","true") and
      trigger.get_attribute("aria-expanded") in (None,"false"))
     if (out["temporary_project_loaded"] and out["no_conversation_route"]
         and out["temporary_editor_empty"] and out["picker_unique"]):
      try:
       trigger.click(timeout=3500)
       out["picker_clicked"]=True
       temp.wait_for_timeout(350)
       menu=inspect_menu(temp)
       out.update(menu)
       out["popup_seen"]=out["popup_count"]>=1
      finally:
       temp.keyboard.press("Escape",timeout=3500)
       out["escape_sent"]=True
       out["popup_closed"]=temp.evaluate("""() => ![...document.querySelectorAll(
        '[role="menu"],[role="listbox"]')].some(e=>
        e.getClientRects().length>0)""") is True
      out["label_stable"]=(trigger.inner_text(timeout=1500).strip()=="Instant"
       and input_box.evaluate("e => !(e.textContent||'').trim()") is True)
   except Exception:
    # Hold for any unexpected UI: never retry a potentially successful click.
    pass
   finally:
    if temp is not None:
     try:
      temp.close(run_before_unload=False)
      out["temporary_closed"]=True
     except Exception:
      pass
   current=list(context.pages)
   out["remaining_page_count"]=min(99,len(current))
   out["original_tabs_preserved"]=(len(current)==len(existing) and
    all(current[i] is existing[i] and current[i].url==original_urls[i]
     for i in range(len(existing))))
   try:
    out["original_draft_still_present"]=(draft_before and editor.count()==1 and
     editor.evaluate("e => !!(e.textContent||'').trim()") is True)
   except Exception:
    pass
print("WEB18_TEMP_PICKER_CHILD "+json.dumps(out,sort_keys=True,separators=(",",":")))
'''


def module(name: str):
    spec = importlib.util.spec_from_file_location(name, HERE / (name + ".py"))
    assert spec and spec.loader
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


def parse_child(value: str) -> dict:
    marker = "WEB18_TEMP_PICKER_CHILD "
    if (type(value) is not str or not value.startswith(marker)
            or len(value) > 1150 or value.count("\n") > 1):
        raise RuntimeError("untrusted temporary browser output; HOLD")
    doc = json.loads(value.removeprefix(marker))
    if (type(doc) is not dict
            or set(doc) != BOOL_FIELDS | COUNT_FIELDS | {"modes"}
            or any(type(doc[key]) is not bool for key in BOOL_FIELDS)
            or any(type(doc[key]) is not int or not 0 <= doc[key] <= 99
                   for key in COUNT_FIELDS)
            or type(doc["modes"]) is not list
            or any(type(mode) is not str or mode not in MODES
                   for mode in doc["modes"])
            or doc["modes"] != [mode for mode in MODES if mode in doc["modes"]]):
        raise RuntimeError("unsafe model picker result; HOLD")
    return doc


def main() -> None:
    browser = module("web18_persistent_chromium")
    installer = module("web18_install_reboot_autostart")
    browser.baseline()
    if (os.geteuid() != 0 or os.environ.get("AE_EXPECTED_CURRENT") != EXPECTED
            or not re.fullmatch(r"[0-9a-f]{32}", os.environ.get("AE_REQUEST_ID", ""))):
        raise RuntimeError("authenticated owner temporary picker check required")
    if not installer.current_browser_healthy():
        raise RuntimeError("existing Chromium unhealthy; HOLD")
    runtime = ROOT / "web18-web-runtimes" / RUNTIME_SOURCE
    manifest = runtime / "web18-runtime-manifest.json"
    if (runtime.is_symlink() or not runtime.is_dir() or manifest.is_symlink()
            or not manifest.is_file()):
        raise RuntimeError("immutable Playwright runtime missing; HOLD")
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
                           timeout=95)
    if child.returncode:
        raise RuntimeError("temporary picker child failed; HOLD")
    result = parse_child(child.stdout)
    browser.baseline()
    if not installer.current_browser_healthy():
        raise RuntimeError("Chromium changed during temporary picker check; HOLD")
    ready = (all(result[key] for key in BOOL_FIELDS)
             and result["original_page_count"] == 2
             and result["remaining_page_count"] == 2
             and "Instant" in result["modes"] and len(result["modes"]) >= 2)
    print("WEB18_TEMP_PICKER_READONLY " + json.dumps({
        "status": "TEMP_PICKER_INSPECTED_NO_SELECTION" if ready else
                  "TEMP_PICKER_HOLD", **result,
        "model_or_effort_selected": False, "browser_send": False,
        "existing_draft_text_read": False, "credentials_read": False,
        "production_unchanged": True,
    }, sort_keys=True, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    main()
