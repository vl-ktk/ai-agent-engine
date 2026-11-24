"""Read-only postmortem of the two existing pilot tunnel services.

No restarts, config writes, credential reads, browser calls or raw log export.
Reuse the reviewed fixed-code classifiers from the owner tunnel diagnostics.
"""
import importlib.util
import json
import os
from pathlib import Path
import pwd
import stat

STATE = Path('/var/lib/ai-agent-engine/web18-mcp')
CORE = Path('/opt/ai-agent-engine/current')
ADDON = Path('/opt/ai-agent-engine/web18-mcp/current')
EXPECTED_CORE = '0e04af007375d82daf8f7d3b36c71abb0c784e0b'
EXPECTED_ADDON = '080cb34c58d276efc0bb1d37d941f615a5ec447a'


def helper(name):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(name + '.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def baseline():
    if (os.geteuid() != 0 or os.environ.get('AE_EXPECTED_CURRENT') != EXPECTED_CORE
            or os.readlink(CORE) != 'releases/' + EXPECTED_CORE
            or os.readlink(ADDON) != 'releases/' + EXPECTED_ADDON):
        raise RuntimeError('PILOT_POSTMORTEM_BASELINE_HOLD')


def log_tail(path, uid, classify):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return {'present': False}
    try:
        meta = os.fstat(fd)
        if (not stat.S_ISREG(meta.st_mode) or meta.st_uid != uid
                or meta.st_nlink != 1 or stat.S_IMODE(meta.st_mode) & 0o077):
            return {'present': True, 'private_metadata_ok': False}
        with os.fdopen(fd, 'rb', closefd=False) as stream:
            stream.seek(max(0, meta.st_size - 524288))
            data = stream.read(524288)
        raw = data.decode('utf-8', errors='replace')
        if meta.st_size > 524288:
            raw = raw.split('\n', 1)[-1]
        return {'present': True, 'private_metadata_ok': True,
                'sample': classify(raw.splitlines())}
    finally:
        os.close(fd)


def inspect_role(role, uid, post, logs):
    if role not in ('gpt1', 'gpt2'):
        raise ValueError('UNKNOWN_PILOT_ROLE')
    service = 'ae-web18-tunnel-' + role + '.service'
    props = post._run('/usr/bin/systemctl', 'show', service,
                      *['-p' + key for key in post._KEYS])
    journal = post._run('/usr/bin/journalctl', '--unit', service, '--no-pager',
                        '--output', 'cat', '--lines', '200')
    return {'systemd_readable': props.returncode == 0,
            'systemd': post.safe_properties(props.stdout) if props.returncode == 0 else {},
            'journal_readable': journal.returncode == 0,
            'journal_categories': post.safe_journal_categories(journal.stdout) if journal.returncode == 0 else {},
            'private_log': log_tail(STATE / ('tunnel-' + role) / 'runtime.ndjson',
                                    uid, logs.categorize)}


def main():
    baseline()
    base = helper('web18_authorized_project_bind')
    post = helper('web18_tunnel_postmortem')
    logs = helper('web18_tunnel_private_log')
    uid = pwd.getpwnam('ae-runtime').pw_uid
    report = {role: inspect_role(role, uid, post, logs) for role in ('gpt1', 'gpt2')}
    baseline()
    print('STAGE2_12_PILOT_POSTMORTEM ' + json.dumps({
        'roles': report,
        'owner_service_active': base.system_active('ae-web18-tunnel.service'),
        'mcp_service_active': base.system_active('ae-web18-browser.service'),
        'core_unchanged': True, 'addon_unchanged': True,
        'runtime_changed': False, 'raw_logs_exported': False,
        'credentials_read': False}, sort_keys=True), flush=True)


if __name__ == '__main__':
    try:
        main()
    except Exception:
        print('STAGE2_12_PILOT_POSTMORTEM_HOLD', flush=True)
        raise SystemExit(1)
