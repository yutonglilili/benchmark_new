"""Copied into each frozen policy as ours_runtime.py; no simulator imports.

Tool traces are public policy data, not evaluator truth. Unsupported handles
make a call non-replayable; recording failure must not change robot behavior.
"""
import base64
import functools
import io
import json
import math
from pathlib import Path
import random
import time
import sys


def encode(value):
    import numpy as np
    if value is None or type(value) in (str, bool, int):
        return value
    if isinstance(value, np.bool_):
        return bool(value)
    if isinstance(value, (float, np.floating)):
        return float(value) if math.isfinite(value) else {'__ours_type__': 'float', 'value': str(value)}
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, np.ndarray):
        if value.dtype.hasobject:
            raise TypeError('object arrays are not replayable')
        stream = io.BytesIO()
        np.save(stream, value, allow_pickle=False)
        return {'__ours_type__': 'ndarray', 'npy': base64.b64encode(stream.getvalue()).decode('ascii')}
    if type(value) in (list, tuple):
        return {'__ours_type__': type(value).__name__, 'items': [encode(v) for v in value]}
    if isinstance(value, dict) and all(isinstance(k, str) for k in value):
        return {'__ours_type__': 'dict', 'items': {k: encode(v) for k, v in value.items()}}
    if type(value).__module__.startswith('open3d') and type(value).__name__ == 'PointCloud':
        return {'__ours_type__': 'pointcloud', **{key: encode(np.asarray(getattr(value, key)))
                for key in ('points', 'colors', 'normals')}}
    if type(value).__module__.startswith('open3d') and type(value).__name__ == 'OrientedBoundingBox':
        return {'__ours_type__': 'oriented_box', **{key: encode(np.asarray(getattr(value, key)))
                for key in ('center', 'R', 'extent', 'color')}}
    raise TypeError(f'unsupported replay type: {type(value).__name__}')


def decode(value):
    if not isinstance(value, dict):
        return value
    kind = value.get('__ours_type__')
    if kind == 'ndarray':
        import numpy as np
        return np.load(io.BytesIO(base64.b64decode(value['npy'], validate=True)), allow_pickle=False)
    if kind == 'pointcloud':
        import open3d as o3d
        cloud = o3d.geometry.PointCloud()
        for key in ('points', 'colors', 'normals'):
            setattr(cloud, key, o3d.utility.Vector3dVector(decode(value[key])))
        return cloud
    if kind == 'oriented_box':
        import open3d as o3d
        box = o3d.geometry.OrientedBoundingBox(decode(value['center']), decode(value['R']), decode(value['extent']))
        box.color = decode(value['color'])
        return box
    if kind == 'dict':
        return {k: decode(v) for k, v in value['items'].items()}
    if kind in ('list', 'tuple'):
        items = [decode(v) for v in value['items']]
        return tuple(items) if kind == 'tuple' else items
    if kind == 'float':
        return float(value['value'])
    raise ValueError('unrecognized Ours replay value')


# One recorder is shared by every tool in the execution, including repeated imports.
_STATE = None


def configure(*, max_bytes=32 * 1024 * 1024, max_calls=256, privileged_boundaries=False):
    global _STATE
    import uuid
    _MODULES.clear()
    _STATE = {'schema_version': 3, 'execution_nonce': uuid.uuid4().hex,
              'total_calls': 0, 'tools': {}, 'complete': False, 'recording_errors': [],
              'max_bytes': max_bytes, 'max_calls': max_calls, 'privileged_boundaries': privileged_boundaries}
    _save_summary()


def _write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(value, allow_nan=False))
    temp.replace(path)


def _save_summary():
    try:
        _write(Path('outputs/ours_trace/summary.json'), _STATE)
    except Exception as exc:
        _STATE['recording_errors'].append(type(exc).__name__)


def _policy_frames():
    """Public call provenance only: no locals, host filenames or evaluator frames."""
    found = []
    frame = None
    try:
        frame = sys._getframe(1)
        for _ in range(32):
            if frame is None or len(found) >= 8:
                break
            if frame.f_code.co_filename == 'policy.py':
                found.append({'function': frame.f_code.co_name, 'line': frame.f_lineno})
            frame = frame.f_back
    except (AttributeError, ValueError, RuntimeError):
        pass
    finally:
        del frame
    return found


def finish():
    if _STATE is not None:
        _STATE['complete'] = True
        _save_summary()


def traced(function, *, tool_id='t001', call_site_id='default', max_bytes=32 * 1024 * 1024, max_calls=256):
    @functools.wraps(function)
    def invoke(inputs):
        if _STATE is None:
            configure(max_bytes=max_bytes, max_calls=max_calls)
        _STATE['total_calls'] += 1
        sequence = _STATE['total_calls']
        stats = _STATE['tools'].setdefault(tool_id, {'total': 0, 'captured': 0, 'sites': {}})
        stats['total'] += 1
        stats['sites'][call_site_id] = stats['sites'].get(call_site_id, 0) + 1
        record = {'schema_version': 3, 'tool_id': tool_id, 'call_site_id': call_site_id,
                  'call_id': f"{_STATE['execution_nonce']}/{sequence}", 'call': sequence,
                  'input_replayable': False, 'output_replayable': False, 'started_at': time.time()}
        record['caller_frames'] = _policy_frames()
        path = Path('outputs/ours_trace/calls') / tool_id / f'{sequence:08d}.json'
        capture = stats['captured'] < _STATE['max_calls']
        try:
            import numpy as np
            if capture:
                record.update(inputs=encode(inputs), random_state=encode(random.getstate()),
                              numpy_state=encode(np.random.get_state()), input_replayable=True)
            else:
                record['recording_error'] = 'capture limit exceeded'
            _write(path, record)
        except Exception as exc:
            record['recording_error'] = f'{type(exc).__name__}: {exc}'
        _save_summary()
        began = time.monotonic()
        def boundary(phase):
            if _STATE.get('privileged_boundaries'):
                # One-way event; no privileged response reaches the interpreter.
                print('__OURS_FACT_BOUNDARY__=' + json.dumps({
                    'call_id': record['call_id'], 'tool_id': tool_id,
                    'call_site_id': call_site_id, 'phase': phase}), flush=True)
        boundary('before')
        try:
            result = function(inputs)
            try:
                if capture:
                    record.update(output=encode(result), output_replayable=True)
            except Exception as exc:
                record['recording_error'] = f'{type(exc).__name__}: {exc}'
            return result
        except Exception as exc:
            record['tool_error'] = f'{type(exc).__name__}: {exc}'
            raise
        finally:
            boundary('after')
            try:
                record['seconds'] = time.monotonic() - began
                if len(json.dumps(record).encode()) > _STATE['max_bytes']:
                    record = {k: v for k, v in record.items() if k not in ('inputs', 'output', 'random_state', 'numpy_state')}
                    record.update(input_replayable=False, output_replayable=False, recording_error='trace size limit exceeded')
                if record['input_replayable'] and record['output_replayable']:
                    stats['captured'] += 1
                _write(path, record)
            except Exception as exc:
                _STATE['recording_errors'].append(type(exc).__name__)
            _save_summary()
    return invoke


_MODULES = {}


def call_tool(tool_id, inputs, *, call_site_id):
    import importlib.util
    root = Path(__file__).resolve().parent
    registry = json.loads((root / 'registry.json').read_text())['tools']
    if tool_id not in registry or call_site_id not in registry[tool_id]['call_sites']:
        raise ValueError('unregistered tool or call site')
    if tool_id not in _MODULES:
        spec = importlib.util.spec_from_file_location('_ours_' + tool_id, root / 'tools' / (tool_id + '.py'))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _MODULES[tool_id] = module
    return traced(_MODULES[tool_id].run, tool_id=tool_id, call_site_id=call_site_id)(inputs)
