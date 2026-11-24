"""Owner-approved inactive mailbox credentials; no auth activation or export.

Create at most one private file. Preserve an existing valid pair, never rotate
on retry, never change a service/config/SQLite or expose credential values.
"""
import json
import os
from pathlib import Path
import re
import secrets
import stat

ROOT = Path('/opt/ai-agent-engine')
STATE = Path('/var/lib/ai-agent-engine/web18-mcp')
CORE = '0e04af007375d82daf8f7d3b36c71abb0c784e0b'
ADDON = '582532f588e6d29dc087bbc30182fe59de70aa66'


def validate(raw):
    value = json.loads(raw)
    if (type(value) is not dict or set(value) != {'gpt1', 'gpt2'}
            or any(type(v) is not str or not re.fullmatch(r'[A-Za-z0-9_-]{43,256}', v)
                   for v in value.values()) or value['gpt1'] == value['gpt2']):
        raise ValueError('INVALID_EXISTING_MAILBOX_CREDENTIALS')
    return value


def existing(path, owner):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                or stat.S_IMODE(info.st_mode) != 0o600
                or info.st_uid != owner.pw_uid or info.st_gid != owner.pw_gid
                or not 1 <= info.st_size <= 2048):
            raise ValueError('PRIVATE_MAILBOX_CREDENTIALS_REQUIRED')
        validate(os.read(fd, 2049))
    finally:
        os.close(fd)


def provision(path, owner, request_id):
    if not re.fullmatch(r'[0-9a-f]{32}', request_id):
        raise ValueError('OWNER_REQUEST_REQUIRED')
    if path.exists() or path.is_symlink():
        existing(path, owner)
        return False
    payload = json.dumps({'gpt1': secrets.token_urlsafe(32),
                          'gpt2': secrets.token_urlsafe(32)}, sort_keys=True).encode()
    validate(payload)
    temporary = path.with_name('.mailbox-credentials-' + request_id)
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        with os.fdopen(fd, 'wb') as file:
            os.fchown(file.fileno(), owner.pw_uid, owner.pw_gid)
            file.write(payload)
            file.flush()
            os.fsync(file.fileno())
        # Atomic create without replacing any existing credential file.
        os.link(temporary, path, follow_symlinks=False)
    finally:
        # Only this request's newly allocated staging file; never delete target.
        temporary.unlink()
    directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)
    existing(path, owner)
    return True


def baseline():
    if (os.geteuid() != 0 or os.environ.get('AE_EXPECTED_CURRENT') != CORE
            or not re.fullmatch(r'[0-9a-f]{32}', os.environ.get('AE_REQUEST_ID', ''))
            or os.readlink(ROOT/'current') != 'releases/'+CORE
            or os.readlink(ROOT/'web18-mcp/current') != 'releases/'+ADDON):
        raise RuntimeError('MAILBOX_PROVISION_BASELINE_HOLD')


def main():
    import importlib.util
    import pwd
    baseline()
    owner = pwd.getpwnam('ae-runtime')
    info = STATE.lstat()
    if (not stat.S_ISDIR(info.st_mode) or stat.S_IMODE(info.st_mode) != 0o700
            or info.st_uid != owner.pw_uid or info.st_gid != owner.pw_gid):
        raise RuntimeError('PRIVATE_OWNER_STATE_REQUIRED')
    spec = importlib.util.spec_from_file_location('owner_admin',
        Path(__file__).with_name('web18_authorized_project_bind.py'))
    helper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helper)
    helper.compare_main()
    created = provision(STATE/'mailbox-credentials.json', owner, os.environ['AE_REQUEST_ID'])
    baseline()
    print('STAGE2_12_CREDENTIALS ' + json.dumps(dict(
        private_pair_created=created, private_pair_valid=True,
        credential_values_exported=False, runtime_auth_activated=False,
        service_changed=False, sqlite_changed=False, core_unchanged=True,
        addon_unchanged=True), sort_keys=True), flush=True)


if __name__ == '__main__':
    try:
        main()
    except Exception:
        print('STAGE2_12_CREDENTIAL_PROVISION_HOLD', flush=True)
        raise SystemExit(1)
