"""Recover only the disposable WEB-18 project tab left by the previous probe.

The previous probe created one third tab but called Playwright page.close with
an unsupported ``timeout`` keyword. This cleanup has strict identity/age
guards, touches no original page, and closes at most the newest project tab.
Never sends, types, selects a mode, navigates or reads private draft contents.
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
BOOL_FIELDS = frozenset(("one_context", "three_tabs", "originals_verified",
                         "original_draft_present", "candidate_verified",
                         "candidate_is_newer", "candidate_closed",
                         "two_original_tabs_preserved", "original_draft_after"))
COUNT_FIELDS = frozenset(("before_count", "after_count"))


CHILD_PROBE = r'''import json
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright
project="g-p-6afb16c6a7e4819188b93bda33bccf59"
out={"one_context":False,"three_tabs":False,"originals_verified":False,
 "original_draft_present":False,"candidate_verified":False,
 "candidate_is_newer":False,"candidate_closed":False,
 "two_original_tabs_preserved":False,"original_draft_after":False,
 "before_count":0,"after_count":0}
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
def age_ms(page):
 value=page.evaluate("() => Date.now() - performance.timeOrigin")
 return value if type(value) in (int,float) and 0<=value<=604800000 else None
with sync_playwright() as p:
 browser=p.chromium.connect_over_cdp("http://127.0.0.1:9222",timeout=15000)
 out["one_context"]=len(browser.contexts)==1
 if out["one_context"]:
  context=browser.contexts[0]
  pages=list(context.pages)
  out["before_count"]=min(99,len(pages))
  out["three_tabs"]=len(pages)==3
  if out["three_tabs"]:
   originals=pages[:2]
   candidate=pages[2]
   original_urls=[page.url for page in originals]
   homes=[page for page in originals if is_home(page.url)]
   projects=[page for page in originals if is_project(page.url)]
   out["originals_verified"]=(len(homes)==1 and len(projects)==1)
   out["candidate_verified"]=(out["originals_verified"]
    and is_project(candidate.url) and candidate is not projects[0])
   if out["originals_verified"] and out["candidate_verified"]:
    original=projects[0]
    editor=original.locator('[contenteditable="true"][role="textbox"]')
    other=candidate.locator('[contenteditable="true"][role="textbox"]')
    try:
     out["original_draft_present"]=(editor.count()==1 and
      editor.evaluate("e => !!(e.textContent||'').trim()") is True)
     candidate_draft=(other.count()==1 and
      other.evaluate("e => !!(e.textContent||'').trim()") is True)
     old_age=age_ms(original)
     new_age=age_ms(candidate)
     # The old owner tab predates the temporary tab by at least 10 minutes.
     # A fresh unrelated or reordered tab never satisfies all these guards.
     out["candidate_is_newer"]=(old_age is not None and new_age is not None
      and old_age-new_age>=600000 and new_age<=1800000)
     if (out["original_draft_present"] and candidate_draft and
         out["candidate_is_newer"]):
      candidate.close(run_before_unload=False)
      out["candidate_closed"]=True
    except Exception:
     pass
   current=list(context.pages)
   out["after_count"]=min(99,len(current))
   out["two_original_tabs_preserved"]=(len(current)==2 and
    all(current[i] is originals[i] and current[i].url==original_urls[i]
     for i in range(2)))
   if out["originals_verified"]:
    try:
     out["original_draft_after"]=(editor.count()==1 and
      editor.evaluate("e => !!(e.textContent||'').trim()") is True)
    except Exception:
     pass
print("WEB18_DISPOSABLE_CLEANUP_CHILD "+json.dumps(
 out,sort_keys=True,separators=(",",":")))
'''


def module(name: str):
    spec = importlib.util.spec_from_file_location(name, HERE / (name + ".py"))
    assert spec and spec.loader
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


def parse_child(value: str) -> dict:
    marker = "WEB18_DISPOSABLE_CLEANUP_CHILD "
    if (type(value) is not str or not value.startswith(marker)
            or len(value) > 700 or value.count("\n") > 1):
        raise RuntimeError("untrusted cleanup output; HOLD")
    doc = json.loads(value.removeprefix(marker))
    if (type(doc) is not dict or set(doc) != BOOL_FIELDS | COUNT_FIELDS
            or any(type(doc[key]) is not bool for key in BOOL_FIELDS)
            or any(type(doc[key]) is not int or not 0 <= doc[key] <= 99
                   for key in COUNT_FIELDS)):
        raise RuntimeError("unsafe cleanup result; HOLD")
    return doc


def main() -> None:
    browser = module("web18_persistent_chromium")
    installer = module("web18_install_reboot_autostart")
    browser.baseline()
    if (os.geteuid() != 0 or os.environ.get("AE_EXPECTED_CURRENT") != EXPECTED
            or not re.fullmatch(r"[0-9a-f]{32}", os.environ.get("AE_REQUEST_ID", ""))):
        raise RuntimeError("authenticated owner cleanup required")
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
                           timeout=45)
    if child.returncode:
        raise RuntimeError("cleanup child failed; HOLD")
    result = parse_child(child.stdout)
    browser.baseline()
    if not installer.current_browser_healthy():
        raise RuntimeError("Chromium changed during cleanup; HOLD")
    ready = (all(result[key] for key in BOOL_FIELDS)
             and result["before_count"] == 3 and result["after_count"] == 2)
    print("WEB18_DISPOSABLE_CLEANUP " + json.dumps({
        "status": "DISPOSABLE_CLOSED_ORIGINALS_PRESERVED" if ready else
                  "CLEANUP_HOLD", **result, "browser_send": False,
        "model_or_effort_selected": False, "draft_content_exported": False,
        "production_unchanged": True,
    }, sort_keys=True, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    main()
