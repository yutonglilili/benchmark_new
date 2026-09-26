"""ASPIRE high-level code environment for project-owned Lift2 tasks."""

from aspire.sim.cap.envs.tasks.base import CodeExecutionEnvBase


PROMPT = """
You control an ARX Lift2 mobile dual-arm robot. Complete the task by using only
the functions documented below. The functions are already imported into the
execution namespace. Import numpy, scipy, OpenCV, or other Python libraries
explicitly if you need them. Tool calls can fail, so inspect their documented
return values and use bounded retries or an alternative exposed tool. Return
only executable Python code without Markdown code fences.
"""


class Lift2CodeEnv(CodeExecutionEnvBase):
    """Native ASPIRE code-execution environment over a Lift2 low-level env."""

    prompt = PROMPT
    oracle_code = None


__all__ = ["Lift2CodeEnv"]
