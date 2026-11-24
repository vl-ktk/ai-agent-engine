"""Connect the two existing owner-created pilot tunnels to the active mailbox runtime.

No new tunnel resources, keys, ACLs, browser operations or model inference.
The old owner connector and the sole MCP/SQLite writer remain untouched.
"""
import importlib.util
import json
import os
from pathlib import Path
import pwd
import re
import socket
import stat
import subprocess
import time
import urllib.request

ROOT = Path('/opt/ai-agent-engine')
APP = ROOT / 'web18-mcp'
STATE = Path('/var/lib/ai-agent-engine/web18-mcp')
TOOLS = APP / 'tools/v0.0.21'
BINARY = TOOLS / 'tunnel-client'
KEY = STATE / 'tunnel/runtime-key'
CORE = '0e04af007375d82daf8f7d3b36c71abb0c784e0b'
ADDON = '080cb34c58d276efc0bb1d37d941f615a5ec447a'
OWNER_TUNNEL = 'ae-web18-tunnel.service'
MCP_UNIT = 'ae-web18-browser.service'
PROFILES = {
    'gpt1': ('tunnel_6b05d4bbbf448191a66048765d18a33c', 9383),
    'gpt2': ('tunnel_6b05d4d5e1dc81919686c4b1cbc6ceb3', 9384),
}


def helper(name):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def profile(role):
    tunnel, port = PROFILES[role]
    return STATE / ('tunnel-' + role), 'ae-web18-tunnel-' + role + '.service', tunnel, port


def config(role):
    work, _, tunnel, port = profile(role)
    return f'''config_version: 1
control_plane:
  tunnel_id: {tunnel}
  api_key: file:{KEY}
  poll_channels: [main]
health:
  listen_addr: 127.0.0.1:{port}
admin_ui:
  open_browser: false
process:
  pid_file: {work}/client.pid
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
    Authorization: file:{work}/upstream-authorization
  oauth_discovery: disabled
  startup_wait_timeout: 30s
  max_concurrent_requests: 1
'''.encode()


def unit(role):
    work, _, _, _ = profile(role)
    return f'''[Unit]
Description=AI Agent Engine private pilot mailbox {role}
After=network-online.target {MCP_UNIT}
Wants=network-online.target
Requires={MCP_UNIT}

[Service]
Type=simple
User=ae-runtime
Group=ae-runtime
WorkingDirectory={work}
Environment=HOME={work}
Environment=PATH={TOOLS}:/usr/sbin:/usr/bin:/sbin:/bin
UMask=0077
ExecStart={BINARY} run --config {work}/config.yaml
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
'''.encode()


def private_file(path, owner, *, read=False, limit=65536):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != owner.pw_uid
                or info.st_gid != owner.pw_gid or info.st_nlink != 1
                or stat.S_IMODE(info.st_mode) != 0o600 or not 0 < info.st_size <= limit):
            raise RuntimeError('PILOT_PRIVATE_FILE_HOLD')
        if read:
            raw = os.read(fd, limit + 1)
            if not 0 < len(raw) <= limit:
                raise RuntimeError('PILOT_PRIVATE_FILE_HOLD')
            return raw
    finally:
        os.close(fd)


def ready(port, attempts=60):
    for _ in range(attempts):
        try:
            with urllib.request.urlopen(f'http://127.0.0.1:{port}/readyz', timeout=2) as response:
                if response.status == 200:
                    return
        except (OSError, TimeoutError):
            pass
        time.sleep(1)
    raise RuntimeError('PILOT_TUNNEL_READINESS_HOLD')


def baseline(base):
    if (os.geteuid() != 0 or os.environ.get('AE_EXPECTED_CURRENT') != CORE
            or not re.fullmatch(r'[0-9a-f]{32}', os.environ.get('AE_REQUEST_ID', ''))
            or os.readlink(ROOT/'current') != 'releases/'+CORE
            or os.readlink(APP/'current') != 'releases/'+ADDON):
        raise RuntimeError('PILOT_TUNNEL_BASELINE_HOLD')
    if not all(base.system_active(s) for s in ('ae-controller.service', 'ae-backup.timer', MCP_UNIT, OWNER_TUNNEL)):
        raise RuntimeError('PILOT_TUNNEL_BASELINE_SERVICE_HOLD')
    base.mcp_idle(APP/'current/venv/bin/python')
    ready(9382, attempts=5)


def preflight_new():
    for role in PROFILES:
        work, service, _, port = profile(role)
        unit_path = Path('/etc/systemd/system') / service
        if work.exists() or work.is_symlink() or unit_path.exists() or unit_path.is_symlink():
            raise RuntimeError('PILOT_TUNNEL_ALREADY_STAGED_HOLD')
        with socket.socket() as listener:
            listener.bind(('127.0.0.1', port))


def doctor(role):
    work, _, _, _ = profile(role)
    env = {'PATH': str(TOOLS)+':/usr/sbin:/usr/bin:/sbin:/bin', 'HOME': str(work), 'LANG': 'C.UTF-8'}
    result = subprocess.run(['/usr/sbin/runuser','-u','ae-runtime','--',str(BINARY),
                             'doctor','--config',str(work/'config.yaml'),'--explain','--json'],
                            env=env, capture_output=True, stdin=subprocess.DEVNULL, timeout=100)
    try:
        report = json.loads(result.stdout)
        checks = {c['id']: c['status'] for c in report['checks']
                  if re.fullmatch(r'[a-z0-9_]{1,80}', c['id']) and c['status'] in ('PASS','FAIL','SKIP')}
    except (ValueError, KeyError, TypeError):
        checks = {}
    print('PILOT_TUNNEL_DOCTOR ' + json.dumps({'agent': role, 'checks': checks, 'exit': result.returncode}), flush=True)
    if result.returncode or not checks or 'FAIL' in checks.values():
        raise RuntimeError('PILOT_TUNNEL_DOCTOR_HOLD')


def start_profiles(base, check):
    """Roll back only the new services on failure; never restart the owner/MCP."""
    touched = []
    ctl = lambda *args: base.external(['/usr/bin/systemctl', *args], timeout=60)
    try:
        ctl('daemon-reload')
        for role in PROFILES:
            _, service, _, port = profile(role)
            touched.append(service)
            ctl('enable','--now',service)
            ready(port)
            if not base.system_active(service):
                raise RuntimeError('PILOT_TUNNEL_SERVICE_HOLD')
        check()
    except BaseException:
        rollback_ok = True
        for service in reversed(touched):
            # Preserve private staged files for diagnosis, but remove active startup.
            try:
                result = subprocess.run(['/usr/bin/systemctl','disable','--now',service],
                                        capture_output=True, timeout=60, check=False)
                if result.returncode or base.system_active(service):
                    rollback_ok = False
            except Exception:
                rollback_ok = False
        if not rollback_ok:
            raise RuntimeError('PILOT_TUNNEL_ROLLBACK_HOLD') from None
        raise


def main():
    base = helper('web18_authorized_project_bind')
    provision = helper('stage2_12_provision_mailbox_credentials')
    owner = pwd.getpwnam('ae-runtime')
    baseline(base)
    base.compare_main()
    preflight_new()
    for name in ('tunnel-client','cloudflared'):
        info = (TOOLS/name).lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022:
            raise RuntimeError('PILOT_TUNNEL_BINARY_HOLD')
    version = base.external([str(BINARY),'--version'],timeout=10)
    if not re.search(rb'(?<![0-9])v?0\.0\.21(?![0-9])', version):
        raise RuntimeError('PILOT_TUNNEL_VERSION_HOLD')
    private_file(KEY, owner, limit=4096)
    tokens = provision.validate(private_file(STATE/'mailbox-credentials.json',owner,read=True,limit=2048))
    old_owner = private_file(STATE/'owner-token',owner,read=True,limit=4096).decode('ascii').strip()
    if old_owner in tokens.values():
        raise RuntimeError('PILOT_TUNNEL_OWNER_COLLISION_HOLD')
    del old_owner
    for role in PROFILES:
        work, service, _, _ = profile(role)
        work.mkdir(mode=0o700)
        os.chown(work, owner.pw_uid, owner.pw_gid)
        base.private_write(work/'upstream-authorization', ('Bearer '+tokens[role]).encode(), owner)
        base.private_write(work/'config.yaml', config(role), owner)
        doctor(role)
    del tokens
    for role in PROFILES:
        _, service, _, _ = profile(role)
        fd = os.open(Path('/etc/systemd/system')/service, os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o644)
        with os.fdopen(fd,'wb') as out:
            os.fchmod(out.fileno(),0o644)
            out.write(unit(role))
            out.flush()
            os.fsync(out.fileno())
    baseline(base)
    base.compare_main()
    start_profiles(base, lambda: baseline(base))
    print('STAGE2_12_PILOT_TUNNELS '+json.dumps(dict(roles=sorted(PROFILES), both_ready=True,
          owner_connector_preserved=True, core_unchanged=True, addon_unchanged=True,
          existing_resources_reused=True, keys_rotated=False, values_exported=False,
          browser_sent=False, ordinary_chat_identity_verified=False),sort_keys=True),flush=True)


if __name__ == '__main__':
    try:
        main()
    except Exception:
        print('STAGE2_12_PILOT_TUNNELS_HOLD',flush=True)
        raise SystemExit(1)
