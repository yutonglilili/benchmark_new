"""Generic native CaP-X code environment for ARX Lift2 tasks."""

from capx.envs.tasks.base import CodeExecutionEnvBase, _guard_trial_timeout
from capx.envs.timeouts import raise_if_trial_timed_out
from robolab.benchmark.policy_execution import PublicPolicyExecutionMixin


from robolab.eval.lift2_prompt import CAPX_CODE_PROMPT as PROMPT


class Lift2BehaviorCodeEnv(PublicPolicyExecutionMixin, CodeExecutionEnvBase):
    """High-level CaP-X environment for RoboLab/IsaacSim Lift2 tasks."""

    prompt = PROMPT
    oracle_code = None

    _check_policy_execution = staticmethod(raise_if_trial_timed_out)
    _policy_api_function = staticmethod(_guard_trial_timeout)

    def _init_exec_globals(self):
        if self.cfg.expose_backend_globals:
            # Explicit handwritten diagnostic mode; agent configs disable it.
            self.close_policy_process()
            return CodeExecutionEnvBase._init_exec_globals(self)
        return super()._init_exec_globals()

    def _exec_user_code(self, code):
        if self.cfg.expose_backend_globals:
            return CodeExecutionEnvBase._exec_user_code(self, code)
        return super()._exec_user_code(code)


__all__ = ["Lift2BehaviorCodeEnv"]
