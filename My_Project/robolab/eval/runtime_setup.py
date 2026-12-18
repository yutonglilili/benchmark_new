"""Method-independent startup settings for native Lift2 evaluation."""
from functools import lru_cache
from contextlib import contextmanager
import json
import os
import signal
import time


NUMERIC_ENVIRONMENT = {
    'OMP_NUM_THREADS': '1',
    'OPENBLAS_NUM_THREADS': '1',
    'MKL_NUM_THREADS': '1',
    'NUMEXPR_NUM_THREADS': '1',
    'OPENCV_FOR_THREADS_NUM': '1',
    'PYTHONHASHSEED': '0',
    # Isaac Kit/TBB otherwise sizes native pools from the host CPU count for
    # every resident evaluator.  That multiplies into thousands of threads
    # when several workers run concurrently and leaves the host scheduler
    # saturated.  Keep native pools bounded per evaluator; explicit Kit args
    # below apply the same cap to pools created after startup.
    'PXR_WORK_THREAD_LIMIT': '4',
}


@contextmanager
def evaluation_app_startup():
    """Apply the native thread contract across SimulationApp initialization.

    Call only after entering the resident's namespaces. Sim 5 overwrites
    OPENBLAS/PXR from its default limit_cpu_threads before loading extensions;
    Kit command-line overrides alone do not constrain those numerical pools.
    """
    os.environ.update(NUMERIC_ENVIRONMENT)
    import numpy  # Initialize BLAS under its own one-thread contract first.
    import torch
    if torch.get_num_interop_threads() > 1:
        torch.set_num_interop_threads(1)
    from isaacsim import SimulationApp

    defaults = SimulationApp.DEFAULT_LAUNCHER_CONFIG
    # The evaluator owns cancellation and writer cleanup. SDK handlers shut
    # down/unload Kit directly from a signal callback, bypassing that owner.
    handlers = {sig: signal.getsignal(sig) for sig in (signal.SIGINT, signal.SIGTERM)}
    SimulationApp.DEFAULT_LAUNCHER_CONFIG = dict(
        defaults, limit_cpu_threads=int(NUMERIC_ENVIRONMENT['PXR_WORK_THREAD_LIMIT']))
    try:
        yield
    finally:
        SimulationApp.DEFAULT_LAUNCHER_CONFIG = defaults
        os.environ.update(NUMERIC_ENVIRONMENT)
        for sig, handler in handlers.items():
            signal.signal(sig, handler)


@lru_cache(maxsize=1)
def _kit_worker_root(portable):
    # Kit outlives AppLauncher construction. Keep the descriptor alive until
    # process exit so a replacement worker cannot open an active database.
    from robolab.benchmark.storage import acquire_kit_cache
    return acquire_kit_cache(portable)


def evaluation_kit_args(existing: str = '') -> str:
    """Disable Kit bookkeeping that retains closed scenes or watches outputs."""
    args = (existing + ' --/app/extensions/pathStatCacheEnabled=false'
            + ' --/app/extensions/fsWatcherEnabled=false').strip()
    # Bound Kit tasking and TBB pools per resident process.  Do not duplicate
    # user-supplied settings when a diagnostic run intentionally overrides it.
    if '/plugins/carb.tasking.plugin/threadCount=' not in args:
        args += ' --/plugins/carb.tasking.plugin/threadCount=4'
    if '/plugins/omni.tbb.globalcontrol/maxThreadCount=' not in args:
        args += ' --/plugins/omni.tbb.globalcontrol/maxThreadCount=4'
    # Isaac Sim 5 otherwise uses portable caches under its installed package,
    # independently of TMPDIR/XDG. AppLauncher forwards these tokens to Kit.
    portable = os.environ.get('ROBOLAB_KIT_PORTABLE_ROOT')
    if portable and '--portable-root' not in existing:
        if os.environ.get('ROBOLAB_BENCHMARK_ENTRY') == '1':
            portable, _lease = _kit_worker_root(portable)
        args += ' --portable-root ' + portable
    return args


@lru_cache(maxsize=1)
def navigation_footprint_model():
    """Load both fixed robot collision models once, outside policy execution.

    These contain robot geometry only. Scene occupancy and joint-dependent
    footprints remain runtime/episode-local, just as in lazy navigation.
    """
    from robolab.agent_tools.tools.navigation import _lift2_footprint_model
    from robolab.core.navigation.agent_tool.footprint import Lift2FootprintModel
    started = time.monotonic()
    _lift2_footprint_model()
    model = Lift2FootprintModel()
    print('[LIFT2_NAVIGATION_WARMUP] ' + json.dumps({
        'seconds': time.monotonic() - started,
        'scope': 'fixed_robot_collision_models_before_policy_budget'}), flush=True)
    return model
