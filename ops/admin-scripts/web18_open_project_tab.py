"""Open a separate, owner-scoped ChatGPT project tab on the live Netcup GUI.

This does not submit prompts, alter credentials, inspect conversation text or
replace the existing login tab. A pinned project URL is checked both against
the existing sidebar and against the actual destination after navigation.
"""

from __future__ import annotations

import http.client
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import time
from urllib.parse import quote, urlsplit


EXPECTED = "0e04af007375d82daf8f7d3b36c71abb0c784e0b"
ROOT = Path("/opt/ai-agent-engine")
PORT = 9222
PROJECT_ID = "g-p-6afb16c6a7e4819188b93bda33bccf59"
PROJECT_URL = "https://chatgpt.com/g/" + PROJECT_ID
GUI_UNITS = (
    "aeweb18-cde71037-xorg.service",
    "aeweb18-cde71037-openbox.service",
    "aeweb18-cde71037-chromium.service",
)
PROD_UNITS = ("ae-controller.service", "ae-backup.timer",
              "ae-host-check.timer")


def active(unit: str) -> bool:
    try:
        return subprocess.run(
            ["/usr/bin/systemctl", "is-active", "--quiet", unit],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, timeout=10, check=False).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def baseline() -> None:
    if (os.geteuid() != 0
            or os.environ.get("AE_EXPECTED_CURRENT") != EXPECTED
            or not re.fullmatch(r"[a-f0-9]{32}", os.environ.get("AE_REQUEST_ID", ""))):
        raise RuntimeError("owner-scoped project navigation required")
    if os.readlink(ROOT / "current") != "releases/" + EXPECTED:
        raise RuntimeError("production release changed; HOLD")
    if not all(active(unit) for unit in (*PROD_UNITS, *GUI_UNITS)):
        raise RuntimeError("required production or private browser unit stopped; HOLD")


def helpers() -> dict:
    # The adjacent immutable source file has its own __main__ guard, so it
    # exposes only reviewed local CDP read helpers, never starts an operation.
    return runpy.run_path(str(Path(__file__).with_name(
        "web18_verify_browser_session.py")), run_name="web18_cdp_helpers")


def project_page(pages: list[dict]) -> list[dict]:
    """Only ChatGPT pages containing the *whole* exact owner-project path ID.

    The application may redirect its root to a project chat/subview and append
    harmless UI query/fragment state; none of those values are logged or used
    for navigation. This function never proves a chat's model or permission.
    """
    matching = []
    for page in pages:
        target = page.get("url")
        if type(target) is not str:
            continue
        url = urlsplit(target)
        if (url.scheme == "https" and url.netloc == "chatgpt.com"
                and url.username is None and url.password is None
                and PROJECT_ID in url.path.split("/")):
            matching.append(page)
    return matching


def open_exact_tab() -> dict:
    # Only this constant, code-reviewed project URL is permitted. The Chrome
    # protocol's PUT /json/new opens a tab without touching the login tab.
    connection = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
    try:
        connection.request("PUT", "/json/new?" + quote(PROJECT_URL, safe=""))
        response = connection.getresponse()
        payload = response.read(16385)
        if response.status != 200 or len(payload) > 16384:
            raise RuntimeError("owner CDP refused a separate project tab")
        result = json.loads(payload)
        if type(result) is not dict or result.get("type") != "page":
            raise RuntimeError("unexpected newly created CDP target")
        return result
    finally:
        connection.close()


def main() -> None:
    baseline()
    funcs = helpers()
    pages = funcs["local_pages"]()
    if len(pages) != 1 or funcs["safe_target"](pages[0]) is None:
        raise RuntimeError("single existing owner ChatGPT login tab required")
    ui = funcs["probe_ui"](funcs["safe_target"](pages[0]))
    if (not ui["valid_origin"] or not ui["home_route"]
            or not ui["current_engine_project_link"]
            or not ui["generic_editor_visible"]):
        raise RuntimeError("existing owner UI does not confirm correct project")
    if project_page(pages):
        raise RuntimeError("project tab already open; HOLD duplicate navigation")
    baseline()
    created = open_exact_tab()
    new_id = created.get("id")
    if (type(new_id) is not str or not re.fullmatch(r"[A-Za-z0-9-]{8,100}", new_id)
            or created.get("type") != "page"):
        raise RuntimeError("unexpected new private browser tab identity")

    evidence = None
    for _ in range(30):
        pages = funcs["local_pages"]()
        page = next((item for item in pages if item.get("id") == new_id), None)
        if page is None:
            raise RuntimeError("new owner project tab disappeared")
        if page in project_page(pages):
            ws = funcs["safe_target"](page)
            if ws:
                evidence = funcs["probe_ui"](ws)
                if evidence["valid_origin"] and evidence["generic_editor_visible"]:
                    break
        time.sleep(1)

    baseline()
    result = {
        "status": ("PROJECT_TAB_EDITOR_READY" if evidence
                   and evidence["valid_origin"] and evidence["generic_editor_visible"]
                   and evidence["project_route"] else "PROJECT_TAB_NOT_READY"),
        "project_tab_opened": True,
        "project_route_verified": bool(evidence and evidence["project_route"]),
        "project_editor_visible": bool(evidence and evidence["generic_editor_visible"]),
        "project_model_controls": evidence["model_controls"] if evidence else 0,
        "project_link_confirmed_in_original_tab": True,
        "original_login_tab_preserved": True,
        "browser_send": False,
        "credentials_or_conversation_read": False,
        "production_unchanged": True,
    }
    print("WEB18_PROJECT_TAB " + json.dumps(result,
          sort_keys=True, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    main()
