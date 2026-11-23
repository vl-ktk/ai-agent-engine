"""Owner-only read-only WEB-18 Chromium service/port recovery diagnosis.

No restart, enable, process kill, profile edits, database writes or raw logs.
All returned evidence is a finite whitelist of booleans and error categories.
"""
from __future__ import annotations
import json
import os
from pathlib import Path
import re
import socket
import stat
import subprocess
from urllib.request import build_opener, ProxyHandler
from urllib.error import URLError, HTTPError

CORE = Path("/opt/ai-agent-engine/current")
ADDON = Path("/opt/ai-agent-engine/web18-mcp/current")
BROWSER = "ae-web18-chromium.service"
MCP = "ae-web18-browser.service"
TUNNEL = "ae-web18-tunnel.service"
PROFILE = Path("/opt/ai-agent-engine/owner-web18-chromium-2")
SERVICE_FILE = Path("/etc/systemd/system/ae-web18-chromium.service")
EXPECTED_ADDON = "27fade1999fb2fd7591df6e307f40a6aee3f8932"


def systemctl(*args):
    permitted = {
        ("is-active", "--quiet", BROWSER), ("is-enabled", "--quiet", BROWSER),
        ("is-active", "--quiet", MCP), ("is-enabled", "--quiet", MCP),
        ("is-active", "--quiet", TUNNEL), ("is-enabled", "--quiet", TUNNEL),
        ("show", BROWSER, "--property=ActiveState,SubState,Result,MainPID,NRestarts,ExecMainStatus")
    }
    if tuple(args) not in permitted:
        raise ValueError("READ_ONLY_UNIT_ALLOWLIST")
    return subprocess.run(("/usr/bin/systemctl", *args), stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          timeout=12, text=True, check=False)


def classify_journal(data):
    patterns = {
        "systemd_exited": r"Main process exited|Failed with result|Deactivated successfully",
        "address_in_use": r"address already in use|bind.*9222|port.*in use",
        "chromium_crash": r"segmentation fault|signal 11|core dump|trace/breakpoint trap",
        "profile_locked": r"ProcessSingleton|SingletonLock|profile.*in use",
        "failed_start": r"Failed to start|start request repeated too quickly|Start request repeated"
    }
    return {key: bool(re.search(pattern, data, re.IGNORECASE)) for key,pattern in patterns.items()}


def journal_flags():
    r = subprocess.run(("/usr/bin/journalctl", "-u", BROWSER, "--no-pager",
                        "--output=cat", "--lines=100"),
                       capture_output=True, text=True, timeout=15, check=False)
    if r.returncode != 0 or len(r.stdout) > 131072:
        return {"journal_readable":False,"signals":{}}
    return {"journal_readable":True,"signals":classify_journal(r.stdout)}


def systemd_status():
    r=systemctl("show",BROWSER,
                "--property=ActiveState,SubState,Result,MainPID,NRestarts,ExecMainStatus")
    if r.returncode:
        return {"systemd_show_readable":False}
    d=dict(line.split("=",1) for line in r.stdout.splitlines() if "=" in line)
    allowed_state=("active","inactive","activating","deactivating","failed")
    allowed_result=("success","exit-code","signal","timeout","core-dump",
                    "start-limit-hit","oom-kill","resources")
    state=d.get("ActiveState","")
    result=d.get("Result","")
    return {
        "systemd_show_readable":True,
        "active_state":state if state in allowed_state else "other",
        "last_result":result if result in allowed_result else "other",
        "main_pid_nonzero":d.get("MainPID","").isdigit() and int(d.get("MainPID","0"))>0,
        "restarts_nonzero":d.get("NRestarts","").isdigit() and int(d.get("NRestarts","0"))>0,
        "exit_status_zero":d.get("ExecMainStatus") == "0"
    }


def cdp_status():
    with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as s:
        s.settimeout(2)
        opened=s.connect_ex(("127.0.0.1",9222))==0
    result={"tcp_9222_reachable":opened, "cdp_http_200":False,
            "cdp_pages_count":None}
    if not opened:
        return result
    opener=build_opener(ProxyHandler({}))
    try:
        with opener.open("http://127.0.0.1:9222/json/list", timeout=3) as r:
            if r.status!=200:
                return result
            content=r.read(65537)
        if len(content)>65536:
            return result
        pages=json.loads(content)
        if not isinstance(pages,list):
            return result
        result["cdp_http_200"]=True
        result["cdp_pages_count"]=min(25,sum(
            p.get("type")=="page" for p in pages if isinstance(p,dict)))
    except (URLError,HTTPError,OSError,ValueError,TypeError):
        pass
    return result


def main():
    expected=os.environ.get("AE_EXPECTED_CURRENT","")
    if (os.geteuid()!=0 or not re.fullmatch(r"[0-9a-f]{40}", expected)
            or not re.fullmatch(r"[0-9a-f]{32}", os.environ.get("AE_REQUEST_ID",""))
            or os.readlink(CORE)!="releases/"+expected
            or os.readlink(ADDON)!="releases/"+EXPECTED_ADDON):
        raise RuntimeError("WEB18_CHROME_DIAG_BASELINE_HOLD")
    flags={}
    for name in (BROWSER,MCP,TUNNEL):
        flags[name]={"active":systemctl("is-active","--quiet",name).returncode==0,
                     "enabled":systemctl("is-enabled","--quiet",name).returncode==0}
    unit=SERVICE_FILE.lstat() if SERVICE_FILE.exists() else None
    profile=PROFILE.lstat() if PROFILE.exists() else None
    result={
        "status":"WEB18_CHROME_DIAGNOSTIC",
        "units":flags, "systemd":systemd_status(), "cdp":cdp_status(),
        "journal":journal_flags(),
        "unit_file_present":bool(unit and stat.S_ISREG(unit.st_mode)),
        "unit_file_symlink":SERVICE_FILE.is_symlink(),
        "profile_directory_present":bool(profile and stat.S_ISDIR(profile.st_mode)),
        "profile_lock_present":(PROFILE/"SingletonLock").is_symlink(),
        "profile_socket_link_present":(PROFILE/"SingletonSocket").is_symlink(),
        "server_changed":False, "credentials_exported":False,
        "browser_tabs_read":False, "restart_attempted":False
    }
    print("WEB18_CHROME_DIAG "+json.dumps(result,sort_keys=True),flush=True)


if __name__=="__main__":
    main()
