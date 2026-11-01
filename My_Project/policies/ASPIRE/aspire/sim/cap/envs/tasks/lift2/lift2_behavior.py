"""ASPIRE high-level code environment for project-owned Lift2 tasks."""

from aspire.sim.cap.envs.tasks.base import CodeExecutionEnvBase
from robolab.benchmark.policy_execution import PublicPolicyExecutionMixin
from robolab.eval.lift2_prompt import ASPIRE_CODE_PROMPT as PROMPT


class Lift2CodeEnv(PublicPolicyExecutionMixin, CodeExecutionEnvBase):
    """Native ASPIRE code-execution environment over a Lift2 low-level env."""

    prompt = PROMPT
    oracle_code = None

    def request_policy_timeout(self):
        # An asynchronous SIGINT can land inside Kit's event loop and be
        # swallowed there. The isolated Python process and synchronous physics
        # boundaries both poll this event, outside Kit's callbacks.
        self.policy_timeout_event.set()
        policy = getattr(self, '_policy_process', None)
        process = getattr(policy, 'process', None)
        if process is not None and process.poll() is None:
            # Stop submitted Python immediately; leave the simulator/artifact
            # writer alive to unwind the current API call and save the trial.
            try:
                process.terminate()
            except ProcessLookupError:
                pass

    def _check_policy_execution(self):
        self._raise_if_policy_timed_out()

    def step(self, action):
        try:
            return super().step(action)
        finally:
            # Trial code has no later turn. Interactive diagnostics call
            # _exec_user_code directly and retain their interpreter instead.
            self.close_policy_process()



__all__ = ["Lift2CodeEnv"]
