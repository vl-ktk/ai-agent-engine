"""Stage 2.11: durable synthetic Project rotation using the existing registry.

The trusted host must quiesce deliveries for this agent before invoking this
fixture. The injected port is synthetic; no live creation or browser read.
A creation claim survives restart; an ambiguous effect is never repeated.
"""
from dataclasses import dataclass, field
from hashlib import sha256
import json
from typing import Protocol

from .chatgpt_web_routes import BrowserChatObservation, ChatRouteHold
from .chatgpt_web_send_checkpoint import SendCheckpointStore


class RotationHold(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class CreateRequest:
    owner_id: str
    project_id: str
    agent_id: str
    chatgpt_project_id: str
    predecessor_id: str = field(repr=False)
    revision: int
    checkpoint_id: str
    operation_id: str
    bootstrap: str = field(repr=False)


@dataclass(frozen=True, slots=True)
class CreatedChat:
    observation: BrowserChatObservation = field(repr=False)
    checkpoint_id: str
    operation_id: str


class SyntheticCreatePort(Protocol):
    def create_chat(self, request: CreateRequest) -> CreatedChat: ...


@dataclass(frozen=True, slots=True)
class RotationState:
    operation_id: str
    checkpoint_id: str
    state: str
    route_revision: int


class SendChatRotation:
    def __init__(self, checkpoints: SendCheckpointStore):
        if type(checkpoints) is not SendCheckpointStore:
            raise RotationHold('TRUSTED_CHECKPOINT_REQUIRED')
        self._cp = checkpoints
        self._host = checkpoints._host
        self._routes = self._host.resolver._routes
        self._db, self._lock, self._scope = checkpoints._db, checkpoints._lock, checkpoints._scope
        with self._lock:
            self._host.journal._ready()
            with self._db:
                self._db.execute('''CREATE TABLE IF NOT EXISTS ae_send_only_rotations (
                    owner_id TEXT NOT NULL, project_id TEXT NOT NULL, agent_id TEXT NOT NULL,
                    revision INTEGER NOT NULL, operation_id TEXT NOT NULL, checkpoint_id TEXT NOT NULL,
                    state TEXT NOT NULL CHECK(state IN ('UNKNOWN_CREATE','OBSERVED','COMPLETE')),
                    conversation_id TEXT, direct_url TEXT,
                    PRIMARY KEY(owner_id,project_id,agent_id,revision),
                    UNIQUE(owner_id,project_id,operation_id))''')

    def _row(self, agent, revision):
        return self._db.execute('''SELECT operation_id,checkpoint_id,state,conversation_id,direct_url
            FROM ae_send_only_rotations WHERE owner_id=? AND project_id=? AND agent_id=? AND revision=?''',
            (*self._scope,agent,revision)).fetchone()

    def _state(self, row, revision):
        return RotationState(row[0],row[1],row[2],revision + (row[2] == 'COMPLETE'))

    def _finish(self, principal, cp, data, row, source_sha256):
        agent, rev = cp.agent_id, cp.route_revision
        op,cid,state,conversation,url = row
        if state not in ('OBSERVED','COMPLETE'):
            return self._state(row,rev)
        # The registry commits separately. If a crash occurred after CAS, exact
        # history is sufficient to settle the journal without another create.
        history = self._routes.history(agent_id=agent)
        matching = [r for r in history if r.rotation_key == op]
        if matching:
            r = matching[0]
            if (r.revision,r.predecessor_id,r.conversation_id,r.direct_url) != (
                    rev+1,data['predecessor_id'],conversation,url):
                raise RotationHold('ROTATION_HISTORY_MISMATCH')
        else:
            if state == 'COMPLETE':
                raise RotationHold('ROTATION_HISTORY_MISMATCH')
            self._cp.assert_current(principal,cid,source_sha256=source_sha256)
            observation = BrowserChatObservation(*self._scope,agent,
                self._routes.chatgpt_project_id,conversation,url,True)
            self._routes.rotate(agent_id=agent,observation=observation,
                expected_conversation_id=data['predecessor_id'],expected_revision=rev,rotation_key=op)
        if state != 'COMPLETE':
            with self._db:
                self._db.execute('''UPDATE ae_send_only_rotations SET state='COMPLETE'
                    WHERE owner_id=? AND project_id=? AND agent_id=? AND revision=?
                    AND operation_id=? AND state='OBSERVED' ''',(*self._scope,agent,rev,op))
        return self._state(self._row(agent,rev),rev)

    def capture_and_rotate(self, principal, *, expected_revision, instructions,
                           source_sha256, summary, task_context,
                           port: SyntheticCreatePort):
        """One internal checkpoint/rotation operation over a trusted synthetic port.

        The caller supplies the approved handoff and predecessor revision.
        Replays recover the original checkpoint, even after task completion;
        a changed request cannot create another chat for that revision.
        """
        with self._lock:
            agent = self._cp._principal(principal)
            if type(expected_revision) is not int or expected_revision < 1:
                raise RotationHold('INVALID_ROUTE_REVISION')
            row = self._row(agent, expected_revision)
            if row is not None:
                cp = self._cp.load(principal, row[1])
                saved = json.loads(cp.bootstrap)
                contexts = {task['task_id']: task['approved_context']
                            for task in saved['tasks']}
                if (cp.route_revision != expected_revision
                        or saved['source_sha256'] != source_sha256
                        or saved['instructions'] != instructions
                        or saved['summary'] != summary
                        or type(task_context) is not dict
                        or contexts != task_context):
                    raise RotationHold('ROTATION_REQUEST_CHANGED')
            else:
                if self._host.resolver._route(agent).revision != expected_revision:
                    raise RotationHold('ROUTE_REVISION_CHANGED')
                if self._db.execute('''SELECT 1 FROM ae_send_only_rotations
                    WHERE owner_id=? AND project_id=? AND agent_id=?
                      AND state!='COMPLETE' ''', (*self._scope, agent)).fetchone():
                    raise RotationHold('ROTATION_ALREADY_FENCED')
                cp = self._cp.capture(principal, instructions=instructions,
                    source_sha256=source_sha256, summary=summary,
                    task_context=task_context)
            return self.rotate(principal, cp.checkpoint_id,
                               source_sha256=source_sha256, port=port)

    def capture_rotate_and_continue(self, principal, *, expected_revision,
                                    instructions, source_sha256, summary,
                                    task_context, port: SyntheticCreatePort,
                                    task_id, dispatcher):
        """Compose the existing rotation and dispatch journals on the same writer.

        Only the selected unfinished incoming assignment is continued. The
        trusted synthetic host may renew a reviewed, explicitly revoked manual
        grant; an existing uncertain dispatch is never retried.
        """
        from .task_capability_dispatch import CapabilityDispatcher, DispatchApproval

        with self._lock:
            agent = self._cp._principal(principal)
            if (type(dispatcher) is not CapabilityDispatcher
                    or dispatcher._routes is not self._routes
                    or dispatcher._store._db is not self._db
                    or dispatcher._store._lock is not self._lock
                    or dispatcher._scope != self._scope):
                raise RotationHold('TRUSTED_DISPATCH_HOST_REQUIRED')
            dispatcher._store._task_id(task_id)
            if type(expected_revision) is not int or expected_revision < 1:
                raise RotationHold('INVALID_ROUTE_REVISION')
            if type(task_context) is not dict or task_id not in task_context:
                raise RotationHold('TASK_CONTEXT_INCOMPLETE_OR_FOREIGN')
            row = self._row(agent, expected_revision)
            if row is None:
                tasks = self._cp._tasks(agent)
            else:
                cp = self._cp.load(principal, row[1])
                tasks = json.loads(cp.bootstrap)['tasks']
            task = next((t for t in tasks if t['task_id'] == task_id
                         and t['recipient_id'] == agent), None)
            if (task is None or task['state'] not in
                    ('CAPABILITY_ASSIGNED', 'CAPABILITY_REVOKED')
                    or task['dispatch_status'] is not None):
                raise RotationHold('CONTINUATION_TASK_UNAVAILABLE')
            approval = DispatchApproval(task_id, agent, expected_revision + 1)
            assignment = dispatcher._store._assignment(task_id)
            entry = dispatcher._entry(task_id)
            if (assignment is None or assignment[0] != agent
                    or (entry is None and assignment[5] <= dispatcher._store._now())):
                raise RotationHold('CONTINUATION_TASK_UNAVAILABLE')
            generation = 0
            prior = dispatcher._store._row(task_id)
            if entry is not None:
                if entry[:2] != (agent, approval.route_revision) or row is None or row[2] != 'COMPLETE':
                    raise RotationHold('DISPATCH_APPROVAL_CHANGED')
                if task['state'] == 'CAPABILITY_REVOKED':
                    generation = entry[2] - 1
                    if generation < 1:
                        raise RotationHold('RECOVERY_GRANT_CHANGED')
            elif task['state'] == 'CAPABILITY_REVOKED':
                if (prior is None or prior[:2] != (agent, task_id)
                        or not prior[5] or prior[6] is not None):
                    raise RotationHold('RECOVERY_GRANT_CHANGED')
                current = next((t for t in self._cp._tasks(agent)
                                if t['task_id'] == task_id), None)
                if current is None or current['evidence_sha256'] != task['evidence_sha256']:
                    raise RotationHold('RECOVERY_GRANT_CHANGED')
                generation = prior[2]
            elif prior is not None:
                raise RotationHold('GRANT_ALREADY_ISSUED')
            out = self.capture_and_rotate(
                principal, expected_revision=expected_revision,
                instructions=instructions, source_sha256=source_sha256,
                summary=summary, task_context=task_context, port=port)
            if out.state != 'COMPLETE':
                return out, None
        # Dispatch revalidates the revision before committing a fresh grant.
        # Its activation runs outside the writer lock, allowing result callbacks.
        return out, dispatcher._dispatch(approval, expected_generation=generation)

    def bind_verified_successor(self, principal, checkpoint_id, *, source_sha256,
                                observation, rotation_key):
        """Record a separately verified successor in the existing rotation journal.

        The trusted caller owns the browser lease and quiescence. No browser
        creation or submission occurs here. The journal binds checkpoint and
        route before CAS, so task-scoped reads can recover the approved context.
        """
        from .chatgpt_web_routes import _OP_ID
        with self._lock:
            cp = self._cp.load(principal,checkpoint_id)
            data = json.loads(cp.bootstrap)
            agent, rev = cp.agent_id, cp.route_revision
            if source_sha256 != data['source_sha256']:
                raise RotationHold('SOURCE_CHANGED')
            if type(rotation_key) is not str or not _OP_ID.fullmatch(rotation_key):
                raise RotationHold('INVALID_ROTATION')
            conversation,url = self._routes._observation(agent,observation)
            row = self._row(agent,rev)
            if row is None:
                self._cp.assert_current(principal,checkpoint_id,source_sha256=source_sha256)
                if self._db.execute('''SELECT 1 FROM ae_send_only_rotations
                    WHERE owner_id=? AND project_id=? AND
                    ((agent_id=? AND state!='COMPLETE') OR operation_id=?)''',
                    (*self._scope,agent,rotation_key)).fetchone():
                    raise RotationHold('ROTATION_ALREADY_FENCED')
                if conversation == data['predecessor_id'] or self._db.execute(
                    'SELECT 1 FROM ae_chatgpt_routes WHERE owner_id=? AND conversation_id=?',
                    (self._scope[0],conversation)).fetchone():
                    raise RotationHold('CONVERSATION_ALREADY_ASSIGNED')
                if self._db.execute('''SELECT 1 FROM ae_chatgpt_routes
                    WHERE owner_id=? AND project_id=? AND agent_id=? AND rotation_key=?''',
                    (*self._scope,agent,rotation_key)).fetchone():
                    raise RotationHold('ROTATION_ALREADY_FENCED')
                with self._db:
                    self._db.execute('''INSERT INTO ae_send_only_rotations VALUES
                        (?,?,?,?,?,?,'OBSERVED',?,?)''',
                        (*self._scope,agent,rev,rotation_key,checkpoint_id,conversation,url))
                row = self._row(agent,rev)
            if (row[:2] != (rotation_key,checkpoint_id)
                    or row[2] not in ('OBSERVED','COMPLETE')
                    or row[3:] != (conversation,url)):
                raise RotationHold('ROTATION_ALREADY_FENCED')
            self._finish(principal,cp,data,row,source_sha256)
            return next(r for r in self._routes.history(agent_id=agent)
                        if r.revision == rev+1 and r.rotation_key == rotation_key)

    def rotate(self, principal, checkpoint_id, *, source_sha256, port: SyntheticCreatePort):
        """At most one synthetic create per agent/predecessor revision.

        A different checkpoint cannot bypass an unresolved creation. The
        fixture holds the writer lock during its local synthetic operation;
        production scheduling and live quiescence are not established here.
        """
        with self._lock:
            self._host.journal._ready()
            cp = self._cp.load(principal,checkpoint_id)
            data = json.loads(cp.bootstrap)
            if source_sha256 != data['source_sha256']:
                raise RotationHold('SOURCE_CHANGED')
            agent,rev = cp.agent_id,cp.route_revision
            row = self._row(agent,rev)
            if row:
                if row[1] != checkpoint_id:
                    raise RotationHold('ROTATION_ALREADY_FENCED')
                return self._finish(principal,cp,data,row,source_sha256)
            # An older unresolved attempt is not silently abandoned even if
            # another host operation has changed the registry in the meantime.
            if self._db.execute('''SELECT 1 FROM ae_send_only_rotations WHERE owner_id=?
                AND project_id=? AND agent_id=? AND state!='COMPLETE' ''',
                (*self._scope,agent)).fetchone():
                raise RotationHold('ROTATION_ALREADY_FENCED')
            self._cp.assert_current(principal,checkpoint_id,source_sha256=source_sha256)
            op = 'rot_' + sha256(checkpoint_id.encode('ascii')).hexdigest()
            request = CreateRequest(*self._scope,agent,self._routes.chatgpt_project_id,
                data['predecessor_id'],rev,checkpoint_id,op,cp.bootstrap)
            with self._db:
                self._db.execute('''INSERT INTO ae_send_only_rotations VALUES
                    (?,?,?,?,?,?,'UNKNOWN_CREATE',NULL,NULL)''',(*self._scope,agent,rev,op,checkpoint_id))
            try:
                created = port.create_chat(request)
                if (type(created) is not CreatedChat or created.checkpoint_id != checkpoint_id
                        or created.operation_id != op):
                    raise RotationHold('CREATE_RECEIPT_MISMATCH')
                conversation,url = self._routes._observation(agent,created.observation)
                if conversation == data['predecessor_id'] or self._db.execute(
                    'SELECT 1 FROM ae_chatgpt_routes WHERE owner_id=? AND conversation_id=?',
                    (self._scope[0],conversation)).fetchone():
                    raise RotationHold('CONVERSATION_ALREADY_ASSIGNED')
            except Exception:
                return self._state(self._row(agent,rev),rev)
            with self._db:
                self._db.execute('''UPDATE ae_send_only_rotations SET state='OBSERVED',conversation_id=?,direct_url=?
                    WHERE owner_id=? AND project_id=? AND agent_id=? AND revision=? AND state='UNKNOWN_CREATE' ''',
                    (conversation,url,*self._scope,agent,rev))
            return self._finish(principal,cp,data,self._row(agent,rev),source_sha256)
