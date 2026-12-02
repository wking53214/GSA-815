# Row Count: 79

"""
cluster_runner.py
------------------

Deterministic job scheduler.

REWRITTEN 2026-07-01. Superseded the earlier ClusterRunner, which required
(simulator, telemetry, workers) at construction and exposed run_batch/
run_episode -- test_cluster_runner.py expects a no-arg constructor with
select_worker/schedule/snapshot.

GAP CLOSED 2026-07-02: schedule() now takes an optional telemetry parameter
(method-level, not constructor-level -- the zero-arg constructor test stays
satisfied). If a caller passes telemetry, the schedule event is recorded to
its ledger and becomes reconstructable via ReplayEngine, same as Simulator's
own step/queue_update events. If telemetry isn't passed, scheduling still
works, it's just not recorded -- an explicit choice by whoever calls
schedule(), not a structural impossibility anymore. The prior version of
this docstring called the integration gap unfixable; that was true given the
zero-arg constructor constraint, until a method-level parameter turned out
to satisfy both requirements at once.

Governance Notes:
- Worker selection avoids Python's hash() entirely (non-deterministic across
  interpreter sessions) -- uses a stable character-sum instead.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Dict, Any, List, Optional


@dataclass
class ClusterRunner:
    version: str = "1.0.0"
    strict_mode: bool = True
    worker_count: int = 8
    _scheduled: List[Dict[str, Any]] = field(default_factory=list)

    def select_worker(self, job: Dict[str, Any]) -> int:
        """Deterministic worker assignment: stable char-sum of caller_id, not hash()."""
        caller_id = str(job.get("caller_id", ""))
        return sum(ord(c) for c in caller_id) % self.worker_count

    def schedule(self, job: Dict[str, Any], telemetry: Optional[Any] = None) -> Dict[str, Any]:
        """
        Assign a worker and record the scheduling decision deterministically.

        Fixed 2026-07-02: telemetry is optional. If provided, the schedule
        event is written to its ledger (type="schedule", matching the key
        every other consumer -- Simulator, ReplayEngine -- already reads),
        making cluster/simulator integration actually reconstructable via
        replay for the first time.
        """
        worker = self.select_worker(job)
        record = {"caller_id": job.get("caller_id"), "intent": job.get("intent"), "worker": worker}
        self._scheduled.append(record)
        if telemetry is not None:
            telemetry.record("schedule", record)
        return record

    def snapshot(self) -> Dict[str, Any]:
        return {
            "version": self.version,
            "strict_mode": self.strict_mode,
            "worker_count": self.worker_count,
            "scheduled": list(self._scheduled),
        }
