"""Evaluation carries public packages without merging developer scratch."""
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from policies.ours.artifacts import seal_bundle, read_json
from policies.ours.config import resolve_method
from policies.ours.simulation import OursTrialExecutor
from robolab.benchmark.aspire_execution import TrialExecutor
from robolab.benchmark.readonly_evidence import bind_task_tmp, task_tmp_root
from .helpers import package


def fixture(tmp_path):
    task = tmp_path/'task'; workspace = task/'actors/actor/workspace'
    for name in ('inputs', 'outputs', 'evidence'):
        (workspace/name).mkdir(parents=True)
    native = task/'tmp'; native.mkdir()
    scratch = task/'actor-tmp'; bind_task_tmp(workspace, scratch)
    (scratch/'teacher-secret.txt').write_text('TEACHER_CANARY')
    (native/'public-state.txt').write_text('PUBLIC_REPLAY_DATA')
    source = workspace/'outputs/base'; package(source)
    bundle = seal_bundle(source, task/'bundles/base', resolve_method({'inner_mode':'privileged'}))
    program = native/'aspire-program-fixture';program.mkdir()
    (program/'inputs').symlink_to(task/'bundles/base/workspace/inputs', target_is_directory=True)
    executor = OursTrialExecutor.__new__(OursTrialExecutor)
    executor.config = {'ours': {'inner_mode':'privileged'}}
    executor.task_tmp, executor.workspace = native, workspace
    executor.evaluation_reference_workspaces = ()
    executor.evaluation_tmp_lock = threading.Lock()
    return executor, task, workspace, native, scratch, bundle


def test_original_mismatch_is_reproduced_and_new_scope_preserves_role_isolation(tmp_path):
    executor, task, workspace, native, scratch, bundle = fixture(tmp_path)
    with pytest.raises(ValueError, match='same task /tmp'):
        TrialExecutor._evaluation_tmp(executor, task/'old-evaluation')
    evaluated = executor._evaluation_tmp(task/'validation')
    assert (evaluated/'public-state.txt').read_text() == 'PUBLIC_REPLAY_DATA'
    assert not list(evaluated.rglob('teacher-secret.txt'))
    assert task_tmp_root(workspace) == scratch
    assert task_tmp_root(task/'evaluation-references/workspace') == native
    frozen = task/'bundles/base/workspace'
    assert not list(frozen.rglob('teacher-secret.txt'))
    assert not list((frozen/'inputs').iterdir())
    (evaluated/'public-state.txt').write_text('EVALUATION_WRITE')
    assert (native/'public-state.txt').read_text() == 'PUBLIC_REPLAY_DATA'
    assert (scratch/'teacher-secret.txt').read_text() == 'TEACHER_CANARY'


def test_concurrent_evaluation_copy_does_not_mutate_executor_workspace(tmp_path):
    executor, task, workspace, *_ = fixture(tmp_path)
    with ThreadPoolExecutor(max_workers=4) as workers:
        roots = list(workers.map(executor._evaluation_tmp, [task/'validation']*4))
    assert len(set(roots)) == 1 and executor.workspace == workspace
    assert (roots[0]/'public-state.txt').read_text() == 'PUBLIC_REPLAY_DATA'


def test_an_unsealed_or_redirected_workspace_cannot_become_an_evaluation_reference(tmp_path):
    executor, task, workspace, native, scratch, bundle = fixture(tmp_path)
    context = task/'bundles/base/code.py.context.json'
    value = read_json(context);value['working_directory'] = str(scratch)
    context.chmod(0o644);context.write_text(__import__('json').dumps(value))
    with pytest.raises(ValueError, match='own frozen workspace'):
        executor._evaluation_tmp(task/'validation')
