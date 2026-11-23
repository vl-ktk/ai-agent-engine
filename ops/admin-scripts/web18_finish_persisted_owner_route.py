"""WEB-18: finish an owner-approved route activation after durable bind.

The Netcup owner triage proved the exact gpt1 route already persists. Do not
bind again. Switch only the approved Project browser allowlist + previously
staged reviewed addon release, restart the local tunnel after MCP upgrades,
and prove readback after service restart. On failure restore previous addon
and config while preserving SQLite rows and the Chromium profile.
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
import time

HERE = Path(__file__).resolve().parent
OLD_ADDON = "58fb7bfd780040ed4448f668a3c45f48f46da2c4"
STAGED_ADDON = "d083a0c5d20c6425754326bdd16a8debd7c9af34"


def module(name: str):
    path = HERE / (name + ".py")
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError("OWNER_ACTIVATION_HELPER_HOLD")
    obj = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


def staged_source(base):
    """Use exactly the already-verified wheel installed by prior owner job."""
    root = base.APP / "releases" / STAGED_ADDON
    python = root / "venv/bin/python"
    # Python venv launchers commonly link to the distro /usr/bin/python3.
    # Only the immutable installed release directory itself must be real.
    if not root.is_dir() or root.is_symlink() or not python.is_file():
        raise RuntimeError("OWNER_STAGED_RELEASE_HOLD")
    env = {
        "PATH": "/usr/sbin:/usr/bin:/sbin:/bin",
        "LANG": "C.UTF-8", "HOME": str(base.STATE),
    }
    smoke = base.external(
        ["/usr/sbin/runuser", "-u", "ae-runtime", "--",
         str(python), "-I", "-c",
         "import ai_agent_engine.chatgpt_web_route_host, "
         "ai_agent_engine.browser_runtime, mcp, playwright, uvicorn; "
         "print('STAGED_OWNER_ADDON_READY')"],
        timeout=40, env=env,
    )
    if smoke.strip() != b"STAGED_OWNER_ADDON_READY":
        raise RuntimeError("OWNER_STAGED_IMPORT_HOLD")
    return python


def tunnel_ready(base):
    for _ in range(25):
        if base.system_active(base.TUNNEL):
            return True
        time.sleep(.5)
    return False


def main():
    base = module("web18_authorized_project_bind")
    base.baseline()
    if os.readlink(base.APP / "current") != "releases/" + OLD_ADDON:
        raise RuntimeError("OWNER_ADDON_BASELINE_CHANGED_HOLD")
    original_config, config, owner = base.private_config()
    urls = base.import_helper("web18_owner_route_preflight").pinned_ack()
    if not base.routes_verified(urls[1]):
        raise RuntimeError("OWNER_EXISTING_ROUTE_REQUIRED_HOLD")
    base.verify_owner_ui(urls)
    upgraded_config = base.scoped_config(config, urls[1])
    unit = base.UNIT_PATH
    if unit.is_symlink() or not unit.is_file():
        raise RuntimeError("OWNER_MCP_UNIT_HOLD")
    unit_text = unit.read_text(encoding="utf-8")
    if ("ExecStart=" + str(base.APP / "current/venv/bin/python") not in unit_text
            or "--config " + str(base.CONFIG) not in unit_text
            or " --token-file " + str(base.STATE / "owner-token") not in unit_text):
        raise RuntimeError("OWNER_MCP_UNIT_CHANGED_HOLD")
    old_python = base.APP / "releases" / OLD_ADDON / "venv/bin/python"
    base.mcp_idle(old_python)
    new_python = staged_source(base)
    source = os.environ.get("AE_SOURCE_SHA", "")
    if not re.fullmatch(r"[0-9a-f]{40}", source):
        raise RuntimeError("OWNER_REQUEST_SOURCE_HOLD")
    evidence = Path(os.environ["AE_EVIDENCE"])
    # The already existing route is immutable throughout this activation.
    (evidence / "previous-owner-config.json").write_bytes(original_config)
    (evidence / "previous-owner-config.json").chmod(0o600)

    candidate = base.STATE / ("approved-policy-next-" +
                              os.environ["AE_REQUEST_ID"] + ".json")
    previous = base.STATE / ("approved-policy-rollback-" +
                             os.environ["AE_REQUEST_ID"] + ".json")
    stopped = False
    policy_switched = False
    release_switched = False
    try:
        # Source and live releases must not change between review and switch.
        base.baseline()
        base.compare_main()
        base.mcp_idle(old_python)
        if not base.routes_verified(urls[1]):
            raise RuntimeError("OWNER_ROUTE_CHANGED_BEFORE_SWITCH")
        base.external(["/usr/bin/systemctl", "stop", base.UNIT],
                      timeout=45)
        stopped = True
        # Existing writer stopped. Keep one private diagnostic DB backup.
        with closing(sqlite3.connect(
            "file:" + str(base.STATE / "tasks.sqlite") + "?mode=ro",
            uri=True, timeout=5,
        )) as db, closing(sqlite3.connect(
            str(evidence / "route-db-before.sqlite")
        )) as backup:
            db.backup(backup)
        (evidence / "route-db-before.sqlite").chmod(0o600)
        base.private_write(
            candidate, (json.dumps(upgraded_config, sort_keys=True)
                        + "\n").encode("utf-8"), owner,
        )
        os.replace(candidate, base.CONFIG)
        policy_switched = True
        base.swap_release(STAGED_ADDON)
        release_switched = True

        # No one-shot binder: exact route is already in the TaskInbox SQLite.
        base.external(["/usr/bin/systemctl", "start", base.UNIT],
                      timeout=45)
        base.http_health()
        base.mcp_idle(new_python)
        if not base.routes_verified(urls[1]):
            raise RuntimeError("OWNER_ROUTE_LOST_AFTER_START_HOLD")
        base.external(["/usr/bin/systemctl", "restart", base.UNIT],
                      timeout=60)
        base.http_health()
        base.mcp_idle(new_python)
        if not base.routes_verified(urls[1]):
            raise RuntimeError("OWNER_ROUTE_LOST_AFTER_RESTART_HOLD")

        # The prior activation failed here. Reconnect the existing tunnel
        # after both MCP restarts rather than requiring an uninterrupted unit.
        base.external(["/usr/bin/systemctl", "restart", base.TUNNEL],
                      timeout=55)
        if not tunnel_ready(base):
            raise RuntimeError("OWNER_TUNNEL_RESTART_HOLD")
        base.mcp_idle(new_python)
        if not base.routes_verified(urls[1]):
            raise RuntimeError("OWNER_ROUTE_LOST_AFTER_TUNNEL_HOLD")
        if (os.readlink(base.APP / "current") !=
                "releases/" + STAGED_ADDON or
                os.readlink(base.ROOT / "current") !=
                "releases/" + base.EXPECTED_CORE):
            raise RuntimeError("OWNER_RELEASE_CHANGED_AFTER_SWITCH_HOLD")

        print("WEB18_OWNER_ROUTE_ACTIVATED " + json.dumps({
            "status": "OWNER_PROJECT_ROUTE_AND_TUNNEL_PASS",
            "addon_release": STAGED_ADDON,
            "addon_rollback": OLD_ADDON,
            "core_unchanged": True,
            "policy_exact_project": True,
            "route_present_after_restart": True,
            "route_present_after_tunnel_restart": True,
            "mcp_idle": True,
            "tunnel_active": True,
            "browser_send": False,
            "browser_navigation": False,
            "sqlite_rows_deleted": False,
            "private_url_exported": False,
        }, sort_keys=True, separators=(",", ":")), flush=True)
    except BaseException:
        # Restore only the exact prior release and private config. Never
        # restore old SQLite backup over durable route/message rows.
        if stopped:
            base.external(["/usr/bin/systemctl", "stop", base.UNIT],
                          timeout=45)
            if release_switched:
                base.swap_release(OLD_ADDON)
            if policy_switched:
                base.private_write(previous, original_config, owner)
                os.replace(previous, base.CONFIG)
            base.external(["/usr/bin/systemctl", "start", base.UNIT],
                          timeout=45)
            base.http_health()
            base.external(["/usr/bin/systemctl", "restart", base.TUNNEL],
                          timeout=55)
        raise
    finally:
        candidate.unlink(missing_ok=True)
        previous.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
