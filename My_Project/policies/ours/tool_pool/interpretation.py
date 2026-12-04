"""Content revision of formal effect interpretation, independent of physical execution."""
import hashlib
from pathlib import Path
from .storage import identity, read_json

ROOT = Path(__file__).resolve().parents[3]
DEPENDENCIES = (
    "policies/ours/tool_pool/interpretation.py",
    "policies/ours/tool_pool/effects.py", "policies/ours/tool_pool/facts.py",
    "policies/ours/tool_pool/reference_core.py", "policies/ours/tool_pool/reference_bindings.py",
    "policies/ours/tool_pool/scene_entity_names.json", "policies/ours/tool_pool/ours_critic_api.py",
    "policies/ours/tool_pool/critic_math.py", "policies/ours/tool_pool/scoring_core.py",
    "policies/ours/tool_pool/validation.py",
    "policies/ours/tool_pool/delivery.py", "policies/ours/tool_pool/dependency_core.py", "policies/ours/tool_pool/records.py",
    "policies/ours/tool_pool/monitor.py", "policies/ours/tool_pool/storage.py",
    "policies/ours/tool_pool/call_core.py", "policies/ours/tool_pool/sandbox.py", "policies/ours/tool_pool/worker.py",
    "policies/ours/tool_pool/historical_ik.py", "policies/ours/runtime.py",
    "policies/ours/tool_pool/runtime_public.py", "policies/ours/tool_pool/ours_public_api.py",
    "policies/ours/pose_api.py", "policies/ours/inner/measurements.py",
    "policies/ours/privileged/output.py", "policies/ours/privileged/types.py",
    "robolab/core/motion/lift2_model.py",
)


def interpretation_revision(root=ROOT):
    from importlib.metadata import version
    return identity(dict(sources={name: hashlib.sha256((root / name).read_bytes()).hexdigest()
                                  for name in DEPENDENCIES},
                         libraries={name: version(name) for name in ("numpy", "scipy", "yourdfpy", "trimesh")}))


def check_waves(root, prior=()):
    revision = interpretation_revision()
    paths = [root / "wave_00.json", *sorted(root.glob("outer_*/wave.json"))]
    for path in paths:
        if path.is_file() and read_json(path).get("interpretation_revision") != revision:
            raise RuntimeError("incompatible effect interpretation in sealed wave: " + str(path)
                               + "; use its original runtime; no historical migration is performed")
        if path.is_file():validate_wave(read_json(path))
    for wave in prior:
        if wave.get("interpretation_revision") != revision:
            raise RuntimeError("incompatible effect interpretation in inherited waves")
        validate_wave(wave)
    return revision


def validate_wave(wave):
    from .execution import load_trace
    seen={}
    for row in wave['rows']:
        if 'execution_record' not in row:raise RuntimeError('wave lacks original accepted evidence; use original runtime')
        signature=[row['execution_record'],row['seed'],row['task_outcome']]
        if row['execution_id'] in seen:
            if seen[row['execution_id']]!=signature:raise RuntimeError('conflicting physical execution evidence')
            continue
        seen[row['execution_id']]=signature
        load_trace(row)
