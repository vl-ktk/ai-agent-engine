"""Bounded trusted host runtime for a previously admitted exchange.

Run in the existing writer's owner thread, with a separately authorized
transport. No new listener, background thread, provider access, or browser
activation path is created. A signal is only a hint; SQLite is the source
of truth. The caller controls when this host session runs.
"""
from dataclasses import dataclass
from threading import Lock
from time import monotonic
import math

from .task_capabilities import CapabilityDenied
from .task_exchange_recovery import ExchangeRecovery


@dataclass(frozen=True)
class HostExchangeOutcome:
    state: object
    disposition: str


class ExchangeHostRuntime:
    def __init__(self, recovery):
        if type(recovery) is not ExchangeRecovery:
            raise CapabilityDenied("TRUSTED_EXCHANGE_HOST_REQUIRED")
        self.recovery = recovery
        self._store = recovery.store
        self._running = Lock()

    def run(self, planning_task_id, *, wait_seconds=0):
        """Drain ready work, optionally await committed result signals.

        A bounded session returns WAITING when no receipt has arrived in
        the budget. The timeout limits waiting, not an already authorized
        transport operation. HOLD and terminal states are never retried.
        Call only from the trusted host, not the worker submit path.
        """
        if (type(wait_seconds) not in (int,float)
                or not math.isfinite(wait_seconds) or not 0 <= wait_seconds <= 60):
            raise CapabilityDenied("INVALID_EXCHANGE_WAIT")
        if not self._running.acquire(blocking=False):
            raise CapabilityDenied("EXCHANGE_HOST_BUSY")
        try:
            deadline = monotonic() + wait_seconds
            coordinator = self.recovery._coordinator(planning_task_id)
            signal = self._store.result_ready
            while True:
                # Clear before durable read: a later commit will set it again.
                signal.clear()
                state = self.recovery.resume(planning_task_id)
                # At most three receipts for the admitted exchange.
                for _ in range(3):
                    progressed = self.recovery.consume_next_result(planning_task_id)
                    if progressed is None:
                        break
                    state = progressed
                if state.phase in ("COMPLETE","COMPLETE_ERROR"):
                    return HostExchangeOutcome(state,"FINISHED")
                if state.phase == "HOLD":
                    return HostExchangeOutcome(state,"HELD")
                if not state.phase.startswith("WAIT_"):
                    return HostExchangeOutcome(state,"READY")
                left = min(deadline-monotonic(),
                           coordinator.authorization.expires_at-self._store._now())
                if left <= 0:
                    return HostExchangeOutcome(state,"WAITING")
                # Another exchange may signal; always re-read this scope.
                if not signal.wait(left):
                    # Final durable read catches a lost hint at the deadline.
                    state = self.recovery.resume(planning_task_id)
                    for _ in range(3):
                        progressed = self.recovery.consume_next_result(planning_task_id)
                        if progressed is None:
                            break
                        state = progressed
                    disposition = ("FINISHED" if state.phase in ("COMPLETE","COMPLETE_ERROR")
                                   else "HELD" if state.phase=="HOLD"
                                   else "WAITING" if state.phase.startswith("WAIT_")
                                   else "READY")
                    return HostExchangeOutcome(state,disposition)
        finally:
            self._running.release()
