"""Ours-only, read-only simulator facts. Never installed in the public tool pool."""

from .scene import PrivilegedScene
from .types import PrivilegedDataError, Reading

__all__ = ["PrivilegedScene", "PrivilegedDataError", "Reading"]
