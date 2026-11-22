"""WEB-18: bounded read-only owner-project link and exact-title inventory.

Never navigate, click, create/close tabs, type, Send or read message contents.
Only sanitized counts and opaque digests of same-project candidates may leave
the unprivileged Playwright process. Title matching is a hint, NOT a pin.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
from urllib.parse import urlsplit


HERE = Path(__file__).resolve().parent
ROOT = Path("/opt/ai-agent-engine")
EXPECTED = "0e04af007375d82daf8f7d3b36c71abb0c784e0b"
RUNTIME_SOURCE = "cd5d47a3428f0d4da3c0ed2b45b7a95d95ecd40d"
PROJECT_ID = "g-p-6afb16c6a7e4819188b93bda33bccf59"
TITLE_HINT = "Exact Token Reply"  # ChatGPT project history; Netcup title unverified.
UUID = re.compile(r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\Z")
CHILD_KEYS = frozenset({
    "one_context", "exact_original_tabs", "drafts_before", "drafts_after",
    "editor_shapes_preserved", "tabs_preserved", "urls_preserved",
    "links_inspected", "anchor_count", "scoped_candidates",
    "unscoped_links", "unique_candidate_sha256", "title_hint_matches",
    "title_hint_candidate_sha256",
})


def candidate_summary(hrefs: list[str]) -> tuple[int, int, str]:
    """Never return a raw URL, only counts and a digest for one safe candidate."""
    if type(hrefs) is not list or len(hrefs) > 256:
        raise ValueError("unbounded link inventory")
    scoped: set[str] = set()
    unscoped: set[str] = set()
    for href in hrefs:
        if type(href) is not str or not 1 <= len(href) <= 2048:
            continue
        address = ("https://chatgpt.com" + href
                   if href.startswith("/") and not href.startswith("//") else href)
        try:
            parsed = urlsplit(address)
        except ValueError:
            continue
        if (parsed.scheme != "https" or parsed.netloc != "chatgpt.com"
                or parsed.username is not None or parsed.password is not None
                or parsed.query or parsed.fragment):
            continue
        parts = parsed.path.split("/")
        if len(parts) == 3 and parts[1] == "c" and UUID.fullmatch(parts[2]):
            unscoped.add(parsed.path)
        elif (len(parts) == 5 and parts[1] == "g" and parts[3] == "c"
              and UUID.fullmatch(parts[4])
              and (parts[2] == PROJECT_ID
                   or parts[2].startswith(PROJECT_ID + "-"))):
            scoped.add("https://chatgpt.com" + parsed.path)
    fingerprint = (hashlib.sha256(next(iter(scoped)).encode("ascii")).hexdigest()
                   if len(scoped) == 1 else "")
    return min(99, len(scoped)), min(99, len(unscoped)), fingerprint


def title_hint_summary(entries: list[dict]) -> tuple[int, str]:
    """Accept only a UI-produced boolean, never an untrusted raw title value."""
    if type(entries) is not list or len(entries) > 256:
        raise ValueError("unbounded title hint inventory")
    fingerprints: set[str] = set()
    for entry in entries:
        if (type(entry) is not dict or set(entry) != {"href", "hint"}
                or type(entry["hint"]) is not bool):
            raise ValueError("raw title or unexpected metadata rejected")
        if entry["hint"]:
            scoped, _, fingerprint = candidate_summary([entry["href"]])
            if scoped == 1:
                fingerprints.add(fingerprint)
    return min(99, len(fingerprints)), (next(iter(fingerprints))
                                       if len(fingerprints) == 1 else "")


CHILD_PROBE = r'''import hashlib,json,re
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright
project="g-p-6afb16c6a7e4819188b93bda33bccf59"
uuid=re.compile(r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\Z")
keys=("one_context","exact_original_tabs","drafts_before","drafts_after",
 "editor_shapes_preserved","tabs_preserved","urls_preserved",
 "links_inspected")
out={key:False for key in keys}
out.update(anchor_count=0,scoped_candidates=0,unscoped_links=0,
 unique_candidate_sha256="",title_hint_matches=0,title_hint_candidate_sha256="")
def classify(address):
 try:
  u=urlsplit(address)
  if u.scheme!="https" or u.netloc!="chatgpt.com" or u.query or u.fragment:
   return "other"
  if u.path=="/":return "home"
  parts=u.path.split("/")
  if (len(parts)>=3 and parts[1]=="g" and
      (parts[2]==project or parts[2].startswith(project+"-")) and
      "/c/" not in u.path):return "project"
 except ValueError:pass
 return "other"
def summarize(entries):
 scoped=set();unscoped=set();hinted=set()
 for entry in entries:
  if (type(entry) is not dict or set(entry)!={"href","hint"} or
      type(entry["hint"]) is not bool):raise ValueError("untrusted DOM hint")
  href=entry["href"]
  if not isinstance(href,str) or not 1<=len(href)<=2048:continue
  address="https://chatgpt.com"+href if href.startswith("/") and not href.startswith("//") else href
  try:
   u=urlsplit(address)
   if (u.scheme!="https" or u.netloc!="chatgpt.com" or
       u.query or u.fragment):continue
   parts=u.path.split("/")
   if len(parts)==3 and parts[1]=="c" and uuid.fullmatch(parts[2]):
    unscoped.add(u.path)
   elif (len(parts)==5 and parts[1]=="g" and parts[3]=="c" and
         uuid.fullmatch(parts[4]) and
         (parts[2]==project or parts[2].startswith(project+"-"))):
    canonical="https://chatgpt.com"+u.path
    scoped.add(canonical)
    if entry["hint"]:hinted.add(canonical)
  except ValueError:continue
 return (min(99,len(scoped)),min(99,len(unscoped)),
  hashlib.sha256(next(iter(scoped)).encode("ascii")).hexdigest() if len(scoped)==1 else "",
  min(99,len(hinted)),
  hashlib.sha256(next(iter(hinted)).encode("ascii")).hexdigest() if len(hinted)==1 else "")
def shape(editor):
 return editor.evaluate("e => [(e.textContent||'').length,e.childElementCount]")
def draft(editor):
 return editor.evaluate("e => !!(e.textContent||'').trim()") is True
with sync_playwright() as p:
 browser=p.chromium.connect_over_cdp("http://127.0.0.1:9222",timeout=15000)
 out["one_context"]=len(browser.contexts)==1
 if out["one_context"]:
  context=browser.contexts[0];pages=list(context.pages)
  urls=[page.url for page in pages]
  home=[page for page in pages if classify(page.url)=="home"]
  project_pages=[page for page in pages if classify(page.url)=="project"]
  out["exact_original_tabs"]=(len(pages)==2 and len(home)==1 and
   len(project_pages)==1 and home[0] is not project_pages[0])
  if out["exact_original_tabs"]:
   editor_selector='[contenteditable="true"][role="textbox"]'
   home_editor=home[0].locator(editor_selector)
   project_editor=project_pages[0].locator(editor_selector)
   if (home_editor.count()==1 and project_editor.count()==1 and
       home_editor.is_visible() and project_editor.is_visible()):
    before=[shape(home_editor),shape(project_editor)]
    out["drafts_before"]=draft(home_editor) and draft(project_editor)
    if out["drafts_before"]:
     anchors=project_pages[0].locator('a[href]')
     total=anchors.count()
     out["anchor_count"]=min(99,total)
     if total<=256:
      entries=anchors.evaluate_all("""els => els.map(e => ({
       href:e.getAttribute('href') || '',
       hint:[e.getAttribute('title') || '',e.getAttribute('aria-label') || '',
        e.innerText || ''].some(s => s.trim()==='Exact Token Reply')
      }))""")
      if type(entries) is list and len(entries)==total:
       a,b,digest,hint_count,hint_digest=summarize(entries)
       out.update(links_inspected=True,scoped_candidates=a,
        unscoped_links=b,unique_candidate_sha256=digest,
        title_hint_matches=hint_count,title_hint_candidate_sha256=hint_digest)
    out["drafts_after"]=draft(home_editor) and draft(project_editor)
    out["editor_shapes_preserved"]=(before==[shape(home_editor),shape(project_editor)])
  current=list(context.pages)
  out["tabs_preserved"]=(len(current)==len(pages) and
   all(any(item is original for item in current) for original in pages))
  out["urls_preserved"]=(out["tabs_preserved"] and
   all(page.url==url for page,url in zip(pages,urls)))
print("WEB18_SIDEBAR_PIN_CHILD "+json.dumps(out,sort_keys=True,separators=(",",":")))
'''


def module(name: str):
    spec = importlib.util.spec_from_file_location(name, HERE / (name + ".py"))
    if spec is None or spec.loader is None:
        raise RuntimeError("missing approved browser component")
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


def parse_child(value: str) -> dict:
    marker = "WEB18_SIDEBAR_PIN_CHILD "
    if (type(value) is not str or not value.startswith(marker)
            or len(value) > 620 or value.count("\n") > 1):
        raise RuntimeError("untrusted sidebar metadata; HOLD")
    try:
        record = json.loads(value.removeprefix(marker))
    except (ValueError, TypeError):
        raise RuntimeError("invalid sidebar metadata; HOLD") from None
    bools = {"one_context", "exact_original_tabs", "drafts_before",
             "drafts_after", "editor_shapes_preserved", "tabs_preserved",
             "urls_preserved", "links_inspected"}
    counts = CHILD_KEYS - bools - {"unique_candidate_sha256",
                                   "title_hint_candidate_sha256"}
    fingerprint = record.get("unique_candidate_sha256") if type(record) is dict else None
    hint_fingerprint = record.get("title_hint_candidate_sha256") if type(record) is dict else None
    if (type(record) is not dict or set(record) != CHILD_KEYS
            or any(type(record[key]) is not bool for key in bools)
            or any(type(record[key]) is not int or not 0 <= record[key] <= 99
                   for key in counts)
            or type(fingerprint) is not str
            or (fingerprint != "" and not re.fullmatch(r"[0-9a-f]{64}", fingerprint))
            or bool(fingerprint) != (record["scoped_candidates"] == 1
                                    and record["links_inspected"])
            or type(hint_fingerprint) is not str
            or (hint_fingerprint != "" and not re.fullmatch(r"[0-9a-f]{64}", hint_fingerprint))
            or bool(hint_fingerprint) != (record["title_hint_matches"] == 1
                                         and record["links_inspected"])
            or record["title_hint_matches"] > record["scoped_candidates"]):
        raise RuntimeError("unsafe sidebar metadata shape; HOLD")
    return record


def main() -> None:
    browser = module("web18_persistent_chromium")
    installer = module("web18_install_reboot_autostart")
    browser.baseline()
    if (os.geteuid() != 0 or os.environ.get("AE_EXPECTED_CURRENT") != EXPECTED
            or not re.fullmatch(r"[0-9a-f]{32}", os.environ.get("AE_REQUEST_ID", ""))):
        raise RuntimeError("authenticated owner sidebar inventory required")
    if not installer.current_browser_healthy():
        raise RuntimeError("existing browser unhealthy; HOLD")
    runtime = ROOT / "web18-web-runtimes" / RUNTIME_SOURCE
    manifest = runtime / "web18-runtime-manifest.json"
    if (runtime.is_symlink() or not runtime.is_dir() or manifest.is_symlink()
            or not manifest.is_file()):
        raise RuntimeError("isolated Playwright runtime missing; HOLD")
    entry = json.loads(manifest.read_text(encoding="utf-8"))
    if (entry.get("source_commit") != RUNTIME_SOURCE
            or entry.get("playwright") != "1.65.2"):
        raise RuntimeError("isolated runtime identity changed; HOLD")
    python = runtime / "venv/bin/python"
    if not python.is_file():
        raise RuntimeError("isolated Python not present; HOLD")
    child = subprocess.run(["/usr/sbin/runuser", "-u", "ae-runtime", "--",
                            str(python), "-I", "-c", CHILD_PROBE],
                           stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.DEVNULL, text=True, check=False,
                           timeout=65)
    if child.returncode:
        raise RuntimeError("unprivileged sidebar inventory failed; HOLD")
    record = parse_child(child.stdout)
    browser.baseline()
    if not installer.current_browser_healthy():
        raise RuntimeError("browser changed during read-only inventory; HOLD")
    safe = (record["one_context"] and record["exact_original_tabs"]
            and record["drafts_before"] and record["drafts_after"]
            and record["editor_shapes_preserved"]
            and record["tabs_preserved"] and record["urls_preserved"]
            and record["links_inspected"])
    output = {
        "status": ("SIDEBAR_TITLE_HINT_CANDIDATE" if safe and
                   record["title_hint_matches"] == 1
                   else "SIDEBAR_TITLE_HINT_HOLD"),
        **record,
        "conversation_pin_verified": False,
        "browser_send": False,
        "browser_navigation": False,
        "browser_click": False,
        "browser_profile_read": False,
        "conversation_text_read": False,
        "production_unchanged": True,
    }
    print("WEB18_SIDEBAR_PIN " + json.dumps(
        output, sort_keys=True, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    main()
