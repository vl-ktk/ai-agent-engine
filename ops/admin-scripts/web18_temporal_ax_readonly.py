"""One owner-pinned, disposable-tab WEB-18 AX/DOM snapshot; no Send.

Runs via existing GitHub owner-admin gate only. The checked-out source of
chatgpt_web_temporal_{,dom,delta,ax,cdp}.py is copied to a disposable, unprivileged
read-only import directory; no production package, login, task SQLite, key,
profile or existing browser tab is changed. Neither raw content nor raw URLs
cross the child/parent boundary or enter GitHub logs. HOLD is an expected
diagnostic outcome and never becomes a provider ACK or retry permission.
"""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile


HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[1]
ROOT = Path("/opt/ai-agent-engine")
EXPECTED = "0e04af007375d82daf8f7d3b36c71abb0c784e0b"
RUNTIME_SOURCE = "cd5d47a3428f0d4da3c0ed2b45b7a95d95ecd40d"
MODULES = ("chatgpt_web_temporal.py", "chatgpt_web_temporal_dom.py",
           "chatgpt_web_temporal_delta.py", "chatgpt_web_temporal_ax.py",
           "chatgpt_web_temporal_cdp.py")
CHILD_PREFIX = "WEB18_TEMPORAL_AX_CHILD "
REASONS = frozenset({
    "NONE", "UNEXPECTED", "NO_CONTEXT", "ORIGINALS_CHANGED", "NO_DRAFT",
    "NO_PIN", "NAVIGATION_HOLD", "URL_DRIFT", "NO_MAIN", "AX_HOLD",
    "AX_NOT_STABLE", "PAGE_CHANGED", "CHALLENGE", "CLEANUP_FAILED",
})
AX_HOLD_CODES = frozenset({
    "NOT_RUN", "NONE", "BAD_SCOPE", "NO_MAIN", "AX_UNAVAILABLE",
    "AX_TOO_LARGE", "AX_DOM_DRIFT", "AX_WINDOW_DRIFT", "AX_NO_CHANGE",
    "UNEXPECTED_AX", "INVALID_AX_METADATA", "NO_UNATTRIBUTED_LEAVES",
    "AX_NOT_STABLE",
})
CDP_HOLD_CODES = frozenset({
    "NOT_RUN", "NONE", "BAD_SCOPE", "CDP_UNAVAILABLE", "CDP_SIZE_LIMIT",
    "CDP_BAD_AX", "CDP_BAD_DOM", "CDP_NO_MAIN", "CDP_NO_LINK",
    "CDP_DOM_DRIFT", "CDP_DETACH_FAILED", "CDP_UNEXPECTED",
})
DOM_HOLD_CODES = frozenset({
    "NOT_RUN", "NONE", "BAD_SCOPE", "NO_CRYPTO", "NO_MAIN",
    "NO_COMPOSER", "BAD_COMPOSER", "NO_LEAF", "SIZE_LIMIT",
    "HIDDEN_LEAF", "NESTED_OR_QUOTED_LEAF", "STOP_DRIFT",
    "DOCUMENT_DRIFT", "UNEXPECTED_DOM",
})


def _module(name: str):
    spec = importlib.util.spec_from_file_location(name, HERE / (name + ".py"))
    if spec is None or spec.loader is None:
        raise RuntimeError("missing reviewed browser component")
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def isolated_python(runtime: Path) -> Path:
    """Allow the normal venv/bin/python symlink to its installed interpreter.

    The runtime directory and signed manifest are separately pinned by main;
    a Python venv conventionally creates this executable as a symlink.
    """
    python = runtime / "venv/bin/python"
    if not python.is_file():
        raise RuntimeError("isolated Python missing; HOLD")
    return python


def parse_child(raw: str) -> dict:
    """Exact sanitized child output, no print of rejected/extra fields."""
    if (type(raw) is not str or len(raw) > 2_048 or raw.count("\n") > 1
            or not raw.startswith(CHILD_PREFIX)):
        raise RuntimeError("untrusted WEB-18 AX child output")
    try:
        item = json.loads(raw.removeprefix(CHILD_PREFIX))
    except (ValueError, TypeError):
        raise RuntimeError("invalid WEB-18 AX child result") from None
    flags = ("one_context", "originals_exact", "drafts_before", "unique_pin",
             "temporary_created", "temporary_closed", "originals_preserved",
             "drafts_after", "shapes_preserved", "urls_preserved", "same_chat",
             "known_content", "weak_ax_observed", "weak_ax_stable",
             "weak_cdp_observed")
    if (type(item) is not dict or set(item) != set(flags) | {
            "reason", "before_pages", "after_pages", "weak_leaf_count",
            "ax_role_counts", "ax_hold_code", "cdp_hold_code",
            "cdp_linked_leaf_count", "cdp_linked_ax_nodes",
            "dom_hold_code", "dom_leaf_count"}
            or type(item["reason"]) is not str
            or item["reason"] not in REASONS
            or type(item["ax_hold_code"]) is not str
            or item["ax_hold_code"] not in AX_HOLD_CODES
            or type(item["cdp_hold_code"]) is not str
            or item["cdp_hold_code"] not in CDP_HOLD_CODES
            or type(item["dom_hold_code"]) is not str
            or item["dom_hold_code"] not in DOM_HOLD_CODES
            or any(type(item[k]) is not bool for k in flags)
            or any(type(item[k]) is not int or not 0 <= item[k] <= 254
                   for k in ("before_pages", "after_pages", "weak_leaf_count",
                             "cdp_linked_leaf_count", "cdp_linked_ax_nodes",
                             "dom_leaf_count"))
            or type(item["ax_role_counts"]) is not list
            or len(item["ax_role_counts"]) != 8
            or any(type(v) is not int or not 0 <= v <= 2_000
                   for v in item["ax_role_counts"])
            or item["weak_ax_stable"] and not item["weak_ax_observed"]
            or item["weak_ax_observed"] != (item["weak_leaf_count"] > 0)
            or item["weak_ax_observed"] and not (
                item["same_chat"] and item["known_content"] and item["unique_pin"])
            or item["weak_ax_stable"] and item["reason"] != "NONE"
            or item["reason"] == "NONE" and not item["weak_ax_stable"]
            or item["reason"] == "NONE" and item["ax_hold_code"] != "NONE"
            or item["reason"] == "AX_NOT_STABLE"
            and item["ax_hold_code"] != "AX_NOT_STABLE"
            or item["reason"] == "AX_HOLD"
            and item["ax_hold_code"] in ("NONE", "NOT_RUN", "AX_NOT_STABLE")
            or item["reason"] not in ("AX_HOLD", "AX_NOT_STABLE", "NONE")
            and item["ax_hold_code"] != "NOT_RUN"
            or item["weak_cdp_observed"] != (item["cdp_hold_code"] == "NONE")
            or item["weak_cdp_observed"] != (item["cdp_linked_leaf_count"] > 0)
            or item["weak_cdp_observed"] and not (
                item["same_chat"] and item["known_content"] and item["unique_pin"])
            or not item["weak_cdp_observed"] and (
                item["cdp_linked_leaf_count"] or item["cdp_linked_ax_nodes"])
            or item["weak_cdp_observed"] and (
                item["cdp_linked_ax_nodes"] < item["cdp_linked_leaf_count"])
            or item["cdp_hold_code"] != "NOT_RUN" and not item["known_content"]
            or item["dom_hold_code"] == "NOT_RUN" and item["known_content"]
            or item["dom_hold_code"] != "NOT_RUN" and not item["known_content"]
            or (item["dom_hold_code"] == "NONE") != (item["dom_leaf_count"] > 0)):
        raise RuntimeError("unsafe WEB-18 AX child metadata")
    return item


# All URL, title and editor data remain inside the unprivileged Chromium
# process. The only output is fixed, bounded JSON metadata defined above.
CHILD = r'''import hashlib,json,os,re,sys
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright
sys.path.insert(0,os.environ["AE_READONLY_SOURCE_DIR"])
from ai_agent_engine.chatgpt_web_temporal_dom import TemporalDOMScope,TemporalCaptureHold
from ai_agent_engine.chatgpt_web_temporal_delta import capture_unattributed_delta
from ai_agent_engine.chatgpt_web_temporal_ax import (
 capture_temporal_ax_bracket,TemporalAXHold)
from ai_agent_engine.chatgpt_web_temporal_cdp import (
 capture_temporal_cdp_linkage,TemporalCDPHold)
from ai_agent_engine.chatgpt_web_temporal import _digest

PROJECT="g-p-6afb16c6a7e4819188b93bda33bccf59"
PIN="e4ac86920ecaa44153cb0af2f97da3632dd2288f2422e0b68d97aae0d57f7432"
UUID=re.compile(r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\Z")
out=dict(one_context=False,originals_exact=False,drafts_before=False,
 unique_pin=False,temporary_created=False,temporary_closed=False,
 originals_preserved=False,drafts_after=False,shapes_preserved=False,
 urls_preserved=False,same_chat=False,known_content=False,
 weak_ax_observed=False,weak_ax_stable=False,reason="NO_CONTEXT",
 before_pages=0,after_pages=0,weak_leaf_count=0,ax_role_counts=[0]*8,
 ax_hold_code="NOT_RUN",weak_cdp_observed=False,cdp_hold_code="NOT_RUN",
 cdp_linked_leaf_count=0,cdp_linked_ax_nodes=0,
 dom_hold_code="NOT_RUN",dom_leaf_count=0)

def classify(url):
 try:
  u=urlsplit(url)
  if u.scheme!="https" or u.netloc!="chatgpt.com" or u.query or u.fragment:
   return "other"
  if u.path=="/":return "home"
  parts=u.path.split("/")
  if len(parts)>=3 and parts[1]=="g" and (parts[2]==PROJECT or
     parts[2].startswith(PROJECT+"-")) and "/c/" not in u.path:
   return "project"
 except ValueError:pass
 return "other"

def candidate(href):
 if type(href) is not str or not 1<=len(href)<=2048:return None
 raw="https://chatgpt.com"+href if href.startswith("/") and not href.startswith("//") else href
 try:
  u=urlsplit(raw);parts=u.path.split("/")
  if (u.scheme=="https" and u.netloc=="chatgpt.com" and
      not u.query and not u.fragment and len(parts)==5 and
      parts[1]=="g" and parts[3]=="c" and UUID.fullmatch(parts[4]) and
      (parts[2]==PROJECT or parts[2].startswith(PROJECT+"-"))):
   return "https://chatgpt.com"+u.path
 except ValueError:pass
 return None

def same_chat(url,target):
 # The known project chat redirects to its canonical project-name route.
 # Require the same UUID, allowed project, exact origin and no parameters.
 if type(url) is not str or len(url)>2048:return False
 try:
  u=urlsplit(url)
  if u.scheme!="https" or u.netloc!="chatgpt.com" or u.query or u.fragment:
   return False
  path=u.path[:-1] if u.path.endswith("/") else u.path
  parts=path.split("/");chat_id=target.rsplit("/",1)[-1]
  if (len(parts)==5 and parts[1]=="g" and parts[3]=="c" and
      parts[4]==chat_id and UUID.fullmatch(parts[4]) and
      (parts[2]==PROJECT or parts[2].startswith(PROJECT+"-"))):
   return True
  return False
 except ValueError:return False

def draft(e):return e.evaluate("n => !!(n.textContent||'').trim()") is True
def shape(e):
 # Editor content stays in Chromium. Hash, length and child count never log.
 return e.evaluate("""async n => {
  const s=n.textContent||'';
  const digest=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(s));
  return [s.length,n.childElementCount,
   Array.from(new Uint8Array(digest),b=>b.toString(16).padStart(2,'0')).join('')];
 }""")

with sync_playwright() as p:
 browser=p.chromium.connect_over_cdp("http://127.0.0.1:9222",timeout=15000)
 out["one_context"]=len(browser.contexts)==1
 if out["one_context"]:
  context=browser.contexts[0];originals=list(context.pages)
  out["before_pages"]=min(254,len(originals))
  urls=[page.url for page in originals]
  homes=[page for page in originals if classify(page.url)=="home"]
  projects=[page for page in originals if classify(page.url)=="project"]
  out["originals_exact"]=(len(originals)==2 and len(homes)==1 and
   len(projects)==1 and homes[0] is not projects[0])
  if out["originals_exact"]:
   editors=[page.locator('[contenteditable="true"][role="textbox"]')
            for page in (homes[0],projects[0])]
   valid=all(e.count()==1 and e.is_visible() for e in editors)
   original_shapes=[shape(e) for e in editors] if valid else None
   out["drafts_before"]=valid and all(draft(e) for e in editors)
   out["reason"]="NO_DRAFT"
   if out["drafts_before"]:
    links=projects[0].locator('a[href]')
    if links.count()<=256:
     entries=links.evaluate_all("""els=>els.map(e=>({
      href:e.getAttribute('href')||'',
      hint:[e.getAttribute('title')||'',e.getAttribute('aria-label')||'',
       e.innerText||''].some(s=>s.trim()==='Exact Token Reply')
     }))""")
     hinted=set();matches=set()
     for entry in entries if type(entries) is list else []:
      if (type(entry) is not dict or set(entry)!={"href","hint"} or
          type(entry["hint"]) is not bool):break
      url=candidate(entry["href"])
      if url and entry["hint"]:
       hinted.add(url)
       if hashlib.sha256(url.encode("ascii")).hexdigest()==PIN:
        matches.add(url)
     out["unique_pin"]=len(hinted)==1 and len(matches)==1
     out["reason"]="NO_PIN"
     if out["unique_pin"]:
      target=next(iter(matches));temp=None
      try:
       temp=context.new_page();out["temporary_created"]=True
       temp.goto(target,wait_until="domcontentloaded",timeout=25000)
       temp.locator('main').wait_for(state="visible",timeout=12000)
       out["same_chat"]=same_chat(temp.url,target)
       if not out["same_chat"]:
        out["reason"]="URL_DRIFT"
       else:
        try:
         temp.wait_for_function("""() => {
          const s=document.body?.innerText||'';
          return s.includes('This is an authorized one-message connection check') &&
           s.split('WEB18_OK_7f4e97d3c218').length>=3;
         }""",timeout=20000)
         out["known_content"]=True
        except Exception:
         out["reason"]="NO_MAIN"
        if out["known_content"]:
         observed_url=temp.url
         if not same_chat(observed_url,target):
          out["same_chat"]=False;out["reason"]="URL_DRIFT"
         else:
          scope=TemporalDOMScope(expected_url=observed_url,
          conversation_sha256=hashlib.sha256(target.encode()).hexdigest(),
          task_sha256=hashlib.sha256(b'web18-readonly-observation').hexdigest(),
          pins_verified=True,exclusive_lease=True)
          # Report the *actual* strict leaf collector HOLD. AX/CDP wrappers
          # intentionally collapse this into generic DOM_DRIFT and cannot
          # distinguish a rejected leaf from real before/after changes.
          try:
           dom_frame=capture_unattributed_delta(temp,scope=scope,
             revision=6,monotonic_ms=3000)
           out["dom_leaf_count"]=len(dom_frame.nodes)
           out["dom_hold_code"]="NONE"
          except TemporalCaptureHold as error:
           out["dom_hold_code"]=error.reason
          except Exception:
           out["dom_hold_code"]="UNEXPECTED_DOM"
          # An independent, read-only structural diagnostic. It cannot
          # prove message authorship or provider ACK, even if both trees join.
          try:
           linked=capture_temporal_cdp_linkage(temp,scope=scope,revision=4,
             before_ms=2000,after_ms=2001)
           out["cdp_linked_leaf_count"]=min(254,linked.linked_leaf_elements)
           out["cdp_linked_ax_nodes"]=min(254,linked.linked_ax_nodes)
           out["weak_cdp_observed"]=True
           out["cdp_hold_code"]="NONE"
          except TemporalCDPHold as error:
           out["cdp_hold_code"]=error.reason
          except ValueError:
           out["cdp_hold_code"]="CDP_UNEXPECTED"
          try:
           first=capture_temporal_ax_bracket(temp,scope=scope,revision=0,
             before_ms=1000,after_ms=1001)
           out["weak_leaf_count"]=len(first.frame.nodes)
           out["weak_ax_observed"]=bool(first.frame.nodes)
           out["ax_role_counts"]=list(first.ax_role_counts)
           if out["weak_ax_observed"]:
            temp.wait_for_timeout(700)
            second=capture_temporal_ax_bracket(temp,scope=scope,revision=2,
              before_ms=1700,after_ms=1701)
            out["weak_ax_stable"]=(first.frame.nodes==second.frame.nodes and
              first.frame.page_sha256==second.frame.page_sha256 and
              first.frame.composer_state==second.frame.composer_state and
              first.frame.composer_sha256==second.frame.composer_sha256 and
              first.frame.stop_visible==second.frame.stop_visible and
              first.ax_sha256==second.ax_sha256 and temp.url==observed_url)
            out["reason"]="NONE" if out["weak_ax_stable"] else "AX_NOT_STABLE"
            out["ax_hold_code"]="NONE" if out["weak_ax_stable"] else "AX_NOT_STABLE"
           else:
            out["reason"]="AX_HOLD"
            out["ax_hold_code"]="NO_UNATTRIBUTED_LEAVES"
          except TemporalAXHold as error:
           out["reason"]="AX_HOLD"
           out["ax_hold_code"]=error.reason
          except ValueError:
           out["reason"]="AX_HOLD"
           out["ax_hold_code"]="INVALID_AX_METADATA"
      except Exception:
       out["reason"]="NAVIGATION_HOLD"
      finally:
       if temp is not None:
        try:
         temp.close(run_before_unload=False)
         out["temporary_closed"]=temp not in context.pages
        except Exception:
         out["reason"]="CLEANUP_FAILED"
   out["drafts_after"]=valid and all(draft(e) for e in editors)
   out["shapes_preserved"]=(original_shapes is not None and
     original_shapes==[shape(e) for e in editors])
  current=list(context.pages)
  out["after_pages"]=min(254,len(current))
  out["originals_preserved"]=(len(current)==2 and
    all(any(p is old for p in current) for old in originals))
  out["urls_preserved"]=(out["originals_preserved"] and
    all(page.url==previous for page,previous in zip(originals,urls)))
  if not (out["originals_preserved"] and out["urls_preserved"] and
          out["drafts_before"] and out["drafts_after"] and
          out["shapes_preserved"] and out["temporary_closed"]):
   out["reason"]="ORIGINALS_CHANGED"
print("WEB18_TEMPORAL_AX_CHILD "+json.dumps(out,sort_keys=True,separators=(',',':')))
'''


def main() -> None:
    chromium = _module("web18_persistent_chromium")
    installer = _module("web18_install_reboot_autostart")
    chromium.baseline()
    if (os.geteuid() != 0 or os.environ.get("AE_EXPECTED_CURRENT") != EXPECTED
            or not re.fullmatch(r"[0-9a-f]{32}", os.environ.get("AE_REQUEST_ID", ""))):
        raise RuntimeError("authenticated owner read-only gate required")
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
        raise RuntimeError("isolated Playwright runtime changed; HOLD")
    python = isolated_python(runtime)
    with tempfile.TemporaryDirectory(prefix="ae-web18-ax-") as path:
        temporary = Path(path)
        package = temporary / "ai_agent_engine"
        package.mkdir()
        # TemporaryDirectory is root-owned; grant *only* local read access to
        # these public source files, never to profile, secrets or credentials.
        temporary.chmod(0o755)
        package.chmod(0o755)
        (package / "__init__.py").write_text("", encoding="utf-8")
        for name in MODULES:
            source = SOURCE / "ai_agent_engine" / name
            if source.is_symlink() or not source.is_file():
                raise RuntimeError("unreviewed AX module source")
            copied = package / name
            shutil.copyfile(source, copied)
            copied.chmod(0o644)
        (package / "__init__.py").chmod(0o644)
        process = subprocess.run(
            ["/usr/sbin/runuser", "-u", "ae-runtime", "--",
             str(python), "-I", "-c", CHILD],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, text=True, timeout=100,
            cwd=temporary,
            env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8",
                 "AE_READONLY_SOURCE_DIR": str(temporary)},
            check=False,
        )
    if process.returncode != 0:
        raise RuntimeError("isolated read-only AX child failed; HOLD")
    result = parse_child(process.stdout)
    chromium.baseline()
    if not installer.current_browser_healthy():
        raise RuntimeError("browser changed during AX read-only; HOLD")
    preserved = all(result[field] for field in (
        "one_context", "originals_exact", "drafts_before", "drafts_after",
        "temporary_created", "temporary_closed", "originals_preserved",
        "shapes_preserved", "urls_preserved")) and result["after_pages"] == 2
    if not preserved:
        raise RuntimeError("original owner browser state not preserved; HOLD")
    observed = (result["weak_ax_stable"] and result["unique_pin"]
                and result["same_chat"] and result["known_content"])
    print("WEB18_TEMPORAL_AX " + json.dumps({
        "status": "WEAK_AX_STABLE" if observed else "WEAK_AX_HOLD",
        "reason": result["reason"],
        "ax_hold_code": result["ax_hold_code"],
        "weak_leaf_count": result["weak_leaf_count"],
        "ax_role_counts": result["ax_role_counts"],
        "cdp_hold_code": result["cdp_hold_code"],
        "weak_cdp_observed": result["weak_cdp_observed"],
        "cdp_linked_leaf_count": result["cdp_linked_leaf_count"],
        "cdp_linked_ax_nodes": result["cdp_linked_ax_nodes"],
        "dom_hold_code": result["dom_hold_code"],
        "dom_leaf_count": result["dom_leaf_count"],
        "pinned_source": True, "browser_send": False,
        "task_inbox_ack": False, "message_role_proven": False,
        "browser_originals_preserved": True,
        "production_unchanged": True, "raw_content_not_exported": True,
    }, sort_keys=True, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    main()
