"""Host storage for experiment artifacts; task /tmp mounts remain unchanged."""
from __future__ import annotations

import hashlib
import fcntl
import os
from pathlib import Path
import tempfile

DATA_ROOT = Path('/data-training/lyt')
OUTPUT_ROOT = DATA_ROOT / 'outputs'
RUNTIME_ROOT = OUTPUT_ROOT / '.runtime'
PROJECT_ROOT = Path(__file__).resolve().parents[2]


def output_path(value):
    """Redirect legacy new-output names, without silently splitting old runs."""
    path = Path(value).expanduser().absolute()
    resolved = path.resolve()
    if resolved.is_relative_to(OUTPUT_ROOT):
        return resolved
    legacy_data = DATA_ROOT / 'My_Project/outputs'
    if path.is_relative_to(legacy_data):
        return OUTPUT_ROOT / path.relative_to(legacy_data)
    if path.is_relative_to(DATA_ROOT):
        return OUTPUT_ROOT / path.relative_to(DATA_ROOT)
    legacy = PROJECT_ROOT / 'outputs'
    if path.is_relative_to(legacy):
        if path.exists():
            raise ValueError('Existing project output must be migrated with checksum verification before resuming: ' + str(path))
        return (OUTPUT_ROOT / path.relative_to(legacy)).resolve()
    raise ValueError('Experiment outputs must be under /data-training/lyt/outputs: ' + str(path))


def storage_environment(output):
    """Pure path resolution, also safe during plan/check and unit tests."""
    root = Path(output).resolve()
    # Real, short directories keep MPS sockets within the Unix address limit.
    # Kit caches belong to the experiment, never to this scratch directory.
    temporary = DATA_ROOT / 'outputs/.runtime/t' / hashlib.sha256(os.fsencode(root)).hexdigest()[:12]
    return {
        'ROBOLAB_EXPERIMENT_STORAGE_DIR': str(root),
        'ROBOLAB_ACTOR_ROOTS_DIR': str(root / 'runtime-storage/actor-roots'),
        'ROBOLAB_CODEX_RUNTIME_DIR': str(root / 'runtime-storage/codex'),
        'ROBOLAB_KIT_PORTABLE_ROOT': str(root / 'cache/kit'),
        'TMPDIR': str(temporary),
        'XDG_CACHE_HOME': str(root / 'cache'),
        'XDG_CONFIG_HOME': str(root / 'config'),
        'XDG_STATE_HOME': str(root / 'state'),
        'CUDA_CACHE_PATH': str(root / 'cache/cuda'),
        'OPTIX_CACHE_PATH': str(root / 'cache/optix'),
        'MPLCONFIGDIR': str(root / 'cache/matplotlib'),
        'TORCH_EXTENSIONS_DIR': str(root / 'cache/torch-extensions'),
        'TRITON_CACHE_DIR': str(root / 'cache/triton'),
        'NUMBA_CACHE_DIR': str(root / 'cache/numba'),
        'LYT_NAVIGATION_MAP_CACHE_DIR': str(root / 'navigation-cache'),
        'PYTHONDONTWRITEBYTECODE': '1',
    }


def prepare_storage(environment):
    """Materialize a resolved storage environment before starting children."""
    root = Path(environment['ROBOLAB_EXPERIMENT_STORAGE_DIR'])
    alias = Path(environment['TMPDIR'])
    if alias.is_symlink():
        raise ValueError('Experiment temporary directory is a symlink belonging to another run: ' + str(alias))
    alias.mkdir(parents=True, exist_ok=True)
    owner = alias / 'experiment.json'
    import json
    # Independent recovery launchers may prepare the same run concurrently.
    # Never expose a truncated owner record to another reader.
    with (alias / '.experiment.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if owner.exists():
            if json.loads(owner.read_text()).get('root') != str(root):
                raise ValueError('Experiment temporary directory belongs to another run: ' + str(alias))
        else:
            with tempfile.NamedTemporaryFile(mode='w', dir=alias, prefix='.experiment-', delete=False) as pending:
                pending.write(json.dumps({'root': str(root)}) + '\n')
            Path(pending.name).replace(owner)
    for key in ('ROBOLAB_ACTOR_ROOTS_DIR', 'ROBOLAB_CODEX_RUNTIME_DIR',
                'ROBOLAB_KIT_PORTABLE_ROOT',
                'XDG_CACHE_HOME', 'XDG_CONFIG_HOME', 'XDG_STATE_HOME',
                'CUDA_CACHE_PATH', 'OPTIX_CACHE_PATH', 'MPLCONFIGDIR', 'LYT_NAVIGATION_MAP_CACHE_DIR',
                'TORCH_EXTENSIONS_DIR', 'TRITON_CACHE_DIR', 'NUMBA_CACHE_DIR'):
        Path(environment[key]).mkdir(parents=True, exist_ok=True)
    # tempfile can cache /tmp before the launch environment has been applied.
    tempfile.tempdir = str(alias)
    return environment


def runtime_root(environment=None):
    env = os.environ if environment is None else environment
    return Path(env.get('ROBOLAB_EXPERIMENT_STORAGE_DIR', RUNTIME_ROOT))


def method_snapshot_allowed(package, project_root=PROJECT_ROOT):
    """Controller-selected frozen methods may live on the data filesystem."""
    package = Path(package).resolve()
    return (package.is_relative_to(DATA_ROOT)
            or package.is_relative_to(Path(project_root) / 'outputs'))
