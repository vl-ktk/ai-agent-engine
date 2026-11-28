"""One-shot read-only count of GPT1 checkpoint obligations; no bodies or tokens."""
import json
import os
from pathlib import Path
import pwd
import re
import sqlite3
import time
from contextlib import closing

CORE = '0e04af007375d82daf8f7d3b36c71abb0c784e0b'
ADDON = '8ea0c666fc40115834307874a660b8d1a93cb82a'
SCOPE = ('vl-ktk', 'ai-agent-engine', 'gpt1', 'gpt1')


def inspect(db, now):
    rows = db.execute('''SELECT CASE WHEN a.expires_at<=? THEN 'expired' ELSE 'live' END,
        CASE WHEN c.generation IS NULL THEN 'unissued' WHEN c.revoked=1 THEN 'revoked'
             ELSE 'issued' END, count(*)
        FROM ae_task_assignments a LEFT JOIN ae_task_capabilities c
          ON a.owner_id=c.owner_id AND a.project_id=c.project_id AND a.task_id=c.task_id
        WHERE a.owner_id=? AND a.project_id=? AND (a.sender_id=? OR a.recipient_id=?)
          AND c.completed_at IS NULL GROUP BY 1,2 ORDER BY 1,2''', (now, *SCOPE)).fetchall()
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    legacy = None
    if {'ae_send_only_recovery','ae_agent_messages'} <= tables:
        legacy = db.execute('''SELECT count(*) FROM ae_send_only_recovery q
            JOIN ae_agent_messages m ON m.owner_id=q.owner_id AND m.project_id=q.project_id
            AND m.message_id=q.task_id WHERE q.owner_id=? AND q.project_id=?
            AND (m.sender_id=? OR m.recipient_id=?)''', SCOPE).fetchone()[0]
    return {'unfinished_assignments': rows, 'legacy_enrolled_count': legacy}


def main():
    if (os.geteuid()!=0 or os.environ.get('AE_EXPECTED_CURRENT')!=CORE
            or not re.fullmatch('[0-9a-f]{32}',os.environ.get('AE_REQUEST_ID',''))):
        raise RuntimeError('REQUEST_HOLD')
    root = Path('/opt/ai-agent-engine')
    if (os.readlink(root/'current')!='releases/'+CORE
            or os.readlink(root/'web18-mcp/current')!='releases/'+ADDON):
        raise RuntimeError('RELEASE_HOLD')
    user = pwd.getpwnam('ae-runtime')
    os.chdir('/')
    os.setgroups([])
    os.setgid(user.pw_gid)
    os.setuid(user.pw_uid)
    if os.geteuid()!=user.pw_uid:
        raise RuntimeError('USER_HOLD')
    dbpath = Path('/var/lib/ai-agent-engine/web18-mcp/tasks.sqlite')
    with closing(sqlite3.connect(dbpath.resolve(strict=True).as_uri()+'?mode=ro',uri=True,timeout=5)) as db:
        db.execute('PRAGMA query_only=ON')
        db.execute('BEGIN')
        if db.execute('PRAGMA quick_check').fetchone()!=('ok',):
            raise RuntimeError('INTEGRITY_HOLD')
        print('CHECKPOINT_DIAG '+json.dumps(inspect(db,time.time()),sort_keys=True),flush=True)


if __name__=='__main__':
    main()
