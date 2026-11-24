"""Reuse the installed, owner-approved HTTPS edge after TCP443 marker PASS.

No reinstall, issuer/account/config/firewall changes, or Keycloak proxy routes.
Respect a recorded CA Retry-After; internal Caddy throttling is not a CA 429.
On failed TLS acceptance stop only this dedicated edge and preserve its state.
"""
import datetime
import importlib.util
import json
import os
from pathlib import Path
import re
import stat
import time

SCRIPT = Path(__file__).resolve().with_name('stage2_12_keycloak_https_edge.py')
UNIT = 'ae-oauth-edge.service'
UTC = datetime.timezone.utc


def report(code):
    print('KEYCLOAK_HTTPS_RESUME '+code, flush=True)


def retry_gate(log, now):
    """Fixed denial code; never expose the raw private journal or CA error."""
    limited = []
    for line in log.splitlines():
        low = line.lower()
        if ('urn:ietf:params:acme:error:ratelimited' in low
                or re.search(r'\bhttp(?:/\S+)?\s+429\b', low)):
            limited.append(line)
    if not limited:
        return 'NO_CA_RATE_LIMIT_RECORDED'
    # A plain 'waiting on internal rate limiter' does not enter this branch.
    # LE errors carry 'retry after YYYY-MM-DD HH:MM:SS UTC'; accept RFC3339 too.
    deadlines = []
    for line in limited:
        matches = re.findall(r'(?i)retry[- ]after[\s:=\"]+(\d{4}-\d\d-\d\d[ T]\d\d:\d\d:\d\d(?:Z| UTC|\+00:00)?)', line)
        if not matches:
            return 'CA_RETRY_AFTER_UNKNOWN_HOLD'
        for value in matches:
            try:
                parsed = datetime.datetime.fromisoformat(value.replace(' UTC','+00:00').replace('Z','+00:00'))
                if parsed.tzinfo is None:
                    return 'CA_RETRY_AFTER_UNKNOWN_HOLD'
                deadlines.append(parsed.timestamp())
            except ValueError:
                return 'CA_RETRY_AFTER_UNKNOWN_HOLD'
    return 'CA_RETRY_AFTER_PENDING_HOLD' if max(deadlines)>now else 'CA_RETRY_AFTER_ELAPSED'


def load(name, path):
    spec = importlib.util.spec_from_file_location(name,path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def root_file(path):
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_uid!=0 or info.st_gid!=0
            or info.st_nlink!=1 or info.st_mode&0o022):
        raise RuntimeError('INSTALLED_FILE_TRUST_HOLD')


def accept(edge, ip, verify):
    """One service start, bounded observation; no restart loop or issuer fallback."""
    started = False
    try:
        started = True
        edge.run('EDGE_START',['systemctl','start',UNIT],30)
        report('EXISTING_SERVICE_STARTED')
        deadline = time.monotonic()+180
        while time.monotonic()<deadline:
            edge.need(not edge.listeners(80) and not edge.listeners(443,'-lun'),'UNAPPROVED_LISTENER')
            rows = edge.listeners(443)
            if rows:
                edge.need(edge.verify_binding(rows,ip),'EXACT_IPV4_BINDING_HOLD')
                if edge.https_status(ip,'/')==404:
                    break
            time.sleep(3)
        else:
            raise RuntimeError('PUBLIC_TRUSTED_TLS_NOT_READY')
        for path in ('/admin/','/realms/master/.well-known/openid-configuration',
                     '/realms/aie-agents/.well-known/openid-configuration'):
            edge.need(edge.https_status(ip,path)==404,'KEYCLOAK_ROUTE_EXPOSED_HOLD')
        edge.baseline()
        verify()
        report('PUBLIC_TRUSTED_IP_TLS_404_PASS')
        edge.run('EDGE_ENABLE',['systemctl','enable',UNIT])
        report('EXISTING_SERVICE_RENEWAL_ENABLED')
    except BaseException:
        if started:
            edge.run('EDGE_ROLLBACK_STOP',['systemctl','stop',UNIT])
            edge.run('EDGE_ROLLBACK_DISABLE',['systemctl','disable',UNIT])
            report('ROLLBACK_EDGE_STOPPED_STATE_PRESERVED')
        raise


def main():
    edge = load('https_edge_base',SCRIPT)
    base = load('owner_main_gate',SCRIPT.with_name('web18_authorized_project_bind.py'))
    edge.baseline()
    base.compare_main()
    approved = json.loads((edge.SOURCE/'ops/requests/20261124213000000000000000000001.json').read_text())
    ip = edge.public_ipv4(approved['server_ipv4'])
    # A separately completed source-pinned marker run is mandatory, not a self-probe.
    receipt = json.loads((edge.SOURCE/'ops/evidence/stage2_12_tcp443.json').read_text())
    edge.need(receipt==dict(schema=1,request_sha='6a4df89b5714633d6c0ca86618b547d1d5834467',
        admin_run=45513516508,external_marker_pass=True,server_marker_pass=True),
        'EXTERNAL_INGRESS_RECEIPT_HOLD')
    for path in (edge.BIN,edge.CONF/'Caddyfile',edge.UNIT):
        root_file(path)
    edge.need(edge.run('BINARY_VERSION',[str(edge.BIN),'version']).split()[0]=='v'+edge.VERSION,'EXISTING_VERSION_HOLD')
    config = (edge.CONF/'Caddyfile').read_bytes()
    unit = edge.UNIT.read_bytes()
    edge.need(config==edge.render_config(ip).encode() and unit==edge.render_unit().encode(),'EXISTING_CONFIGURATION_HOLD')
    edge.need(edge.run('EDGE_STATE',['systemctl','show','-p','ActiveState','--value',UNIT])=='inactive','EDGE_NOT_INACTIVE_HOLD')
    edge.need(edge.run('EDGE_ENABLED',['systemctl','show','-p','UnitFileState','--value',UNIT])=='disabled','EDGE_NOT_DISABLED_HOLD')
    edge.need(not edge.listeners(443) and not edge.listeners(80) and not edge.listeners(443,'-lun'),'EXISTING_LISTENER_HOLD')
    journal = edge.run('READ_JOURNAL',['journalctl','-u',UNIT,'-n','500','--no-pager','-o','cat'])
    gate = retry_gate(journal,time.time())
    report(gate)
    edge.need(not gate.endswith('_HOLD'),gate)
    base.compare_main()
    edge.baseline()
    def verify():
        edge.need((edge.CONF/'Caddyfile').read_bytes()==config and edge.UNIT.read_bytes()==unit,'CONFIG_CHANGED_HOLD')
    accept(edge,ip,verify)
    report('PASS_REUSED_BINARY_CONFIG_ACCOUNT_AND_STATE')


if __name__=='__main__':
    try:
        main()
    except RuntimeError as exc:
        code = str(exc)
        report('HOLD_'+code if re.fullmatch('[A-Z0-9_]{1,80}',code) else 'HOLD_OTHER')
        raise SystemExit(1) from None
    except Exception:
        report('HOLD_OTHER')
        raise SystemExit(1) from None
