"""Lossless public RPC value codec for replay workers and checkpoints."""

import base64
import io
import math


def encode(value):
    import numpy as np

    if value is None or type(value) in (str, bool, int):
        return value
    if isinstance(value, bytes):
        return {"__ours_type__": "bytes", "data": base64.b64encode(value).decode("ascii")}
    if isinstance(value, np.bool_):
        return bool(value)
    if isinstance(value, (float, np.floating)):
        return float(value) if math.isfinite(value) else {"__ours_type__": "float", "value": str(value)}
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, np.ndarray):
        if value.dtype.hasobject:
            raise TypeError("object arrays are not replayable")
        stream = io.BytesIO()
        np.save(stream, value, allow_pickle=False)
        return {"__ours_type__": "ndarray", "npy": base64.b64encode(stream.getvalue()).decode("ascii")}
    if type(value) in (list, tuple):
        return {"__ours_type__": type(value).__name__, "items": [encode(v) for v in value]}
    if isinstance(value, dict) and all(isinstance(k, str) for k in value):
        return {"__ours_type__": "dict", "items": {k: encode(v) for k, v in value.items()}}
    if type(value).__module__.startswith("open3d") and type(value).__name__ == "PointCloud":
        return {
            "__ours_type__": "pointcloud",
            **{key: encode(np.asarray(getattr(value, key))) for key in ("points", "colors", "normals")},
        }
    if type(value).__module__.startswith("open3d") and type(value).__name__ == "OrientedBoundingBox":
        return {
            "__ours_type__": "oriented_box",
            **{key: encode(np.asarray(getattr(value, key))) for key in ("center", "R", "extent", "color")},
        }
    raise TypeError(f"unsupported replay type: {type(value).__name__}")


def decode(value):
    if not isinstance(value, dict):
        return value
    kind = value.get("__ours_type__")
    if kind == "bytes":
        return base64.b64decode(value["data"], validate=True)
    if kind == "ndarray":
        import numpy as np

        return np.load(io.BytesIO(base64.b64decode(value["npy"], validate=True)), allow_pickle=False)
    if kind in ("pointcloud", "oriented_box"):
        # The public replay/context interface carries measured geometry. Its
        # numeric fields are sufficient even when no Open3D runtime is loaded.
        return {key: decode(item) for key, item in value.items() if key != "__ours_type__"}
    if kind == "dict":
        return {k: decode(v) for k, v in value["items"].items()}
    if kind in ("list", "tuple"):
        items = [decode(v) for v in value["items"]]
        return tuple(items) if kind == "tuple" else items
    if kind == "float":
        return float(value["value"])
    raise ValueError("unrecognized Ours replay value")


def restore_public(value):
    if isinstance(value, dict):
        if "__ours_type__" in value:
            return decode(value)
        return {k: restore_public(v) for k, v in value.items()}
    if isinstance(value, list):
        return [restore_public(v) for v in value]
    return value
