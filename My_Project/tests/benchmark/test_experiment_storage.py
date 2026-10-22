"""Storage must follow a run across host launch, cached imports and scratch."""
import os
from pathlib import Path

import pytest

from robolab.benchmark import storage


def test_legacy_new_output_redirects_but_existing_unmigrated_run_is_not_split(tmp_path, monkeypatch):
    project = tmp_path / 'project'
    project.mkdir()
    monkeypatch.setattr(storage, 'PROJECT_ROOT', project)
    monkeypatch.setattr(storage, 'DATA_ROOT', tmp_path / 'disk')
    monkeypatch.setattr(storage, 'OUTPUT_ROOT', tmp_path / 'disk/outputs')
    assert storage.output_path(project/'outputs/new') == tmp_path/'disk/outputs/new'
    old = project/'outputs/old'; old.mkdir(parents=True)
    with pytest.raises(ValueError, match='checksum verification'):
        storage.output_path(old)
    target = tmp_path/'disk/outputs/migrated'; target.mkdir(parents=True)
    (project/'outputs/migrated').symlink_to(target, target_is_directory=True)
    assert storage.output_path(project/'outputs/migrated') == target
    with pytest.raises(ValueError, match='/data-training/lyt'):
        storage.output_path(tmp_path/'outside')


def test_run_paths_reach_sandboxes_and_implicit_scratch_without_using_home(tmp_path, monkeypatch):
    from robolab.benchmark.workspace_tools import _sandbox_directory
    from robolab.benchmark.readonly_evidence import task_tmp_root, bind_task_tmp
    run = tmp_path/'experiment'
    monkeypatch.setattr(storage, 'DATA_ROOT', tmp_path)
    values = storage.storage_environment(run)
    assert not run.exists()  # Planning never creates a run.
    for key, value in values.items():
        monkeypatch.setenv(key, value)
    import tempfile
    monkeypatch.setattr(tempfile, 'tempdir', None)
    storage.prepare_storage(values)
    # OptiX has its own default on /var/tmp and ignores XDG/Kit cache routing.
    assert Path(values['OPTIX_CACHE_PATH']).is_relative_to(run)
    assert Path(values['OPTIX_CACHE_PATH']).is_dir()
    assert Path(values['TMPDIR']).is_relative_to(tmp_path/'outputs/.runtime/t')
    assert not Path(values['TMPDIR']).is_symlink()
    workspace = run/'actor'; workspace.mkdir()
    implicit = task_tmp_root(workspace)
    assert implicit.is_relative_to(run)
    with _sandbox_directory() as sandbox:
        assert Path(sandbox).is_relative_to(run/'runtime-storage/actor-roots')
    bound = run/'task/tmp'
    bind_task_tmp(workspace, bound)
    assert task_tmp_root(workspace) == bound
    # Never rebind the explicit scope of a resident that is already running.
    monkeypatch.setenv('ROBOLAB_EXPERIMENT_STORAGE_DIR', str(tmp_path/'second'))
    assert task_tmp_root(workspace) == bound


def test_temporary_alias_collision_never_overwrites_another_experiment(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, 'DATA_ROOT', tmp_path)
    values = storage.storage_environment(tmp_path/'new')
    Path(values['TMPDIR']).parent.mkdir(parents=True, exist_ok=True)
    Path(values['TMPDIR']).symlink_to(tmp_path/'someone-else', target_is_directory=True)
    with pytest.raises(ValueError, match='another run'):
        storage.prepare_storage(values)


def test_codex_home_root_resolves_per_run_even_after_module_import(tmp_path, monkeypatch):
    from robolab.benchmark.codex_cli_agent import _codex_runtime_root
    first = storage.storage_environment(tmp_path/'first')
    second = storage.storage_environment(tmp_path/'second')
    assert _codex_runtime_root(first) != _codex_runtime_root(second)
    assert _codex_runtime_root(second).is_relative_to(tmp_path/'second')


def test_data_disk_method_snapshots_are_allowed_without_accepting_arbitrary_home_code():
    assert storage.method_snapshot_allowed('/data-training/lyt/ours_model_backends/run/codex/runtime/policies/ours')
    assert not storage.method_snapshot_allowed('/home/lyt/unrelated/policies/ours')


def test_real_temporary_prefix_stays_short_for_deep_experiment_paths():
    env = storage.storage_environment('/data-training/lyt/' + 'long-name/' * 30)
    assert len(env['TMPDIR']) < 64


def test_isaac_portable_paths_do_not_fall_back_to_installed_package_cache(monkeypatch):
    from robolab.eval.runtime_setup import evaluation_kit_args
    env = storage.storage_environment('/data-training/lyt/example-run')
    monkeypatch.setenv('ROBOLAB_KIT_PORTABLE_ROOT', env['ROBOLAB_KIT_PORTABLE_ROOT'])
    args = evaluation_kit_args('--/app/custom=true').split()
    index = args.index('--portable-root')
    assert args[index + 1] == '/data-training/lyt/example-run/cache/kit'
    assert '--/app/custom=true' in args
    assert evaluation_kit_args('--portable-root /chosen').count('--portable-root') == 1


def test_data_root_outputs_are_redirected_to_unified_root(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, 'DATA_ROOT', tmp_path/'disk')
    monkeypatch.setattr(storage, 'OUTPUT_ROOT', tmp_path/'disk/outputs')
    assert storage.output_path(tmp_path/'disk/new-run') == tmp_path/'disk/outputs/new-run'


def test_real_scratch_owner_cannot_be_rebound(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, 'DATA_ROOT', tmp_path)
    values = storage.storage_environment(tmp_path/'one')
    import tempfile
    monkeypatch.setattr(tempfile, 'tempdir', None)
    storage.prepare_storage(values)
    values['ROBOLAB_EXPERIMENT_STORAGE_DIR'] = str(tmp_path/'another')
    with pytest.raises(ValueError, match='another run'):
        storage.prepare_storage(values)
