"""Extract the public window inputs for the graded pinch / articulated estimator."""


def _plain(v):
    try:
        import numpy as _np
    except Exception:
        _np = None
    if _np is not None and isinstance(v, _np.ndarray):
        return v.tolist()
    if isinstance(v, dict):
        if "__ours_type__" in v or "__ours_array__" in v:
            try:
                from public_codec import restore_public
                return _plain(restore_public(v))
            except Exception:
                pass
            if "__ours_array__" in v:
                return [_plain(x) for x in (v.get("items") or [])]
            return v
        return {k: _plain(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_plain(x) for x in v]
    return v


def _vec(v, n):
    item = _plain(v)
    if not isinstance(item, (list, tuple)) or len(item) != n:
        return None
    out = []
    for e in item:
        if isinstance(e, bool) or not isinstance(e, (int, float)):
            return None
        out.append(float(e))
    return out


def _bound(b):
    return isinstance(b, dict) and b.get("status") == "available" and isinstance(b.get("context"), dict)


def _obs(b):
    return _plain(b["context"].get("observation")) if _bound(b) else None


def _args(b):
    if not _bound(b):
        return None
    ctx = b["context"]
    a = _plain(ctx.get("args")) or []
    k = _plain(ctx.get("kwargs")) or {}
    return (a if isinstance(a, list) else []), (k if isinstance(k, dict) else {})


def _gap(b):
    if not isinstance(b, dict):
        return None
    g = b.get("public_call_gap")
    return g if isinstance(g, int) and not isinstance(g, bool) and g >= 0 else None


def _seq(b):
    s = b.get("order_seq") if isinstance(b, dict) else None
    return s if isinstance(s, int) and not isinstance(s, bool) else None


def _apertures(b):
    o = _obs(b)
    if isinstance(o, (list, tuple)) and len(o) >= 18:
        return _vec(list(o[16:18]), 2)
    return None


def _tcp(b):
    o = _obs(b)
    if not isinstance(o, (list, tuple)) or len(o) < 2:
        return None
    p, q = _vec(o[0], 3), _vec(o[1], 4)
    if p is None or q is None:
        return None
    return {"gap_public_calls": _gap(b), "position_world": p, "quaternion_xyzw": q}


def _part(b):
    o = _obs(b)
    if not isinstance(o, (list, tuple)) or len(o) < 2:
        return None
    c, q = _vec(o[0], 3), _vec(o[1], 4)
    if c is None or q is None:
        return None
    return {"gap_public_calls": _gap(b), "center_world": c, "quaternion_wxyz": q, "_seq": _seq(b)}


def prepare_inputs(context):
    from ours_public_api import InputUnavailable

    if not isinstance(context, dict):
        raise InputUnavailable("missing public context")
    bindings = context.get("public_bindings")
    if not isinstance(bindings, dict):
        raise InputUnavailable("missing public bindings")
    if context.get("operation") != "get_current_joint_positions":
        raise InputUnavailable("anchor is not a joint-state reading")
    end = _apertures({"status": "available", "context": context})
    if end is None:
        raise InputUnavailable("anchor joint state without finger apertures")
    start = _apertures(bindings.get("joints_start"))
    if start is None:
        raise InputUnavailable("no earlier joint-state reading inside the window")

    ref = _tcp(bindings.get("tcp_reference"))
    end_pose = _tcp(bindings.get("tcp_end"))
    if ref is None or end_pose is None:
        end_pose = None
    else:
        gr, ge = ref.get("gap_public_calls"), end_pose.get("gap_public_calls")
        sr, se = _seq(bindings.get("tcp_reference")), _seq(bindings.get("tcp_end"))
        if sr is not None and se is not None and sr == se:
            end_pose = None
        elif gr is None or ge is None or ge >= gr:
            end_pose = None

    command = None
    parsed = _args(bindings.get("motion_command"))
    if parsed is not None:
        a, k = parsed
        pos = _vec(a[0], 3) if len(a) >= 1 else None
        quat = _vec(a[1], 4) if len(a) >= 2 else None
        if pos is None or quat is None:
            pos, quat = _vec(k.get("position"), 3), _vec(k.get("quaternion_wxyz"), 4)
        if pos is not None and quat is not None:
            command = {"gap_public_calls": _gap(bindings.get("motion_command")),
                       "target_position_world": pos, "target_quaternion_wxyz": quat}

    parts = []
    for role in ("part_panel", "part_later"):
        est = _part(bindings.get(role))
        if est is not None:
            parts.append(est)
    part_start = part_end = None
    if len(parts) == 1:
        part_start = parts[0]
    elif len(parts) == 2:
        f, s = parts
        gf, gs = f.get("gap_public_calls"), s.get("gap_public_calls")
        same = f["_seq"] is not None and f["_seq"] == s["_seq"]
        if not same and gf is not None and gs is not None and gf != gs:
            part_start, part_end = (f, s) if gf > gs else (s, f)
        else:
            part_start = min(parts, key=lambda p: p["gap_public_calls"] if p.get("gap_public_calls") is not None else 10 ** 9)
    for est in (part_start, part_end):
        if est is not None:
            est.pop("_seq", None)

    return {"arm": 0, "aperture_start_rad": start, "aperture_end_rad": end,
            "aperture_start_gap": _gap(bindings.get("joints_start")),
            "tcp_reference": ref, "tcp_end": end_pose, "motion_command": command,
            "part_start": part_start, "part_end": part_end}
