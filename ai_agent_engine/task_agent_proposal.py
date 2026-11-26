"""Reserve an agent-authored task proposal through the existing trusted writer.

The worker uses its current task capability to submit data only. A proposal
is not authority to assign, dispatch, invoke a tool or activate a chat.
The trusted caller approves the exact immutable result and recipient first.
"""
import hmac
import json
import re

from .agent_message_bus import MessagePrincipal
from .task_capabilities import TaskCapabilityStore, CapabilityDenied
from .task_correlated_return import result_digest


def _object(text, keys, code):
    def unique(pairs):
        data = {}
        for key, value in pairs:
            if key in data:
                raise ValueError
            data[key] = value
        return data
    try:
        value = json.loads(text, object_pairs_hook=unique)
        if type(value) is not dict or set(value) != keys:
            raise ValueError
        if any(type(v) is not str for v in value.values()):
            raise ValueError
        return value
    except (ValueError, TypeError, RecursionError):
        raise CapabilityDenied(code) from None


def reserve_agent_proposal(store, principal, *, parent_task_id,
                           expected_recipient_id, approved_result_digest,
                           ttl_seconds=900):
    """Accept at most one explicitly approved proposal from a planning task.

    The parent assignment names the allowed recipient and the originating
    agent is obtained from its stored assignment and completed grant, not
    from an agent identifier in the worker's JSON. The existing peer graph
    is authoritative. No new worker API or grant issuance is introduced.
    """
    if (type(store) is not TaskCapabilityStore or type(principal) is not MessagePrincipal
            or (principal.owner_id, principal.project_id) != store._scope
            or type(expected_recipient_id) is not str
            or expected_recipient_id not in principal.allowed_peers
            or type(approved_result_digest) is not str
            or not re.fullmatch("[0-9a-f]{64}", approved_result_digest)):
        raise CapabilityDenied("PROPOSAL_APPROVAL_DENIED")
    store._task_id(parent_task_id)
    with store._lock:
        with store._transaction():
            assignment = store._assignment(parent_task_id)
            if assignment is None or assignment[0] != principal.agent_id:
                raise CapabilityDenied("PROPOSAL_SOURCE_DENIED")
            plan = _object(assignment[3], {"type", "recipient_id", "objective"},
                           "PROPOSAL_SOURCE_DENIED")
            if (plan["type"] != "agent_task_planning"
                    or plan["recipient_id"] != expected_recipient_id
                    or not plan["objective"].strip()):
                raise CapabilityDenied("PROPOSAL_SOURCE_DENIED")
            row = store._row(parent_task_id)
            if row is None or row[6] is None or row[8] is None:
                raise CapabilityDenied("PROPOSAL_PENDING")
            if row[:2] != (principal.agent_id, parent_task_id) or row[6] != "result":
                raise CapabilityDenied("PROPOSAL_RESULT_DENIED")
            receipt = {"task_id": parent_task_id, "correlation_id": parent_task_id,
                       "agent_id": row[0], "kind": row[6], "body": row[7]}
            if not hmac.compare_digest(result_digest(receipt), approved_result_digest):
                raise CapabilityDenied("PROPOSAL_APPROVAL_CHANGED")
            proposal = _object(row[7], {"type", "recipient_id", "task"},
                               "PROPOSAL_FORMAT_DENIED")
            if (proposal["type"] != "agent_task_proposal"
                    or proposal["recipient_id"] != expected_recipient_id
                    or not proposal["task"].strip() or "\x00" in proposal["task"]):
                raise CapabilityDenied("PROPOSAL_FORMAT_DENIED")
            body = json.dumps({
                "type": "approved_agent_task",
                "in_reply_to": parent_task_id,
                "from_agent": principal.agent_id,
                "task": proposal["task"]
            }, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            if len(body) > 8192:
                raise CapabilityDenied("PROPOSAL_BODY_TOO_LARGE")
        child = store.assign(principal, recipient_id=expected_recipient_id,
                             body=body, request_id="proposal-"+parent_task_id,
                             ttl_seconds=ttl_seconds)
        return {**child, "in_reply_to": parent_task_id,
                "recipient_id": expected_recipient_id}
