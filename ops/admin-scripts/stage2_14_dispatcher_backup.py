"""One-shot private SQLite snapshot; no restore to the live database."""
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import os
import re
import stat
from pathlib import Path
import sqlite3
import tempfile
import time

TABLES = ('ae_chatgpt_routes', 'ae_task_assignments', 'ae_task_capabilities',
          'ae_task_chains', 'ae_capability_dispatch', 'ae_chain_offer_receipts')


# Leave operational headroom on the VPS even for a one-shot local snapshot.
FREE_RESERVE_BYTES = 64 * 1024 ** 2


def _require_space(folder, required):
    space = os.statvfs(folder)
    if space.f_bavail * space.f_frsize < required + FREE_RESERVE_BYTES:
        raise RuntimeError('insufficient backup space')


def _page_geometry(db):
    return (db.execute('PRAGMA page_size').fetchone()[0],
            db.execute('PRAGMA page_count').fetchone()[0])


def _copy(source, target):
    deadline = time.monotonic() + 60
    with closing(sqlite3.connect(source.resolve(strict=True).as_uri() + '?mode=ro',
                                 uri=True, timeout=5)) as src:
        src.execute('PRAGMA query_only=ON')
        page_size, page_count = _page_geometry(src)
        _require_space(target.parent, page_size * page_count)

        def progress(status, remaining, total):
            if time.monotonic() >= deadline:
                raise TimeoutError('snapshot deadline exceeded')
            _require_space(target.parent, page_size * remaining)

        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        os.close(fd)
        with closing(sqlite3.connect(target, timeout=5)) as dst:
            src.backup(dst, pages=128, progress=progress, sleep=0.05)
            dst.execute('PRAGMA journal_mode=DELETE')


def _inspect(path):
    with closing(sqlite3.connect(path.resolve(strict=True).as_uri() + '?mode=ro',
                                 uri=True, timeout=5)) as db:
        db.execute('PRAGMA query_only=ON')
        if db.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
            raise RuntimeError('database integrity check failed')
        schema = db.execute('SELECT type,name,tbl_name,sql FROM sqlite_master '
                            'ORDER BY type,name').fetchall()
        names = {row[1] for row in schema if row[0] == 'table'}
        if not set(TABLES).issubset(names):
            raise RuntimeError('required dispatcher schema is missing')
        counts = {table: db.execute(f'SELECT count(*) FROM {table}').fetchone()[0]
                  for table in TABLES}
        return counts, hashlib.sha256(json.dumps(schema).encode()).hexdigest()


def _digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def snapshot(source, destination, *, release_check=None):
    source = Path(source).resolve(strict=True)
    destination = Path(destination)
    if not source.is_file():
        raise FileNotFoundError('source is not a file')
    parent = destination.parent.lstat()
    if (not stat.S_ISDIR(parent.st_mode) or parent.st_uid != os.geteuid()
            or stat.S_IMODE(parent.st_mode) != 0o700):
        raise PermissionError('backup parent is not private')
    release = release_check() if release_check else None
    # Account for the persistent snapshot and the isolated restore copy.
    with closing(sqlite3.connect(source.as_uri() + '?mode=ro', uri=True, timeout=5)) as db:
        db.execute('PRAGMA query_only=ON')
        page_size, page_count = _page_geometry(db)
    _require_space(destination.parent, 2 * page_size * page_count)
    destination.mkdir(mode=0o700, exist_ok=False)
    copy = destination / 'tasks.sqlite'
    _copy(source, copy)
    counts, schema = _inspect(copy)
    with tempfile.TemporaryDirectory(prefix='.restore-', dir=destination) as tmp:
        restored = Path(tmp) / 'restored.sqlite'
        _copy(copy, restored)
        if _inspect(restored) != (counts, schema):
            raise RuntimeError('restored schema or row counts differ')
    receipt = {'created_at': datetime.now(timezone.utc).isoformat(),
               'sha256': _digest(copy), 'bytes': copy.stat().st_size,
               'schema_sha256': schema, 'table_counts': counts,
               'integrity': 'ok', 'restore_integrity': 'ok'}
    if release_check:
        if release_check() != release:
            raise RuntimeError('release changed during backup')
        receipt['release'] = release
    with copy.open('rb') as data:
        os.fsync(data.fileno())
    # Manifest is the completion marker; incomplete copies have no manifest.
    fd = os.open(destination / '.manifest.pending', os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as manifest:
        json.dump(receipt, manifest, sort_keys=True)
        manifest.flush()
        os.fsync(manifest.fileno())
    os.replace(destination / '.manifest.pending', destination / 'manifest.json')
    for folder in (destination, destination.parent):
        fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    return receipt


EXPECTED_RELEASE = {
    'version': '0.3.75a0',
    'addon': '06d3976debc1dbf91cbc9b2391c38036c262e06d',
    'rollback': 'bc10289d0a6207ca45a4178d97798757178ebf7c',
    'core': '0e04af007375d82daf8f7d3b36c71abb0c784e0b',
}


def release_state(root, expected, *, uid=0):
    addon_root = root / 'web18-mcp'
    for base, current, releases in (
        (root, expected['core'], (expected['core'],)),
        (addon_root, expected['addon'], (expected['addon'], expected['rollback'])),
    ):
        if os.readlink(base / 'current') != 'releases/' + current:
            raise RuntimeError('release pointer changed')
        for release in releases:
            info = (base / 'releases' / release).lstat()
            if not stat.S_ISDIR(info.st_mode) or info.st_uid != uid or info.st_mode & 0o022:
                raise RuntimeError('release directory is not protected')
    return dict(expected)


def main():
    import pwd

    request = os.environ.get('AE_REQUEST_ID', '')
    if (not re.fullmatch('[0-9a-f]{32}', request)
            or os.environ.get('AE_EXPECTED_CURRENT') != EXPECTED_RELEASE['core']):
        raise RuntimeError('owner request mismatch')
    owner = pwd.getpwnam('ae-runtime')
    # The existing owner-admin runner starts a separate process as root.
    # Irreversibly drop privilege before reading or writing any SQLite data.
    os.chdir('/')
    os.umask(0o077)
    if os.geteuid() == 0:
        os.setgroups([])
        os.setgid(owner.pw_gid)
        os.setuid(owner.pw_uid)
    if os.getuid() != owner.pw_uid or os.geteuid() != owner.pw_uid:
        raise PermissionError('wrong runtime user')
    source = Path('/var/lib/ai-agent-engine/web18-mcp/tasks.sqlite')
    info = source.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != owner.pw_uid:
        raise PermissionError('unexpected dispatcher database')
    destination = Path('/var/backups/ai-agent-engine') / ('dispatcher-' + request)
    receipt = snapshot(source, destination, release_check=lambda: release_state(
        Path('/opt/ai-agent-engine'), EXPECTED_RELEASE))
    print('DISPATCHER_BACKUP_PASS ' + json.dumps(receipt, sort_keys=True), flush=True)


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        # Never send database contents or exception text to CI logs.
        print('DISPATCHER_BACKUP_HOLD ' + type(exc).__name__, flush=True)
        raise SystemExit(1)
