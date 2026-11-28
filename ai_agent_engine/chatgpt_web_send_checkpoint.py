"""Stage 2.10: durable scoped bootstrap from the send-only core.

The trusted host supplies approved instructions and working summaries, not
browser transcripts. Task metadata is derived from the existing writer.
No chat creation, browser access, new grants or task state changes occur here.
"""
from dataclasses import dataclass, field
from hashlib import sha256
import json
import re

from .agent_message_bus import MessagePrincipal
from .chatgpt_web_send_recovery import SendRecovery

_ID = re.compile(r'cp_[0-9a-f]{64}\Z')
_SHA = re.compile(r'[0-9a-f]{64}\Z')


class CheckpointHold(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class Checkpoint:
    checkpoint_id: str
    agent_id: str
    route_revision: int
    bootstrap: str = field(repr=False)


def _encode(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def _hash(text):
    return sha256(text.encode('utf-8')).hexdigest()


def _text(value, maximum):
    if (type(value) is not str or not value.strip() or len(value) > maximum
            or '\x00' in value):
        raise CheckpointHold('INVALID_APPROVED_CONTEXT')
    try:
        value.encode('utf-8')
    except UnicodeError:
        raise CheckpointHold('INVALID_APPROVED_CONTEXT') from None
    return value


class SendCheckpointStore:
    def __init__(self, recovery: SendRecovery):
        if type(recovery) is not SendRecovery:
            raise CheckpointHold('TRUSTED_RECOVERY_REQUIRED')
        self._recovery = recovery
        self._host = recovery.host
        self._db, self._lock, self._scope = recovery._db, recovery._lock, recovery._scope
        with self._lock:
            self._host.journal._ready()
            with self._db:
                self._db.execute('''CREATE TABLE IF NOT EXISTS ae_send_only_checkpoints (
                    owner_id TEXT NOT NULL, project_id TEXT NOT NULL, agent_id TEXT NOT NULL,
                    checkpoint_id TEXT NOT NULL, route_revision INTEGER NOT NULL,
                    bootstrap TEXT NOT NULL,
                    PRIMARY KEY(owner_id,project_id,agent_id,checkpoint_id))''')

    def _principal(self, principal):
        if (type(principal) is not MessagePrincipal
                or self._host._principals.get(principal.agent_id) != principal):
            raise CheckpointHold('CHECKPOINT_SCOPE_DENIED')
        return principal.agent_id

    def _tasks(self, agent):
        h = self._host
        rows = self._db.execute('''SELECT m.message_id,m.sender_id,m.recipient_id,m.kind,
                m.correlation_id,m.acked_at,m.expires_at,m.body,m.payload_sha256
            FROM ae_send_only_recovery q JOIN ae_agent_messages m
              ON m.owner_id=q.owner_id AND m.project_id=q.project_id AND m.message_id=q.task_id
            WHERE q.owner_id=? AND q.project_id=? AND (m.sender_id=? OR m.recipient_id=?)
            ORDER BY q.serial''', (*self._scope,agent,agent)).fetchall()
        tasks = []
        for mid,sender,recipient,kind,corr,acked,expires,body,digest in rows:
            h._check_peers(sender,recipient)
            if kind not in ('task','question'):
                raise CheckpointHold('INVALID_ENROLLED_TASK')
            entry = h.journal.entry(mid)
            result_id = None
            if entry is None:
                state = 'ACK_WITHOUT_INTENT' if acked is not None else 'QUEUED'
            elif entry.status == 'NOT_SENT':
                state = 'NOT_SENT'
            elif acked is None:
                state = 'UNKNOWN_SEND' if entry.status == 'UNKNOWN_SEND' else 'AWAITING_ACK'
            else:
                returned = h.returns.status(mid)
                state, result_id = returned.state, returned.result_id
                if state == 'COMPLETE':
                    continue
            result_digest = None
            if result_id is not None:
                r = self._db.execute('''SELECT body,payload_sha256,acked_at,expires_at
                    FROM ae_agent_messages WHERE owner_id=? AND project_id=? AND message_id=?''',
                    (*self._scope,result_id)).fetchone()
                if r is None:
                    raise CheckpointHold('RESULT_EVIDENCE_MISMATCH')
                result_digest = _hash(_encode(list(r)))
            tasks.append(dict(task_id=mid,sender_id=sender,recipient_id=recipient,kind=kind,
                correlation_id=corr,state=state,result_id=result_id,expires_at=expires,
                evidence_sha256=_hash(_encode([body,digest,acked,expires,
                    None if entry is None else [entry.attempt_sha256,entry.status],result_digest]))))
        tasks.extend(self._capability_tasks(agent))
        return tasks

    def _capability_tasks(self, agent):
        """Read current task assignments, without granting access or copying credentials.

        The legacy-only fixture may predate both capability tables. A partially
        installed schema must not be mistaken for an empty task queue.
        """
        tables = {row[0] for row in self._db.execute("""
            SELECT name FROM sqlite_master WHERE type='table' AND name IN
                ('ae_task_assignments','ae_task_capabilities','ae_capability_dispatch')""")}
        if not tables:
            return []
        if not {'ae_task_assignments','ae_task_capabilities'} <= tables:
            raise CheckpointHold('CAPABILITY_SCHEMA_INCOMPLETE')
        rows = self._db.execute("""
            SELECT a.task_id,a.sender_id,a.recipient_id,a.body,a.payload_sha256,
                a.expires_at,c.agent_id,c.correlation_id,c.generation,
                c.expires_at,c.revoked,c.result_kind,c.completed_at
            FROM ae_task_assignments a LEFT JOIN ae_task_capabilities c
              ON c.owner_id=a.owner_id AND c.project_id=a.project_id AND c.task_id=a.task_id
            WHERE a.owner_id=? AND a.project_id=? AND (a.sender_id=? OR a.recipient_id=?)
            ORDER BY a.task_id""", (*self._scope,agent,agent)).fetchall()
        now = self._host._bus._clock()
        tasks = []
        for (mid,sender,recipient,body,digest,expires,assigned,corr,generation,
             grant_expires,revoked,result_kind,completed_at) in rows:
            self._host._check_peers(sender,recipient)
            if generation is not None and (assigned,corr) != (recipient,mid):
                raise CheckpointHold('CAPABILITY_ASSIGNMENT_MISMATCH')
            if (result_kind is None) != (completed_at is None):
                raise CheckpointHold('CAPABILITY_RESULT_MISMATCH')
            if completed_at is not None:
                continue
            # An expired assignment cannot be issued or read by the capability
            # store. Its durable history stays intact, but it is no longer a
            # working-context obligation. An expired or revoked GRANT alone
            # does not end a still-live assignment.
            if expires <= now:
                continue
            # No token or token hash is read.
            state = ('CAPABILITY_ASSIGNED' if generation is None else
                     'CAPABILITY_REVOKED' if revoked else 'CAPABILITY_PENDING')
            dispatch = None
            if 'ae_capability_dispatch' in tables:
                dispatch = self._db.execute("""
                    SELECT recipient_id,route_revision,generation,attempt_id,status
                    FROM ae_capability_dispatch
                    WHERE owner_id=? AND project_id=? AND task_id=?""",
                    (*self._scope,mid)).fetchone()
            if dispatch is not None:
                dest,revision,issued,attempt,status = dispatch
                if (dest != recipient or generation is None
                        or type(revision) is not int or revision < 1
                        or type(issued) is not int or not 1 <= issued <= generation
                        or type(attempt) is not str or not _SHA.fullmatch(attempt)
                        or status not in ('UNKNOWN_SEND','SUBMITTED','NOT_SENT')):
                    raise CheckpointHold('CAPABILITY_DISPATCH_MISMATCH')
            tasks.append(dict(task_id=mid,sender_id=sender,recipient_id=recipient,
                kind='task',correlation_id=mid,state=state,result_id=None,
                expires_at=expires,dispatch_status=None if dispatch is None else dispatch[4],
                evidence_sha256=_hash(_encode(
                    [body,digest,expires,generation,grant_expires,revoked,dispatch]))))
        return tasks

    def capture(self, principal, *, instructions, source_sha256, summary, task_context):
        """Persist a bounded, owner-approved bootstrap; do not silently drop tasks.

        task_context must cover every non-complete enrolled mailbox task and
        unexpired incomplete capability assignment involving this principal,
        including already-ACKed mailbox tasks. The host must review supplied
        summaries for privacy and accuracy; digests are integrity, not approval.
        """
        agent = self._principal(principal)
        instructions, summary = _text(instructions,4096), _text(summary,4096)
        if type(source_sha256) is not str or not _SHA.fullmatch(source_sha256):
            raise CheckpointHold('INVALID_SOURCE_DIGEST')
        if type(task_context) is not dict:
            raise CheckpointHold('INVALID_TASK_CONTEXT')
        with self._lock:
            self._host.journal._ready()
            route = self._host.resolver._route(agent)
            tasks = self._tasks(agent)
            if set(task_context) != {t['task_id'] for t in tasks}:
                raise CheckpointHold('TASK_CONTEXT_INCOMPLETE_OR_FOREIGN')
            for task in tasks:
                task['approved_context'] = _text(task_context[task['task_id']],4096)
            data = dict(protocol='aie-checkpoint-v1', owner_id=self._scope[0],
                project_id=self._scope[1],agent_id=agent,route_revision=route.revision,
                predecessor_id=route.conversation_id,source_sha256=source_sha256,
                instructions=instructions,summary=summary,tasks=tasks,
                resume_rule='Use core task IDs; verify current status; never repeat an uncertain external effect.')
            bootstrap = _encode(data)
            if len(bootstrap) > 8192:
                raise CheckpointHold('BOOTSTRAP_TOO_LARGE')
            cid = 'cp_' + _hash(bootstrap)
            with self._db:
                self._db.execute('''INSERT OR IGNORE INTO ae_send_only_checkpoints
                    VALUES(?,?,?,?,?,?)''',(*self._scope,agent,cid,route.revision,bootstrap))
            return self.load(principal,cid)

    def load(self, principal, checkpoint_id):
        agent = self._principal(principal)
        if type(checkpoint_id) is not str or not _ID.fullmatch(checkpoint_id):
            raise CheckpointHold('INVALID_CHECKPOINT_ID')
        with self._lock:
            row = self._db.execute('''SELECT route_revision,bootstrap FROM ae_send_only_checkpoints
                WHERE owner_id=? AND project_id=? AND agent_id=? AND checkpoint_id=?''',
                (*self._scope,agent,checkpoint_id)).fetchone()
            if row is None:
                raise CheckpointHold('CHECKPOINT_NOT_FOUND')
            if 'cp_' + _hash(row[1]) != checkpoint_id:
                raise CheckpointHold('CHECKPOINT_INTEGRITY_MISMATCH')
            data = json.loads(row[1])
            if (data['owner_id'],data['project_id'],data['agent_id'],data['route_revision']) != (*self._scope,agent,row[0]):
                raise CheckpointHold('CHECKPOINT_INTEGRITY_MISMATCH')
            return Checkpoint(checkpoint_id,agent,row[0],row[1])

    def assert_current(self, principal, checkpoint_id, *, source_sha256):
        """Before rotation, reject changed route, source or durable task evidence."""
        with self._lock:
            saved = self.load(principal,checkpoint_id)
            data = json.loads(saved.bootstrap)
            route = self._host.resolver._route(saved.agent_id)
            tasks = [{k:v for k,v in task.items() if k != 'approved_context'} for task in data['tasks']]
            if (source_sha256 != data['source_sha256'] or route.revision != saved.route_revision
                    or route.conversation_id != data['predecessor_id'] or tasks != self._tasks(saved.agent_id)):
                raise CheckpointHold('CHECKPOINT_STALE')
            return saved
