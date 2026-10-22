import importlib.util
from pathlib import Path

import pytest


SOURCE = Path(__file__).resolve().parents[2] / 'policies/cap-x/capx/envs/timeouts.py'


def load_budget():
    spec = importlib.util.spec_from_file_location('isolated_capx_timeouts', SOURCE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.TRIAL_TIMEOUT_SECONDS


def test_default_and_explicit_timeout(monkeypatch):
    monkeypatch.delenv('CAPX_TRIAL_TIMEOUT_SECONDS', raising=False)
    assert load_budget() == 1500
    monkeypatch.setenv('CAPX_TRIAL_TIMEOUT_SECONDS', '1000')
    assert load_budget() == 1000


def test_invalid_timeout(monkeypatch):
    monkeypatch.setenv('CAPX_TRIAL_TIMEOUT_SECONDS', '0')
    with pytest.raises(ValueError, match='positive'):
        load_budget()


def test_watchdog_rearm_uses_shared_budget():
    import ast
    module = ast.parse(SOURCE.with_name('trial.py').read_text())
    arms = [n for n in ast.walk(module) if isinstance(n, ast.Call)
            and isinstance(n.func, ast.Attribute) and n.func.attr == 'alarm']
    assert any(isinstance(n.args[0], ast.Name)
               and n.args[0].id == 'TRIAL_TIMEOUT_SECONDS' for n in arms)
    assert not any(isinstance(n.args[0], ast.Constant)
                   and n.args[0].value == 1000 for n in arms)
