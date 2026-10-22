from pathlib import Path

from policies.ours.simulation import OursTrialExecutor
from policies.aspire_family.persistent_evaluate import parse_frozen_command, evaluator_args
from policies.aspire_family.evaluate import _app_launcher_namespace
from robolab.benchmark.unified import ROOT, resolve


def test_shared_headless_settings_reach_ours_without_a_special_executor(tmp_path):
    config = resolve(ROOT/'configs/benchmark/default.yaml', 'ours')
    code = tmp_path/'code.py'; code.write_text('pass\n')
    executor = OursTrialExecutor(config, config['selected_tasks'][0], [0],
        task_tmp=tmp_path/'scratch', workspace=tmp_path)
    try:
        command = executor._command(code, 1, tmp_path/'run', 'ours_development', False)
        frozen, passthrough = parse_frozen_command(command)
        args = evaluator_args(frozen, passthrough)
        assert '--/app/extensions/fsWatcherEnabled=false' in _app_launcher_namespace(args).kit_args
        assert '--/app/extensions/pathStatCacheEnabled=false' in _app_launcher_namespace(args).kit_args
        assert not any('fsWatcherEnabled' in value for value in command)
    finally:
        executor.close()
