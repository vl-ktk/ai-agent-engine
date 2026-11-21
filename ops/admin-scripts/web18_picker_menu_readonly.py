"""Inspect the existing ChatGPT unified picker, without choosing a mode.

One authorized click is allowed ONLY on the unique, closed model-menu trigger.
Escape closes it. No option click, typing, navigation, Send, profile/cookie
access, conversation text or production-controller/database changes.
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
BOOL_FIELDS = frozenset(("one_context", "owner_project_tab", "trigger_closed",
                         "trigger_clicked", "escape_sent", "popup_visible",
                         "popup_closed", "url_unchanged", "label_unchanged",
                         "editor_empty_before", "editor_empty_after",
                         "editor_content_blank", "editor_visible_blank",
                         "editor_placeholder_marker", "editor_empty_dom_marker",
                         "editor_nonplaceholder_text_leaf", "editor_direct_text_node"))
COUNT_FIELDS = frozenset(("page_count", "project_tab_count", "trigger_count",
                          "editor_count", "popup_count", "item_count",
                          "editor_child_count"))


# No imported project code in the unprivileged child: the pinned venv is used
# only for Playwright and is NOT allowed to send or navigate. The only UI click
# is the exact model-picker trigger; no menu item is selected, even on errors.
CHILD_PROBE = r'''import json,re
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright
project="g-p-6afb16c6a7e4819188b93bda33bccf59"
modes=("Instant","Medium","High","Extra High","Pro Standard","Pro Extended")
out={"one_context":False,"owner_project_tab":False,"trigger_closed":False,
 "trigger_clicked":False,"escape_sent":False,"popup_visible":False,
 "popup_closed":False,"url_unchanged":False,"label_unchanged":False,
 "editor_empty_before":False,"editor_empty_after":False,
 "editor_content_blank":False,"editor_visible_blank":False,
 "editor_placeholder_marker":False,"editor_empty_dom_marker":False,
 "editor_nonplaceholder_text_leaf":False,"editor_direct_text_node":False,
 "page_count":0,"project_tab_count":0,"trigger_count":0,
 "editor_count":0,"popup_count":0,"item_count":0,
 "editor_child_count":0,"modes":[]}
def is_project(url):
 try:
  u=urlsplit(url)
  parts=u.path.split("/")
  slug=parts[2] if len(parts)>2 and parts[1]=="g" else ""
  return (u.scheme=="https" and u.netloc=="chatgpt.com"
   and not u.query and not u.fragment and
   (slug==project or slug.startswith(project+"-"))
   and len(parts)>=3 and "/c/" not in u.path)
 except ValueError:
  return False
def inspect_menu(page):
 return page.evaluate("""() => {
  const shown=e=>!!e && e.getClientRects().length>0 &&
    getComputedStyle(e).visibility!=='hidden';
  const roots=[...document.querySelectorAll('[role="menu"],[role="listbox"]')]
    .filter(shown);
  const options=[...document.querySelectorAll(
    '[role="menuitem"],[role="menuitemradio"],[role="option"],'+
    '[data-radix-collection-item]')].filter(shown);
  const allowed=['Instant','Medium','High','Extra High','Pro Standard',
    'Pro Extended'];
  const seen=allowed.filter(mode=>roots.some(root=>
    [...root.querySelectorAll('*')].some(el=>shown(el) &&
      el.children.length===0 && (el.textContent||'').trim()===mode)));
  return {popup_count:Math.min(99,roots.length),
    item_count:Math.min(99,options.length),modes:seen};
}""")
def inspect_editor(editor):
 # Only booleans and bounded counts leave the browser; no raw draft text.
 return editor.evaluate("""e => {
  const textNode=n=>n.nodeType===3 && !!(n.nodeValue||'').trim();
  const isPlaceholder=n=>!!n.closest(
    '[data-placeholder],[aria-hidden="true"],.placeholder,.is-empty');
  const leaves=[...e.querySelectorAll('*')].filter(n=>n.children.length===0);
  return {
    editor_content_blank:!(e.textContent||'').trim(),
    editor_visible_blank:!(e.innerText||'').trim(),
    editor_placeholder_marker:!!e.getAttribute('data-placeholder') ||
      !!e.querySelector('[data-placeholder],[aria-placeholder]'),
    editor_empty_dom_marker:e.classList.contains('is-editor-empty') ||
      !!e.querySelector('.is-editor-empty,.is-empty'),
    editor_nonplaceholder_text_leaf:leaves.some(n=>
      !!(n.textContent||'').trim() && !isPlaceholder(n)),
    editor_direct_text_node:[...e.childNodes].some(textNode),
    editor_child_count:Math.min(99,e.childNodes.length)
  };
}""")
with sync_playwright() as p:
 browser=p.chromium.connect_over_cdp("http://127.0.0.1:9222",timeout=15000)
 out["one_context"]=len(browser.contexts)==1
 if out["one_context"]:
  pages=browser.contexts[0].pages
  out["page_count"]=min(99,len(pages))
  if len(pages)<=8:
   targets=[page for page in pages if is_project(page.url)]
   out["project_tab_count"]=min(99,len(targets))
   if len(targets)==1:
    page=targets[0]
    out["owner_project_tab"]=True
    url_before=page.url
    trigger=page.locator('button[aria-label="Select ChatGPT model"]')
    editor=page.locator('[contenteditable="true"][role="textbox"]')
    out["trigger_count"]=min(99,trigger.count())
    out["editor_count"]=min(99,editor.count())
    if out["trigger_count"]==1 and out["editor_count"]==1:
     try:
      label_before=trigger.inner_text(timeout=1500).strip()
      popup_before=page.evaluate("""() => [...document.querySelectorAll(
       '[role="menu"],[role="listbox"]')].filter(e=>
       e.getClientRects().length>0).length""")
      editor_metadata=inspect_editor(editor)
      out.update(editor_metadata)
      out["editor_empty_before"]=out["editor_content_blank"] is True
      out["trigger_closed"]=(trigger.is_visible() and
       trigger.get_attribute("aria-haspopup") in ("menu","listbox","true") and
       trigger.get_attribute("aria-expanded") in (None,"false") and
       label_before=="Instant" and popup_before==0)
      if out["trigger_closed"] and out["editor_empty_before"]:
       try:
        trigger.click(timeout=3500)
        out["trigger_clicked"]=True
        page.wait_for_timeout(350)
        menu=inspect_menu(page)
        out.update(menu)
        out["popup_visible"]=out["popup_count"]>=1
       finally:
        # Escape is the only other UI input; never choose any menu entry.
        page.keyboard.press("Escape",timeout=3500)
        out["escape_sent"]=True
        out["popup_closed"]=page.evaluate("""() => ![...document.querySelectorAll(
         '[role="menu"],[role="listbox"]')].some(e=>
         e.getClientRects().length>0)""") is True
      out["url_unchanged"]=page.url==url_before
      out["label_unchanged"]=trigger.inner_text(timeout=1500).strip()==label_before
      out["editor_empty_after"]=editor.evaluate(
       "e => !(e.textContent||'').trim()") is True
     except Exception:
      # A failed/unknown click is HOLD. Never retry or click another element.
      pass
print("WEB18_CHILD_PICKER "+json.dumps(out,sort_keys=True,separators=(",",":")))
'''


def module(name: str):
    spec = importlib.util.spec_from_file_location(name, HERE / (name + ".py"))
    assert spec and spec.loader
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


def parse_child(text: str) -> dict:
    marker = "WEB18_CHILD_PICKER "
    if (type(text) is not str or not text.startswith(marker)
            or len(text) > 1024 or text.count("\n") > 1):
        raise RuntimeError("unexpected owner picker result; HOLD")
    result = json.loads(text.removeprefix(marker))
    if (type(result) is not dict
            or set(result) != BOOL_FIELDS | COUNT_FIELDS | {"modes"}
            or any(type(result[key]) is not bool for key in BOOL_FIELDS)
            or any(type(result[key]) is not int or not 0 <= result[key] <= 99
                   for key in COUNT_FIELDS)
            or type(result["modes"]) is not list
            or any(type(mode) is not str or mode not in MODES
                   for mode in result["modes"])
            or len(result["modes"]) != len(set(result["modes"]))
            or result["modes"] != [mode for mode in MODES if mode in result["modes"]]):
        raise RuntimeError("untrusted picker result shape; HOLD")
    return result


def main() -> None:
    browser = module("web18_persistent_chromium")
    installer = module("web18_install_reboot_autostart")
    browser.baseline()
    if (os.geteuid() != 0 or os.environ.get("AE_EXPECTED_CURRENT") != EXPECTED
            or not re.fullmatch(r"[0-9a-f]{32}", os.environ.get("AE_REQUEST_ID", ""))):
        raise RuntimeError("authenticated owner picker inventory required")
    if not installer.current_browser_healthy():
        raise RuntimeError("existing owner Chromium unhealthy; HOLD")
    runtime = ROOT / "web18-web-runtimes" / RUNTIME_SOURCE
    manifest = runtime / "web18-runtime-manifest.json"
    if (runtime.is_symlink() or not runtime.is_dir() or manifest.is_symlink()
            or not manifest.is_file()):
        raise RuntimeError("immutable WEB-18 runtime missing; HOLD")
    data = json.loads(manifest.read_text(encoding="utf-8"))
    if (data.get("source_commit") != RUNTIME_SOURCE
            or data.get("playwright") != "1.65.2"):
        raise RuntimeError("isolated Playwright runtime identity changed; HOLD")
    python = runtime / "venv/bin/python"
    if not python.is_file():
        raise RuntimeError("isolated Playwright interpreter missing; HOLD")
    child = subprocess.run(["/usr/sbin/runuser", "-u", "ae-runtime", "--",
                            str(python), "-I", "-c", CHILD_PROBE],
                           stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.DEVNULL, text=True,
                           check=False, timeout=60)
    if child.returncode:
        raise RuntimeError("owner picker inspection failed; HOLD")
    result = parse_child(child.stdout)
    browser.baseline()
    if not installer.current_browser_healthy():
        raise RuntimeError("browser changed during picker inspection; HOLD")
    ready = (result["one_context"] and result["owner_project_tab"]
             and result["project_tab_count"] == 1 and result["trigger_count"] == 1
             and result["editor_count"] == 1 and result["trigger_closed"]
             and result["editor_empty_before"] and result["trigger_clicked"]
             and result["escape_sent"] and result["popup_visible"]
             and result["popup_closed"] and result["url_unchanged"]
             and result["label_unchanged"] and result["editor_empty_after"]
             and "Instant" in result["modes"] and len(result["modes"]) >= 2)
    print("WEB18_PICKER_MENU_READONLY " + json.dumps({
        "status": "PICKER_OPENED_CLOSED_NO_SELECTION" if ready else "PICKER_HOLD",
        **result, "model_or_effort_selected": False, "browser_send": False,
        "browser_navigation": False, "conversation_text_read": False,
        "browser_profile_read": False, "production_unchanged": True,
    }, sort_keys=True, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    main()
