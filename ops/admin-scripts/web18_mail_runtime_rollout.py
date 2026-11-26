"""Owner-approved mailbox runtime rollout, with idle gate and source rollback.

Only the isolated MCP addon changes. Core, config, credentials and Chromium
remain untouched. This script never attaches a browser or sends a model turn.
Registered route metadata is delivered privately to the owner's kernel inbox.
"""
from contextlib import closing
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import re
import sqlite3
from uuid import uuid4

ROOT = Path('/opt/ai-agent-engine')
APP = ROOT/'web18-mcp'
STATE = Path('/var/lib/ai-agent-engine/web18-mcp')
CORE = '0e04af007375d82daf8f7d3b36c71abb0c784e0b'
OLD = 'd083a0c5d20c6425754326bdd16a8debd7c9af34'
UNIT = 'ae-web18-browser.service'
TUNNEL = 'ae-web18-tunnel.service'

# Sole TaskInbox writer while its normal service is stopped. Route URLs remain
# inside the existing owner's private database and authenticated mailbox.
ROUTE_NOTICE = r'''
import json,os
from pathlib import Path
from ai_agent_engine.browser_runtime import private_file
from ai_agent_engine.agent_message_bus import AgentMessageBus,MessagePrincipal
from ai_agent_engine.task_api import TaskInbox
from ai_agent_engine.task_storage import SQLiteTaskStore
from ai_agent_engine.task_assignment import WorkspaceRoot
state=Path('/var/lib/ai-agent-engine/web18-mcp')
cfg=json.loads(private_file(state/'config.json'))
inbox=TaskInbox(store=SQLiteTaskStore(cfg['database']),workspace_root=WorkspaceRoot(Path(cfg['workspaces'])))
try:
 db,lock=inbox._store._db(),inbox._lock
 rows=db.execute("SELECT agent_id,direct_url,revision FROM ae_chatgpt_routes WHERE owner_id=? AND project_id=? ORDER BY agent_id",(cfg['owner_id'],cfg['project_id'])).fetchall()
 assert [r[0] for r in rows]==['gpt1','gpt2']
 bus=AgentMessageBus(db,lock,owner_id=cfg['owner_id'],project_id=cfg['project_id'])
 owner=MessagePrincipal(cfg['owner_id'],cfg['project_id'],'kernel',frozenset({'gpt1'}))
 receipt=bus.post(owner,recipient_id='gpt1',kind='notice',request_id='route_notice_'+os.environ['AE_PRIVATE_ROUTE_REQ'],ttl_seconds=86400,
   body=json.dumps({'type':'registered_owner_chat_routes','routes':[{'agent_id':r[0],'direct_url':r[1],'revision':r[2]} for r in rows]},separators=(',',':')))
 print('OWNER_ROUTE_NOTICE '+receipt['message_id'])
finally:
 inbox.close()
'''


def helper():
    path = Path(__file__).with_name('web18_authorized_project_bind.py')
    spec=importlib.util.spec_from_file_location('mail_rollout_base',path)
    obj=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


def fingerprint():
    """Fingerprint all registered agents and their complete route histories.

    A rotation retains the preceding row. The number of rows is therefore
    neither the number of agents nor a valid deployment prerequisite.
    Read a consistent snapshot; never change routes, credentials or data.
    """
    with closing(sqlite3.connect((STATE/'tasks.sqlite').resolve().as_uri()+'?mode=ro',
                                 uri=True,timeout=5)) as db:
        db.execute('PRAGMA query_only=ON')
        db.execute('BEGIN')
        if db.execute('PRAGMA quick_check').fetchone()!=('ok',):
            raise RuntimeError('OWNER_DB_INTEGRITY_HOLD')
        rows=db.execute('''SELECT owner_id,project_id,agent_id,chatgpt_project_id,
            conversation_id,direct_url,revision,predecessor_id,rotation_key,created_at
            FROM ae_chatgpt_routes WHERE owner_id=? AND project_id=?
            ORDER BY agent_id,revision''',('vl-ktk','ai-agent-engine')).fetchall()
        if not rows:
            raise RuntimeError('OWNER_ROUTES_REQUIRED')
        latest={}
        conversations=set()
        rotation_keys=set()
        for row in rows:
            _,_,agent,project,conversation,url,revision,predecessor,key,_=row
            previous=latest.get(agent)
            if (not isinstance(agent,str) or not agent
                    or not isinstance(project,str) or not project
                    or not isinstance(conversation,str) or not conversation
                    or not isinstance(url,str) or not url
                    or type(revision) is not int or conversation in conversations):
                raise RuntimeError('OWNER_ROUTE_HISTORY_HOLD')
            if previous is None:
                if revision!=1 or predecessor is not None or key is not None:
                    raise RuntimeError('OWNER_ROUTE_HISTORY_HOLD')
            elif (project!=previous[0] or revision!=previous[2]+1
                    or predecessor!=previous[1] or not isinstance(key,str)
                    or not key or (agent,key) in rotation_keys):
                raise RuntimeError('OWNER_ROUTE_HISTORY_HOLD')
            if key is not None:
                rotation_keys.add((agent,key))
            conversations.add(conversation)
            latest[agent]=(project,conversation,revision)
        return sha256(json.dumps(rows,sort_keys=True).encode()).hexdigest()


def swap(target):
    temporary=APP/('.mail-release-'+uuid4().hex)
    try:
        os.symlink('releases/'+target,temporary)
        os.replace(temporary,APP/'current')
    finally:
        temporary.unlink(missing_ok=True)


def activate(base,source,verify,notice):
    """Rollback source on any failed health or route check; never revert DB rows."""
    stopped=False
    switched=False
    tunnel_was_active=base.system_active(TUNNEL)
    try:
        stopped=True
        base.external(['/usr/bin/systemctl','stop',UNIT],timeout=45)
        verify(backup=True)
        notice()
        switched=True
        swap(source)
        base.external(['/usr/bin/systemctl','start',UNIT],timeout=45)
        base.http_health()
        base.mcp_idle(APP/'releases'/source/'venv/bin/python')
        verify(backup=False)
        if tunnel_was_active:
            base.external(['/usr/bin/systemctl','restart',TUNNEL],timeout=55)
            if not base.system_active(TUNNEL):
                raise RuntimeError('OWNER_TUNNEL_ROLLOUT_HOLD')
    except BaseException:
        if stopped:
            base.external(['/usr/bin/systemctl','stop',UNIT],timeout=45)
            if switched:
                swap(OLD)
            base.external(['/usr/bin/systemctl','start',UNIT],timeout=45)
            base.http_health()
            base.mcp_idle(APP/'releases'/OLD/'venv/bin/python')
            if tunnel_was_active:
                base.external(['/usr/bin/systemctl','restart',TUNNEL],timeout=55)
        raise


def main():
    source=os.environ.get('AE_SOURCE_SHA','')
    if (os.geteuid()!=0 or os.environ.get('AE_EXPECTED_CURRENT')!=CORE
            or not re.fullmatch('[0-9a-f]{40}',source)
            or not re.fullmatch('[0-9a-f]{32}',os.environ.get('AE_REQUEST_ID',''))
            or os.readlink(ROOT/'current')!='releases/'+CORE
            or os.readlink(APP/'current')!='releases/'+OLD):
        raise RuntimeError('OWNER_MAIL_ROLLOUT_BASELINE_HOLD')
    base=helper()
    if not all(base.system_active(u) for u in ['ae-controller.service','ae-backup.timer',UNIT]):
        raise RuntimeError('OWNER_MAIL_ROLLOUT_SERVICE_HOLD')
    config_bytes=(STATE/'config.json').read_bytes()
    routes_before=fingerprint()
    base.compare_main()
    base.mcp_idle(APP/'releases'/OLD/'venv/bin/python')
    interpreter=base.stage_new_release(source)
    base.compare_main()
    base.mcp_idle(APP/'releases'/OLD/'venv/bin/python')
    evidence=Path(os.environ['AE_EVIDENCE'])
    def verify(*,backup):
        if (os.readlink(ROOT/'current')!='releases/'+CORE
                or (backup and os.readlink(APP/'current')!='releases/'+OLD)
                or (STATE/'config.json').read_bytes()!=config_bytes
                or fingerprint()!=routes_before):
            raise RuntimeError('OWNER_STATE_CHANGED_DURING_ROLLOUT')
        if backup:
            with closing(sqlite3.connect('file:'+str(STATE/'tasks.sqlite')+'?mode=ro',uri=True)) as db:
                with closing(sqlite3.connect(evidence/'tasks-before.sqlite')) as saved:
                    db.backup(saved)
            (evidence/'tasks-before.sqlite').chmod(0o600)
    notice_id=[]
    def notice():
        env={'PATH':'/usr/sbin:/usr/bin:/sbin:/bin','LANG':'C.UTF-8','HOME':str(STATE),
             'AE_PRIVATE_ROUTE_REQ':os.environ['AE_REQUEST_ID']}
        result=base.external(['/usr/sbin/runuser','-u','ae-runtime','--',str(interpreter),'-I','-c',ROUTE_NOTICE],timeout=60,env=env).decode().strip()
        if not re.fullmatch('OWNER_ROUTE_NOTICE msg_[0-9a-f]{32}',result):
            raise RuntimeError('OWNER_PRIVATE_ROUTE_NOTICE_HOLD')
        notice_id.append(result.split()[1])
    base.compare_main()
    activate(base,source,verify,notice)
    print(json.dumps({'status':'OWNER_MAIL_RUNTIME_ROLLED_OUT','core_unchanged':True,
        'addon_sha':source,'addon_rollback':OLD,'config_unchanged':True,'routes_preserved':True,
        'private_route_notice':notice_id[0],'browser_attached':False,'model_turns_sent':0},sort_keys=True))


if __name__=='__main__':
    main()
