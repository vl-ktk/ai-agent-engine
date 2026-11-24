"""Activate only the reviewed mailbox authentication addon, preserving owner access.

Use the existing source-pinned owner admin runner. No browser interaction,
message sends, key creation/rotation, new tunnels or controller deployment.
"""
from contextlib import closing
import importlib.util
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import tempfile
import time
import urllib.request

ROOT = Path('/opt/ai-agent-engine')
APP = ROOT / 'web18-mcp'
STATE = Path('/var/lib/ai-agent-engine/web18-mcp')
CORE = '0e04af007375d82daf8f7d3b36c71abb0c784e0b'
OLD = '582532f588e6d29dc087bbc30182fe59de70aa66'
UNIT = 'ae-web18-browser.service'
TUNNEL = 'ae-web18-tunnel.service'
UNIT_PATH = Path('/etc/systemd/system') / UNIT
BASE_EXEC = (f'ExecStart={APP}/current/venv/bin/python -I -m '
             f'ai_agent_engine.browser_runtime --config {STATE}/config.json '
             f'--token-file {STATE}/owner-token')
AUTH_EXEC = (BASE_EXEC + f' --mailbox-credentials-file {STATE}/mailbox-credentials.json'
             ' --preserve-owner-connector')

PROBE = r'''
import asyncio,json
from pathlib import Path
import httpx2 as httpx
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from ai_agent_engine.browser_runtime import private_file
from ai_agent_engine.mailbox_http_binding import _validated_tokens
state=Path('/var/lib/ai-agent-engine/web18-mcp')
owner=private_file(state/'owner-token').decode('ascii').strip()
tokens=_validated_tokens(json.loads(private_file(state/'mailbox-credentials.json')))
assert set(tokens)=={'gpt1','gpt2'} and owner not in tokens.values()
url='http://127.0.0.1:9381/mcp'
async def main():
 async with httpx.AsyncClient(timeout=20) as http:
  assert (await http.get(url)).status_code==401
  assert (await http.get(url,headers={'Authorization':'Bearer invalid'})).status_code==401
 for role,key in [('owner',owner),*tokens.items()]:
  async with httpx.AsyncClient(headers={'Authorization':'Bearer '+key},timeout=25) as http:
   async with Client(streamable_http_client(url,http_client=http)) as client:
    status=await client.call_tool('browser_task_status',{})
    assert not status.is_error
    value=json.loads(next(x.text for x in status.content if x.type=='text'))
    assert value['status']=='IDLE' and value['task_id'] is None
    assert value['mailbox_binding']==dict(mode='SHARED_OWNER' if role=='owner' else 'HOST_BOUND',agent_id=None if role=='owner' else role,conversation_attested=False)
    if role!='owner':
     tools={t.name:t.input_schema.get('properties',{}) for t in (await client.list_tools()).tools}
     assert 'correlation_id' in tools['message_ack'] and 'message_id' in tools['message_receive']
     # Wrong-role rejection precedes any inbox read; no message body is fetched.
     wrong=await client.call_tool('message_receive',{'agent_id':'gpt2' if role=='gpt1' else 'gpt1'})
     assert wrong.is_error and 'MESSAGE_ROLE_DENIED' in str(wrong)
 print('MAILBOX_AUTH_LOCAL_3_PASS')
asyncio.run(main())
'''


def helper(name):
    path = Path(__file__).with_name(name + '.py')
    spec = importlib.util.spec_from_file_location(name, path)
    obj = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


def enabled_unit(raw):
    text = raw.decode('utf-8')
    lines = text.splitlines()
    if ([line for line in lines if line.startswith('ExecStart=')] != [BASE_EXEC]
            or '--mailbox-credentials-file' in text or '--preserve-owner-connector' in text
            or 'User=ae-runtime' not in lines or 'Group=ae-runtime' not in lines):
        raise RuntimeError('MAILBOX_AUTH_UNIT_SHAPE_HOLD')
    return text.replace(BASE_EXEC + '\n', AUTH_EXEC + '\n', 1).encode('utf-8')


def unit_bytes(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        s = os.fstat(fd)
        if (not stat.S_ISREG(s.st_mode) or s.st_uid != 0 or s.st_gid != 0
                or stat.S_IMODE(s.st_mode) != 0o644 or s.st_nlink != 1
                or not 1 <= s.st_size <= 65536):
            raise RuntimeError('MAILBOX_AUTH_UNIT_METADATA_HOLD')
        return os.read(fd, 65537)
    finally:
        os.close(fd)


def replace_unit(path, expected, desired):
    if unit_bytes(path) != expected:
        raise RuntimeError('MAILBOX_AUTH_UNIT_CHANGED_HOLD')
    fd, temp = tempfile.mkstemp(prefix='.mailbox-auth-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as out:
            os.fchmod(out.fileno(), 0o644)
            os.fchown(out.fileno(), 0, 0)
            out.write(desired)
            out.flush()
            os.fsync(out.fileno())
        if unit_bytes(path) != expected:
            raise RuntimeError('MAILBOX_AUTH_UNIT_CHANGED_HOLD')
        os.replace(temp, path)
    finally:
        Path(temp).unlink(missing_ok=True)


def baseline(base):
    if (os.geteuid() != 0 or os.environ.get('AE_EXPECTED_CURRENT') != CORE
            or not re.fullmatch(r'[0-9a-f]{40}', os.environ.get('AE_SOURCE_SHA', ''))
            or not re.fullmatch(r'[0-9a-f]{32}', os.environ.get('AE_REQUEST_ID', ''))
            or os.readlink(ROOT/'current') != 'releases/'+CORE
            or os.readlink(APP/'current') != 'releases/'+OLD):
        raise RuntimeError('MAILBOX_AUTH_BASELINE_HOLD')
    if not all(base.system_active(u) for u in ('ae-controller.service', 'ae-backup.timer', UNIT, TUNNEL)):
        raise RuntimeError('MAILBOX_AUTH_SERVICE_HOLD')
    fields = base.external(['/usr/bin/systemctl','show',UNIT,'--no-pager',
                            '--property=FragmentPath','--property=DropInPaths']).decode().splitlines()
    if set(fields) != {'FragmentPath='+str(UNIT_PATH), 'DropInPaths='}:
        raise RuntimeError('MAILBOX_AUTH_EFFECTIVE_UNIT_HOLD')


def activate(base, rollout, source, raw, desired, verify, probe):
    """Stop sole writer, backup, switch unit/release, verify, rollback on failure."""
    ctl = lambda *args: base.external(['/usr/bin/systemctl', *args], timeout=60)
    stopped = unit_changed = switched = False
    try:
        stopped = True
        ctl('stop', UNIT)
        if base.system_active(UNIT):
            raise RuntimeError('MAILBOX_AUTH_WRITER_STILL_ACTIVE')
        verify(backup=True)
        replace_unit(UNIT_PATH, raw, desired)
        unit_changed = True
        ctl('daemon-reload')
        rollout.swap(source)
        switched = True
        ctl('start', UNIT)
        base.http_health()
        probe()
        verify(backup=False)
        ctl('start', TUNNEL)
        if not base.system_active(TUNNEL):
            raise RuntimeError('MAILBOX_AUTH_OLD_TUNNEL_HOLD')
    except BaseException:
        if stopped:
            ctl('stop', UNIT)
            if switched:
                rollout.swap(OLD)
            if unit_changed:
                replace_unit(UNIT_PATH, desired, raw)
                ctl('daemon-reload')
            ctl('start', UNIT)
            base.http_health()
            base.mcp_idle(APP/'current/venv/bin/python')
            ctl('start', TUNNEL)
        raise


def main():
    base = helper('web18_authorized_project_bind')
    rollout = helper('web18_mail_runtime_rollout')
    provision = helper('stage2_12_provision_mailbox_credentials')
    import pwd
    baseline(base)
    provision.existing(STATE/'mailbox-credentials.json', pwd.getpwnam('ae-runtime'))
    raw = unit_bytes(UNIT_PATH)
    desired = enabled_unit(raw)
    if desired == raw:
        raise RuntimeError('MAILBOX_AUTH_NO_DELTA_HOLD')
    source = os.environ['AE_SOURCE_SHA']
    old = APP/'releases'/OLD/'venv/bin/python'
    routes_before = rollout.fingerprint()
    config = (STATE/'config.json').read_bytes()
    base.compare_main()
    base.mcp_idle(old)
    interpreter = base.stage_new_release(source)
    evidence = Path(os.environ['AE_EVIDENCE'])
    with (evidence/'original-browser-unit').open('xb') as out:
        os.fchmod(out.fileno(), 0o600)
        out.write(raw)
    def verify(*, backup):
        expected = OLD if backup else source
        if (os.readlink(ROOT/'current') != 'releases/'+CORE
                or os.readlink(APP/'current') != 'releases/'+expected
                or unit_bytes(UNIT_PATH) != (raw if backup else desired)
                or (STATE/'config.json').read_bytes() != config
                or rollout.fingerprint() != routes_before):
            raise RuntimeError('MAILBOX_AUTH_STATE_CHANGED_HOLD')
        if backup:
            target = evidence/'tasks-before.sqlite'
            with target.open('xb') as out:
                os.fchmod(out.fileno(), 0o600)
            with closing(sqlite3.connect('file:'+str(STATE/'tasks.sqlite')+'?mode=ro', uri=True)) as db:
                with closing(sqlite3.connect(target)) as saved:
                    db.backup(saved)
    def probe():
        env = {'PATH':'/usr/sbin:/usr/bin:/sbin:/bin','LANG':'C.UTF-8','HOME':str(STATE)}
        output = base.external(['/usr/sbin/runuser','-u','ae-runtime','--',str(interpreter),'-I','-c',PROBE],
                               timeout=100, env=env)
        if output.strip() != b'MAILBOX_AUTH_LOCAL_3_PASS':
            raise RuntimeError('MAILBOX_AUTH_LOCAL_PROBE_HOLD')
    baseline(base)
    base.compare_main()
    base.mcp_idle(old)
    if unit_bytes(UNIT_PATH) != raw:
        raise RuntimeError('MAILBOX_AUTH_UNIT_CHANGED_HOLD')
    activate(base, rollout, source, raw, desired, verify, probe)
    print('STAGE2_12_AUTH_ACTIVATED '+json.dumps(dict(addon_release=source, addon_rollback=OLD,
          core_unchanged=True, routes_preserved=True, owner_connector_preserved=True,
          local_agent_credentials_verified=True, browser_sent=False, messages_written=False,
          new_tunnels_configured=False, ordinary_chat_identity_verified=False),sort_keys=True),flush=True)


if __name__ == '__main__':
    try:
        main()
    except Exception:
        print('STAGE2_12_AUTH_ACTIVATION_HOLD', flush=True)
        raise SystemExit(1)
