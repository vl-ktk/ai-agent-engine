"""Connect the owner's private WEB-18 tunnel; no inference or browser actions."""
import json
import os
from pathlib import Path
import pwd
import re
import stat
import subprocess
import time
import urllib.request
import urllib.error

ROOT=Path("/opt/ai-agent-engine")
STATE=Path("/var/lib/ai-agent-engine/web18-mcp")
TOOLS=ROOT/"web18-mcp/tools/v0.0.21"
TUNNEL="tunnel_6b040df11c508191936117f9eac0d6d2"
UNIT="ae-web18-tunnel.service"
UNIT_PATH=Path("/etc/systemd/system")/UNIT
RUNTIME_SOURCE="27fade1999fb2fd7591df6e307f40a6aee3f8932"

def private_write(path,data,owner):
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"wb") as out:
        out.write(data)
        out.flush()
        os.fsync(out.fileno())
        os.fchown(out.fileno(),owner.pw_uid,owner.pw_gid)

def main():
    expected=os.environ.get("AE_EXPECTED_CURRENT","")
    if (os.geteuid()!=0 or not re.fullmatch("[0-9a-f]{40}",expected)
            or os.readlink(ROOT/"current")!="releases/"+expected
            or os.readlink(ROOT/"web18-mcp/current")!="releases/"+RUNTIME_SOURCE):
        raise RuntimeError("WEB18_BASELINE_CHANGED")
    if UNIT_PATH.exists() or UNIT_PATH.is_symlink():
        raise RuntimeError("WEB18_TUNNEL_UNIT_ALREADY_EXISTS")
    for name in ("tunnel-client","cloudflared"):
        info=(TOOLS/name).lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_uid!=0 or info.st_mode&0o022:
            raise RuntimeError("WEB18_CLIENT_BINARY_UNTRUSTED")
    owner=pwd.getpwnam("ae-runtime")
    for name in ("ae-controller.service","ae-backup.timer","ae-web18-browser.service"):
        subprocess.run(["systemctl","is-active","--quiet",name],check=True)
    source=Path(".web18-runtime-key")
    info=source.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid!=0 or info.st_nlink!=1 or info.st_mode&0o077:
        raise RuntimeError("WEB18_KEY_STAGING_UNTRUSTED")
    key=source.read_bytes().strip()
    if not re.fullmatch(rb"sk-[A-Za-z0-9_-]{29,4093}",key):
        raise RuntimeError("WEB18_KEY_FORMAT_INVALID")
    work=STATE/"tunnel"
    work.mkdir(mode=0o700)
    os.chown(work,owner.pw_uid,owner.pw_gid)
    try:
        private_write(work/"runtime-key",key,owner)
    finally:
        del key
        # Delete only this request's private transport payload, never repository data.
        source.unlink()
        request=os.environ["AE_REQUEST_ID"]
        for staged in (Path(os.environ["AE_EVIDENCE"]).parent/"payload.tar",
                Path("/home/ae-deploy/ae-admin-incoming")/(request+".tar")):
            staged.unlink()
    config=f"""config_version: 1
control_plane:
  tunnel_id: {TUNNEL}
  api_key: file:{work}/runtime-key
  poll_channels: [main]
health:
  listen_addr: 127.0.0.1:9382
admin_ui:
  open_browser: false
log:
  level: warn
  format: json
  file: {work}/runtime.ndjson
cloudflared:
  managed: true
  path: {TOOLS}/cloudflared
mcp:
  server_urls:
    - channel: main
      url: http://127.0.0.1:9381/mcp
  extra_headers:
    Authorization: file:{STATE}/upstream-authorization
  oauth_discovery: disabled
  startup_wait_timeout: 30s
  max_concurrent_requests: 1
"""
    private_write(work/"config.yaml",config.encode(),owner)
    env={"PATH":str(TOOLS)+":/usr/sbin:/usr/bin:/sbin:/bin","HOME":str(work),"LANG":"C.UTF-8"}
    binary=str(TOOLS/"tunnel-client")
    doctor=subprocess.run(["/usr/sbin/runuser","-u","ae-runtime","--",binary,
        "doctor","--config",str(work/"config.yaml"),"--explain","--json"],
        env=env,capture_output=True,timeout=100)
    evidence=Path(os.environ["AE_EVIDENCE"])
    (evidence/"tunnel-doctor-private.txt").write_bytes(doctor.stdout+doctor.stderr)
    try:
        report=json.loads(doctor.stdout)
        checks={c["id"]:c["status"] for c in report["checks"]
                if re.fullmatch("[a-z0-9_]{1,80}",c["id"]) and c["status"] in ("PASS","FAIL","SKIP")}
    except (ValueError,KeyError,TypeError):
        checks={}
    print("WEB18_TUNNEL_DOCTOR_CHECKS "+json.dumps(checks,sort_keys=True))
    if doctor.returncode:
        print("WEB18_TUNNEL_DOCTOR_HOLD "+json.dumps({"exit_code":doctor.returncode,
            "credential_saved":True,"daemon_started":False}))
        raise RuntimeError("WEB18_TUNNEL_DOCTOR_FAILED")
    unit=f"""[Unit]
Description=AI Agent Engine WEB-18 private MCP tunnel
After=network-online.target ae-web18-browser.service
Wants=network-online.target
Requires=ae-web18-browser.service

[Service]
Type=simple
User=ae-runtime
Group=ae-runtime
WorkingDirectory={work}
Environment=HOME={work}
Environment=PATH={TOOLS}:/usr/sbin:/usr/bin:/sbin:/bin
UMask=0077
ExecStart={binary} run --config {work}/config.yaml
Restart=on-failure
RestartSec=5
KillMode=control-group
TimeoutStopSec=30
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
ReadWritePaths={work}
MemoryMax=512M
TasksMax=100
StandardOutput=null
StandardError=null

[Install]
WantedBy=multi-user.target
"""
    UNIT_PATH.write_text(unit)
    UNIT_PATH.chmod(0o644)
    subprocess.run(["systemctl","daemon-reload"],check=True)
    subprocess.run(["systemctl","enable","--now",UNIT],check=True,capture_output=True)
    ready=False
    try:
        for _ in range(60):
            try:
                with urllib.request.urlopen("http://127.0.0.1:9382/readyz",timeout=2) as response:
                    ready=response.status==200
            except (urllib.error.URLError,TimeoutError):
                pass
            if ready:
                break
            time.sleep(1)
        if not ready:
            raise RuntimeError("WEB18_TUNNEL_READINESS_HOLD")
        with urllib.request.urlopen("http://127.0.0.1:9382/health?details=true",timeout=5) as response:
            health=json.load(response)
        (evidence/"tunnel-health-private.json").write_text(json.dumps(health))
        receipt={"tunnel_id":TUNNEL,"ready":ready,"service":UNIT,
            "runtime_source":RUNTIME_SOURCE,"client_version":"v0.0.21",
            "upstream_bearer":True,"key_permissions":"Tunnels Read+Use",
            "inference_api_used":False,"chatgpt_tool_call":False,
            "rollback":"systemctl disable --now "+UNIT}
        (work/"connection-receipt.json").write_text(json.dumps(receipt,sort_keys=True))
        print("WEB18_TUNNEL_CONNECTED "+json.dumps(receipt,sort_keys=True))
    except BaseException:
        subprocess.run(["systemctl","disable","--now",UNIT],capture_output=True)
        raise

if __name__=="__main__":
    main()
