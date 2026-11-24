"""Switch only the two stopped pilot profiles to the existing owner's polling mode.

Same authenticated control plane, resource IDs, keys, upstream credentials and
MCP listener. No permission changes, new resources or browser operations.
"""
import importlib.util
import json
import os
from pathlib import Path
import re
import stat
import time
import urllib.request


def helper(name):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(name+'.py'))
    obj = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


def candidate(raw, expected, owner_config):
    old = b'cloudflared:\n  managed: true\n'
    new = b'cloudflared:\n  managed: false\n'
    if raw != expected or raw.count(old) != 1 or owner_config.count(new) != 1:
        raise RuntimeError('PILOT_POLLING_CONFIG_HOLD')
    return raw.replace(old, new, 1)


def inactive_pair(base, pilot):
    for role in pilot.PROFILES:
        work, service, _, _ = pilot.profile(role)
        if base.system_active(service):
            raise RuntimeError('PILOT_POLLING_ACTIVE_HOLD')
        state = base.external(['/usr/bin/systemctl','show',service,'--property=UnitFileState','--value']).strip()
        if state != b'disabled':
            raise RuntimeError('PILOT_POLLING_NOT_DISABLED_HOLD')
        path = Path('/etc/systemd/system')/service
        meta = path.lstat()
        if (not stat.S_ISREG(meta.st_mode) or meta.st_uid != 0 or meta.st_nlink != 1
                or stat.S_IMODE(meta.st_mode) != 0o644 or path.read_bytes() != pilot.unit(role)):
            raise RuntimeError('PILOT_POLLING_UNIT_CHANGED_HOLD')


def poll_observation(raw, project):
    value = project(raw)
    cp = raw.get('components',{}).get('control-plane',{}) if isinstance(raw,dict) else {}
    details = cp.get('details',{}) if isinstance(cp,dict) else {}
    if not isinstance(details,dict):
        details = {}
    status = details.get('http_status')
    category = details.get('failure_category')
    return {
        'ready': value['ready'],
        'successful_poll_observed': value['successful_poll_observed'],
        'consecutive_poll_failures': value.get('consecutive_poll_failures'),
        'control_state': cp.get('state') if isinstance(cp,dict) and cp.get('state') in
                         ('polling','backoff','waiting','stopped','starting','backpressure') else 'unknown',
        'failure_category': category if category in
                            ('http_error','timeout','canceled','network_error','request_error') else None,
        'http_status': status if type(status) is int and 100 <= status <= 599 else None,
    }


def polling_health(port, project, *, observation_seconds=75):
    # v0.0.21 default first empty poll is 30s + 5s client guardrail.
    # Readiness is independent of successful control-plane polling.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    deadline = time.monotonic() + observation_seconds
    last = None
    while time.monotonic() < deadline:
        try:
            with opener.open(f'http://127.0.0.1:{port}/health?details=true',timeout=2) as res:
                data = res.read(65537)
                if res.status != 200 or len(data) > 65536:
                    raise RuntimeError('PILOT_POLLING_HEALTH_HOLD')
            raw = json.loads(data)
            last = poll_observation(raw, project)
            if last['http_status'] in (401,403,404,429):
                print('PILOT_POLL_OBSERVATION '+json.dumps({'port':port,**last},sort_keys=True),flush=True)
                raise RuntimeError('PILOT_POLLING_REMOTE_REJECTED_HOLD')
            with opener.open(f'http://127.0.0.1:{port}/readyz',timeout=2) as res:
                if (res.status == 200 and last['ready']
                        and last['control_state'] == 'polling'
                        and last['successful_poll_observed']
                        and last['consecutive_poll_failures'] == 0):
                    return project(raw)
        except (OSError, ValueError, TimeoutError):
            pass
        time.sleep(1)
    print('PILOT_POLL_OBSERVATION '+json.dumps({'port':port,'last':last},sort_keys=True),flush=True)
    raise RuntimeError('PILOT_POLLING_CONTROL_PLANE_HOLD')


def apply_pair(base, pilot, replace, owner, entries, request, check):
    changed = []
    try:
        for role, path, original, desired in entries:
            if path.read_bytes() != original:
                raise RuntimeError('PILOT_POLLING_CONCURRENT_CONFIG_HOLD')
            replace(path, desired, owner, request+'-'+role)
            changed.append((role,path,original,desired))
            pilot.doctor(role)
        base.compare_main()
        pilot.start_profiles(base, check)
    except BaseException:
        # start_profiles has already stopped newly started services on failure.
        if any(base.system_active(pilot.profile(role)[1]) for role in pilot.PROFILES):
            raise RuntimeError('PILOT_POLLING_ROLLBACK_SERVICE_HOLD') from None
        for role,path,original,desired in reversed(changed):
            if path.read_bytes() != desired:
                raise RuntimeError('PILOT_POLLING_ROLLBACK_CONFIG_HOLD') from None
            replace(path, original, owner, request+'-rollback-'+role)
        raise


def main():
    import pwd
    base = helper('web18_authorized_project_bind')
    pilot = helper('stage2_12_connect_agent_tunnels')
    post = helper('stage2_12_pilot_postmortem')
    oldpatch = helper('web18_activate_unmanaged_tunnel')
    health = helper('web18_tunnel_stability')
    classifier = helper('web18_tunnel_private_log')
    owner = pwd.getpwnam('ae-runtime')
    request = os.environ.get('AE_REQUEST_ID','')
    if not re.fullmatch(r'[0-9a-f]{32}',request):
        raise RuntimeError('PILOT_POLLING_REQUEST_HOLD')
    pilot.baseline(base)
    base.compare_main()
    inactive_pair(base,pilot)
    owner_path = pilot.STATE/'tunnel/config.yaml'
    owner_config = pilot.private_file(owner_path,owner,read=True)
    evidence = post.log_tail(pilot.STATE/'tunnel-gpt1/runtime.ndjson',owner.pw_uid,classifier.categorize)
    if evidence.get('sample',{}).get('precise_supervisor_error_codes',{}).get('MANAGED_RUNTIME_HTTP_404',0) < 1:
        raise RuntimeError('PILOT_POLLING_FAILURE_NOT_CONFIRMED')
    # Previous attempt stopped at our short observation window. Never repeat
    # a known control-plane credential rejection or rate-limit denial.
    for role in pilot.PROFILES:
        previous = post.log_tail(pilot.STATE/('tunnel-'+role)/'runtime.ndjson',
                                 owner.pw_uid,classifier.categorize)
        categories = previous.get('sample',{}).get('category_counts',{})
        if categories.get('KEY_REJECTED',0) or categories.get('RATE_LIMIT',0):
            raise RuntimeError('PILOT_POLLING_PRIOR_REJECTION_HOLD')
    entries = []
    for role in pilot.PROFILES:
        work, _, _, _ = pilot.profile(role)
        path = work/'config.yaml'
        raw = pilot.private_file(path,owner,read=True)
        desired = candidate(raw,pilot.config(role),owner_config)
        entries.append((role,path,raw,desired))
        # Backup exact existing private bytes; never read or rotate keys.
        backup = work/('config.yaml.rollback-'+request)
        base.private_write(backup,raw,owner)
    pilot.baseline(base)
    inactive_pair(base,pilot)
    base.compare_main()
    observed = {}
    def check():
        for role in pilot.PROFILES:
            observed[role] = polling_health(pilot.profile(role)[3], health.project_health)
        pilot.baseline(base)
        if pilot.private_file(owner_path,owner,read=True) != owner_config:
            raise RuntimeError('PILOT_POLLING_OWNER_CHANGED_HOLD')
        for role,path,_,desired in entries:
            if pilot.private_file(path,owner,read=True) != desired:
                raise RuntimeError('PILOT_POLLING_CONFIG_CHANGED_HOLD')
    apply_pair(base,pilot,oldpatch._atomic_replace,owner,entries,request,check)
    print('STAGE2_12_PILOT_POLLING '+json.dumps({
        'both_ready': True,'roles': observed,'owner_connector_preserved': True,
        'core_unchanged': True,'addon_unchanged': True,'keys_rotated': False,
        'raw_logs_exported': False,'ordinary_chat_identity_verified': False,
        'browser_sent': False},sort_keys=True),flush=True)


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        # Only fixed, predefined error categories; no arbitrary exception text.
        code = str(exc)
        if not re.fullmatch(r'(?:PILOT|OWNER|WEB18|NETCUP)_[A-Z0-9_]+_HOLD',code):
            code = 'PILOT_POLLING_UNKNOWN_HOLD'
        print('STAGE2_12_PILOT_POLLING_HOLD '+code,flush=True)
        raise SystemExit(1)
