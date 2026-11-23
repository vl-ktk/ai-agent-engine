"""WEB-18 / 7.11: read-only owner Netcup search for a *different* GPT2 chat.

Does not create/navigate/click/Send, read chat messages, modify the TaskInbox
SQLite writer, reveal any owner URL or UUID, or change a service. The observed
CDP tab URLs are classified only on the owner host; output contains booleans
and bounded counts. A candidate does not become a registered agent route.
"""
from __future__ import annotations

from contextlib import closing
import importlib.util
import json
import os
from pathlib import Path
import re
import sqlite3
from urllib.parse import urlsplit
from uuid import UUID

HERE = Path(__file__).resolve().parent
ROOT = Path("/opt/ai-agent-engine")
STATE = Path("/var/lib/ai-agent-engine/web18-mcp")
CORE = "0e04af007375d82daf8f7d3b36c71abb0c784e0b"
ADDON = "d083a0c5d20c6425754326bdd16a8debd7c9af34"
PROJECT_ID = "g-p-6afb16c6a7e4819188b93bda33bccf59"
PROJECT_SLUG = PROJECT_ID + "-ai-agent-engine"
PREFIX = "https://chatgpt.com/g/" + PROJECT_SLUG + "/"


def helper(name: str):
    spec = importlib.util.spec_from_file_location(name, HERE / (name + ".py"))
    if spec is None or spec.loader is None:
        raise RuntimeError("OWNER_HELPER_UNAVAILABLE")
    x = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(x)
    return x


def baseline() -> None:
    if (os.geteuid() != 0
            or os.environ.get("AE_EXPECTED_CURRENT") != CORE
            or not re.fullmatch(r"[0-9a-f]{32}", os.environ.get("AE_REQUEST_ID", ""))
            or os.readlink(ROOT / "current") != "releases/" + CORE
            or os.readlink(ROOT / "web18-mcp/current") != "releases/" + ADDON):
        raise RuntimeError("OWNER_SOURCE_RELEASE_HOLD")
    chk = helper("web18_owner_route_preflight")
    if not (chk.service_active("ae-web18-browser.service")
            and chk.service_active("ae-web18-tunnel.service")):
        raise RuntimeError("OWNER_TUNNEL_OR_ADDON_HOLD")


def valid_project_chat(value: object) -> bool:
    """Exact Project conversation, not a root, share, other Project or query."""
    if type(value) is not str or len(value) > 240:
        return False
    try:
        u = urlsplit(value)
        if (u.scheme != "https" or u.netloc != "chatgpt.com"
                or u.query or u.fragment or u.username or u.password
                or not value.startswith(PREFIX)):
            return False
        tail = value[len(PREFIX):]
        if not tail.startswith("c/") or tail.count("/") != 1:
            return False
        item = tail[2:]
        return str(UUID(item)) == item
    except ValueError:
        return False


def inspect_route_rows() -> list[tuple]:
    path = "file:" + str(STATE / "tasks.sqlite") + "?mode=ro"
    try:
        with closing(sqlite3.connect(path, uri=True, timeout=5)) as db:
            db.execute("PRAGMA query_only=ON")
            rows = db.execute("""SELECT agent_id,chatgpt_project_id,direct_url,revision
                FROM ae_chatgpt_routes WHERE owner_id=? AND project_id=?
                ORDER BY agent_id,revision""",
                ("vl-ktk", "ai-agent-engine")).fetchall()
    except (sqlite3.Error, OSError):
        raise RuntimeError("OWNER_ROUTE_READONLY_HOLD") from None
    if len(rows) > 20 or any(
        type(r[0]) is not str or type(r[1]) is not str
        or type(r[2]) is not str or type(r[3]) is not int
        for r in rows
    ):
        raise RuntimeError("OWNER_ROUTE_SHAPE_HOLD")
    return rows


def classify(pages: list[dict], rows: list[tuple], pinned: str,
             project_url: str, ui_check) -> dict:
    """Never return pages, private pinned URLs, chat IDs or conversation text."""
    if (type(pages) is not list or not 1 <= len(pages) <= 32
            or type(rows) is not list or not callable(ui_check)
            or not valid_project_chat(pinned)):
        raise RuntimeError("OWNER_AUDIT_INPUT_HOLD")
    unique_ids = [p.get("id") for p in pages if type(p) is dict]
    if any(type(x) is not str for x in unique_ids) or len(set(unique_ids)) != len(pages):
        raise RuntimeError("OWNER_TABS_CHANGED_HOLD")
    matching = [p for p in pages if p.get("url") == project_url]
    original = [p for p in pages if p.get("url") == pinned]
    gpt1_registered = [r for r in rows if r[0] == "gpt1" and r[1] == PROJECT_ID
                       and r[2] == pinned and r[3] == 1]
    others = [p for p in pages if valid_project_chat(p.get("url"))
              and p.get("url") != pinned]
    distinct = {p.get("url") for p in others}
    unbound = {url for url in distinct if not any(
        r[1] == PROJECT_ID and r[2] == url for r in rows)}
    candidate_pages = [p for p in others if p.get("url") in unbound]
    # Only a single tab at a single different URL can be an unambiguous
    # candidate; verify compositor without any screenshot or chat text.
    candidate_ready = (len(candidate_pages) == 1 and len(unbound) == 1
                       and bool(ui_check(candidate_pages[0])))
    return {
        "project_tab_ready": len(matching) == 1 and bool(ui_check(matching[0])),
        "gpt1_route_registered": len(gpt1_registered) == 1 and len(original) == 1
                                  and bool(ui_check(original[0])),
        "gpt2_route_registered": any(r[0] == "gpt2"
                                      and r[1] == PROJECT_ID for r in rows),
        "registered_owner_routes": len(rows),
        "project_chat_tab_count": 1 + len(others) if original else len(others),
        "unregistered_project_chat_tabs": len(candidate_pages),
        "unique_unregistered_urls": len(unbound),
        "single_gpt2_candidate_ready": bool(candidate_ready),
        "tab_count": len(pages),
    }


def main():
    baseline()
    chk = helper("web18_owner_route_preflight")
    ui = helper("web18_verify_owner_chat_url")
    session = helper("web18_verify_browser_session")
    project_url, gpt1_url = chk.pinned_ack()
    config = chk.owner_config()
    if (config.get("owner_id") != "vl-ktk"
            or config.get("project_id") != "ai-agent-engine"
            or "chatgpt.com" not in config.get("allowed_hosts", ())
            or PREFIX not in config.get("allowed_url_prefixes", ())):
        raise RuntimeError("OWNER_EXACT_PROJECT_POLICY_HOLD")
    result = classify(
        session.local_pages(), inspect_route_rows(), gpt1_url,
        project_url, lambda page: ui.ui_ready(session, page),
    )
    result["status"] = (
        "ONE_DISTINCT_UNBOUND_GPT2_CANDIDATE"
        if result["project_tab_ready"] and result["gpt1_route_registered"]
        and not result["gpt2_route_registered"]
        and result["single_gpt2_candidate_ready"]
        else "GPT2_ALREADY_BOUND" if result["gpt2_route_registered"]
        else "GPT2_DISTINCT_CHAT_NOT_VERIFIED"
    )
    result.update(read_only=True, sqlite_modified=False,
                  browser_navigation=False, browser_send=False,
                  url_or_uuid_exported=False, services_changed=False)
    print("WEB18_GPT2_CANDIDATE_AUDIT "+json.dumps(
        result, sort_keys=True, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    main()
