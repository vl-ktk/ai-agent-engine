"""Inspect the project model picker without modifying the saved draft.

One click on the verified, closed 'Instant' model trigger and one Escape.
Never types, chooses a model, navigates, creates tabs, sends or exports draft
text. Preserves both original pages; unexpected UI holds without retry.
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
MODES = ("Instant", "Medium", "High", "Extra High", "Pro",
         "Pro Standard", "Pro Extended")
MENU_HINTS = ("Instant", "Medium", "High", "Extra High", "Pro",
              "Pro Standard", "Pro Extended", "Thinking", "Auto",
              "Fast", "Configure", "Standard", "Extended", "GPT-6",
              "GPT-5.6", "GPT-6 Pro")
MENU_ROLES = frozenset(("menuitem", "menuitemradio", "option", "unknown"))
EFFORT_HINTS = ("Instant", "Medium", "High", "Extra High", "Pro",
                "Pro Standard", "Pro Extended", "Thinking")
SLIDER_ROLES = frozenset(("slider", "range", "other"))
BOOL_FIELDS = frozenset(("one_context", "exact_owner_pages",
                         "home_draft_before", "project_draft_before",
                         "project_trigger_unique_closed", "home_trigger_not_instant",
                         "project_trigger_clicked", "escape_sent",
                         "popup_seen", "popup_closed", "model_label_stable",
                         "home_draft_after", "project_draft_after",
                         "project_editor_shape_stable", "pages_preserved",
                         "urls_preserved"))
COUNT_FIELDS = frozenset(("before_count", "after_count", "popup_count",
                          "item_count", "slider_count"))


CHILD_PROBE = r'''import json
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright
project="g-p-6afb16c6a7e4819188b93bda33bccf59"
allowed=("Instant","Medium","High","Extra High","Pro",
 "Pro Standard","Pro Extended")
out={"one_context":False,"exact_owner_pages":False,
 "home_draft_before":False,"project_draft_before":False,
 "project_trigger_unique_closed":False,"home_trigger_not_instant":False,
 "project_trigger_clicked":False,"escape_sent":False,
 "popup_seen":False,"popup_closed":False,"model_label_stable":False,
 "home_draft_after":False,"project_draft_after":False,
 "project_editor_shape_stable":False,"pages_preserved":False,
 "urls_preserved":False,"before_count":0,"after_count":0,
 "popup_count":0,"item_count":0,"slider_count":0,
 "modes":[],"item_hints":[],"sliders":[]}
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
 return page.evaluate(r"""() => {
  const shown=e=>!!e && e.getClientRects().length>0 &&
    getComputedStyle(e).visibility!=='hidden';
  const roots=[...document.querySelectorAll('[role="menu"],[role="listbox"]')]
    .filter(shown);
  const items=[...new Set(roots.flatMap(root=>[...root.querySelectorAll(
    '[role="menuitem"],[role="menuitemradio"],[role="option"],'+
    '[data-radix-collection-item]')]))].filter(shown);
  const allowed=['Instant','Medium','High','Extra High','Pro',
    'Pro Standard','Pro Extended'];
  const hints=['Instant','Medium','High','Extra High','Pro',
    'Pro Standard','Pro Extended','Thinking','Auto','Fast','Configure',
    'Standard','Extended','GPT-6','GPT-5.6','GPT-6 Pro'];
  const effort=['Instant','Medium','High','Extra High','Pro',
    'Pro Standard','Pro Extended','Thinking'];
  const matches=(value,term)=>{
    const escaped=term.replace(/[.*+?^${}()|[\]\\]/g,'\\$&');
    return new RegExp('(^|[^A-Za-z0-9])'+escaped+
      '($|[^A-Za-z0-9])','i').test(value||'');
  };
  const modes=allowed.filter(mode=>roots.some(root=>
    [...root.querySelectorAll('*')].some(el=>shown(el) &&
      el.children.length===0 && (el.textContent||'').trim()===mode)));
  const item_hints=items.slice(0,12).map(item=>{
    const visible=(item.innerText||item.textContent||'').replace(/\s+/g,' ').trim();
    const accessible=item.getAttribute('aria-label')||'';
    const role=item.getAttribute('role')||'unknown';
    return {hints:hints.filter(h=>matches(visible,h)||matches(accessible,h)),
      role:['menuitem','menuitemradio','option'].includes(role)?role:'unknown',
      checked:item.getAttribute('aria-checked')==='true'||
        item.getAttribute('data-state')==='checked',
      submenu:['true','menu','listbox'].includes(item.getAttribute('aria-haspopup')),
      has_slider:!!item.querySelector('[role="slider"],input[type="range"],'+
        '[aria-valuenow]'),
      has_text:!!visible,
      disabled:item.getAttribute('aria-disabled')==='true'||
        item.hasAttribute('disabled')};
  });
  const slider_nodes=[...new Set(roots.flatMap(root=>
    [...root.querySelectorAll('[role="slider"],input[type="range"],'+
    '[aria-valuenow]')]))].filter(shown);
  const boundedNumber=value=>{
    if (typeof value!=='string'||
        !/^(0|[1-9]\d{0,2})(\.\d{1,2})?$/.test(value)) return null;
    const number=Number(value);
    return Number.isFinite(number)&&number<=100?number:null;
  };
  const sliders=slider_nodes.slice(0,8).map(el=>{
    const role=el.getAttribute('role');
    const label=el.getAttribute('aria-label')||'';
    const valueText=el.getAttribute('aria-valuetext')||'';
    const ariaValue=el.getAttribute('aria-valuenow');
    const numeric=ariaValue===null&&el.matches('input[type="range"]')?
      el.value:ariaValue;
    const min=el.getAttribute('aria-valuemin')||
      (el.matches('input[type="range"]')?el.min:null);
    const max=el.getAttribute('aria-valuemax')||
      (el.matches('input[type="range"]')?el.max:null);
    const parent=el.closest('[role="menuitem"]');
    const nearby=parent?(parent.textContent||''):'';
    return {role:role==='slider'?'slider':
        el.matches('input[type="range"]')?'range':'other',
      effort_hints:effort.filter(h=>matches(label,h)||matches(valueText,h)),
      nearby_hints:effort.filter(h=>matches(nearby,h)),
      numeric_value_present:boundedNumber(numeric)!==null,
      value_source:ariaValue!==null?'aria':
        el.matches('input[type="range"]')?'input':'none',
      numeric_min:boundedNumber(min),numeric_now:boundedNumber(numeric),
      numeric_max:boundedNumber(max),
      horizontal:el.getAttribute('aria-orientation')==='horizontal'};
  });
  return {popup_count:Math.min(99,roots.length),
    item_count:Math.min(99,items.length),slider_count:Math.min(99,slider_nodes.length),
    modes,item_hints,sliders};
}""")
def shape(editor):
 # Only counts leave the page and only the equality boolean is reported.
 return editor.evaluate("e => [(e.textContent||'').length,e.childElementCount]")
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
  out["exact_owner_pages"]=(len(pages)==2 and len(homes)==1
   and len(projects)==1 and homes[0] is not projects[0])
  if out["exact_owner_pages"]:
   home=homes[0]
   page=projects[0]
   home_editor=home.locator('[contenteditable="true"][role="textbox"]')
   editor=page.locator('[contenteditable="true"][role="textbox"]')
   trigger=page.locator('button[aria-label="Select ChatGPT model"]')
   home_trigger=home.locator('button[aria-label="Select ChatGPT model"]')
   try:
    out["home_draft_before"]=(home_editor.count()==1 and
     home_editor.evaluate("e => !!(e.textContent||'').trim()") is True)
    out["project_draft_before"]=(editor.count()==1 and
     editor.evaluate("e => !!(e.textContent||'').trim()") is True)
    before_shape=shape(editor) if out["project_draft_before"] else None
    home_menu_closed=menu_count(home)==0
    project_menu_closed=menu_count(page)==0
    out["home_trigger_not_instant"]=(home_trigger.count()==1 and
     home_trigger.inner_text(timeout=1500).strip()!="Instant" and
     home_menu_closed)
    label_before=trigger.inner_text(timeout=1500).strip()
    out["project_trigger_unique_closed"]=(trigger.count()==1 and
     trigger.is_visible() and label_before=="Instant" and
     trigger.get_attribute("aria-haspopup") in ("menu","listbox","true")
     and trigger.get_attribute("aria-expanded") in (None,"false")
     and project_menu_closed)
    if (out["home_draft_before"] and out["project_draft_before"]
        and out["home_trigger_not_instant"] and
        out["project_trigger_unique_closed"]):
     try:
      trigger.click(timeout=3500)
      out["project_trigger_clicked"]=True
      page.wait_for_timeout(350)
      out.update(inspect_menu(page))
      out["popup_seen"]=out["popup_count"]>=1
     finally:
      page.keyboard.press("Escape")
      out["escape_sent"]=True
      out["popup_closed"]=menu_count(page)==0
    out["model_label_stable"]=(trigger.inner_text(timeout=1500).strip()
     ==label_before)
    out["home_draft_after"]=(home_editor.count()==1 and
     home_editor.evaluate("e => !!(e.textContent||'').trim()") is True)
    out["project_draft_after"]=(editor.count()==1 and
     editor.evaluate("e => !!(e.textContent||'').trim()") is True)
    out["project_editor_shape_stable"]=(before_shape is not None and
     shape(editor)==before_shape)
   except Exception:
    # No retry. Unknown menu or failed click -> HOLD.
    pass
  current=list(context.pages)
  out["after_count"]=min(99,len(current))
  out["pages_preserved"]=(len(current)==len(pages) and
   all(any(item is page for item in current) for page in pages))
  out["urls_preserved"]=(out["pages_preserved"] and
   all(page.url==url for page,url in zip(pages,urls)))
print("WEB18_PROJECT_PICKER_CHILD "+json.dumps(
 out,sort_keys=True,separators=(",",":")))
'''


def module(name: str):
    spec = importlib.util.spec_from_file_location(name, HERE / (name + ".py"))
    assert spec and spec.loader
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


def parse_child(value: str) -> dict:
    marker = "WEB18_PROJECT_PICKER_CHILD "
    if (type(value) is not str or not value.startswith(marker)
            or len(value) > 4500 or value.count("\n") > 1):
        raise RuntimeError("untrusted model picker output; HOLD")
    doc = json.loads(value.removeprefix(marker))
    if (type(doc) is not dict or set(doc) != BOOL_FIELDS | COUNT_FIELDS | {"modes", "item_hints", "sliders"}
            or any(type(doc[key]) is not bool for key in BOOL_FIELDS)
            or any(type(doc[key]) is not int or not 0 <= doc[key] <= 99
                   for key in COUNT_FIELDS)
            or type(doc["modes"]) is not list
            or doc["modes"] != [mode for mode in MODES if mode in doc["modes"]]
            or type(doc["item_hints"]) is not list
            or len(doc["item_hints"]) != doc["item_count"]
            or len(doc["item_hints"]) > 12
            or any(type(item) is not dict
                   or set(item) != {"hints", "role", "checked", "submenu",
                                    "has_slider", "has_text", "disabled"}
                   or type(item["hints"]) is not list
                   or item["hints"] != [h for h in MENU_HINTS if h in item["hints"]]
                   or type(item["role"]) is not str
                   or item["role"] not in MENU_ROLES
                   or type(item["checked"]) is not bool
                   or type(item["submenu"]) is not bool
                   or type(item["has_slider"]) is not bool
                   or type(item["has_text"]) is not bool
                   or type(item["disabled"]) is not bool
                   for item in doc["item_hints"])
            or type(doc["sliders"]) is not list
            or len(doc["sliders"]) != doc["slider_count"]
            or len(doc["sliders"]) > 8
            or any(type(item) is not dict
                   or set(item) != {"role", "effort_hints",
                                    "nearby_hints", "numeric_value_present",
                                    "value_source", "numeric_min", "numeric_now",
                                    "numeric_max", "horizontal"}
                   or type(item["role"]) is not str
                   or item["role"] not in SLIDER_ROLES
                   or type(item["effort_hints"]) is not list
                   or item["effort_hints"] != [h for h in EFFORT_HINTS
                                                if h in item["effort_hints"]]
                   or type(item["nearby_hints"]) is not list
                   or item["nearby_hints"] != [h for h in EFFORT_HINTS
                                                if h in item["nearby_hints"]]
                   or type(item["numeric_value_present"]) is not bool
                   or item["value_source"] not in ("aria", "input", "none")
                   or any(val is not None and
                          (type(val) not in (int, float) or not 0 <= val <= 100)
                          for val in (item["numeric_min"], item["numeric_now"],
                                      item["numeric_max"]))
                   or item["numeric_value_present"] != (item["numeric_now"] is not None)
                   or type(item["horizontal"]) is not bool
                   for item in doc["sliders"])):
        raise RuntimeError("unsafe model picker output; HOLD")
    return doc


def slider_bounds_coherent(result: dict) -> bool:
    if result["slider_count"] != 1 or len(result["sliders"]) != 1:
        return False
    slider = result["sliders"][0]
    lower, now, upper = (slider[key] for key in
                         ("numeric_min", "numeric_now", "numeric_max"))
    return (slider["role"] == "slider" and slider["value_source"] == "aria"
            and slider["horizontal"] and all(value is not None for value in
                                             (lower, now, upper))
            and lower < upper and lower <= now <= upper)


def main() -> None:
    browser = module("web18_persistent_chromium")
    installer = module("web18_install_reboot_autostart")
    browser.baseline()
    if (os.geteuid() != 0 or os.environ.get("AE_EXPECTED_CURRENT") != EXPECTED
            or not re.fullmatch(r"[0-9a-f]{32}", os.environ.get("AE_REQUEST_ID", ""))):
        raise RuntimeError("authenticated owner picker check required")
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
        raise RuntimeError("picker child failed; HOLD")
    result = parse_child(child.stdout)
    browser.baseline()
    if not installer.current_browser_healthy():
        raise RuntimeError("Chromium changed during picker check; HOLD")
    ready = (all(result[key] for key in BOOL_FIELDS)
             and result["before_count"] == 2 and result["after_count"] == 2
             and result["item_count"] == len(result["item_hints"])
             and result["slider_count"] == len(result["sliders"])
             and result["popup_count"] == 1
             and result["item_count"] >= 1
             and slider_bounds_coherent(result))
    print("WEB18_PROJECT_PICKER_READONLY " + json.dumps({
        "status": "PROJECT_PICKER_SLIDER_BOUNDS_INSPECTED" if ready
                  else "PROJECT_PICKER_HOLD", **result,
        "model_or_effort_selected": False, "browser_send": False,
        "raw_draft_exported": False, "production_unchanged": True,
    }, sort_keys=True, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    main()
