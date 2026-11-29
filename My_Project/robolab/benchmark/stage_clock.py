"""Public stage clock: tools/inference count; observed model permit waits do not."""
import time

from .budget_handle import BudgetHandle


class StageClock:
    def __init__(self, policy, *, clock=time.time):
        self.clock = clock
        self.original_deadline = policy['deadline_at']
        self.pending, self.excluded, self.wait_started = set(), 0., None
        self.budget = (BudgetHandle(policy['budget_path'], budget_id=policy['budget_id'],
                                   seconds=policy['time_budget']['stage_seconds'])
                       if policy.get('budget_path') else None)
        self.job_id = policy.get('budget_job_id')

    def admission(self, request_id, *, waiting, occurred_at=None):
        now = self.clock() if occurred_at is None else occurred_at
        if self.budget:
            return self.budget.admission(self.job_id, request_id, waiting=waiting, occurred_at=now)
        if waiting and request_id not in self.pending:
            if self.remaining() <= 0:
                return
            if not self.pending:
                self.wait_started = now
            self.pending.add(request_id)
        elif not waiting and request_id in self.pending:
            self.pending.remove(request_id)
            if not self.pending:
                self.excluded += now-self.wait_started
                self.wait_started = None

    @property
    def deadline(self):
        if self.budget:
            snapshot = self.budget.snapshot()
            if snapshot['remaining_seconds'] <= 0:
                return self.clock()
            return snapshot['effective_deadline_at'] or float('inf')
        return float('inf') if self.pending else self.original_deadline+self.excluded

    def remaining(self):
        if self.budget:
            return self.budget.snapshot()['remaining_seconds']
        at = self.wait_started if self.pending else self.clock()
        return max(0., self.original_deadline+self.excluded-at)
