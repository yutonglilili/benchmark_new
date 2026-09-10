from __future__ import annotations

from pathlib import Path
import sys

import pytest


ROOT = Path(__file__).resolve().parents[1]
ASPIRE_ROOT = ROOT / "policies/ASPIRE"
if str(ASPIRE_ROOT) not in sys.path:
    sys.path.insert(0, str(ASPIRE_ROOT))

from aspire.sim.cap.envs.tasks.base import _policy_builtins, _policy_import


@pytest.mark.parametrize(
    "module",
    ("os", "sys", "subprocess", "socket", "pathlib", "requests", "urllib.request"),
)
def test_policy_import_blocks_filesystem_process_and_network_modules(module: str):
    with pytest.raises(ImportError, match="blocked"):
        _policy_import(module)


def test_policy_builtins_remove_direct_io_and_dynamic_execution():
    namespace = _policy_builtins()
    assert {
        "open", "input", "eval", "exec", "compile", "globals", "locals", "vars"
    }.isdisjoint(namespace)
    assert namespace["len"]([1, 2]) == 2


def test_policy_import_keeps_numerical_modules_available():
    numpy = _policy_import("numpy")
    assert numpy.asarray([1, 2]).tolist() == [1, 2]
