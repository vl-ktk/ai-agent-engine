"""Install the real owner WEB-18 loopback MCP service, preserving core/profile data.

Run only through the source-pinned owner-admin channel. This does not install
a tunnel credential or send a consumer ChatGPT message.
"""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import pwd
import re
import secrets
import shutil
import subprocess
import time
import urllib.error
import urllib.request

ROOT = Path("/opt/ai-agent-engine")
APP = ROOT/"web18-mcp"
STATE = Path("/var/lib/ai-agent-engine/web18-mcp")
UNIT = "ae-web18-browser.service"
UNIT_PATH = Path("/etc/systemd/system")/UNIT
PORT = 9381


def run(argv, timeout=120):
    result = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True,
                            timeout=timeout, umask=0o022)
    if result.returncode:
        # Private diagnostics only. Never export installed settings or tokens.
        evidence = Path(os.environ["AE_EVIDENCE"])
        (evidence/"last-command-error").write_bytes(result.stderr[-12000:])
        raise RuntimeError("WEB18_HOST_OPERATION_FAILED")
    return result.stdout


def private(path, content, uid, gid):
    fd = os.open(path, os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd,"w") as file:
        file.write(content)
        file.flush()
        os.fsync(file.fileno())
    os.chown(path,uid,gid)


def baseline():
    expected = os.environ.get("AE_EXPECTED_CURRENT","")
    source = os.environ.get("AE_SOURCE_SHA","")
    if (os.geteuid()!=0 or not re.fullmatch("[a-f0-9]{40}",expected)
            or not re.fullmatch("[a-f0-9]{40}",source)
            or os.readlink(ROOT/"current")!="releases/"+expected):
        raise RuntimeError("WEB18_BASELINE_CHANGED")
    for unit in ("ae-controller.service","ae-backup.timer"):
        run(["systemctl","is-active","--quiet",unit],20)
    return source,expected


SMOKE = r'''
import asyncio,hashlib,json
from pathlib import Path
import httpx2 as httpx
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
state=Path("/var/lib/ai-agent-engine/web18-mcp")
headers={"Authorization":"Bearer "+(state/"owner-token").read_text().strip()}
async def main():
 async with httpx.AsyncClient(headers=headers) as http:
  async with Client(streamable_http_client("http://127.0.0.1:9381/mcp",http_client=http)) as client:
   tools=await client.list_tools()
   assert len(tools.tools)==22
   result=await client.call_tool("browser_task_status",{})
   assert not result.is_error
   print("WEB18_HTTP_SMOKE "+json.dumps({"tools":len(tools.tools),"authenticated":True,"task_status_returned":True}))
asyncio.run(main())
'''


def main():
    source,expected=baseline()
    if UNIT_PATH.exists() or APP.exists() or STATE.exists():
        raise RuntimeError("WEB18_EXISTING_INSTALL_REQUIRES_UPGRADE_PATH")
    owner=pwd.getpwnam("ae-runtime")
    # Verify immutable application wheel before creating a service or changing data.
    spec=importlib.util.spec_from_file_location("web18_promotion",Path("infra/deploy/promotion.py"))
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    wheel,manifest=module.verified_bundle(Path.cwd()/"bundle",source)
    if manifest["source_commit"]!=source:
        raise RuntimeError("WEB18_BUNDLE_CHANGED")
    free=shutil.disk_usage(ROOT).free
    if free<1024*1024*1024:
        raise RuntimeError("WEB18_DISK_CAPACITY_HOLD")
    APP.mkdir(mode=0o755)
    APP.chmod(0o755)
    releases=APP/"releases"
    releases.mkdir(mode=0o755)
    releases.chmod(0o755)
    release=releases/source
    release.mkdir(mode=0o755)
    release.chmod(0o755)
    run(["/usr/bin/python3","-m","venv",str(release/"venv")])
    python=str(release/"venv/bin/python")
    run([python,"-m","pip","install","--disable-pip-version-check",
         "--report",str(Path(os.environ["AE_EVIDENCE"])/"dependencies.json"),
         str(wheel),"mcp==2.3.0","playwright==1.62.0"],300)
    run([python,"-I","-c","import ai_agent_engine.browser_runtime,mcp,playwright,uvicorn"])
    # New immutable runtime only; never follow interpreter symlinks to chmod.
    for folder,_,files in os.walk(release,followlinks=False):
        os.chmod(folder,0o755)
        for name in files:
            path=Path(folder)/name
            if not path.is_symlink():
                os.chmod(path,0o755 if path.stat().st_mode&0o111 else 0o644)
    STATE.mkdir(mode=0o700)
    os.chown(STATE,owner.pw_uid,owner.pw_gid)
    for sub in ("workspaces","browser-leases"):
        (STATE/sub).mkdir(mode=0o700)
        (STATE/sub/"web18").mkdir(mode=0o700)
        os.chown(STATE/sub,owner.pw_uid,owner.pw_gid)
        os.chown(STATE/sub/"web18",owner.pw_uid,owner.pw_gid)
    config={
        "database":str(STATE/"tasks.sqlite"),
        "workspaces":str(STATE/"workspaces"),
        "browser_leases":str(STATE/"browser-leases"),
        "owner_id":"vl-ktk","project_id":"ai-agent-engine","worker_id":"web18-browser",
        "allowed_hosts":["example.com","www.iana.org","github.com"],
        "allowed_url_prefixes":["https://example.com/","https://www.iana.org/help/example-domains",
                                "https://www.iana.org/domains/example",
                                "https://github.com/vl-ktk/ai-agent-engine"],
        "cdp_endpoint":"http://127.0.0.1:9222","port":PORT,"grant_seconds":3600}
    private(STATE/"config.json",json.dumps(config)+"\n",owner.pw_uid,owner.pw_gid)
    token=secrets.token_urlsafe(48)
    private(STATE/"owner-token",token+"\n",owner.pw_uid,owner.pw_gid)
    # Only this local upstream credential is injected by the owner tunnel client.
    # It never leaves this host and is never embedded in arguments or Git.
    private(STATE/"upstream-authorization","Bearer "+token+"\n",owner.pw_uid,owner.pw_gid)
    del token
    private(release/"source.json",json.dumps({"source":source,"core_rollback":expected})+"\n",0,0)
    # recheck core and GitHub main immediately before activation
    baseline()
    req=urllib.request.Request("https://api.github.com/repos/vl-ktk/ai-agent-engine/git/ref/heads/main",
                               headers={"User-Agent":"ai-agent-engine-web18"})
    with urllib.request.urlopen(req,timeout=20) as response:
        if json.load(response)["object"]["sha"]!=os.environ["AE_REQUEST_SHA"]:
            raise RuntimeError("WEB18_MAIN_CHANGED")
    os.symlink("releases/"+source,APP/"current")
    unit=f"""[Unit]
Description=AI Agent Engine owner browser MCP
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=ae-runtime
Group=ae-runtime
UMask=0077
Environment=PYTHONUNBUFFERED=1
Environment=HOME={STATE}
WorkingDirectory={STATE}
ExecStart={APP}/current/venv/bin/python -I -m ai_agent_engine.browser_runtime --config {STATE}/config.json --token-file {STATE}/owner-token
Restart=on-failure
RestartSec=5
TimeoutStopSec=35
KillMode=control-group
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true
ReadWritePaths={STATE}
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX
ProtectKernelTunables=true
ProtectKernelModules=true
ProtectControlGroups=true
LockPersonality=true
LimitNOFILE=2048
MemoryMax=768M
TasksMax=80

[Install]
WantedBy=multi-user.target
"""
    UNIT_PATH.write_text(unit)
    UNIT_PATH.chmod(0o644)
    try:
        run(["systemctl","daemon-reload"])
        run(["systemctl","enable","--now",UNIT])
        healthy=False
        for _ in range(30):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{PORT}/mcp",timeout=1)
            except urllib.error.HTTPError as exc:
                if exc.code==401:
                    healthy=True
                    break
            except OSError:
                pass
            time.sleep(.5)
        if not healthy:
            raise RuntimeError("WEB18_PRIVATE_HTTP_NOT_HEALTHY")
        smoke=run(["runuser","-u","ae-runtime","--",python,"-I","-c",SMOKE],60)
        if not smoke.startswith(b"WEB18_HTTP_SMOKE "):
            raise RuntimeError("WEB18_HTTP_SMOKE_FAILED")
        print(smoke.decode().strip())
        baseline()
        (Path(os.environ["AE_EVIDENCE"])/"rollback.json").write_text(json.dumps({
            "core_release":expected,"browser_service":UNIT,
            "previous_browser_runtime":None,
            "rollback":"systemctl disable --now ae-web18-browser.service",
            "data_restore_required":False}))
        print("WEB18_RUNTIME_DEPLOY "+json.dumps({
            "source":source,"version":"0.3.52a0","service":UNIT,
            "loopback_port":PORT,"bearer_required":True,"enabled":True,
            "core_release_unchanged":expected,"original_tabs_untouched":True,
            "tunnel_connected":False,"chatgpt_tool_call":False}))
    except BaseException:
        run(["systemctl","disable","--now",UNIT])
        # Preserve all newly provisioned state and immutable release for audit.
        # Do not delete/restore task DB or touch the owner's browser profile.
        raise


if __name__=="__main__":
    main()
