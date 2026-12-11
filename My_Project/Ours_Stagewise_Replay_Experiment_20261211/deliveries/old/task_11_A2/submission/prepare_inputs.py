"""Build one pull-grasp reachability request from a recorded public observation.

Anchor: the ``get_object_pose`` observation of the drawer-front pull target
(knob or handle), i.e. the world point cloud that localises the pull aim.
Bound public readings: the planar base pose (``get_robot_position``) and, when
the caller can bind it, the complete 20D joint state
(``get_current_joint_positions``).

Every geometric field is derived from the decoded public observations at call
time; no private evaluator reference becomes a tool input.  Frames/units follow
the issued contract: metres, world frame, unit outward normal and in-plane pull
axis, joint4 (index 3) in metres, all other joint entries in radians.
"""
import numpy as np

# Public consumer constants (policy.py of the tool-consulting program): the
# largest single step the consumer actually applies per consultation.
MAX_FORWARD_M = 0.070          # CREEP_MAX_M applied by tool_creep -> creep()
MAX_LATERAL_M = 0.050          # lateral clip in consume_tool
MAX_YAW_RAD = 0.200            # yaw clip in consume_tool
MAX_JOINT4_STEP_M = 0.050      # joint4 clip in consume_tool
PREGRASP_DISTANCE_M = 0.060    # PREGRASP_GAP_M
SEAT_DEPTHS_M = [0.006, 0.016]
GRIP_OFFSETS_M = [-0.018, 0.0, 0.018]
PITCH_LIMIT_RAD = 0.5585       # 32 deg approach-pitch bound
ROLL_LIMIT_RAD = 0.3491        # 20 deg wrist-roll bound
PROBE_BUDGET = 12
MIN_STANDOFF_M = 0.25
JOINT4_LIMITS_M = [0.0, 0.46]
ARM = 0
# A pinch handle/knob: the half-extent along the pull axis of the segmented
# point cloud.  A whole drawer front (tens of centimetres) is not a grasp target
# for this tool, so such anchors are out of the declared family.
MAX_HANDLE_HALF_M = 0.060


try:  # Host public-input exception: the preparation runner treats it as an exclusion
    from ours_public_api import InputUnavailable
except ImportError:  # standalone import for local checks

    class InputUnavailable(ValueError):
        """Required public evidence is missing/undecodable or out of domain."""


def _arr(value):
    if value is None:
        raise InputUnavailable("missing value")
    try:
        out = np.array(value, dtype=float)
    except (TypeError, ValueError) as exc:
        raise InputUnavailable("undecodable value: %s" % (exc,))
    if out.size == 0 or not np.isfinite(out).all():
        raise InputUnavailable("empty or nonfinite value")
    return out


def _unit(vec):
    norm = float(np.linalg.norm(vec))
    if not np.isfinite(norm) or norm < 1e-6:
        raise InputUnavailable("degenerate direction")
    return vec / norm


def _floats(value):
    return [float(x) for x in np.asarray(_arr(value)).reshape(-1)]


def _bindings(context):
    """Declared public bindings of the anchor context."""
    if not isinstance(context, dict):
        return {}
    bindings = context.get("public_bindings")
    return bindings if isinstance(bindings, dict) else {}


def _binding_entries(context):
    """All declared public-binding entries carried by one delivered context."""
    entries = {}
    if not isinstance(context, dict):
        return entries
    for key in ("public_bindings", "bindings", "context_bindings",
                "bound_contexts", "bound"):
        block = context.get(key)
        if isinstance(block, dict):
            for role, entry in block.items():
                if isinstance(entry, dict) and isinstance(entry.get("context"), dict):
                    entries.setdefault(role, entry)
                elif isinstance(entry, dict) and "operation" in entry:
                    entries.setdefault(role, {"status": "available", "context": entry})
    return entries


def _views(context):
    """The anchor capture first, then every bound public capture."""
    views = []
    if isinstance(context, dict):
        views.append(context)
    for entry in _binding_entries(context).values():
        if not isinstance(entry, dict):
            continue
        if entry.get("status") not in (None, "available"):
            continue
        inner = entry.get("context")
        if isinstance(inner, dict):
            views.append(inner)
    return views


def _pose_observation(view):
    """The get_object_pose return inside one decoded context, or None."""
    obs = view.get("observation")
    if not isinstance(obs, (list, tuple)) or len(obs) < 4:
        return None
    try:
        points = _arr(obs[3])
    except InputUnavailable:
        return None
    if points.ndim != 2 or points.shape[1] != 3 or points.shape[0] < 3:
        return None
    return points


def _entity_name(view):
    """The public object name of one decoded context (metadata or first argument)."""
    name = view.get("target_entity")
    if not isinstance(name, str) or not name.strip():
        args = view.get("args")
        if isinstance(args, (list, tuple)) and args and isinstance(args[0], str):
            name = args[0]
    return str(name or "").strip()


def _ordered(views, operation):
    """Views of one recorded public operation, preferring the anchor capture."""
    hits = [view for view in views if view.get("operation") == operation]
    return hits


def _anchor(context):
    """(points, entity) of the drawer-front pull target."""
    views = _views(context)
    seen = []
    for view in _ordered(views, "get_object_pose"):
        seen.append(_entity_name(view))
        points = _pose_observation(view)
        if points is None:
            continue
        entity = _entity_name(view).lower()
        if not any(word in entity for word in ("knob", "handle", "pull")):
            continue
        return points, entity
    raise InputUnavailable("no drawer-front knob/handle geometry read among the public "
                           "captures; object reads=%r, operations=%r"
                           % (seen[:6], [v.get("operation") for v in views][:8]))


def _joint_state(context):
    for view in _ordered(_views(context), "get_current_joint_positions"):
        try:
            flat = _floats(view.get("observation"))
        except InputUnavailable:
            continue
        if len(flat) == 20:
            return flat
    return None


def _binding(bindings, role):
    """One declared context binding: return its decoded context or None."""
    if not isinstance(bindings, dict):
        return None
    entry = bindings.get(role)
    if isinstance(entry, dict):
        if entry.get("status") != "available":
            return None
        return entry.get("context")
    return entry


def _base_pose(base_ctx):
    obs = base_ctx.get("observation")
    xyz = yaw = None
    if isinstance(obs, (list, tuple)) and len(obs) >= 2:
        xyz = _arr(obs[0]).reshape(-1)[:3]
        if len(obs) >= 3 and obs[2] is not None:
            yaw = float(_arr(obs[2]).reshape(-1)[0])
    elif isinstance(obs, dict):
        xyz = _arr(obs.get("position")).reshape(-1)[:3]
        if obs.get("yaw") is not None:
            yaw = float(_arr(obs.get("yaw")).reshape(-1)[0])
    if xyz is None or xyz.shape != (3,):
        raise InputUnavailable("undecodable base pose")
    return xyz, yaw


def _base(context):
    """Planar base pose from the recorded get_robot_position capture."""
    views = _ordered(_views(context), "get_robot_position")
    for view in views:
        try:
            return _base_pose(view)
        except InputUnavailable:
            continue
    bound = _binding(_bindings(context), "base_pose")
    if isinstance(bound, dict):
        return _base_pose(bound)
    entries = _binding_entries(context)
    diag = {role: (entry.get("status"), sorted(entry.get("context") or {}))
            for role, entry in list(entries.items())[:4]}
    raise InputUnavailable("no recorded base pose among the public captures; keys=%r "
                           "bindings=%r ops=%r"
                           % (sorted(context), diag,
                              [v.get("operation") for v in _views(context)][:6]))


def prepare_inputs(context, public_bindings=None, **extra_bindings):
    """Build the declared pull-grasp reach decision inputs from public captures.

    Anchor: the ``get_object_pose`` reading of the drawer-front knob/handle. The
    planar base pose comes from ``get_robot_position`` and the complete 20D joint
    state from ``get_current_joint_positions`` when the caller bound it. Every
    geometric field is derived here from the decoded public observations; no
    evaluator reference or stored per-scene constant becomes a tool input.
    """
    if not isinstance(context, dict):
        raise InputUnavailable("no decoded anchor context")
    merged = dict(public_bindings) if isinstance(public_bindings, dict) else {}
    for value in extra_bindings.values():
        if isinstance(value, dict):
            merged.update(value)
    if merged:
        context = dict(context)
        context["public_bindings"] = dict(context.get("public_bindings") or {},
                                          **merged)
    points, entity = _anchor(context)
    base_xyz, base_yaw = _base(context)

    aim = points.mean(axis=0)
    ground = np.array([aim[0] - base_xyz[0], aim[1] - base_xyz[1], 0.0])
    standoff = float(np.linalg.norm(ground))
    if standoff < 1e-6:
        raise InputUnavailable("aim is directly above the base; no planar pull bearing")
    if standoff < MIN_STANDOFF_M + 0.01:
        raise InputUnavailable("aim is inside the declared minimum standoff")
    normal = _unit(ground)
    tangent = _unit(np.cross(np.array([0.0, 0.0, 1.0]), normal))
    along = points @ tangent
    half = float(0.5 * (along.max() - along.min()))
    if not np.isfinite(half) or half <= 0.0:
        raise InputUnavailable("degenerate handle extent")
    if half > MAX_HANDLE_HALF_M:
        raise InputUnavailable("anchor %r is not a pinch handle: half-extent %.3f m"
                               % (entity, half))
    if base_yaw is None:
        base_yaw = float(np.arctan2(normal[1], normal[0]))

    return {
        "aim_world": [float(x) for x in aim],
        "outward_normal_world": [float(x) for x in normal],
        "pull_tangent_world": [float(x) for x in tangent],
        "handle_half_length_m": half,
        "base_pose": {"x": float(base_xyz[0]), "y": float(base_xyz[1]),
                      "yaw": float(base_yaw)},
        "current_joint_state_20": _joint_state(context),
        "preferred_arm": ARM,
        "probe_budget": PROBE_BUDGET,
        "pregrasp_distance_m": PREGRASP_DISTANCE_M,
        "seat_depths_m": list(SEAT_DEPTHS_M),
        "grip_offsets_m": list(GRIP_OFFSETS_M),
        "pitch_limit_rad": PITCH_LIMIT_RAD,
        "roll_limit_rad": ROLL_LIMIT_RAD,
        "min_standoff_m": MIN_STANDOFF_M,
        "joint4_limits_m": list(JOINT4_LIMITS_M),
        "max_forward_step_m": MAX_FORWARD_M,
        "max_lateral_step_m": MAX_LATERAL_M,
        "max_yaw_step_rad": MAX_YAW_RAD,
        "max_joint4_step_m": MAX_JOINT4_STEP_M,
    }
