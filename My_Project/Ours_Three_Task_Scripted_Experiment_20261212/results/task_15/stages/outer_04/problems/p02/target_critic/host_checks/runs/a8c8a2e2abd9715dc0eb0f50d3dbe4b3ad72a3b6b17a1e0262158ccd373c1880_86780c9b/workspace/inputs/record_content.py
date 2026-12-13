"""Pure, versioned public record projection. No stage or private-reference access."""
import ast
import base64
import hashlib
import json
from dataclasses import dataclass

LAYOUT = "ours-three-level-records-v3-audit"
L2_VALUE_MAX_BYTES = 8192
L2_ARRAY_MAX_ITEMS = 256
L3_TEXT_MAX_BYTES = 65536
DESCRIPTION_PREVIEW_MAX_CHARS = 160
CONTENT_POLICY = dict(layout_revision=LAYOUT, l2_value_max_bytes=L2_VALUE_MAX_BYTES,
    l2_array_max_items=L2_ARRAY_MAX_ITEMS, l3_text_max_bytes=L3_TEXT_MAX_BYTES,
    description_preview_max_chars=DESCRIPTION_PREVIEW_MAX_CHARS)


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def array_header(value):
    """Read only the npy header, never the pixel/point payload."""
    import numpy as np
    prefix = base64.b64decode(value["npy"][:24])
    start = 10 if prefix[6:8] == b"\x01\x00" else 12
    length = int.from_bytes(prefix[8:start], "little")
    chars = ((start + length + 2) // 3) * 4
    header = base64.b64decode(value["npy"][:chars])[start:start + length]
    fields = ast.literal_eval(header.decode("utf-8" if prefix[6:8] == b"\x03\x00" else "latin1"))
    return np.lib.format.descr_to_dtype(fields["descr"]),list(fields["shape"])


def text_dtype(dtype):
    """Only dtypes whose list scalars have an exact JSON numeric/text counterpart."""
    return dtype.fields is None and (dtype.kind in "biuU" or dtype.kind=="f" and dtype.itemsize<=8
                                     or dtype.kind=="c" and dtype.itemsize<=16)


def array_layout(value):
    dtype,shape=array_header(value)
    text=str(dtype)
    result=dict(type="ndarray",shape=shape)
    if len(text)<=DESCRIPTION_PREVIEW_MAX_CHARS:
        result["dtype"]=text
    else:
        result.update(dtype_kind=dtype.kind,itemsize=dtype.itemsize,field_count=len(dtype.names or ()),
            dtype_preview=text[:DESCRIPTION_PREVIEW_MAX_CHARS],dtype_complete=False,dtype_location="original npy file header")
    return result


def lossless_text(value):
    import numpy as np
    if isinstance(value,np.ndarray):
        return text_dtype(value.dtype) and lossless_text(value.tolist())
    if isinstance(value,np.generic):
        return text_dtype(value.dtype) and lossless_text(value.item())
    if isinstance(value,dict):
        if value.get("__ours_type__")=="ndarray":
            return text_dtype(array_header(value)[0])
        return all(lossless_text(v) for v in value.values())
    if isinstance(value,(list,tuple)):
        return all(lossless_text(v) for v in value)
    return value is None or type(value) in (str,bool,int,float,complex)


def description(value):
    if isinstance(value, dict):
        kind = value.get("__ours_type__")
        if kind == "ndarray":
            return array_layout(value)
        if kind in ("dict", "list", "tuple"):
            return dict(type=kind, length=len(value["items"]))
        if kind:
            return dict(type=kind)
        return dict(type="dict", length=len(value))
    return dict(type=type(value).__name__, **(dict(length=len(value)) if isinstance(value, (str, list, tuple, bytes)) else {}))


def readable(value):
    """The shared lossless text representation used by records and the Reader."""
    import numpy as np
    if __package__:
        from ..runtime import encode
    else:
        from public_codec import encode
    if isinstance(value, np.ndarray):
        if not lossless_text(value):
            raise ValueError("dtype requires original codec file delivery")
        items = value.tolist()
        return dict(__ours_array__=True, dtype=str(value.dtype), shape=list(value.shape), items=readable(items))
    if isinstance(value,np.generic):
        if not lossless_text(value):
            raise ValueError("scalar requires original codec file delivery")
        return readable(value.item())
    if isinstance(value, complex):
        return {"__ours_complex__": [readable(value.real), readable(value.imag)]}
    if isinstance(value, dict):
        return {k:readable(v) for k,v in value.items()}
    if isinstance(value, tuple):
        return {"__ours_tuple__": [readable(v) for v in value]}
    if isinstance(value, list):
        return [readable(v) for v in value]
    return encode(value)


def readable_codec(value):
    if isinstance(value, list):
        return [readable_codec(v) for v in value]
    if not isinstance(value, dict):
        return value
    kind = value.get("__ours_type__")
    if kind == "ndarray":
        if __package__:
            from ..runtime import restore_public
        else:
            from public_codec import restore_public
        return readable(restore_public(value))
    if kind in ("dict", "list", "tuple"):
        items = readable_codec(value["items"])
        return {"__ours_tuple__":items} if kind == "tuple" else items
    return {k:readable_codec(v) for k,v in value.items()}


def contains_binary(value):
    if isinstance(value,dict):
        return value.get("__ours_type__") in ("bytes","pointcloud") or any(contains_binary(v) for v in value.values())
    return isinstance(value,list) and any(contains_binary(v) for v in value)


@dataclass
class Asset:
    original: object
    layout: dict
    raw: bytes | None = None


class Projector:
    """Plan first, publish only reachable assets. Sizes are accumulated bottom-up."""
    def __init__(self):
        self.memo = {}
        self.assets = {}
        self.finalized = {}

    def payload(self, value):
        return self._project(value)[0]

    def _project(self, value):
        compound = isinstance(value, (dict, list, tuple))
        if compound and id(value) in self.memo:
            return self.memo[id(value)]
        if isinstance(value, dict) and value.get("__ours_type__") in ("ndarray", "bytes", "pointcloud"):
            raw = encoded(value)
            size = len(raw)
            layout = description(value)
            count = 1
            for n in layout.get("shape", []):
                count *= n
            if layout["type"] == "ndarray" and size <= L2_VALUE_MAX_BYTES and count <= L2_ARRAY_MAX_ITEMS and lossless_text(value):
                projected = readable_codec(value)
                inline = len(encoded(projected))
                result = (projected, size, inline) if inline <= L2_VALUE_MAX_BYTES else (Asset(value, layout, raw), size, 0)
            else:
                result = Asset(value, layout, raw), size, 0
        elif isinstance(value, (dict, list, tuple)):
            mapping = isinstance(value, dict)
            children = [(k,self._project(v)) for k,v in value.items()] if mapping else [(i,self._project(v)) for i,v in enumerate(value)]
            raw_size = 2 + max(0,len(children)-1)
            plain = 2 + max(0,sum(r[2]>0 for _,r in children)-1)
            for key, (_,raw,small) in children:
                key_size = len(encoded(str(key)))+1 if mapping else 0
                raw_size += key_size + raw
                plain += key_size + small if small else 0
            projected = {k:r[0] for k,r in children} if mapping else [r[0] for _,r in children]
            kind = value.get("__ours_type__") if mapping else None
            if kind in ("dict", "list", "tuple"):
                projected = projected["items"] if kind != "tuple" else {"__ours_tuple__":projected["items"]}
            if kind in ("dict", "list", "tuple") and isinstance(dict(children)["items"][0], Asset):
                result = Asset(value, description(value)), raw_size, 0
            elif plain > L2_VALUE_MAX_BYTES:
                result = Asset(value, description(value)), raw_size, 0
            else:
                result = projected, raw_size, plain
        else:
            raw = encoded(value)
            size = len(raw)
            result = (Asset(value, description(value), raw),size,0) if size > L2_VALUE_MAX_BYTES else (value,size,size)
        if compound:
            self.memo[id(value)] = result
        return result

    def structure(self, value):
        """Keep call/scope/context identities in L2; project only business fields."""
        if isinstance(value, list):
            return [self.structure(v) for v in value]
        if not isinstance(value, dict):
            return value
        if value.get("__ours_type__") == "dict":
            value = value["items"]
        return {k:self.payload(v) if k in ("inputs", "output", "observation", "args", "kwargs", "measurements", "error", "traceback", "reason")
                else self.structure(v) for k,v in value.items()}

    def finish(self, value):
        if isinstance(value, Asset):
            key = id(value.original)
            if key not in self.finalized:
                raw = value.raw if value.raw is not None else encoded(value.original)
                sha = hashlib.sha256(raw).hexdigest()
                self.assets.setdefault(sha, raw)
                self.finalized[key] = dict(__ours_record_asset__=True, sha256=sha,
                    encoding="public_codec_json", encoded_nbytes=len(raw), value_inlined=False, **value.layout)
            return dict(self.finalized[key])
        if isinstance(value, dict):
            return {k:self.finish(v) for k,v in value.items()}
        if isinstance(value, list):
            return [self.finish(v) for v in value]
        return value


def project_record(value):
    projector = Projector()
    body = projector.finish(projector.structure(value))
    return body, projector.assets


def error_summary(calls):
    result = {}
    for call in calls:
        if "error" not in call:
            continue
        error = call["error"]
        category = next((str(call[k]) for k in ("error_type", "reason_code", "error_domain") if call.get(k)), None)
        raw = encoded(error)
        key = category if category and len(category) <= DESCRIPTION_PREVIEW_MAX_CHARS else "error:" + hashlib.sha256(raw).hexdigest()
        preview = error if isinstance(error,str) else raw.decode()
        entry = result.setdefault(key, dict(count=0, preview=preview[:DESCRIPTION_PREVIEW_MAX_CHARS],
                                             preview_complete=len(preview)<=DESCRIPTION_PREVIEW_MAX_CHARS))
        entry["count"] += 1
    return result
