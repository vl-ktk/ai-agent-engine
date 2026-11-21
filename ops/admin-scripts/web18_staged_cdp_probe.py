"""Read-only WEB-18 staged adapter/CDP dependency check on Netcup.

Attach to the already running private Chromium only if staged Playwright is
available. Never navigate, create/close pages, click Send, read cookies, tab
content, credentials or ChatGPT output, and never switch production release.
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
STAGED = "64d40a7980373e6fc815900319af4b2ff3855f4c"
FIELDS = frozenset(("adapter_import", "playwright_available", "cdp_attached",
                    "one_browser_context"))

# Run from the staged Python as the unprivileged browser user. This source is
# fixed and reviewed, not a request-controlled argument. No page is opened.
CHILD_PROBE = '''import importlib.util,json
v={"adapter_import":False,"playwright_available":False,"cdp_attached":False,"one_browser_context":False}
try:
 from ai_agent_engine.chatgpt_web_cdp import CDPBrowserPort
 v["adapter_import"]=True
except Exception:
 pass
if importlib.util.find_spec("playwright") is not None:
 v["playwright_available"]=True
 try:
  from playwright.sync_api import sync_playwright
  p=sync_playwright().start()
  try:
   b=p.chromium.connect_over_cdp("http://127.0.0.1:9222",timeout=10000)
   v["cdp_attached"]=True
   v["one_browser_context"]=len(b.contexts)==1
  finally:
   p.stop()
 except Exception:
  pass
print("WEB18_CHILD " + json.dumps(v,sort_keys=True,separators=(",",":")))
'''


def module(name: str):
    spec = importlib.util.spec_from_file_location(name, HERE / (name + ".py"))
    assert spec and spec.loader
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


def parse_child(text: str) -> dict[str, bool]:
    prefix = "WEB18_CHILD "
    if not text.startswith(prefix) or text.count("\n") > 1 or len(text) > 512:
        raise ValueError("invalid bounded staged CDP result")
    data = json.loads(text[len(prefix):])
    if (type(data) is not dict or set(data) != FIELDS
            or any(type(value) is not bool for value in data.values())):
        raise ValueError("untrusted staged CDP result shape")
    return data


def main() -> None:
    browser = module("web18_persistent_chromium")
    installer = module("web18_install_reboot_autostart")
    browser.baseline()  # Exact release and three production units.
    if (os.geteuid() != 0
            or not re.fullmatch(r"[a-f0-9]{32}",
                                os.environ.get("AE_REQUEST_ID", ""))
            or os.environ.get("AE_EXPECTED_CURRENT") != EXPECTED):
        raise RuntimeError("authenticated owner probe required")
    if not installer.current_browser_healthy():
        raise RuntimeError("owner Chromium no longer healthy; HOLD")
    release = ROOT / "releases" / STAGED
    if release.is_symlink() or not release.is_dir():
        raise RuntimeError("expected isolated release missing; HOLD")
    manifest = release / "release-manifest.json"
    if manifest.is_symlink() or not manifest.is_file():
        raise RuntimeError("isolated release manifest missing; HOLD")
    record = json.loads(manifest.read_text(encoding="utf-8"))
    if record.get("source_commit") != STAGED:
        raise RuntimeError("staged release identity changed; HOLD")
    interpreter = release / "venv/bin/python"
    if not interpreter.is_file():
        raise RuntimeError("staged Python runtime missing; HOLD")
    result = subprocess.run(
        ["/usr/sbin/runuser", "-u", "ae-runtime", "--", str(interpreter),
         "-I", "-c", CHILD_PROBE],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL, text=True, timeout=30, check=False)
    if result.returncode:
        raise RuntimeError("staged unprivileged probe could not execute; HOLD")
    flags = parse_child(result.stdout)
    browser.baseline()
    if not installer.current_browser_healthy():
        raise RuntimeError("owner Chromium changed during staged probe; HOLD")
    print("WEB18_STAGED_CDP_PROBE " + json.dumps({
        "status": ("CDP_ATTACHED_READONLY" if flags["cdp_attached"]
                   and flags["one_browser_context"] else "STAGED_CDP_HOLD"),
        "staged_release": STAGED,
        "adapter_version": "0.3.42a0",
        "browser_send": False,
        "browser_page_navigation": False,
        "browser_profile_read": False,
        "production_unchanged": True,
        **flags,
    }, sort_keys=True, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    main()
