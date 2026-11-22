"""Temporarily inspect the thinking labels after closing the picker.

Only the existing GPT-6 project slider may receive two ArrowRight keys and
one Home restore. The menu is closed after each step to read the selected
effort label. Never sends, types, navigates, selects a model family or touches
production; ambiguous state is reported without another attempt.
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
MODE_LABELS = ("unknown", "Instant", "Medium", "High")
BOOLS = ("one_context", "exact_owner_pages", "drafts_before",
         "trigger_verified", "menu_opened", "gpt6_initially_selected",
         "slider_initially_zero", "first_arrow_sent", "second_arrow_sent",
         "first_menu_closed", "second_menu_opened", "gpt6_before_second",
         "second_menu_closed",
         "home_restore_sent", "slider_restored", "gpt6_after_restore",
         "menu_closed", "trigger_restored", "drafts_after",
         "editor_shape_preserved", "pages_preserved", "urls_preserved",
         "restore_reopened")


CHILD_PROBE = r'''import json
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright
project="g-p-6afb16c6a7e4819188b93bda33bccf59"
keys=("one_context","exact_owner_pages","drafts_before",
 "trigger_verified","menu_opened","gpt6_initially_selected",
 "slider_initially_zero","first_arrow_sent","second_arrow_sent",
 "first_menu_closed","second_menu_opened","gpt6_before_second",
 "second_menu_closed",
 "home_restore_sent","slider_restored","gpt6_after_restore",
 "menu_closed","trigger_restored","drafts_after",
 "editor_shape_preserved","pages_preserved","urls_preserved",
 "restore_reopened")
out={key:False for key in keys}
out.update(before_count=0,after_count=0,position_one=-1,position_two=-1,
 mode_one="unknown",mode_two="unknown")
def is_home(address):
 try:
  u=urlsplit(address)
  return u.scheme=="https" and u.netloc=="chatgpt.com" and u.path=="/" and not u.query and not u.fragment
 except ValueError:
  return False
def is_project(address):
 try:
  u=urlsplit(address)
  parts=u.path.split("/")
  slug=parts[2] if len(parts)>2 and parts[1]=="g" else ""
  return (u.scheme=="https" and u.netloc=="chatgpt.com" and not u.query
   and not u.fragment and (slug==project or slug.startswith(project+"-"))
   and "/c/" not in u.path)
 except ValueError:
  return False
def popup_count(page):
 return page.evaluate("""() => [...document.querySelectorAll(
  '[role="menu"],[role="listbox"]')].filter(e=>e.getClientRects().length>0 &&
  getComputedStyle(e).visibility!=='hidden').length""")
def gpt6_checked(page):
 return page.evaluate("""() => {
  const roots=[...document.querySelectorAll('[role="menu"],[role="listbox"]')]
   .filter(e=>e.getClientRects().length>0 && getComputedStyle(e).visibility!=='hidden');
  if(roots.length!==1)return false;
  const radios=[...roots[0].querySelectorAll('[role="menuitemradio"]')]
   .filter(e=>e.getClientRects().length>0);
  const chosen=radios.filter(e=>e.getAttribute('aria-checked')==='true');
  if(chosen.length!==1)return false;
  const label=(chosen[0].innerText||chosen[0].textContent||'');
  return /(^|[^A-Za-z0-9])GPT-6($|[^A-Za-z0-9])/.test(label) &&
    !label.includes('GPT-5.6') && !label.includes('GPT-6 Pro');
 }""")
def slider(page):
 return page.locator('[role="menu"] [role="slider"],'+
  '[role="listbox"] [role="slider"]')
def slider_valid(s,position):
 return (s.count()==1 and s.is_visible() and
  s.get_attribute("aria-valuemin")=="0" and
  s.get_attribute("aria-valuemax")=="2" and
  s.get_attribute("aria-valuenow")==str(position) and
  s.get_attribute("aria-orientation")=="horizontal")
def mode(trigger):
 value=trigger.inner_text(timeout=1500).strip()
 return value if value in ("Instant","Medium","High") else "unknown"
def draft(editor):
 return (editor.count()==1 and
  editor.evaluate("e => !!(e.textContent||'').trim()") is True)
def shape(editor):
 return editor.evaluate("e => [(e.textContent||'').length,e.childElementCount]")
with sync_playwright() as p:
 browser=p.chromium.connect_over_cdp("http://127.0.0.1:9222",timeout=15000)
 out["one_context"]=len(browser.contexts)==1
 if out["one_context"]:
  ctx=browser.contexts[0]
  pages=list(ctx.pages)
  urls=[page.url for page in pages]
  out["before_count"]=min(99,len(pages))
  homes=[page for page in pages if is_home(page.url)]
  projects=[page for page in pages if is_project(page.url)]
  out["exact_owner_pages"]=(len(pages)==2 and len(homes)==1 and
   len(projects)==1 and homes[0] is not projects[0])
  if out["exact_owner_pages"]:
   home=homes[0]
   page=projects[0]
   home_editor=home.locator('[contenteditable="true"][role="textbox"]')
   editor=page.locator('[contenteditable="true"][role="textbox"]')
   trigger=page.locator('button[aria-label="Select ChatGPT model"]')
   home_trigger=home.locator('button[aria-label="Select ChatGPT model"]')
   before_shape=None
   try:
    out["drafts_before"]=draft(home_editor) and draft(editor)
    before_shape=shape(editor) if out["drafts_before"] else None
    out["trigger_verified"]=(trigger.count()==1 and trigger.is_visible()
     and mode(trigger)=="Instant" and popup_count(page)==0
     and popup_count(home)==0 and home_trigger.count()==1 and
     mode(home_trigger)!="Instant" and
     trigger.get_attribute("aria-haspopup") in ("menu","listbox","true")
     and trigger.get_attribute("aria-expanded") in (None,"false"))
    if out["drafts_before"] and out["trigger_verified"]:
     trigger.click(timeout=3500)
     out["menu_opened"]=True
     page.wait_for_timeout(200)
     out["gpt6_initially_selected"]=gpt6_checked(page)
     out["slider_initially_zero"]=(popup_count(page)==1 and
      slider_valid(slider(page),0))
     if out["gpt6_initially_selected"] and out["slider_initially_zero"]:
      out["first_arrow_sent"]=True
      slider(page).press("ArrowRight",timeout=3500)
      page.wait_for_timeout(250)
      if popup_count(page)==1 and slider_valid(slider(page),1):
       out["position_one"]=1
       page.keyboard.press("Escape")
       page.wait_for_timeout(200)
       out["first_menu_closed"]=popup_count(page)==0
       if out["first_menu_closed"]:
        out["mode_one"]=mode(trigger)
        if out["mode_one"]=="Medium":
         trigger.click(timeout=3500)
         out["second_menu_opened"]=True
         page.wait_for_timeout(200)
         out["gpt6_before_second"]=gpt6_checked(page)
         if (out["gpt6_before_second"] and popup_count(page)==1 and
             slider_valid(slider(page),1)):
          out["second_arrow_sent"]=True
          slider(page).press("ArrowRight",timeout=3500)
          page.wait_for_timeout(250)
          if popup_count(page)==1 and slider_valid(slider(page),2):
           out["position_two"]=2
           page.keyboard.press("Escape")
           page.wait_for_timeout(200)
           out["second_menu_closed"]=popup_count(page)==0
           if out["second_menu_closed"]:
            out["mode_two"]=mode(trigger)
   except Exception:
    # Never send or retry arrows after an unexpected UI event.
    pass
   finally:
    if out["trigger_verified"]:
     # Home is an idempotent, bounded slider reset. Reopen only for restoration.
     try:
      if (out["first_arrow_sent"] and popup_count(page)==0 and
          trigger.count()==1 and trigger.is_visible()):
       trigger.click(timeout=3500)
       out["restore_reopened"]=True
      if popup_count(page)==1 and slider(page).count()==1:
       s=slider(page)
       if (s.get_attribute("aria-valuemin")=="0" and
           s.get_attribute("aria-valuemax")=="2"):
        if out["first_arrow_sent"]:
         s.press("Home",timeout=3500)
         out["home_restore_sent"]=True
         page.wait_for_timeout(250)
        out["slider_restored"]=slider_valid(slider(page),0)
        out["gpt6_after_restore"]=gpt6_checked(page)
     except Exception:
      pass
     try:
      if popup_count(page)==1:
       page.keyboard.press("Escape")
      out["menu_closed"]=popup_count(page)==0
      out["trigger_restored"]=out["menu_closed"] and mode(trigger)=="Instant"
     except Exception:
      pass
    try:
     out["drafts_after"]=draft(home_editor) and draft(editor)
     out["editor_shape_preserved"]=(before_shape is not None and
      shape(editor)==before_shape)
    except Exception:
     pass
  current=list(ctx.pages)
  out["after_count"]=min(99,len(current))
  out["pages_preserved"]=(len(current)==len(pages) and
   all(any(item is page for item in current) for page in pages))
  out["urls_preserved"]=(out["pages_preserved"] and
   all(page.url==url for page,url in zip(pages,urls)))
print("WEB18_SLIDER_MAPPING_CHILD "+json.dumps(
 out,sort_keys=True,separators=(",",":")))
'''


def module(name: str):
    spec = importlib.util.spec_from_file_location(name, HERE / (name + ".py"))
    assert spec and spec.loader
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


def parse_child(value: str) -> dict:
    marker = "WEB18_SLIDER_MAPPING_CHILD "
    if (type(value) is not str or not value.startswith(marker)
            or len(value) > 1650 or value.count("\n") > 1):
        raise RuntimeError("untrusted slider mapping output; HOLD")
    doc = json.loads(value.removeprefix(marker))
    if (type(doc) is not dict or set(doc) != set(BOOLS) | {
            "before_count", "after_count", "position_one", "position_two",
            "mode_one", "mode_two"}
            or any(type(doc[key]) is not bool for key in BOOLS)
            or any(type(doc[key]) is not int or not 0 <= doc[key] <= 99
                   for key in ("before_count", "after_count"))
            or any(type(doc[key]) is not int or doc[key] not in (-1, 1, 2)
                   for key in ("position_one", "position_two"))
            or doc["mode_one"] not in MODE_LABELS
            or doc["mode_two"] not in MODE_LABELS):
        raise RuntimeError("unsafe slider mapping output; HOLD")
    return doc


def main() -> None:
    browser = module("web18_persistent_chromium")
    installer = module("web18_install_reboot_autostart")
    browser.baseline()
    if (os.geteuid() != 0 or os.environ.get("AE_EXPECTED_CURRENT") != EXPECTED
            or not re.fullmatch(r"[0-9a-f]{32}", os.environ.get("AE_REQUEST_ID", ""))):
        raise RuntimeError("authenticated owner slider mapping required")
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
                           timeout=90)
    if child.returncode:
        raise RuntimeError("slider mapping child failed; HOLD, check restore")
    result = parse_child(child.stdout)
    browser.baseline()
    if not installer.current_browser_healthy():
        raise RuntimeError("Chromium changed during slider mapping; HOLD")
    safety = (all(result[key] for key in BOOLS if key != "restore_reopened")
              and result["before_count"] == result["after_count"] == 2)
    verified = (safety and result["position_one"] == 1
                and result["position_two"] == 2
                and result["mode_one"] == "Medium"
                and result["mode_two"] == "High")
    status = ("SLIDER_RESTORE_UNVERIFIED" if result["first_arrow_sent"]
              and not (result["slider_restored"] and result["trigger_restored"]
                       and result["gpt6_after_restore"] and result["menu_closed"])
              else "SLIDER_MAPPING_VERIFIED" if verified else "SLIDER_MAPPING_HOLD")
    print("WEB18_SLIDER_MAPPING " + json.dumps({
        "status": status, **result, "model_family_item_clicked": False,
        "browser_send": False, "draft_text_exported": False,
        "production_unchanged": True,
    }, sort_keys=True, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    main()
