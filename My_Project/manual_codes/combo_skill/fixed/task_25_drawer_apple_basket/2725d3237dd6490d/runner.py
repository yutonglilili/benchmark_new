"""Execute the combo oracle installed by the real Isaac manual harness."""
import importlib.util
import os
from pathlib import Path
import sys

ROOT = Path(os.environ.get('ROBOLAB_MANUAL_PROJECT_ROOT', str(Path(__file__).resolve().parents[2])))
_POLICY = None


def _task_module(stem):
    name = 'manual_combo_' + stem
    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(name, ROOT/'robolab/tasks/combo_skill_tasks'/f'{stem}.py')
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
    return sys.modules[name]


def run(stem, namespace):
    if _POLICY is None:
        raise RuntimeError('Combo manual requires --oracle; no external perception/model calls are used.')
    return _POLICY.run()
