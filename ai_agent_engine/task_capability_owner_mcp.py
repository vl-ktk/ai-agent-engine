"""Optional trusted owner-only task delegation tools.

The caller must construct these tools solely on the authenticated owner
server. The worker connector never registers them. The short-lived grant
is returned once to the trusted issuer for private task delivery; never log
it, publish it, or persist the raw bearer in the mailbox. No wake mechanism.
"""
from .task_capabilities import TaskCapabilityStore, CapabilityDenied


def register_task_owner_tools(server, store):
    if type(store) is not TaskCapabilityStore:
        raise ValueError("TRUSTED_TASK_CAPABILITY_STORE_REQUIRED")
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
        return {"task_id": task_id, "result": result}
