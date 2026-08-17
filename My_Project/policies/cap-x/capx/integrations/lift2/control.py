"""Compatibility imports for the project-owned Lift2 tool-pool adapter.

This module intentionally contains no robot, perception, planning, or simulator
logic. New evaluation configs register ``Lift2ToolPoolApi`` directly.
"""

from policies.capx_family.tool_adapter import Lift2ToolPoolApi

__all__ = ["Lift2ToolPoolApi"]
