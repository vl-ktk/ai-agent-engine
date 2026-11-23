"""WEB-18: read-only owner ChatGPT route bind prerequisites on live Netcup.

Never navigates, sends a ChatGPT message, exposes an owner URL, modifies
SQLite, touches Chromium profiles or changes service configuration.
Reuses the previously ACKED, hash-pinned owner notice from the existing DB.
"""
from __future__ import annotations

from contextlib import closing
import importlib.util
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import subprocess
from urllib.parse import quote

HERE = Path(__file__).resolve().parent
ROOT = Path("/opt/ai-agent-engine")
STATE = Path("/var/lib/ai-agent-engine/web18-mcp")
EXPECTED_CORE = "0e04af007375d82daf8f7d3b36c71abb0c784e0b"
EXPECTED_ADDON = "58fb7bfd780040ed4448f668a3c45f48f46da2c4"


def module(name):
    spec = importlib.util.spec_from_file_location(name, HERE / (name + ".py"))
    if spec is None or spec.loader is None:
        raise RuntimeError("OWNER_HELPER_UNAVAILABLE")
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


def baseline():
    if (os.geteuid() != 0
            or os.environ.get("AE_EXPECTED_CURRENT") != EXPECTED_CORE
            or not re.fullmatch(r"[a-f0-9]{32}", os.environ.get("AE_REQUEST_ID", ""))
            or os.readlink(ROOT / "current") != "releases/" + EXPECTED_CORE
            or os.readlink(ROOT / "web18-mcp/current") != "releases/" + EXPECTED_ADDON):
        raise RuntimeError("OWNER_RELEASE_PIN_HOLD")
    module("web18_verify_owner_chat_url").baseline()


def pinned_ack():
    """Read known owner notice even after ACK/expiry; never treat as a new grant."""
    verify = module("web18_verify_owner_chat_url")
    uri = "file:" + quote(str(STATE / "tasks.sqlite"), safe="/") + "?mode=ro"
    try:
        with closing(sqlite3.connect(uri, uri=True, timeout=5)) as db:
            db.execute("PRAGMA query_only=ON")
            rows = db.execute(
                """SELECT body,sender_id,recipient_id,kind,acked_at
                   FROM ae_agent_messages
                   WHERE message_id=? AND request_id=?""",
                (verify.MESSAGE_ID, verify.MESSAGE_REQUEST_ID)).fetchall()
        if (len(rows) != 1 or rows[0][1:4] != ("gpt1", "gpt2", "notice")
                or type(rows[0][4]) not in (int, float)):
            raise RuntimeError("OWNER_PINNED_ACK_HOLD")
        return verify.validate_owner_urls(rows[0][0])
    except (OSError, sqlite3.Error, ValueError):
        raise RuntimeError("OWNER_PINNED_ACK_HOLD") from None


def owner_config():
    path = STATE / "config.json"
    try:
        info = path.lstat()
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                or stat.S_IMODE(info.st_mode) != 0o600
                or not 1 <= info.st_size <= 65536):
            raise ValueError("private config invalid")
        data = json.loads(path.read_text(encoding="utf-8"))
        if type(data) is not dict:
            raise ValueError("config shape invalid")
        return data
    except (OSError, UnicodeError, ValueError):
        raise RuntimeError("OWNER_CONFIG_HOLD") from None


def service_active(unit):
    return subprocess.run(
        ["/usr/bin/systemctl", "is-active", "--quiet", unit],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL, timeout=10, check=False,
    ).returncode == 0


def evaluate(config, urls, pages, verifier):
    project_url, chat_url = urls
    urls_of_pages = [p.get("url") for p in pages if type(p) is dict]
    projects = [p for p in pages if type(p) is dict and
                verifier.module("web18_live_tab_route").target_project_url(p.get("url"))]
    chats = [p for p in pages if type(p) is dict and p.get("url") == chat_url]
    project_ready = len(projects) == 1 and verifier.ui_ready(
        verifier.module("web18_verify_browser_session"), projects[0])
    chat_ready = len(chats) == 1 and verifier.ui_ready(
        verifier.module("web18_verify_browser_session"), chats[0])
    prefixes = config.get("allowed_url_prefixes", ())
    hosts = config.get("allowed_hosts", ())
    scope_ready = (
        type(prefixes) is list and type(hosts) is list
        and "chatgpt.com" in hosts
        and any(type(prefix) is str and chat_url.startswith(prefix)
                and prefix.startswith("https://chatgpt.com/g/")
                for prefix in prefixes)
    )
    return {
        "pinned_ack_verified": True,
        "project_tab_ready": bool(project_ready),
        "chat_tab_ready": bool(chat_ready),
        "chatgpt_policy_ready": bool(scope_ready),
        "addon_active": service_active("ae-web18-browser.service"),
        "tunnel_active": service_active("ae-web18-tunnel.service"),
        "tab_count": len(urls_of_pages),
    }


def main():
    baseline()
    verifier = module("web18_verify_owner_chat_url")
    urls = pinned_ack()
    config = owner_config()
    pages = module("web18_verify_browser_session").local_pages()
    if not 1 <= len(pages) <= 32:
        raise RuntimeError("OWNER_BROWSER_TABS_HOLD")
    result = evaluate(config, urls, pages, verifier)
    result["status"] = (
        "OWNER_ROUTE_BIND_PREFLIGHT_PASS"
        if all(result[key] for key in (
            "pinned_ack_verified", "project_tab_ready", "chat_tab_ready",
            "chatgpt_policy_ready", "addon_active", "tunnel_active"
        )) else "OWNER_ROUTE_BIND_PREFLIGHT_HOLD"
    )
    result.update({
        "read_only": True, "sqlite_modified": False,
        "browser_navigation": False, "browser_send": False,
        "private_urls_exported": False, "services_changed": False,
    })
    print("WEB18_ROUTE_PREFLIGHT " + json.dumps(
        result, sort_keys=True, separators=(",", ":")), flush=True)
    return result


if __name__ == "__main__":
    main()
