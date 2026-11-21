"""Method-independent startup settings for native Lift2 evaluation."""
from functools import lru_cache
import json
import os
import time


NUMERIC_ENVIRONMENT = {
    'OMP_NUM_THREADS': '1',
    'OPENBLAS_NUM_THREADS': '1',
    'MKL_NUM_THREADS': '1',
    'NUMEXPR_NUM_THREADS': '1',
    'PYTHONHASHSEED': '0',
    # Isaac Kit/TBB otherwise sizes native pools from the host CPU count for
    # every resident evaluator.  That multiplies into thousands of threads
    # when several workers run concurrently and leaves the host scheduler
    # saturated.  Keep native pools bounded per evaluator; explicit Kit args
    # below apply the same cap to pools created after startup.
    'PXR_WORK_THREAD_LIMIT': '4',
}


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
