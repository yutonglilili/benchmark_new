"""Canonical model-side defaults for active benchmark runs.

The Qwen serving path receives an explicit thinking budget because an effort
label alone does not make every OpenAI-compatible backend choose the same
budget.  Keeping these values together prevents a launcher fallback from
silently restoring the old medium-sized output reservation.
"""

QWEN_LOW_REASONING_EFFORT = "low"
QWEN_LOW_THINKING_BUDGET = 4096
# Total response capacity is kept at the existing 20480 so lowering the
# thinking budget cannot reduce the space available for code delivery.
QWEN_LOW_MAX_TOKENS = 20480
QWEN_LOW_CLOSEOUT_THINKING_BUDGET = 4096
QWEN_COMPACTION_MAX_TOKENS = 14336

