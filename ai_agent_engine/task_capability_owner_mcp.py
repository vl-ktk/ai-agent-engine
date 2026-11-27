"""Optional trusted owner-only task delegation tools.

The caller must construct these tools solely on the authenticated owner
server. The worker connector never registers them. The short-lived grant
is returned once to the trusted issuer for private task delivery; never log
it, publish it, or persist the raw bearer in the mailbox. No wake mechanism.
"""
from .task_capabilities import TaskCapabilityStore, CapabilityDenied
from .agent_message_bus import MessagePrincipal
from .task_correlated_return import reserve_correlated_return, result_digest
from .task_agent_proposal import reserve_agent_proposal
from .task_exchange_state import inspect_owner_exchange, advance_owner_exchange
from dataclasses import asdict
from .task_exchange_coordinator import ExchangeAuthorization
from .task_exchange_recovery import ExchangeRecovery
from .task_chain import TaskChain
import inspect


def register_task_owner_tools(server, store, principals, *, launch_admitted=None):
    # Trusted server composition only; not a tool parameter or worker callback.
    # A configured launch hook must supply its own independently authorized port.
    if launch_admitted is not None and not callable(launch_admitted):
        raise ValueError("TRUSTED_CHAIN_LAUNCH_REQUIRED")
    if type(store) is not TaskCapabilityStore:
        raise ValueError("TRUSTED_TASK_CAPABILITY_STORE_REQUIRED")
    if (type(principals) is not dict or not principals or any(
            type(p) is not MessagePrincipal or p.agent_id!=a
            or (p.owner_id,p.project_id)!=store._scope for a,p in principals.items())):
        raise ValueError("TRUSTED_TASK_PRINCIPALS_REQUIRED")
    principals=dict(principals)
    recovery=ExchangeRecovery(store,principals)
    store._exchange_recovery=recovery
    chain=TaskChain(store,principals)
    store._task_chain=chain
    if launch_admitted is not None:
        # A receipt records an attempt to offer an admitted chain, not
        # authority to deliver it. Commit UNKNOWN before calling the port.
        with store._transaction():
            store._db.execute("""CREATE TABLE IF NOT EXISTS ae_chain_offer_receipts (
                owner_id TEXT NOT NULL, project_id TEXT NOT NULL,
                chain_id TEXT NOT NULL, outcome TEXT NOT NULL
                    CHECK(outcome IN ('UNKNOWN','OFFERED')),
                PRIMARY KEY(owner_id,project_id,chain_id))""")
    from mcp.server.mcpserver.exceptions import ToolError
    from mcp.types import ToolAnnotations

    def invoke(fn, *args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except CapabilityDenied as exc:
            raise ToolError(str(exc)) from None
        except Exception:
            raise ToolError("TASK_SERVICE_UNAVAILABLE") from None

    @server.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False,
                                             idempotentHint=True, openWorldHint=False))
    async def task_assign(agent_id: str, recipient_id: str, body: str,
                          request_id: str, ttl_seconds: int=900):
        """Owner only: reserve a capability-only task, never a legacy mailbox message."""
        principal=principals.get(agent_id)
        if principal is None:
            raise ToolError("MESSAGE_ROLE_DENIED")
        return invoke(store.assign,principal,recipient_id=recipient_id,body=body,
                      request_id=request_id,ttl_seconds=ttl_seconds)

    @server.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False,
                                             idempotentHint=False, openWorldHint=False))
    async def task_delegate(task_id: str, agent_id: str, expected_generation: int,
                            ttl_seconds: int = 900):
        """Owner only: issue or rotate a grant for an existing assigned task.

        Keep the returned capability private, deliver only to the assigned
        worker, and do not include it in a user-facing response or task body.
        A lost response requires explicit generation recovery, not blind retry.
        """
        grant = invoke(store.issue, task_id, agent_id=agent_id,
                       expected_generation=expected_generation, ttl_seconds=ttl_seconds)
        return {"task_id": grant.task_id, "agent_id": grant.agent_id,
                "generation": grant.generation, "expires_at": grant.expires_at,
                "capability": grant.token}

    @server.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False,
                                             idempotentHint=True, openWorldHint=False))
    async def task_revoke(task_id: str, expected_generation: int):
        """Owner only: invalidate exactly the specified generation."""
        invoke(store.revoke, task_id, expected_generation=expected_generation)
        return {"task_id": task_id, "generation": expected_generation, "status": "REVOKED"}

    @server.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False))
    async def task_collect(task_id: str):
        """Owner only: read the stored result; no claim of delivery or chat identity."""
        result = invoke(store.collect_result, task_id)
        return {"task_id": task_id, "result": result,
                "result_digest": invoke(result_digest, result) if result is not None else None}

    @server.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False,
                                             idempotentHint=True, openWorldHint=False))
    async def task_reserve_return(parent_task_id: str, agent_id: str, recipient_id: str,
                                  approved_result_digest: str, ttl_seconds: int=900):
        """Owner only: reserve one reverse assignment for the exact collected result.

        agent_id is the parent recipient; recipient_id is the original sender.
        Use the digest from task_collect after approving the exact result.
        No new grant, browser action or automatic delivery occurs here.
        """
        principal = principals.get(agent_id)
        if principal is None or recipient_id not in principals:
            raise ToolError("MESSAGE_ROLE_DENIED")
        return invoke(reserve_correlated_return, store, principal,
                      parent_task_id=parent_task_id, expected_recipient_id=recipient_id,
                      approved_result_digest=approved_result_digest, ttl_seconds=ttl_seconds)

    @server.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False,
                                             idempotentHint=True, openWorldHint=False))
    async def task_reserve_proposal(parent_task_id: str, agent_id: str, recipient_id: str,
                                    approved_result_digest: str, ttl_seconds: int=900):
        """Owner only: reserve an approved task formulated by a planning agent.

        The stored planning assignment must name the destination. The exact
        result digest binds approval to the agent's actual proposed task.
        This does not dispatch, grant a capability or activate a chat.
        """
        principal = principals.get(agent_id)
        if principal is None or recipient_id not in principals:
            raise ToolError("MESSAGE_ROLE_DENIED")
        return invoke(reserve_agent_proposal, store, principal,
                      parent_task_id=parent_task_id, expected_recipient_id=recipient_id,
                      approved_result_digest=approved_result_digest, ttl_seconds=ttl_seconds)

    @server.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False))
    async def task_exchange_status(planning_task_id: str):
        """Owner only: recover current phase and next action of one proposal exchange.

        Read-only; no approval, dispatch, task creation or retry. The returned
        digest identifies a result requiring review, not an authorization.
        No capability, browser route or task body is returned.
        """
        return asdict(invoke(inspect_owner_exchange, store, principals, planning_task_id))

    @server.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False,
                                             idempotentHint=True, openWorldHint=False))
    async def task_exchange_advance(planning_task_id: str, expected_phase: str,
                                    approved_result_digest: str, ttl_seconds: int=900):
        """Owner only: reserve the next exact approved exchange step and read back state.

        Accepts APPROVE_PROPOSAL or APPROVE_RETURN. The trusted caller must
        approve the actual stored result digest. Derives both agent IDs
        from durable records. A stale phase is rejected without a new task.
        No browser activation or grant issuance.
        """
        return asdict(invoke(advance_owner_exchange, store, principals, planning_task_id,
                      expected_phase=expected_phase, approved_result_digest=approved_result_digest,
                      ttl_seconds=ttl_seconds))


    @server.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False,
                                             idempotentHint=True, openWorldHint=False))
    async def task_exchange_admit(planning_task_id: str, planning_body_sha256: str,
                                  planner_id: str, executor_id: str,
                                  planner_route_revision: int, executor_route_revision: int,
                                  approved_task: str, expires_at: float):
        """Owner only: admit one exact preapproved exchange for internal continuation.

        Hash the stored planning body exactly, specify the approved task text
        and an absolute expiry timestamp. The server can reserve correlated
        child tasks on receipt. Sending, granting and browser operations still
        require their existing separately authorized owner calls. No renewal.
        """
        approval=ExchangeAuthorization(*store._scope,planning_task_id,planning_body_sha256,
            planner_id,executor_id,planner_route_revision,executor_route_revision,
            approved_task,expires_at)
        return invoke(recovery.admit,approval)


    @server.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False,
                                             idempotentHint=True,
                                             openWorldHint=launch_admitted is not None))
    async def task_chain_admit(request_id: str, planner_id: str, executor_id: str,
                               objective: str, max_cycles: int, ttl_seconds: int=900):
        """Owner only: admit a goal for planner-led dependent task/review cycles.
        Normally reserves internal assignments only. If a trusted host explicitly
        supplies an independently authorized transport, it may offer this chain
        for delivery; the offer is not a receipt, grant or proof of activation.
        The planner proposes each next task or reports completion after review.
        """
        state = invoke(chain.admit,request_id=request_id,planner_id=planner_id,
                       executor_id=executor_id,objective=objective,
                       max_cycles=max_cycles,ttl_seconds=ttl_seconds)
        if launch_admitted is None:
            return state
        if state["phase"] in ("COMPLETE", "HOLD"):
            return dict(state, delivery_admission="NOT_OFFERED")
        scope = (*store._scope, state["chain_id"])
        try:
            with store._transaction():
                existing = store._db.execute("""SELECT outcome FROM ae_chain_offer_receipts
                    WHERE owner_id=? AND project_id=? AND chain_id=?""", scope).fetchone()
                if existing is not None:
                    return dict(state, delivery_admission=existing[0])
                store._db.execute("""INSERT INTO ae_chain_offer_receipts
                    VALUES(?,?,?,'UNKNOWN')""", scope)
            offered = launch_admitted(state["chain_id"])
            if inspect.isawaitable(offered):
                # A trusted host may need the already authorized transport to
                # prepare its scope before it can offer a chain.
                offered = await offered
            if offered is True:
                with store._transaction():
                    store._db.execute("""UPDATE ae_chain_offer_receipts SET outcome='OFFERED'
                        WHERE owner_id=? AND project_id=? AND chain_id=?""", scope)
                return dict(state, delivery_admission="OFFERED")
            if offered is False:
                # A definite refusal has no external effect; permit an explicit
                # retry of the same admitted chain if conditions later change.
                with store._transaction():
                    store._db.execute("""DELETE FROM ae_chain_offer_receipts
                        WHERE owner_id=? AND project_id=? AND chain_id=?""", scope)
                return dict(state, delivery_admission="NOT_OFFERED")
        except Exception:
            # Preserve chain identity and UNKNOWN across reconstruction. Never
            # re-offer an uncertain attempt or leak a private transport error.
            pass
        return dict(state, delivery_admission="UNKNOWN")

    @server.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False))
    async def task_chain_status(chain_id: str):
        """Owner only: read durable chain state and correlated completed cycles."""
        return invoke(chain.status,chain_id)

    @server.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False))
    async def panel_lifecycle_status():
        """Owner only: read bounded diagnostic samples; no chat identity or task content."""
        return store.panel_lifecycle_journal.status()
