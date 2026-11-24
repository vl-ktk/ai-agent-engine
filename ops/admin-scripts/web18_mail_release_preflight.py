"""Read-only deployment preflight for the owner mailbox worker rollout.

Only service state, release identities, database integrity and route counts.
No browser attachment, page inspection, configuration change or message send.
"""
from pathlib import Path
import json
import os
import re
import sqlite3
import subprocess
from urllib.parse import quote

CORE = '0e04af007375d82daf8f7d3b36c71abb0c784e0b'
ROOT = Path('/opt/ai-agent-engine')
STATE = Path('/var/lib/ai-agent-engine/web18-mcp')


def main():
    if (os.geteuid() != 0 or os.environ.get('AE_EXPECTED_CURRENT') != CORE
            or not re.fullmatch('[0-9a-f]{32}',os.environ.get('AE_REQUEST_ID',''))):
        raise RuntimeError('OWNER_PREFLIGHT_IDENTITY_HOLD')
    core = os.readlink(ROOT/'current')
    addon = os.readlink(ROOT/'web18-mcp/current')
    if core != 'releases/'+CORE or not re.fullmatch('releases/[0-9a-f]{40}',addon):
        raise RuntimeError('OWNER_RELEASE_PREFLIGHT_HOLD')
    units = ['ae-controller.service','ae-backup.timer','ae-web18-browser.service',
             'ae-web18-tunnel.service','ae-web18-chromium.service']
    active = {unit: subprocess.run(['/usr/bin/systemctl','is-active','--quiet',unit],
        stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
        timeout=10).returncode == 0 for unit in units}
    db = sqlite3.connect('file:'+quote(str(STATE/'tasks.sqlite'),safe='/')+'?mode=ro',uri=True,timeout=5)
    try:
        db.execute('PRAGMA query_only=ON')
        integrity = db.execute('PRAGMA quick_check').fetchone()[0] == 'ok'
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        route_tables = sorted(t for t in tables if 'route' in t)
        # Only public schema identifiers, counts and booleans; no route URLs.
        counts = {t: db.execute('SELECT count(*) FROM "'+t.replace('"','""')+'"').fetchone()[0]
                  for t in route_tables}
    finally:
        db.close()
    result = {'status':'OWNER_MAIL_RELEASE_PREFLIGHT','core_sha':core.split('/')[1],
              'addon_sha':addon.split('/')[1],'services_active':active,
              'task_db_integrity_ok':integrity,'route_row_counts':counts,
              'browser_attached':False,'configuration_changed':False,'messages_sent':0}
    print(json.dumps(result,sort_keys=True),flush=True)
    required = ['ae-controller.service','ae-backup.timer','ae-web18-browser.service','ae-web18-tunnel.service']
    if not integrity or not all(active[u] for u in required):
        raise RuntimeError('OWNER_SERVICE_PREFLIGHT_HOLD')


if __name__ == '__main__':
    main()
