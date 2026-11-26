"""Bounded process-local diagnostic evidence, separate from task data.

Samples are authenticated by the existing worker transport, not proof of
chat identity or UI visibility. No persistence across a service restart.
"""
from collections import OrderedDict
from threading import RLock
import re
import time

_RUN = re.compile(r"[0-9a-f]{32}\Z")
MARKER = "AIE_PANEL_SAMPLE"


class PanelLifecycleJournal:
    def __init__(self, *, clock=time.time, monotonic=time.monotonic):
        self._clock = clock
        self._monotonic = monotonic
        self._lock = RLock()
        self._runs = OrderedDict()

    def sample(self, run_id, sequence, visibility):
        if (type(run_id) is not str or not _RUN.fullmatch(run_id)
                or type(sequence) is not int or sequence not in (1, 2, 3)
                or visibility not in ("visible", "hidden")):
            raise ValueError("INVALID_DIAGNOSTIC_SAMPLE")
        with self._lock:
            now = self._monotonic()
            run = self._runs.get(run_id)
            if run is None:
                if sequence != 1:
                    raise ValueError("UNKNOWN_DIAGNOSTIC_RUN")
                if len(self._runs) >= 32:
                    oldest = next(iter(self._runs))
                    if now - self._runs[oldest]["start"] < 300:
                        raise ValueError("DIAGNOSTIC_CAPACITY")
                    self._runs.popitem(last=False)
                run = {"start": now, "samples": []}
                self._runs[run_id] = run
            age = now - run["start"]
            if age > 60 or sequence != len(run["samples"]) + 1:
                raise ValueError("DIAGNOSTIC_SEQUENCE_OR_EXPIRY")
            if age < (0, 7, 27)[sequence - 1]:
                raise ValueError("DIAGNOSTIC_TOO_EARLY")
            record = {"sequence": sequence, "server_unix_ms": int(self._clock()*1000),
                      "server_elapsed_ms": round(age*1000), "reported_visibility": visibility}
            run["samples"].append(record)
            return {"marker": MARKER, "run_id": run_id, **record}

    def status(self):
        with self._lock:
            now = self._monotonic()
            return {"storage": "process_local", "identity_verified": False,
                    "runs": [{"run_id": key,
                              "status": "THREE_RECEIVED" if len(run["samples"]) == 3 else
                                        ("INCOMPLETE" if now - run["start"] > 60 else "IN_PROGRESS"),
                              "samples": [dict(s) for s in run["samples"]]}
                             for key, run in reversed(self._runs.items())]}
