"""Bounded text views and lossless files for privileged readings."""
import json
import math
import hashlib
import os
import shutil
from pathlib import Path
import tempfile

import numpy as np

from .types import PrivilegedDataError, Stamp, freeze

TEXT_LIMIT = 8192


def _pointer(path, key):
    return path + "/" + str(key).replace("~", "~0").replace("/", "~1")


def _scalar(value):
    if isinstance(value, np.generic):
        value = value.item()
    if isinstance(value, float) and not math.isfinite(value):
        return {"$float": str(value)}
    return value


def _summary(value, path, limit, offset, depth=0):
    if isinstance(value, np.ndarray):
        if value.size <= 32:
            return _summary(value.tolist(), path, limit, 0, depth)
        return {"kind": "array", "shape": list(value.shape), "dtype": str(value.dtype),
                "nbytes": value.nbytes, "data_path": path}
    if depth >= 12 and isinstance(value, (dict, tuple, list)):
        return {"kind": "container", "count": len(value), "data_path": path}
    if isinstance(value, dict):
        items = list(value.items())
        result = {k: _summary(v, _pointer(path, k), limit, offset, depth + 1)
                  for k, v in items[:max(limit, 16)]}
        if len(items) > max(limit, 16):
            result["$omitted_keys"] = {"count": len(items) - max(limit, 16), "data_path": path}
        return result
    if isinstance(value, (tuple, list)):
        # Small numeric vectors stay complete (pose, axis, force, AABB).
        if len(value) <= 32 and all(not isinstance(v, (dict, tuple, list, np.ndarray)) for v in value):
            return [_summary(v, _pointer(path, i), limit, 0, depth + 1) for i, v in enumerate(value)]
        start = offset if path in ("/meshes", "/shapes") else 0
        stop = min(start + limit, len(value))
        items = [_summary(value[i], _pointer(path, i), limit, offset, depth + 1)
                 for i in range(start, stop)]
        if start == 0 and stop == len(value):
            return items
        return {"kind": "collection", "count": len(value), "offset": start,
                "items": items, "next_offset": stop if stop < len(value) else None,
                "data_path": path}
    value = _scalar(value)
    if isinstance(value, str) and len(value) > 256:
        return {"kind": "string", "preview": value[:256], "length": len(value), "data_path": path}
    return value


def summarize(reading, *, max_chars=TEXT_LIMIT, max_items=8, offset=0, artifact=None):
    """JSON pointers address reading.data (or the saved manifest's data).

    Budget includes the entire JSON envelope, measured with json.dumps defaults.
    Pagination never truncates or changes the underlying numerical arrays.
    """
    if not isinstance(max_chars, int) or max_chars < 1024:
        raise ValueError("max_chars must be an integer >= 1024")
    if not isinstance(max_items, int) or max_items < 1 or not isinstance(offset, int) or offset < 0:
        raise ValueError("max_items must be positive and offset nonnegative")
    from dataclasses import asdict
    envelope = {"stamp": asdict(reading.stamp), "source": _summary(reading.source, "/source", 1, 0),
                "output": {"mode": "summary", "full_data": "reading.data", "max_chars": max_chars}}
    if artifact is not None:
        envelope["output"]["artifact"] = artifact
    while True:
        result = {"data": _summary(reading.data, "", max_items, offset), **envelope}
        if len(json.dumps(result, allow_nan=False)) <= max_chars:
            return result
        if max_items == 1:
            break
        max_items = max(1, max_items // 2)
    result = {"data": {"kind": "container", "data_path": "", "details_omitted": "text_budget"}, **envelope}
    if len(json.dumps(result, allow_nan=False)) > max_chars:
        raise PrivilegedDataError("output_limit", "reading metadata exceeds the requested text budget")
    return result


def save(reading, output_dir, *, array_cache=None, **summary_options):
    """Create a unique snapshot with an NPZ array archive and JSON manifest."""
    directory = Path(output_dir).resolve()
    directory.mkdir(parents=True, exist_ok=True)
    directory = Path(tempfile.mkdtemp(prefix="reading-", dir=directory))
    arrays = {}

    def encode(value):
        if isinstance(value, np.ndarray):
            key = f"a{len(arrays):06d}"
            arrays[key] = value
            return {"$array": key, "shape": list(value.shape), "dtype": str(value.dtype)}
        if isinstance(value, dict):
            return {k: encode(v) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [encode(v) for v in value]
        return _scalar(value)

    from dataclasses import asdict
    manifest = {"format": "ours_privileged_reading", "version": 1, "arrays_file": "arrays.npz",
                "data": encode(reading.data), "stamp": asdict(reading.stamp), "source": reading.source}
    payload = directory / "arrays.npz"
    identity = None
    if array_cache is not None:
        digest = hashlib.sha256()
        for name, value in arrays.items():
            if value.dtype.hasobject:
                raise PrivilegedDataError('unsupported_snapshot_array', 'object arrays cannot be cached as numerical evidence')
            digest.update(json.dumps([name, value.dtype.str, list(value.shape)]).encode())
            # Only detached, read-only owned arrays can use object memoization.
            # The memo belongs to one trusted recorder.finalize(), holds owners
            # alive, and is cleared before another trial. Mutable arrays rehash.
            memo = array_cache.setdefault("immutable_array_hashes", {})
            cached = memo.get(id(value))
            immutable = value.flags.owndata and not value.flags.writeable
            if immutable and cached is not None and cached[0] is value:
                block = cached[1]
            else:
                block_hash = hashlib.sha256()
                if value.size:
                    block_hash.update(memoryview(np.ascontiguousarray(value)).cast('B'))
                block = block_hash.digest()
                if immutable:
                    memo[id(value)] = (value, block)
            digest.update(block)
        identity = digest.hexdigest()
    from contextlib import nullcontext
    import threading
    lock = (array_cache.setdefault('archive_locks', {}).setdefault(identity, threading.Lock())
            if array_cache is not None else nullcontext())
    with lock:
        previous = array_cache.get(identity) if array_cache is not None else None
        if previous is not None and Path(previous).is_file():
            try:
                os.link(previous, payload)
            except OSError:
                shutil.copyfile(previous, payload)
        else:
            np.savez_compressed(payload, **arrays)
            if array_cache is not None:
                array_cache[identity] = payload
        if array_cache is not None:
            array_cache.setdefault('archive_identity_by_path', {})[str(payload)] = identity
    path = directory / "reading.json"
    path.write_text(json.dumps(manifest, allow_nan=False) + "\n")
    return summarize(reading, artifact={"manifest_path": str(path), "arrays_path": str(directory / "arrays.npz")},
                     **summary_options)


def load(manifest_path, *, manifest_bytes=None, arrays_bytes=None):
    """Restore a snapshot, including every array element, dtype and stamp."""
    from .types import Reading
    path = Path(manifest_path)
    manifest = json.loads(manifest_bytes) if manifest_bytes is not None else json.loads(path.read_text())
    if manifest.get("format") != "ours_privileged_reading" or manifest.get("version") != 1:
        raise PrivilegedDataError("invalid_snapshot", "unsupported reading manifest")
    import io
    with np.load(io.BytesIO(arrays_bytes) if arrays_bytes is not None else path.parent / manifest["arrays_file"], allow_pickle=False) as arrays:
        def decode(value):
            if isinstance(value, dict):
                if "$array" in value:
                    array = arrays[value["$array"]]
                    if list(array.shape) != value["shape"] or str(array.dtype) != value["dtype"]:
                        raise PrivilegedDataError("invalid_snapshot", "array metadata mismatch")
                    return array
                if set(value) == {"$float"}:
                    return float(value["$float"])
                return {k: decode(v) for k, v in value.items()}
            if isinstance(value, list):
                return [decode(v) for v in value]
            return value
        data = freeze(decode(manifest["data"]))
    return Reading(data, Stamp(**manifest["stamp"]), manifest["source"])
