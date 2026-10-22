"""Shared Tool-API programs for the 50 optimized single-skill tasks.

The CaP-X manual runner executes one flat Python file with the task-selected
Lift2 Tools injected as globals (``get_object_pose``, ``solve_ik``,
``move_to_joint_positions``, ``close_gripper``, ...).  A flat file has neither
``__file__`` nor its own imports of those tools, so each task file calls
``runner.run("<Task_Dir>")``; the runner imports this module, copies the
injected Tools in through :func:`bind`, and dispatches to the family program
below.

Physics conventions used throughout (read from the capability source):

* TCP local +X is the approach direction; the fingers close along local Y.
* Top-down grasp  -> local +X maps to world -Z (the OBB fallback of
  ``sample_grasp_pose`` uses exactly this rotation).
* Horizontal grasp -> local +X maps to the world horizontal approach direction
  and local Z stays world up.
* ``solve_ik`` takes a **wxyz** quaternion; ``move_hand``/``grasp_object`` take
  **xyzw**.  Perception Tools return wxyz.
"""

import math

import numpy as np
from scipy.spatial.transform import Rotation
from scipy.spatial import cKDTree
from scipy.optimize import least_squares
from scipy.ndimage import binary_dilation, label

_TOOLS = {}
_PERCEPTION_LABELS = {}
_APPROXIMATE_GEOMETRY = {}

ARM_PRIMARY = 0
ARM_FALLBACK = 1
MAX_GRASP_CANDIDATES = 2
PREFERRED_GRASP_TILT_DEG = None
USE_ATOMIC_GRASP = True
ACCEPT_PHYSICAL_HELD_WITHOUT_RETENTION = False
RECOVER_GRASP_FAILURE = True
RECOVER_GRASP_LIFT_HEIGHT = None
STRICT_PLACE_ORIENTATION = False
GRIPPER_OPEN = 1.0


# --------------------------------------------------------------------------
# Tool plumbing
# --------------------------------------------------------------------------


def bind(namespace):
    """Copy the injected Tool callables into this module's globals."""

    _TOOLS.clear()
    _PERCEPTION_LABELS.clear()
    _APPROXIMATE_GEOMETRY.clear()
    for name, value in dict(namespace).items():
        if callable(value) and not name.startswith("_"):
            _TOOLS[name] = value
    globals().update(_TOOLS)
    return _TOOLS


def have(name):
    return name in _TOOLS


def _log(message):
    print(f"[manual] {message}", flush=True)


# --------------------------------------------------------------------------
# Orientation helpers
# --------------------------------------------------------------------------


def _quat_wxyz_from_matrix(matrix):
    m = np.asarray(matrix, dtype=float)
    trace = float(np.trace(m))
    if trace > 0.0:
        s = 2.0 * math.sqrt(trace + 1.0)
        q = np.array([0.25 * s, (m[2, 1] - m[1, 2]) / s, (m[0, 2] - m[2, 0]) / s, (m[1, 0] - m[0, 1]) / s])
    elif m[0, 0] > m[1, 1] and m[0, 0] > m[2, 2]:
        s = 2.0 * math.sqrt(max(1.0 + m[0, 0] - m[1, 1] - m[2, 2], 1e-12))
        q = np.array([(m[2, 1] - m[1, 2]) / s, 0.25 * s, (m[0, 1] + m[1, 0]) / s, (m[0, 2] + m[2, 0]) / s])
    elif m[1, 1] > m[2, 2]:
        s = 2.0 * math.sqrt(max(1.0 + m[1, 1] - m[0, 0] - m[2, 2], 1e-12))
        q = np.array([(m[0, 2] - m[2, 0]) / s, (m[0, 1] + m[1, 0]) / s, 0.25 * s, (m[1, 2] + m[2, 1]) / s])
    else:
        s = 2.0 * math.sqrt(max(1.0 + m[2, 2] - m[0, 0] - m[1, 1], 1e-12))
        q = np.array([(m[1, 0] - m[0, 1]) / s, (m[0, 2] + m[2, 0]) / s, (m[1, 2] + m[2, 1]) / s, 0.25 * s])
    return q / max(float(np.linalg.norm(q)), 1e-12)


def topdown_wxyz():
    """TCP +X into world -Z: the standard grasp-from-above orientation."""

    return _quat_wxyz_from_matrix(((0.0, -1.0, 0.0), (0.0, 0.0, 1.0), (-1.0, 0.0, 0.0)))


def topdown_for_points(points, forward):
    """Pinch an elongated object's narrow side using observed geometry."""
    xy = np.asarray(points, dtype=float)[:, :2]
    values, vectors = np.linalg.eigh(np.cov(xy.T))
    if values[-1] <= 1.5 * max(values[0], 1e-12):
        return rotate_wxyz(horizontal_wxyz(forward), [-forward[1], forward[0], 0.], math.pi/2)
    long_axis = vectors[:, -1]
    jaw = np.array([-long_axis[1], long_axis[0], 0.])
    reference_jaw = np.array([-forward[1], forward[0], 0.])
    if np.dot(jaw, reference_jaw) < 0:
        jaw = -jaw
    approach = np.array([0., 0., -1.])
    return _quat_wxyz_from_matrix(np.column_stack((approach, jaw, np.cross(approach, jaw))))


def panel_frame(points, grasp, base_xy):
    """Infer a vertical panel's width, outward approach and far hinge edge."""
    xy = np.asarray(points, dtype=float)[:, :2]
    _, vectors = np.linalg.eigh(np.cov(xy.T))
    width = vectors[:, -1]
    center = np.median(xy, axis=0)
    approach = np.array([-width[1], width[0], 0.])
    if np.dot(approach[:2], np.asarray(grasp)[:2] - base_xy) < 0:
        approach = -approach
    projected = (xy - center) @ width
    handle_side = float(np.dot(np.asarray(grasp)[:2] - center, width))
    edge = float(np.percentile(projected, 3 if handle_side >= 0 else 97))
    return approach, center + edge * width


def horizontal_wxyz(forward_xy):
    """TCP +X along ``forward_xy``; finger opening axis Y is horizontal."""

    x = np.array([forward_xy[0], forward_xy[1], 0.0], dtype=float)
    x /= max(float(np.linalg.norm(x)), 1e-12)
    z = np.array([0.0, 0.0, 1.0])
    y = np.cross(z, x)
    y /= max(float(np.linalg.norm(y)), 1e-12)
    return _quat_wxyz_from_matrix(np.column_stack((x, y, z)))


def rotate_wxyz(quaternion_wxyz, axis_unit, angle_rad):
    """Rotate a wxyz quaternion about a world axis (Rodrigues product)."""

    axis = np.asarray(axis_unit, dtype=float)
    axis = axis / max(float(np.linalg.norm(axis)), 1e-12)
    half = 0.5 * float(angle_rad)
    dq = np.array([math.cos(half), *(math.sin(half) * axis)])
    # World-axis composition is dq * q (left multiplication). Right
    # multiplication would rotate about the TCP's local axis.
    w1, x1, y1, z1 = dq
    w2, x2, y2, z2 = quaternion_wxyz
    q = np.array(
        [
            w1 * w2 - x1 * x2 - y1 * y2 - z1 * z2,
            w1 * x2 + x1 * w2 + y1 * z2 - z1 * y2,
            w1 * y2 - x1 * z2 + y1 * w2 + z1 * x2,
            w1 * z2 + x1 * y2 - y1 * x2 + z1 * w2,
        ]
    )
    return q / max(float(np.linalg.norm(q)), 1e-12)


def to_xyzw(quaternion_wxyz):
    w, x, y, z = np.asarray(quaternion_wxyz, dtype=float)
    return np.array([x, y, z, w])


def to_wxyz(quaternion_xyzw):
    """Convert sample_grasp_pose xyzw to the solve_ik wxyz contract."""
    x, y, z, w = np.asarray(quaternion_xyzw, dtype=float).reshape(4)
    return np.array([w, x, y, z], dtype=float)


def _approach_vector(quaternion_wxyz):
    """World direction of Lift2 TCP local +X."""
    return Rotation.from_quat(to_xyzw(quaternion_wxyz)).apply([1.0, 0.0, 0.0])


def normalize_xy(vector):
    v = np.array([vector[0], vector[1], 0.0], dtype=float)
    return v / max(float(np.linalg.norm(v)), 1e-12)


# --------------------------------------------------------------------------
# Perception helpers
# --------------------------------------------------------------------------


def observe(name=None):
    rgb, depth = get_env_observation()
    if name:
        save_current_observation(name)
    return rgb, depth


def ensure_visible(name, support_name=None, geometry_query=None, max_turns=8):
    """Return geometry for ``name``, rotating the base when SAM3 cannot see it."""

    read_geometry = geometry_of if geometry_query is None else geometry_query
    geometry = read_geometry(name)
    if geometry is not None:
        return geometry
    if have('navigate_relative'):
        # The coarse search tool can stop on an unrelated low-confidence mask.
        # Verify the requested geometry after each ordinary collision-checked
        # turn, including its semantic relation, rather than trusting that stop.
        _log(f'Cannot verify {name!r}; inspect successive public camera views')
        support_attempts = 0
        for _ in range(max_turns):
            result = navigate_relative(delta_yaw=math.pi/4)
            geometry = read_geometry(name)
            if geometry is not None:
                return geometry
            if support_name and support_attempts < 2:
                support = geometry_of(support_name)
                if support is not None:
                    support_attempts += 1
                    if approach_visible_support(support):
                        geometry = read_geometry(name)
                        if geometry is not None:
                            return geometry
            if not result.get('success'):
                break
        return None
    if have("find_object_base_rotate"):
        _log(f"SAM3 cannot see {name!r}; rotating the base to find it")
        find_object_base_rotate(_PERCEPTION_LABELS.get(name, perception_names(name)[-1]))
        geometry = read_geometry(name)
    return geometry


def geometry_of(name, support_name=None):
    """``dict`` with position/quaternion_wxyz/extent/points, or ``None``."""

    try:
        selected = None
        if 'microwave' in name.lower() and 'handle' in name.lower():
            rgb, _ = get_env_observation()
            selected = select_visible_mask(name, vertical_bar=True, rgb=rgb)
            if selected is None:
                # A handle need not be vertical in the image. Use another
                # orientation only when the public semantic point agrees
                # with its text mask in this same frame.
                selected = select_visible_mask(name, verify_point=True, rgb=rgb)
            if selected is None:
                return None
        elif name == 'microwave door':
            selected = select_microwave_frame_mask()
            if selected is None:
                return None
        elif name == 'coffee table':
            selected = select_coffee_table_mask()
            if selected is None:
                return None
        elif name in ('drawer on the dining table', 'open drawer with the apple'):
            # A generic "drawer" detection is not evidence for this relation:
            # it can belong to a cabinet in another room. Keep the full phrase
            # for pointing while using the visual noun only for segmentation.
            selected = select_visible_mask(name, verify_point=True, text_prompt='drawer')
            if selected is None:
                return None
        elif name in ('top drawer of the chest of drawers',
                      'drawer of the chest of drawers',
                      'top drawer of the chest of drawers handle',
                      'drawer of the chest of drawers handle'):
            # Preserve the public instruction's object description for
            # pointing. The generic noun alone can miss this visible drawer
            # and send a search to a different piece of furniture.
            is_handle = name.endswith(' handle')
            query = 'handle of the '+name[:-7] if is_handle else name
            selected = select_visible_mask(query, verify_point=True,
                text_prompt='drawer handle' if is_handle else 'drawer')
            if selected is None and not is_handle:
                selected = select_drawer_panel_by_qualified_handle(name)
            if selected is None:
                return None
        elif name == 'apple':
            selected = select_apple_mask()
            if selected is None:
                return None
        kwargs = {} if selected is None else {'mask': selected}
        prompts = (name,) if selected is not None else perception_names(name)
        position = points = None
        for prompt in prompts:
            try:
                position, quaternion, extent, points, _ = get_object_pose(
                    prompt, return_bbox_extent=True, **kwargs)
            except (ValueError, RuntimeError):
                continue
            if position is not None and points is not None and len(points) >= 4:
                _PERCEPTION_LABELS[name] = prompt
                break
        if position is None or points is None or len(points) < 4:
            # A small but visible object may have a low text score. Require
            # agreement with the public pointing model before selecting its
            # mask explicitly; never lower the shared tool's default gate.
            selected = select_visible_mask(name, verify_point=True)
            if selected is not None:
                position, quaternion, extent, points, _ = get_object_pose(
                    name, return_bbox_extent=True, mask=selected)
    except Exception as error:
        _log(f"get_object_pose({name!r}) failed: {error!r}")
        return None
    if position is None or points is None or len(points) < 4:
        return (supported_cup_observation(name, support_name)
                if support_name and 'cup' in name else None)
    geometry = {
        "name": name,
        "position": np.asarray(position, dtype=float),
        "quaternion_wxyz": np.asarray(quaternion, dtype=float),
        "extent": None if extent is None else np.asarray(extent, dtype=float),
        "points": np.asarray(points, dtype=float),
        "approximate": bool(_APPROXIMATE_GEOMETRY.get(name, False)),
    }
    return (supported_cup_observation(name, support_name, geometry)
            if support_name and 'cup' in name else geometry)


def supported_cup_observation(name, support_name, candidate=None):
    """Check a cup/support relation before planning or grasping its cloud.

    Reject remote floor/furniture detections using only the current public
    support cloud. A semantic point can propose a closer image crop, whose
    qualified mask must project back into this same full RGB-D frame.
    """
    support = geometry_of(support_name)
    if support is None:
        return None
    table = np.asarray(support['points'], dtype=float)
    if (table.ndim != 2 or table.shape[1] != 3 or len(table) < 4
            or not np.all(np.isfinite(table))):
        return None
    lower, upper = np.percentile(table[:, :2], [1, 99], axis=0)
    top = float(np.percentile(table[:, 2], 95))
    def compatible(geometry):
        if geometry is None:
            return False
        points = np.asarray(geometry['points'], dtype=float)
        position = np.asarray(geometry['position'], dtype=float)
        if (points.ndim != 2 or points.shape[1] != 3 or len(points) < 4
                or not np.all(np.isfinite(points)) or position.shape != (3,)
                or not np.all(np.isfinite(position)) or np.max(np.ptp(points, axis=0)) > .25):
            return False
        center = np.median(points, axis=0)
        # A pulled-out drawer can extend beyond its supporting tabletop.
        # Keep a generous relative envelope, rather than requiring the cup
        # to lie inside the support's convex hull or at an absolute height.
        return bool(np.all(center[:2] >= lower-.40)
            and np.all(center[:2] <= upper+.40) and top-.25 <= center[2] <= top+.35)
    if compatible(candidate):
        return candidate
    if not all(have(tool) for tool in ('get_env_observation', 'point_prompt_molmo',
            'segment_sam3_text_prompt', 'get_object_pose')):
        return None
    try:
        rgb, _ = get_env_observation()
        rgb = np.asarray(rgb)
        height, width = rgb.shape[:2]
        query = name+' inside the open drawer on the '+support_name
        point = point_prompt_molmo(rgb, query).get(query)
        point = np.asarray(point,dtype=float)
        if (point.shape != (2,) or not np.all(np.isfinite(point))
                or not (0 <= point[0] < width and 0 <= point[1] < height)):
            return None
        x, y = int(point[0]), int(point[1])
        # Try the same full-frame semantic mask first, then one bounded crop.
        windows = [(0, width, 0, height),
                   (max(0, x-24), min(width, x+25), max(0, y-24), min(height, y+25))]
        for index, (x0, x1, y0, y1) in enumerate(windows):
            crop = rgb[y0:y1, x0:x1]
            detections = segment_sam3_text_prompt(crop, 'cup')
            for item in sorted(detections, key=lambda entry:float(entry.get('score',0.)), reverse=True)[:10]:
                score = float(item.get('score', 0.))
                mask = np.asarray(item['mask'], dtype=bool)
                if (not math.isfinite(score) or score < (.05 if index == 0 else .10)
                        or mask.shape != crop.shape[:2] or int(mask.sum()) < 4):
                    continue
                px, py = x-x0, y-y0
                if not mask[max(0,py-2):py+3, max(0,px-2):px+3].any():
                    continue
                selected = np.zeros((height, width), dtype=bool)
                selected[y0:y1, x0:x1] = mask
                position, quaternion, extent, points, _ = get_object_pose(
                    name, return_bbox_extent=True, mask=selected)
                if position is None or points is None:
                    continue
                geometry = {'name':name, 'position':np.asarray(position,dtype=float),
                    'quaternion_wxyz':np.asarray(quaternion,dtype=float),
                    'extent':None if extent is None else np.asarray(extent,dtype=float),
                    'points':np.asarray(points,dtype=float), 'approximate':False}
                if compatible(geometry):
                    _log('Cup mask agrees with the observed support; use current qualified geometry')
                    return geometry
    except (ValueError, RuntimeError, TypeError, KeyError) as error:
        _log(f'Supported cup observation unavailable: {error}')
    return None


def make_supported_cup_query(support_name):
    """Remember a qualified public cloud only to validate fresh recovery."""
    previous={}
    def query(name):
        current=geometry_of(name,support_name=support_name)
        if current is None and name in previous:
            recovered=recover_cup_geometry_from_current_crop(name,previous[name])
            if recovered is not None:
                current=supported_cup_observation(name,support_name,recovered)
        if current is not None:
            previous[name]=current
        # Never return the previous cloud as a current motion target.
        return current
    return query


def perception_names(name):
    """Use simple visual nouns when a relational task phrase is not detected."""
    alternatives = {
        'wooden bowl': ('bowl',), 'pink storage box': ('storage box', 'box'),
        'coke can': ('soda can', 'can'), 'drink can': ('soda can', 'can'),
        'orange cup': ('cup',), 'open cabinet': ('cabinet', 'wooden box'),
        'white bedside table drawer': ('drawer',),
        'white bedside table drawer handle': ('drawer handle',),
        'drawer on the dining table': ('drawer',),
        'open drawer with the apple': ('drawer',),
    }
    return (name, *alternatives.get(name, ()))


def select_microwave_frame_mask(rgb=None):
    """Measure the opaque door rim rather than depth through its glass.

    The text mask often covers only the window. Include its adjacent dark
    frame using this camera image, so depth projects the door surface rather
    than the shelf behind the window. No robot motion occurs between this
    image and the explicit-mask get_object_pose call.
    """
    if rgb is None:
        rgb, _ = get_env_observation()
    detections = segment_sam3_text_prompt(rgb, 'microwave door')
    if not detections:
        return None
    item = max(detections, key=lambda item: float(item.get('score', 0.)))
    if float(item.get('score', 0.)) < .10:
        return None
    window = np.asarray(item['mask'], dtype=bool)
    frame = binary_dilation(window, iterations=2) & (np.asarray(rgb).max(axis=2) < 65)
    return frame if int(frame.sum()) >= 12 else None


def select_coffee_table_mask():
    """Reject a supposed table that is the visible floor in this same image."""
    rgb, _ = get_env_observation()
    selected = select_visible_mask('coffee table', verify_point=True, rgb=rgb)
    if selected is None:
        return None
    floor = np.zeros(np.asarray(rgb).shape[:2], dtype=bool)
    for item in segment_sam3_text_prompt(rgb, 'floor'):
        if float(item.get('score', 0.)) >= .5:
            floor |= np.asarray(item['mask'], dtype=bool)
    overlap = float(np.count_nonzero(selected & floor))/max(1, int(selected.sum()))
    if overlap >= .8:
        _log('Supposed coffee-table mask agrees with visible floor; seek another view')
        return None
    selected = selected & ~floor
    return selected if int(selected.sum()) >= 4 else None


def select_visible_mask(name, vertical_bar=False, verify_point=False, text_prompt=None, rgb=None,
                        min_score=.05):
    """Select among public image detections before projecting their depth."""
    if rgb is None:
        rgb, _ = get_env_observation()
    choices = []
    point = None
    if verify_point:
        located = point_prompt_molmo(rgb, name)
        point = located.get(name)
        if point is None or point[0] is None or point[1] is None:
            return None
        if not (0 <= point[0] < rgb.shape[1] and 0 <= point[1] < rgb.shape[0]):
            return None
    detections = segment_sam3_text_prompt(rgb, text_prompt or name)
    for item in detections:
        mask = np.asarray(item['mask'], dtype=bool)
        yy, xx = np.nonzero(mask)
        # A weaker text mask needs independent agreement from the semantic
        # point. Ordinary image selection retains its existing score gate.
        score_gate = max(float(min_score), .02 if verify_point else .05)
        if len(xx) < 4 or float(item.get('score', 0.)) < score_gate:
            continue
        if vertical_bar:
            width, height = float(np.ptp(xx)+1), float(np.ptp(yy)+1)
            # Reject the microwave control panel, small buttons and the robot
            # fingers. These are image-shape constraints on a vertical bar,
            # without object IDs, world coordinates or per-seed answers.
            if height < .12*rgb.shape[0] or height < 2.5*width:
                continue
        if point is not None:
            x, y = int(point[0]), int(point[1])
            nearby = mask[max(0,y-2):min(mask.shape[0],y+3),
                          max(0,x-2):min(mask.shape[1],x+3)]
            if not nearby.any():
                continue
        choices.append(item)
    if not choices:
        return None
    return np.asarray(max(choices, key=lambda item: float(item['score']))['mask'], dtype=bool)


def select_drawer_panel_by_qualified_handle(name):
    """Associate a weak panel candidate with its same-frame qualified handle."""
    rgb, _ = get_env_observation()
    handle = select_visible_mask('handle of the '+name, verify_point=True,
                                 text_prompt='drawer handle', rgb=rgb)
    if handle is None:
        return None
    choices = []
    handle_pixels = int(handle.sum())
    for item in segment_sam3_text_prompt(rgb, 'drawer'):
        panel = np.asarray(item['mask'], dtype=bool)
        if panel.shape != handle.shape or float(item.get('score', 0.)) < .02:
            continue
        panel_pixels = int(panel.sum())
        if panel_pixels < 2*handle_pixels:
            continue
        # The independent handle mask must already agree with the full
        # qualified semantic point. A large panel must contain that handle,
        # rather than replacing the requested drawer with a remote fixture.
        overlap = float(np.count_nonzero(panel & handle))/handle_pixels
        if overlap >= .75:
            choices.append(item)
    if not choices:
        return None
    return np.asarray(max(choices, key=lambda item:float(item['score']))['mask'], dtype=bool)


def select_apple_mask():
    """Cross-check weak apple text detections against visible fruit pixels.

    The pointing model can confuse a pink bowl with a tiny red apple. Do not
    replace a conflicting text detection with that point's whole-object mask.
    These colour/compactness features use this image only, with no world pose
    or seed-specific pixel locations.
    """
    rgb, _ = get_env_observation()
    _APPROXIMATE_GEOMETRY['apple'] = False
    colours = np.asarray(rgb, dtype=float)
    red, green, blue = colours[..., 0], colours[..., 1], colours[..., 2]
    fruit_pixels = ((red > 40.) & (red > 1.6*green) & (red > 1.5*blue)) | (
        (green > 40.) & (green > 1.4*red) & (green > 1.3*blue))
    choices = []
    for item in segment_sam3_text_prompt(rgb, 'apple'):
        mask = np.asarray(item['mask'], dtype=bool)
        yy, xx = np.nonzero(mask)
        if len(xx) < 2 or float(item.get('score', 0.)) < .01:
            continue
        width, height = float(np.ptp(xx)+1), float(np.ptp(yy)+1)
        if max(width, height) > 2.*min(width, height):
            continue
        colour_fraction = float(np.mean(fruit_pixels[mask]))
        if len(xx) >= 4 and colour_fraction >= .35:
            choices.append((float(item['score'])*colour_fraction, mask, False))
        elif len(xx) <= 16:
            # A distant apple can occupy just two strong fruit pixels inside
            # a mixed object/background mask. Use their local depth patch as
            # an approximate approach cue, then require a fresh near view.
            strong = fruit_pixels & mask & (colours.max(axis=2) > 80.)
            strong[:2] = False; strong[-2:] = False
            strong[:, :2] = False; strong[:, -2:] = False
            components, count = label(strong, structure=np.ones((3, 3)))
            for component in range(1, count+1):
                part = components == component
                yy_part, xx_part = np.nonzero(part)
                if len(xx_part) < 2:
                    continue
                span = np.ptp(np.column_stack((xx_part, yy_part)), axis=0)+1
                if max(span) > 2*min(span):
                    continue
                patch = binary_dilation(part, iterations=1)
                choices.append((.5*float(item['score'])*colour_fraction, patch, True))
    if not choices:
        return None
    _, selected, approximate = max(choices, key=lambda item: item[0])
    _APPROXIMATE_GEOMETRY['apple'] = approximate
    return selected


def grasp_candidates(name):
    """Return ``(pregrasps, grasps)`` from ``sample_grasp_pose`` (xyzw poses)."""

    try:
        pregrasps, grasps = sample_grasp_pose(_PERCEPTION_LABELS.get(name, name))
    except Exception as error:
        _log(f"sample_grasp_pose({name!r}) failed: {error!r}")
        return None, None
    if not pregrasps or not grasps:
        return None, None
    # sample_grasp_pose returns xyzw while solve_ik consumes wxyz. Convert at
    # this single boundary so every family uses one internal convention.
    def convert(items):
        return [
            (np.asarray(position, dtype=float), to_wxyz(quaternion))
            for position, quaternion in items
        ]
    return convert(pregrasps), convert(grasps)


def _pose(position, quaternion_wxyz):
    return np.asarray(position, dtype=float), np.asarray(quaternion_wxyz, dtype=float)


def front_grasp_point(points, base_xy=None, height_band=(0.30, 0.70)):
    """Grasp point on the panel/handle face nearest the robot.

    Used for drawers, doors and other vertical faces where the contact point is
    not the object's geometric centre.
    """

    pts = np.asarray(points, dtype=float)
    if base_xy is None:
        base_xy = np.asarray(get_robot_position()[0][:2], dtype=float)
    distance = np.linalg.norm(pts[:, :2] - base_xy[None, :], axis=1)
    near = pts[distance <= np.percentile(distance, 15.0)]
    if len(near) < 8:
        near = pts[np.argsort(distance)[: min(80, len(pts))]]
    z0, z1 = float(np.min(pts[:, 2])), float(np.max(pts[:, 2]))
    band = near[(near[:, 2] >= z0 + height_band[0] * (z1 - z0)) & (near[:, 2] <= z0 + height_band[1] * (z1 - z0))]
    if len(band) < 5:
        band = near
    return np.median(band, axis=0)


# --------------------------------------------------------------------------
# Motion helpers
# --------------------------------------------------------------------------


def move_to(position, quaternion_wxyz, arm=ARM_PRIMARY, max_steps=100, settle_steps=12,
            offset=None, include_lift=True):
    """``solve_ik`` + ``move_to_joint_positions`` for one world pose."""

    if offset is None:
        joints = solve_ik(np.asarray(position, dtype=float), np.asarray(quaternion_wxyz, dtype=float),
                          arm=arm, include_lift=include_lift)
    else:
        joints = solve_ik(
            np.asarray(position, dtype=float),
            np.asarray(quaternion_wxyz, dtype=float),
            arm=arm,
            offset_translation=np.asarray(offset, dtype=float),
            include_lift=include_lift,
        )
    reached = bool(move_to_joint_positions(joints, max_steps=max_steps, settle_steps=settle_steps))
    if not reached and have('get_current_eef_pose'):
        actual, actual_q = get_current_eef_pose(arm=arm)
        position_error = float(np.linalg.norm(np.asarray(actual)-np.asarray(position)))
        angle_error = float((Rotation.from_quat(actual_q).inv()*Rotation.from_quat(to_xyzw(quaternion_wxyz))).magnitude())
        # Joint tracking can miss the strict global tolerance while a handle
        # contact constrains motion. Accept only measured TCP agreement, after
        # normal execution has finished; do not change tool stopping criteria.
        reached = position_error <= .015 and angle_error <= math.radians(7)
        _log(f'joint tool returned False; measured TCP error={position_error:.4f}m/{math.degrees(angle_error):.1f}deg accepted={reached}')
    return reached


def try_move_to(position, quaternion_wxyz, arm=ARM_PRIMARY, max_steps=100, settle_steps=12,
                offset=None, include_lift=True):
    """Motion wrapper that records a failed pose attempt instead of aborting a task."""
    try:
        return move_to(position, quaternion_wxyz, arm=arm, max_steps=max_steps,
                       settle_steps=settle_steps, offset=offset, include_lift=include_lift)
    except Exception as error:
        _log(f"pose motion failed arm={arm}: {type(error).__name__}: {error}")
        return False


def move_grasp_contact_with_feedback(position, quaternion_wxyz, arm):
    """Approach with one IK target and confirm public TCP pose before closing.

    These are ordinary calls to the shared motion API. Contact is not assumed
    while the jaws are open. Keep at most80 motion/settling steps, and stop
    only at the same15mm/7degree pose gate as the normal manual motion wrapper.
    """
    if not all(have(name) for name in ('solve_ik', 'move_to_joint_positions',
            'get_current_eef_pose', 'get_current_joint_positions')):
        return try_move_to(position, quaternion_wxyz, arm=arm, max_steps=80,
                           include_lift=False)
    try:
        position = np.asarray(position, dtype=float)
        desired = Rotation.from_quat(to_xyzw(quaternion_wxyz))
        if position.shape != (3,) or not np.all(np.isfinite(position)):
            return False
        joints = np.asarray(solve_ik(position, quaternion_wxyz, arm=arm,
                                     include_lift=False), dtype=float)
        def agrees():
            p, q = get_current_eef_pose(arm=arm)
            p = np.asarray(p, dtype=float)
            return bool(p.shape == (3,) and np.all(np.isfinite(p))
                and np.linalg.norm(p-position) <= .015
                and (Rotation.from_quat(q).inv()*desired).magnitude() <= math.radians(7.))
        def command(steps):
            target = joints.copy()
            target[:3] = np.asarray(get_current_joint_positions(), dtype=float)[:3]
            return bool(move_to_joint_positions(target, max_steps=steps, settle_steps=3))
        spent = 0
        while 80-spent > 3:
            steps = min(12, 80-spent-3)
            reached = command(steps)
            spent += steps+3*int(reached)
            if not agrees():
                continue
            if reached:
                return True  # The shared Tool already applied3 settling steps.
            if 80-spent < 6:
                return False
            confirmed = command(3)
            spent += 3+3*int(confirmed)
            if agrees():
                _log('Grasp contact pose confirmed before a prolonged joint-stall wait')
                return True
        return False
    except Exception as error:
        _log(f'Grasp contact feedback unavailable: {error}')
        return False


def move_held_wrist_with_feedback(position, quaternion_wxyz, arm, require_contact=True,
                                 early_angle_degrees=1., allow_base_completion=False):
    """Bound a small held-wrist move with public TCP/contact feedback.

    Only a tight pose verified across another short command can stop before
    the original forty-step budget. Keep one IK target throughout and keep
    the original final TCP gate when the short checks do not converge. An
    opted-in retained grasp can finish a <=4cm residual with checked base
    translation after the original joint budget; orientation stays verified.
    """
    if not all(have(name) for name in ('solve_ik', 'move_to_joint_positions',
            'get_current_eef_pose', 'get_current_joint_positions', 'check_object_in_hand')):
        return try_move_to(position, quaternion_wxyz, arm=arm,
                           max_steps=40, settle_steps=3, include_lift=False)
    try:
        if not math.isfinite(early_angle_degrees) or not 0. < early_angle_degrees <= 7.:
            return False
        position = np.asarray(position, dtype=float)
        desired = Rotation.from_quat(to_xyzw(quaternion_wxyz))
        if position.shape != (3,) or not np.all(np.isfinite(position)):
            return False
        if require_contact and not check_object_in_hand(arm=arm):
            return False
        joints = np.asarray(solve_ik(position, quaternion_wxyz, arm=arm, include_lift=False), dtype=float)
        def agrees(distance, degrees):
            actual, actual_q = get_current_eef_pose(arm=arm)
            actual = np.asarray(actual, dtype=float)
            if actual.shape != (3,) or not np.all(np.isfinite(actual)):
                return False
            return (np.linalg.norm(actual-position) <= distance
                    and (Rotation.from_quat(actual_q).inv()*desired).magnitude() <= math.radians(degrees))
        def continue_target(steps):
            # Wheels are never commanded by this public API, but its input
            # validation requires their current measured values. Preserve
            # the same carriage, arm and finger entries of the IK solution.
            target = joints.copy()
            target[:3] = np.asarray(get_current_joint_positions(), dtype=float)[:3]
            return bool(move_to_joint_positions(target, max_steps=steps, settle_steps=3))
        reached = bool(move_to_joint_positions(joints, max_steps=8, settle_steps=3))
        if require_contact and not check_object_in_hand(arm=arm):
            return False
        # A successful Tool call also applies its three settling steps.
        # Reserve those if we still need the continuation after a TCP check.
        spent = 8 + 3*int(reached)
        if agrees(.006, early_angle_degrees):
            if reached:
                # True includes the Tool's own final three-step settling.
                return True
            confirmed = continue_target(3)
            spent += 3 + 3*int(confirmed)
            if require_contact and not check_object_in_hand(arm=arm):
                return False
            if agrees(.006, early_angle_degrees):
                _log('Held wrist verified at tight public pose before joint-stall wait')
                return True
        continue_target(40-spent)
        if (not require_contact or check_object_in_hand(arm=arm))and agrees(.015,7.):
            return True
        if allow_base_completion and require_contact and have('navigate_relative'):
            actual,actual_q=get_current_eef_pose(arm=arm)
            actual=np.asarray(actual,dtype=float);actual_q=np.asarray(actual_q,dtype=float)
            if (actual.shape==(3,)and actual_q.shape==(4,)
                    and np.all(np.isfinite(np.r_[actual,actual_q]))
                    and np.linalg.norm(actual-position)<=.04
                    and(Rotation.from_quat(actual_q).inv()*desired).magnitude()<=math.radians(7.)
                    and check_object_in_hand(arm=arm)
                    and _continue_pull_with_base(position,arm,max_corrections=1)):
                return bool(check_object_in_hand(arm=arm)and agrees(.015,7.))
        return False
    except Exception as error:
        _log(f'Held wrist feedback move unavailable: {error}')
        return False


def refine_open_contact_pose(position, quaternion_wxyz, arm, initial_pose=None):
    """Bound two Cartesian residual corrections before closing the fingers.

    An IK/joint command can finish within the normal15mm contact tolerance
    while still missing a small cup body or knob. Compensate its measured
    residual by at most2cm, using the same fixed-lift public motion APIs.
    Return the actual pose, not a promise that an object has been grasped.
    """
    actual, actual_q = initial_pose if initial_pose is not None else get_current_eef_pose(arm=arm)
    actual, actual_q = np.asarray(actual,dtype=float), np.asarray(actual_q,dtype=float)
    if not all(have(name) for name in ('solve_ik','move_to_joint_positions',
            'get_current_eef_pose','get_current_joint_positions','check_object_in_hand')):
        return actual, actual_q
    target = np.asarray(position,dtype=float)
    desired = Rotation.from_quat(to_xyzw(quaternion_wxyz))
    offset = np.zeros(3)
    previous_offset = None
    try:
        for _ in range(2):
            if (target.shape != (3,) or actual.shape != (3,) or actual_q.shape != (4,)
                    or not np.all(np.isfinite(np.r_[target,actual,actual_q]))):
                break
            error = target-actual
            distance = float(np.linalg.norm(error))
            if (distance <= .006 or distance > .03
                    or (Rotation.from_quat(actual_q).inv()*desired).magnitude() > math.radians(7.)):
                break
            offset += error
            length = float(np.linalg.norm(offset))
            if length > .02:
                offset *= .02/length
            if previous_offset is not None and np.linalg.norm(offset-previous_offset) < 1e-6:
                break
            previous_offset = offset.copy()
            move_held_wrist_with_feedback(target+offset,quaternion_wxyz,arm,require_contact=False)
            actual, actual_q = get_current_eef_pose(arm=arm)
            actual, actual_q = np.asarray(actual,dtype=float), np.asarray(actual_q,dtype=float)
            if actual.shape != (3,) or not np.all(np.isfinite(actual)):
                break
            if float(np.linalg.norm(target-actual)) >= distance-.001:
                break
    except (ValueError, RuntimeError, TypeError) as error:
        _log(f'Fine contact feedback unavailable: {error}')
    return actual, actual_q


def refine_open_contact_with_planner(position, quaternion_wxyz, arm, initial_pose,
                                      clear_blocked_jaws=False, capture_distance_m=.05,
                                      tight_aim=False, keep_open_command=False,
                                      plan_with_open_command=False):
    """Offer one planned compensation for a measured open-jaw pose miss.

    This changes the commanded pose, not the final15mm/7deg acceptance gate.
    A configured <=6cm/15deg miss can try at most3cm of translation compensation and
    its measured orientation compensation through the ordinary full planner.
    An opted-in precontact retry can reopen and retract3cm before correction
    when contact is physically preventing the jaws from opening fully.
    ``keep_open_command`` requires the caller to have already commanded open;
    the public arm/joint tools preserve that command during the withdrawal.
    An opted-in cup can instead try the same bounded full-planner correction
    while preserving that open command. A blocked finger is not evidence of
    a grasp; the caller still verifies actual TCP alignment before closing.
    """
    actual,actual_q=(np.asarray(item,dtype=float) for item in initial_pose)
    if not all(have(name)for name in ('move_hand','get_current_eef_pose','get_current_joint_positions')):
        return actual,actual_q
    try:
        target=np.asarray(position,dtype=float)
        if not math.isfinite(capture_distance_m)or not .015<=capture_distance_m<=.06:
            return actual,actual_q
        if (target.shape!=(3,) or actual.shape!=(3,) or actual_q.shape!=(4,)
                or not np.all(np.isfinite(np.r_[target,actual,actual_q]))):
            return actual,actual_q
        desired=Rotation.from_quat(to_xyzw(quaternion_wxyz))
        observed=Rotation.from_quat(actual_q)
        delta=target-actual;distance=float(np.linalg.norm(delta))
        angle=float((observed.inv()*desired).magnitude())
        if (distance<=(.006 if tight_aim else .015)
                and angle<=math.radians(1. if tight_aim else 7.)
                or distance>capture_distance_m or angle>math.radians(15.)):
            return actual,actual_q
        def open_jaws():
            fingers=np.asarray(get_current_joint_positions(),dtype=float)[16+2*arm:18+2*arm]
            if fingers.shape!=(2,)or not np.all(np.isfinite(fingers)):
                return None
            return bool(np.all(fingers>=.042))
        opened=open_jaws()
        if opened is None:
            return actual,actual_q
        if not opened:
            if not clear_blocked_jaws:
                return actual,actual_q
            if not (plan_with_open_command and keep_open_command):
                if not keep_open_command:
                    if not have('open_gripper')or open_gripper(arm=arm)is False:
                        return actual,actual_q
                opened=open_jaws()
                if opened is None:
                    return actual,actual_q
                if not opened:
                    withdrawal=actual-.03*_approach_vector(quaternion_wxyz)
                    reached=move_hand((withdrawal,actual_q),arm=arm,allow_lift=False)
                    actual,actual_q=get_current_eef_pose(arm=arm)
                    actual,actual_q=np.asarray(actual,dtype=float),np.asarray(actual_q,dtype=float)
                    if not reached or not open_jaws():
                        return actual,actual_q
        if actual.shape!=(3,)or actual_q.shape!=(4,)or not np.all(np.isfinite(np.r_[actual,actual_q])):
            return actual,actual_q
        correction=delta*min(1.,.03/max(distance,1e-12))
        commanded=desired*observed.inv()*desired
        move_hand((target+correction,commanded.as_quat()),arm=arm,allow_lift=False)
        actual,actual_q=get_current_eef_pose(arm=arm)
        return np.asarray(actual,dtype=float),np.asarray(actual_q,dtype=float)
    except (ValueError,RuntimeError,TypeError) as error:
        _log(f'Planned open-contact compensation unavailable: {error}')
        return actual,actual_q


def home(arm=ARM_PRIMARY):
    try:
        return bool(goto_home_joint_position(arm=arm, max_steps=300, settle_steps=10))
    except Exception as error:
        _log(f"goto_home_joint_position(arm={arm}) failed: {error!r}")
        return False


def _grasp_with_pair(pregrasp, grasp, arm):
    pregrasp_position, pregrasp_quaternion = pregrasp
    grasp_position, grasp_quaternion = grasp
    if not try_move_to(pregrasp_position, pregrasp_quaternion, arm=arm):
        return False, "pregrasp"
    if not try_move_to(grasp_position, grasp_quaternion, arm=arm, max_steps=80):
        return False, "grasp"
    if close_gripper(arm=arm) is False:
        return False, "close"
    try:
        if not bool(check_object_in_hand(arm=arm)):
            return False, "gripper"
    except Exception as error:
        _log(f"check_object_in_hand failed after close: {error!r}")
        return False, "gripper_check"
    return True, "ok"


def _has_fixed_lift_grasp_tools():
    return all(have(tool) for tool in (
        'move_hand', 'move_lift', 'get_current_joint_positions',
        'get_current_eef_pose', 'solve_ik', 'open_gripper',
        'close_gripper', 'check_object_in_hand'))


def _can_fixed_lift_grasp(name):
    return 'bowl' in name and _has_fixed_lift_grasp_tools()


def _prepare_fixed_grasp_working_height(arm):
    current = float(get_current_joint_positions()[3])
    if abs(current-.34) > .005:
        open_gripper(arm=arm)
        if not home(arm):
            return False
        return bool(move_lift(.34))
    return True


def _prepare_bowl_working_height(name, arm):
    if _can_fixed_lift_grasp(name):
        return _prepare_fixed_grasp_working_height(arm)
    return True


def raise_held_lift(target, arm, maximum_increment=.005):
    """Raise a held object in small public joint4 moves with contact feedback."""
    current = float(get_current_joint_positions()[3])
    target = float(target)
    if not math.isfinite(target) or not 0. <= target <= .46:
        raise ValueError('Held lift target must be finite and within joint4 limits')
    if not math.isfinite(maximum_increment) or maximum_increment <= 0.:
        raise ValueError('Held lift increment must be positive and finite')
    if not check_object_in_hand(arm=arm):
        return False
    if target <= current:
        return bool(move_lift(target))
    steps = max(1, int(math.ceil((target-current)/maximum_increment-1e-9)))
    for height in np.linspace(current+(target-current)/steps, target, steps):
        if not move_lift(float(height)):
            return False
        if not check_object_in_hand(arm=arm):
            _log('Object contact lost during incremental carriage raise')
            return False
    return True


def cup_observation_still_matches(previous, current):
    """Require a fresh comparable public cup before a nearer staging retry."""
    try:
        if previous is None or current is None:
            return False
        before=np.asarray(previous['points'],dtype=float);after=np.asarray(current['points'],dtype=float)
        centre=np.asarray(previous['position'],dtype=float);fresh=np.asarray(current['position'],dtype=float)
        if (before.ndim!=2 or after.ndim!=2 or before.shape[1]!=3 or after.shape[1]!=3
                or min(len(before),len(after))<4 or centre.shape!=(3,) or fresh.shape!=(3,)
                or not np.all(np.isfinite(np.r_[before.ravel(),after.ravel(),centre,fresh]))):
            return False
        size=float(np.linalg.norm(np.ptp(before,axis=0)))
        observed_size=float(np.linalg.norm(np.ptp(after,axis=0)))
        return bool(size>1e-6 and .5*size<=observed_size<=1.8*size
            and np.linalg.norm(fresh-centre)<=.015)
    except (ValueError,TypeError,KeyError):
        return False


def move_tcp_with_checked_base(position, quaternion_wxyz, arm, require_contact=True,
                               step_m=.02, maximum_distance=.8,position_tolerance=.015,
                               final_step_lead=0.):
    """Keep the arm posture and move a measured TCP by checked base steps."""
    required=('navigate_relative','get_robot_position','get_current_eef_pose')
    if not all(have(name)for name in required)or(require_contact and not have('check_object_in_hand')):
        return False
    try:
        target=np.asarray(position,dtype=float)
        desired=Rotation.from_quat(to_xyzw(quaternion_wxyz))
        if (target.shape!=(3,)or not np.all(np.isfinite(target))
                or not math.isfinite(step_m)or not .005<=step_m<=.08
                or not math.isfinite(maximum_distance)or not 0.<maximum_distance<=1.
                or not math.isfinite(position_tolerance)or not .005<=position_tolerance<=.015
                or not math.isfinite(final_step_lead)or not 0.<=final_step_lead<=.005
                or final_step_lead>=position_tolerance):
            return False
        actual,actual_q=get_current_eef_pose(arm=arm)
        actual=np.asarray(actual,dtype=float)
        if actual.shape!=(3,)or not np.all(np.isfinite(actual)):return False
        distance=float(np.linalg.norm(target[:2]-actual[:2]))
        if distance>maximum_distance:return False
        # A navigation success may stop short of the requested endpoint.
        # Allow the observed half-step progress, and verify the final returned
        # pose even when the last permitted motion has just reached the goal.
        budget=int(math.ceil(2.*distance/step_m))+4
        for attempt in range(budget+1):
            actual=np.asarray(actual,dtype=float);actual_q=np.asarray(actual_q,dtype=float)
            if (actual.shape!=(3,)or actual_q.shape!=(4,)
                    or not np.all(np.isfinite(np.r_[actual,actual_q]))
                    or abs(float(target[2]-actual[2]))>.015
                    or(Rotation.from_quat(actual_q).inv()*desired).magnitude()>math.radians(7.)
                    or(require_contact and not check_object_in_hand(arm=arm))):
                return False
            delta=target-actual;remaining=float(np.linalg.norm(delta[:2]))
            if np.linalg.norm(delta)<=position_tolerance:return True
            if remaining<.005 or attempt==budget:return False
            # An opted-in<=5mm lead avoids a no-motion request inside the
            # navigator's1cm arrival band. Measured pose still decides
            # completion, and possible overshoot stays below the tolerance.
            world_step=delta[:2]*min(step_m,remaining+final_step_lead)/remaining
            _,_,yaw=get_robot_position();c,s=math.cos(yaw),math.sin(yaw)
            result=navigate_relative(forward_m=float(c*world_step[0]+s*world_step[1]),
                lateral_m=float(-s*world_step[0]+c*world_step[1]))
            if not result.get('success'):return False
            after,after_q=get_current_eef_pose(arm=arm)
            after=np.asarray(after,dtype=float)
            if (after.shape!=(3,)or not np.all(np.isfinite(after))
                    or np.linalg.norm(target[:2]-after[:2])>=remaining-.001):
                return False
            actual,actual_q=after,after_q
        return False
    except (ValueError,RuntimeError,TypeError)as error:
        _log(f'Checked TCP base approach unavailable: {error}')
        return False


def finish_base_cup_contact_with_planner(position, quaternion, arm, geometry, geometry_query, name):
    """Finish a small base-contact residual only against a fresh stationary cup."""
    if not all(have(key) for key in ('get_current_eef_pose','move_hand')):
        return False
    try:
        target=np.asarray(position,dtype=float)
        actual,actual_q=get_current_eef_pose(arm=arm)
        actual=np.asarray(actual,dtype=float);actual_q=np.asarray(actual_q,dtype=float)
        desired=Rotation.from_quat(to_xyzw(quaternion))
        if (target.shape!=(3,)or actual.shape!=(3,)or actual_q.shape!=(4,)
                or not np.all(np.isfinite(np.r_[target,actual,actual_q]))
                or np.linalg.norm(target-actual)>.04
                or abs(float(target[2]-actual[2]))>.015
                or(Rotation.from_quat(actual_q).inv()*desired).magnitude()>math.radians(7.)):
            return False
        fresh=geometry_query(name)
        if not cup_observation_still_matches(geometry,fresh):return False
        if not move_hand((target,to_xyzw(quaternion)),arm=arm,allow_lift=False):return False
        final,final_q=get_current_eef_pose(arm=arm)
        final=np.asarray(final,dtype=float);final_q=np.asarray(final_q,dtype=float)
        return bool(final.shape==(3,)and final_q.shape==(4,)
            and np.all(np.isfinite(np.r_[final,final_q]))
            and np.linalg.norm(final-target)<=.015
            and(Rotation.from_quat(final_q).inv()*desired).magnitude()<=math.radians(7.))
    except(ValueError,RuntimeError,TypeError)as error:
        _log(f'Checked base-cup contact correction unavailable: {error}')
    return False


def withdraw_failed_planned_cup(pregrasp, quaternion, arm):
    """Require a checked escape before folding an arm out of an open drawer."""
    if not all(have(name)for name in('get_current_eef_pose','move_hand')):return False
    try:
        target=np.asarray(pregrasp,dtype=float);q=np.asarray(quaternion,dtype=float)
        if(target.shape!=(3,)or q.shape!=(4,)or not np.all(np.isfinite(np.r_[target,q]))):return False
        desired=Rotation.from_quat(to_xyzw(q))
        for index,rise in enumerate((0.,.03,.06)):
            actual,_=get_current_eef_pose(arm=arm);actual=np.asarray(actual,dtype=float)
            if actual.shape!=(3,)or not np.all(np.isfinite(actual)):return False
            escape=target.copy()if index==0 else actual+np.array([0.,0.,rise])
            escape[2]=max(float(escape[2]),float(actual[2]))
            if not move_hand((escape,to_xyzw(q)),arm=arm,allow_lift=False):continue
            final,final_q=get_current_eef_pose(arm=arm)
            final=np.asarray(final,dtype=float);final_q=np.asarray(final_q,dtype=float)
            return bool(final.shape==(3,)and final_q.shape==(4,)
                and np.all(np.isfinite(np.r_[final,final_q]))
                and np.linalg.norm(final-escape)<=.015
                and(Rotation.from_quat(final_q).inv()*desired).magnitude()<=math.radians(7.))
    except(ValueError,RuntimeError,TypeError)as error:
        _log(f'Checked failed-cup withdrawal unavailable: {error}')
    return False


def _fixed_lift_grasp_attempt(pregrasp, grasp, name, arm, geometry, geometry_query=None,
                              refine_contact=False, endpoint_screened=False, base_contact=False,
                              planned_contact=False):
    """Use public tools to keep carriage travel available until after closing."""
    initial_lift = float(get_current_joint_positions()[3])
    result = {'success': False, 'pregrasp_reached': False,
              'grasp_reached': False, 'gripper_closed': False}
    held = None
    motion_started = False
    try:
        if base_contact:
            approach=_approach_vector(grasp[1])
            if abs(float(approach[2]))>.10:
                result['failure_phase']='base_contact_not_horizontal'
                return None,result
            pregrasp=(np.asarray(grasp[0],dtype=float)-.10*approach,grasp[1])
        if initial_lift+.10 > .45:
            result['failure_phase'] = 'no_carriage_lift_reserve'
            return None, result
        # Both endpoint screens keep the same physical carriage height. The
        # public planner still checks the full pregrasp trajectory itself.
        result['failure_phase'] = 'fixed_lift_screen'
        result['screening_endpoint'] = 'pregrasp'
        if not endpoint_screened:
            solve_ik(pregrasp[0], pregrasp[1], arm=arm, include_lift=False)
            if not base_contact:
                result['screening_endpoint'] = 'contact'
                solve_ik(grasp[0], grasp[1], arm=arm, include_lift=False)
        result.pop('screening_endpoint')
        motion_started = True
        result['failure_phase'] = 'fixed_lift_pregrasp'
        open_gripper(arm=arm)
        staged=move_hand((pregrasp[0], to_xyzw(pregrasp[1])), arm=arm, allow_lift=False)
        if (not staged and refine_contact and 'cup'in name and geometry_query is not None):
            # An8cm staging target can be blocked while a nearer point is
            # accessible. Confirm that the cup is still where this contact
            # was observed, then require the same full collision planner at
            # one distinct4cm staging point. Never accept failed planning.
            fresh=geometry_query(name)
            if cup_observation_still_matches(geometry,fresh):
                nearer=np.asarray(grasp[0],dtype=float)-.04*_approach_vector(grasp[1])
                staged=move_hand((nearer,to_xyzw(grasp[1])),arm=arm,allow_lift=False)
                if staged:
                    geometry=fresh
        if not staged:
            return None, result
        result['pregrasp_reached'] = True
        result['failure_phase'] = 'fixed_lift_contact'
        contact_reached = (move_tcp_with_checked_base(grasp[0],grasp[1],arm,
            require_contact=False,step_m=.02,maximum_distance=.14)if base_contact else
            bool(move_hand((grasp[0],to_xyzw(grasp[1])),arm=arm,allow_lift=False))if planned_contact else
            move_grasp_contact_with_feedback(grasp[0], grasp[1], arm))
        if (base_contact and not contact_reached and refine_contact
                and 'cup'in name and geometry_query is not None):
            contact_reached=finish_base_cup_contact_with_planner(
                grasp[0],grasp[1],arm,geometry,geometry_query,name)
        if (base_contact or planned_contact)and not contact_reached:return None,result
        contact_position, contact_xyzw = get_current_eef_pose(arm=arm)
        contact_position = np.asarray(contact_position, dtype=float)
        if contact_position.shape != (3,) or not np.all(np.isfinite(contact_position)):
            return None, result
        if refine_contact and not base_contact:
            if not planned_contact:
                contact_position, contact_xyzw = refine_open_contact_pose(
                    grasp[0],grasp[1],arm,initial_pose=(contact_position,contact_xyzw))
            if 'cup'in name:
                contact_position,contact_xyzw=refine_open_contact_with_planner(
                    grasp[0],grasp[1],arm,initial_pose=(contact_position,contact_xyzw),
                    clear_blocked_jaws=True,capture_distance_m=.06,tight_aim=True,
                    keep_open_command=True,plan_with_open_command=True)
        contact_position = np.asarray(contact_position,dtype=float)
        contact_xyzw = np.asarray(contact_xyzw,dtype=float)
        if (contact_position.shape != (3,) or contact_xyzw.shape != (4,)
                or not np.all(np.isfinite(np.r_[contact_position,contact_xyzw]))):
            return None, result
        angle_error = float((Rotation.from_quat(contact_xyzw).inv() *
            Rotation.from_quat(to_xyzw(grasp[1]))).magnitude())
        contact_delta = contact_position-np.asarray(grasp[0])
        if refine_contact:
            contact_reached = bool(np.linalg.norm(contact_delta) <= .015
                and angle_error <= math.radians(7.))
        if (not contact_reached or np.linalg.norm(contact_delta) > .015
                or angle_error > math.radians(7.)):
            # Return measured public feedback so a caller can choose another
            # observed contact, rather than retrying an identical deep target.
            result.update(contact_vertical_residual_m=float(contact_delta[2]),
                contact_horizontal_residual_m=float(np.linalg.norm(contact_delta[:2])),
                contact_orientation_error_rad=angle_error)
            return None, result
        result['grasp_reached'] = True
        result['gripper_closed'] = True
        result['failure_phase'] = 'contact_check'
        if close_gripper(arm=arm) is False or not check_object_in_hand(arm=arm):
            return None, result
        result['failure_phase'] = 'carriage_lift'
        if not raise_held_lift(initial_lift+.10, arm):
            return None, result
        raised, raised_xyzw = get_current_eef_pose(arm=arm)
        raised = np.asarray(raised, dtype=float)
        gain = float(raised[2]-contact_position[2])
        if ('cup' in name and .05-1e-9 <= gain < .075 and have('move_hand')
                and np.all(np.isfinite(raised)) and check_object_in_hand(arm=arm)):
            # Carriage travel is not guaranteed TCP travel under contact.
            # A cup already raised5cm can finish the original10cm target
            # with a small checked arm motion at the reached carriage height.
            # Keep the measured wrist, original lift gate and identity check.
            target = raised.copy(); target[2] = contact_position[2]+.10
            if 0. < target[2]-raised[2] <= .05+1e-9:
                result['failure_phase'] = 'cup_lift_compensation'
                _log(f'Cup TCP rose {gain:.3f}m; finish with checked arm lift of {target[2]-raised[2]:.3f}m')
                if not move_hand((target, raised_xyzw), arm=arm, allow_lift=False):
                    return None, result
                raised, final_xyzw = get_current_eef_pose(arm=arm)
                raised = np.asarray(raised, dtype=float)
                if (not np.all(np.isfinite(raised)) or np.linalg.norm(raised-target) > .015
                        or (Rotation.from_quat(final_xyzw).inv()*
                            Rotation.from_quat(raised_xyzw)).magnitude() > math.radians(7.)):
                    return None, result
                raised_xyzw = final_xyzw
        if float(np.asarray(raised)[2]-contact_position[2]) < .075:
            return None, result
        if not check_object_in_hand(arm=arm):
            return None, result
        # Contact alone does not identify the object. A comparable public
        # observation still at the original location contradicts a real lift.
        observed = (geometry_query or geometry_of)(name)
        refined_cup = bool(refine_contact and 'cup' in name and geometry is not None)
        rotation_gain = (Rotation.from_quat(raised_xyzw)*Rotation.from_quat(contact_xyzw).inv()
                         if refined_cup else None)
        if refined_cup and observed is not None:
            try:
                current_points = np.asarray(observed['points'],dtype=float)
                current_center = np.asarray(observed['position'],dtype=float)
                if (current_points.ndim != 2 or current_points.shape[1] != 3 or len(current_points) < 4
                        or current_center.shape != (3,)
                        or not np.all(np.isfinite(np.r_[current_points.ravel(),current_center]))):
                    observed = None
            except (ValueError,TypeError,KeyError):
                observed = None
        if refined_cup and observed is None:
            # This is only a search proposal. A new current-frame mask and
            # RGB-D projection must provide the returned geometry itself.
            predicted = dict(geometry)
            predicted['points'] = raised+rotation_gain.apply(np.asarray(geometry['points'])-contact_position)
            predicted['position'] = raised+rotation_gain.apply(np.asarray(geometry['position'])-contact_position)
            observed = recover_cup_geometry_from_current_crop(name,predicted)
        anchor_observation = False
        if observed is not None and geometry is not None:
            size = float(np.linalg.norm(np.ptp(geometry['points'], axis=0)))
            new_size = float(np.linalg.norm(np.ptp(observed['points'], axis=0)))
            stationary = np.linalg.norm(observed['position']-geometry['position']) < .025
            insufficient_rise = bool(refine_contact and (geometry_query is not None or refined_cup)
                and float(observed['position'][2]-geometry['position'][2])
                    < .5*float(raised[2]-contact_position[2]))
            if .5*size <= new_size <= 1.8*size and (stationary or insufficient_rise):
                result['failure_phase'] = 'object_visibly_not_lifted'
                return None, result
            if refined_cup and .5*size <= new_size <= 1.8*size:
                predicted_center = raised+rotation_gain.apply(np.asarray(geometry['position'])-contact_position)
                anchor_observation = bool(np.linalg.norm(np.asarray(observed['position'])-predicted_center)
                    <= max(.05,.5*size))
        held = {'arm': arm, 'index': 'public_fixed_lift',
                'grasp': ((raised.copy(),to_wxyz(raised_xyzw)) if anchor_observation
                          else (contact_position,to_wxyz(contact_xyzw))),
                'lift_done': True, 'source_geometry': observed if anchor_observation else geometry,
                'postlift_public_geometry': observed,
                'postlift_anchor_from_public_geometry': anchor_observation}
        if refined_cup:
            # A new view may hide the lower cup wall. Retain already observed
            # shape in the measured contact frame; it is a carried-envelope
            # estimate, not another observation or a claim of rigid retention.
            contact_shape = np.asarray(geometry['points'],dtype=float)
            if (contact_shape.ndim==2 and contact_shape.shape[1]==3
                    and len(contact_shape)>=4 and np.all(np.isfinite(contact_shape))):
                held['cup_contact_shape_local_points'] = Rotation.from_quat(
                    contact_xyzw).inv().apply(contact_shape-contact_position)
        result.update(success=True, failure_phase=None)
        return held, result
    except Exception as error:
        result['error'] = str(error)
        return None, result
    finally:
        if held is None and motion_started:
            # Restore before the caller acquires fresh geometry for a retry.
            try:
                cleared_for_home=not planned_contact
                if result['gripper_closed']:
                    open_gripper(arm=arm)
                if planned_contact and result['pregrasp_reached']:
                    cleared_for_home=withdraw_failed_planned_cup(pregrasp[0],pregrasp[1],arm)
                elif refine_contact and result['pregrasp_reached'] and have('move_hand'):
                    # An unplanned home swing inside a cup/drawer can push
                    # the target away before its next observation. Withdraw
                    # toward the already reached clear stage first.
                    try:
                        current, _ = get_current_eef_pose(arm=arm)
                        current = np.asarray(current,dtype=float)
                        withdrawal = np.asarray(pregrasp[0],dtype=float).copy()
                        if current.shape == (3,) and np.all(np.isfinite(current)):
                            withdrawal[2] = max(float(withdrawal[2]),float(current[2]))
                            move_hand((withdrawal,to_xyzw(pregrasp[1])),arm=arm,allow_lift=False)
                    except (ValueError,RuntimeError,TypeError) as error:
                        _log(f'Failed-grasp withdrawal unavailable: {error}')
                homed=home(arm)if cleared_for_home else False
                if not cleared_for_home:
                    _log('No checked cup escape; keep the arm instead of an unsafe home sweep')
                if (cleared_for_home and (homed or not planned_contact)
                        and abs(float(get_current_joint_positions()[3])-initial_lift) > .005):
                    move_lift(initial_lift)
            except Exception as error:
                _log(f'fixed-lift grasp recovery interrupted: {error}')


def _prepare_cup_grasp(name, arm, grasp, geometry):
    """Stage outside/above the observed cup before a low side approach."""
    if geometry is None:
        return None
    try:
        tcp, current_xyzw = get_current_eef_pose(arm=arm)
        forward = normalize_xy(geometry['position'][:2]-get_robot_position()[0][:2])
        staging = geometry['position']-.18*forward
        side = np.array([-forward[1], forward[0], 0.])
        staging += (.10 if arm == 0 else -.10)*side
        staging[2] = max(float(tcp[2]), float(np.percentile(geometry['points'][:,2],95))+.10)
        target_xyzw = to_xyzw(grasp[1])
        translation_xyzw = current_xyzw
        if have('solve_ik'):
            solve_ik(staging, grasp[1], arm=arm, include_lift=False)
            try:
                solve_ik(staging, to_wxyz(current_xyzw), arm=arm, include_lift=False)
            except (ValueError, RuntimeError):
                # The same clear staging point may be reachable only with
                # the selected grasp wrist. Do not require an infeasible
                # preservation of the starting wrist orientation.
                translation_xyzw = target_xyzw
        # When feasible, separate translation from the larger wrist rotation
        # while clear of the cup/support. Both segments retain the planner's
        # and fixed-lift collision checks.
        rotation_change = min(np.linalg.norm(np.asarray(translation_xyzw)-target_xyzw),
                              np.linalg.norm(np.asarray(translation_xyzw)+target_xyzw))
        translated = bool(move_hand((staging, translation_xyzw), arm=arm, allow_lift=False))
        if not translated and rotation_change <= 1e-6:
            return None
        if rotation_change > 1e-6:
            # Public IK is a kinematic screen, not a promise that the stricter
            # motion planner will accept this wrist. Its rejection may still
            # leave the selected grasp wrist feasible at the same clear point.
            if not move_hand((staging, target_xyzw), arm=arm, allow_lift=False):
                return None
        fresh = geometry_of(name)
        if fresh is None:
            return None
        change = float(np.linalg.norm(fresh['position']-geometry['position']))
        maximum_change = min(.10, max(.04,
            .5*float(np.linalg.norm(np.ptp(geometry['points'], axis=0)))))
        if change > maximum_change:
            _log('Cup observation changed beyond its observed scale; obtain another view')
            return None
        if change > .015:
            _log('Cup view changed at a reached stage; resample here before contact')
            fresh = dict(fresh)
            fresh['resample_after_staging'] = True
        return fresh
    except (ValueError, RuntimeError) as error:
        _log(f'Cup staging unavailable: {error}')
        return None


def _recover_free_grasp(result, arm, working_lift):
    """Restore a failed free-lift attempt before observing a new candidate."""
    if result.get('gripper_closed'):
        open_gripper(arm=arm)
    if not home(arm):
        return False
    if 'start state exceeds hard joint limits' in str(result.get('error', '')):
        open_gripper(arm=1-arm)
        if not home(1-arm):
            return False
    target = RECOVER_GRASP_LIFT_HEIGHT if RECOVER_GRASP_LIFT_HEIGHT is not None else working_lift
    if target is not None and have('move_lift'):
        if (not have('get_current_joint_positions')
                or abs(float(get_current_joint_positions()[3])-float(target)) > .005):
            return bool(move_lift(float(target)))
    return True


def _execute_grasp(name, arm_preference, prefer_top_down=False, geometry_query=None,
                    refine_contact=False, base_cup_approach=False, planned_contact=False):
    """Try the sampled candidates (and the other arm) until one sticks."""

    if planned_contact and not _has_fixed_lift_grasp_tools():return None
    arms = [arm_preference, ARM_FALLBACK if arm_preference == ARM_PRIMARY else ARM_PRIMARY]
    fixed_top_cup = bool(prefer_top_down and 'cup' in name and have('get_object_pose')
                         and _has_fixed_lift_grasp_tools())
    if fixed_top_cup and not _prepare_fixed_grasp_working_height(arm_preference):
        return None
    if not _prepare_bowl_working_height(name, arm_preference):
        return None
    working_lift = (float(get_current_joint_positions()[3])
                    if have('move_lift') and have('get_current_joint_positions') else None)
    if 'bowl' in name and have('grasp_object'):
        rim = _grasp_bowl_rim(name, arm_preference)
        if rim is not None:
            return rim
        # The failed rim lift may leave joint4 above its working height,
        # including within the lift tool's centimetre completion tolerance.
        # Restore before sampling another fixed-height grasp.
        if not _prepare_bowl_working_height(name, arm_preference):
            return None
    pregrasps, grasps = grasp_candidates(name)
    if pregrasps is None:
        _log(f"no grasp candidates for {name!r}")
        if _can_fixed_lift_grasp(name):
            return _grasp_bowl_rim(name, arm_preference, jaw_sign=-1., max_attempts=1)
        return None
    base_contact_forward=None
    if base_cup_approach:
        _,_,yaw=get_robot_position()
        base_contact_forward=np.array([math.cos(yaw),math.sin(yaw),0.])
    def priority(index):
        approach = _approach_vector(grasps[index][1])
        # Candidate index is not semantic after tool-side screening. Select by
        # actual TCP approach direction instead.
        # Equivalent wrist rolls have the same approach. Floating-point noise
        # must not reorder them when refreshing a moved object's pose.
        if prefer_top_down and PREFERRED_GRASP_TILT_DEG is not None:
            return round(abs(float(approach[2])+math.cos(math.radians(PREFERRED_GRASP_TILT_DEG))),6)
        return round(float(approach[2]) if prefer_top_down else abs(float(approach[2])), 6)
    def ordered_candidates():
        indices=range(len(grasps))
        if base_contact_forward is not None:
            # A base-led front approach must not turn into a sideways scrape
            # merely because the next newly sampled index has another axis.
            indices=[i for i in indices if abs(float(_approach_vector(grasps[i][1])[2]))<=.10
                and float(np.dot(_approach_vector(grasps[i][1]),base_contact_forward))>=math.cos(math.radians(30.))]
        return sorted(indices,key=priority)
    order = ordered_candidates()
    cup_stage_backoff_used = False
    for arm in arms:
        for attempt, index in enumerate(order[:MAX_GRASP_CANDIDATES]):
            if index >= len(grasps)and not base_cup_approach:
                continue
            if not (have('grasp_object') and USE_ATOMIC_GRASP):
                open_gripper(arm=arm)
            # A failed closure may push the object. Never reuse its old world
            # position for another attempt.
            if attempt or arm != arms[0]:
                if not _prepare_bowl_working_height(name, arm):
                    return None
                if fixed_top_cup and not _prepare_fixed_grasp_working_height(arm):
                    return None
                fresh_pre, fresh_grasp = grasp_candidates(name)
                if not fresh_grasp:
                    break
                pregrasps, grasps = fresh_pre, fresh_grasp
                fresh_order = ordered_candidates()
                if not fresh_order:break
                index = fresh_order[min(attempt, len(fresh_order)-1)]
                pregrasps, grasps = fresh_pre, fresh_grasp
            # For movable objects use the public atomic grasp sequence. It
            # executes pregrasp, contact, close, measured lift and one post-lift
            # contact sample. Drawer/door primitives intentionally use the lower
            # level path below because their grasp must stay at the handle.
            read_geometry = geometry_query or geometry_of
            source_geometry = read_geometry(name) if have('get_object_pose') else None
            if planned_contact and source_geometry is None:continue
            if base_cup_approach:
                if (source_geometry is None or 'cup'not in name
                        or abs(float(_approach_vector(grasps[index][1])[2]))>.10):
                    continue
                held,result=_fixed_lift_grasp_attempt(pregrasps[index],grasps[index],
                    name,arm,source_geometry,refine_contact=True,base_contact=True,
                    geometry_query=read_geometry)
                _log(f'Base-led10cm cup grasp arm={arm} candidate={index}: {result}')
                if held is not None:return held
                continue
            sampled_top_cup = (fixed_top_cup and
                               float(_approach_vector(grasps[index][1])[2]) <= -.6)
            if _can_fixed_lift_grasp(name) or (sampled_top_cup and source_geometry is not None):
                if source_geometry is None:
                    _log('Cannot confirm the bowl before the next grasp attempt')
                    continue
                held, result = _fixed_lift_grasp_attempt(
                    pregrasps[index], grasps[index], name, arm, source_geometry,
                    **({'planned_contact':True}if planned_contact else{}),
                    **({'geometry_query':geometry_query} if geometry_query is not None else {}),
                    **({'refine_contact':True} if refine_contact else {}))
                _log(f'fixed-lift grasp {name!r} arm={arm} candidate={index}: {result}')
                if held is not None:
                    return held
                if planned_contact:continue
                if (not sampled_top_cup or result.get('failure_phase') not in
                        ('fixed_lift_screen', 'no_carriage_lift_reserve')):
                    continue
            if have("grasp_object") and USE_ATOMIC_GRASP:
                staged_cup = False
                if ('cup' in name and abs(float(_approach_vector(grasps[index][1])[2])) < .6
                        and have('move_hand') and
                        have('get_current_eef_pose') and have('get_robot_position')):
                    source_geometry = _prepare_cup_grasp(name, arm, grasps[index], source_geometry)
                    if source_geometry is None and not cup_stage_backoff_used and have('navigate_relative'):
                        # Docking uses the chassis footprint. A cup stage
                        # nearer the torso can have no self-collision-free
                        # wrist even though its IK exists. Make room once,
                        # then resample in the new public camera/base state.
                        cup_stage_backoff_used = True
                        _log('Cup staging blocked; home before one checked20cm retreat')
                        if not home(arm):
                            return None
                        backed_off = navigate_relative(forward_m=-.20)
                        if backed_off.get('success'):
                            _log('Cup retreat reached; resample current poses before staging')
                            fresh_pre, fresh_grasp = grasp_candidates(name)
                            if not fresh_grasp:
                                return None
                            pregrasps, grasps = fresh_pre, fresh_grasp
                            fresh_order = sorted(range(len(grasps)), key=priority)
                            index = fresh_order[min(attempt, len(fresh_order)-1)]
                            source_geometry = read_geometry(name)
                            source_geometry = _prepare_cup_grasp(name, arm, grasps[index], source_geometry)
                    if source_geometry is None:
                        home(arm)
                        continue
                    if source_geometry.get('resample_after_staging', False):
                        previous_q = np.asarray(grasps[index][1], dtype=float)
                        previous_approach = _approach_vector(previous_q)
                        fresh_pre, fresh_grasp = grasp_candidates(name)
                        compatible = ([] if not fresh_grasp else [i for i, pose in enumerate(fresh_grasp)
                            if abs(float(_approach_vector(pose[1])[2])) < .6 and
                            float(np.dot(_approach_vector(pose[1]), previous_approach)) > .85])
                        if not compatible:
                            home(arm)
                            continue
                        # Stay at the already-planned clear stage. Use the
                        # current-frame pair closest to that wrist, rather
                        # than homing/restaging or contacting the stale pose.
                        index = max(compatible, key=lambda i:abs(float(np.dot(
                            np.asarray(fresh_grasp[i][1]), previous_q))))
                        pregrasps, grasps = fresh_pre, fresh_grasp
                        source_geometry = dict(source_geometry)
                        source_geometry.pop('resample_after_staging', None)
                    staged_cup = True
                if staged_cup and _has_fixed_lift_grasp_tools():
                    # Preserve the carriage reserve through a side pinch as
                    # well as a top pinch. Use the same sampled current-view
                    # pair and the existing fixed-height planner; after closing,
                    # its measured incremental carriage lift keeps the wrist.
                    held, result = _fixed_lift_grasp_attempt(
                        pregrasps[index], grasps[index], name, arm, source_geometry,
                        **({'planned_contact':True}if planned_contact else{}),
                        **({'geometry_query':geometry_query} if geometry_query is not None else {}),
                        **({'refine_contact':True} if refine_contact else {}))
                    _log(f'fixed-lift cup grasp arm={arm} candidate={index}: {result}')
                    if held is not None:
                        return held
                    if planned_contact:continue
                    if result.get('failure_phase') not in ('fixed_lift_screen', 'no_carriage_lift_reserve'):
                        # The helper already restored the arm/carriage after
                        # motion. Obtain another current pair instead of
                        # repeating the failed contact with a different lift.
                        continue
                try:
                    result = grasp_object(
                        (pregrasps[index][0], to_xyzw(pregrasps[index][1])),
                        (grasps[index][0], to_xyzw(grasps[index][1])),
                        name, arm=arm,
                    )
                except Exception as error:
                    _log(f"grasp_object candidate={index} raised: {error!r}")
                    result = None
                physically_held = (
                    isinstance(result, dict)
                    and bool(result.get("postgrasp_lift_reached"))
                    and bool(result.get("object_retained"))
                )
                if isinstance(result, dict) and (
                    bool(result.get("success"))
                    or (ACCEPT_PHYSICAL_HELD_WITHOUT_RETENTION and physically_held)
                ):
                    return {"arm": arm, "index": index, "grasp": grasps[index],
                            "lift_done": True, "result": result,
                            "source_geometry": source_geometry,
                            "physical_hold_only": not bool(result.get("success"))}
                _log(f"grasp_object {name!r} arm={arm} candidate={index} -> {result}")
                if RECOVER_GRASP_FAILURE and isinstance(result,dict):
                    # A failed pregrasp execution may already have moved the
                    # arm into a blocked pose despite pregrasp_reached=False.
                    # Restore through normal tools before the next candidate.
                    if not _recover_free_grasp(result, arm, working_lift):
                        return None
                continue
            ok, phase = _grasp_with_pair(pregrasps[index], grasps[index], arm)
            _log(f"grasp {name!r} arm={arm} candidate={index} -> {ok} ({phase})")
            if ok:
                return {"arm": arm, "index": index, "grasp": grasps[index],
                        "source_geometry": source_geometry}
    if _can_fixed_lift_grasp(name):
        # A reachable opposite rim roll can still slip and disturb the bowl.
        # Give the normal sampled grasps their first chance; only then obtain
        # a fresh rim and permit one physical attempt with the opposite roll.
        return _grasp_bowl_rim(name, arm_preference, jaw_sign=-1., max_attempts=1)
    return None


def _grasp_bowl_rim(name, arm, jaw_sign=1., max_attempts=3):
    """Pinch a visible rim rather than closing in the empty bowl centre."""
    if not _prepare_bowl_working_height(name, arm):
        return None
    geometry = geometry_of(name)
    if geometry is None:
        return None
    points = geometry['points']
    rim = points[points[:, 2] >= np.percentile(points[:, 2], 92)]
    base = np.asarray(get_robot_position()[0][:2])
    distances = np.linalg.norm(rim[:, :2]-base, axis=1)
    near = rim[distances <= np.percentile(distances, 25)]
    grasp = np.median(near, axis=0)
    # Pinch one wall with one pad inside and the other outside.  Using the
    # median Z of the whole upper wall put both pads roughly halfway down the
    # tapered bowl, where the bowl was squeezed upward and slipped during the
    # measured lift.  Stay just below the actual lip instead.
    grasp[2] = float(points[:, 2].max() - .012)
    jaw = normalize_xy(grasp[:2]-geometry['position'][:2])
    # A mathematically vertical TCP leaves Lift2 at a wrist singularity in
    # this scene.  Keep the fingers horizontal/radial as requested, while
    # approaching the same lip at a small tangent tilt.  Both signs are valid
    # rim pinches and give the planner two non-singular elbow branches.
    tangent = np.cross(jaw, np.array([0., 0., 1.]))
    tangent /= max(float(np.linalg.norm(tangent)), 1e-12)
    robot_forward = normalize_xy(geometry['position'][:2]-base)
    if np.dot(tangent, robot_forward) < 0:
        tangent = -tangent
    attempts = 0
    fixed = _can_fixed_lift_grasp(name)
    for tilt_deg, candidate_arm in ((t, a) for t in (20., -20., 30.) for a in (arm, 1-arm)):
        tilt = math.radians(tilt_deg)
        approach = math.cos(tilt)*np.array([0.,0.,-1.])+math.sin(tilt)*tangent
        # An explicitly requested opposite roll preserves the pinch line.
        # Its call site must leave normal sampled grasps ahead of this option.
        closure = jaw_sign*jaw
        q = _quat_wxyz_from_matrix(np.column_stack((approach, closure, np.cross(approach, closure))))
        pre = grasp - .05*approach
        if have('solve_ik') and not fixed:
            try:
                solve_ik(pre, q, arm=candidate_arm, include_lift=not fixed)
                solve_ik(grasp, q, arm=candidate_arm, include_lift=not fixed)
            except (ValueError, RuntimeError):
                continue
        # Keep the 300s budget for fresh sampled candidates if the
        # collision planner rejects these self-computed lip pinches.
        if attempts >= max_attempts:
            return None
        if fixed:
            held, result = _fixed_lift_grasp_attempt((pre, q), (grasp, q), name,
                candidate_arm, geometry)
            if (result.get('failure_phase') == 'fixed_lift_screen'
                    and result.get('screening_endpoint') == 'pregrasp'):
                # A high lip can leave its5cm-above staging pose outside the
                # fixed-height arm workspace. Keep the same observed contact
                # and wrist, but screen one closer2.5cm stage. The public
                # planner still checks the complete path from the current arm;
                # no rejected trajectory or contact endpoint is accepted.
                nearer_pre = grasp-.025*approach
                held, result = _fixed_lift_grasp_attempt((nearer_pre, q), (grasp, q),
                    name, candidate_arm, geometry)
            if result.get('failure_phase') == 'fixed_lift_screen':
                continue
            attempts += 1
            if held is not None:
                _log(f'bowl rim grasp arm={candidate_arm} tilt={tilt_deg:g} jaw={jaw_sign:+g}: {result}')
                return held
        else:
            attempts += 1
            result = grasp_object((pre, to_xyzw(q)), (grasp, to_xyzw(q)), name, arm=candidate_arm)
        _log(f'bowl rim grasp arm={candidate_arm} tilt={tilt_deg:g} jaw={jaw_sign:+g}: {result}')
        if result.get('success'):
            return {'arm':candidate_arm, 'index':f'visible_rim_{tilt_deg:g}',
                    'grasp':(grasp,q), 'lift_done':True, 'source_geometry':geometry}
        if result.get('grasp_reached') or result.get('gripper_closed'):
            # A physical attempt can displace the bowl. Let the sampler
            # obtain fresh public geometry instead of reusing this rim.
            if not fixed:
                open_gripper(arm=candidate_arm)
                home(candidate_arm)
            return None
    return None


def _room_route_checkpoints(route, spacing=.75):
    """Select fewer short goals from a dense, public room route.

    The existing navigator checks each selected goal from the measured base
    pose. This is a calling strategy, not permission to skip collision checks
    or to change the footprint recorded in the original route.
    """
    poses = np.asarray(route.get('waypoints_world_xyyaw', []), dtype=float)
    if (poses.ndim != 2 or poses.shape[1] != 3 or len(poses) < 3
            or not np.all(np.isfinite(poses))):
        return None
    length = float(np.linalg.norm(np.diff(poses[:, :2], axis=0), axis=1).sum())
    if length < 1.5:
        return None

    def yaw_distance(a, b):
        return abs(math.atan2(math.sin(a-b), math.cos(a-b)))

    compressed = [poses[0]]
    for i in range(1, len(poses)-1):
        before = poses[i, :2]-compressed[-1][:2]
        after = poses[i+1, :2]-poses[i, :2]
        cross = before[0]*after[1]-before[1]*after[0]
        if (abs(cross) <= 1e-6 and np.dot(before, after) >= 0
                and yaw_distance(poses[i, 2], compressed[-1][2]) <= math.radians(2)):
            continue
        compressed.append(poses[i])
    compressed.append(poses[-1])
    goals = []

    def append_goal(pose):
        previous = goals[-1] if goals else poses[0]
        if (np.linalg.norm(pose[:2]-previous[:2]) > 1e-6
                or yaw_distance(pose[2], previous[2]) > 1e-6):
            goals.append(pose.copy())

    travel = 0.
    i = 1
    while i < len(poses):
        previous, current = poses[i-1], poses[i]
        step = float(np.linalg.norm(current[:2]-previous[:2]))
        turn = yaw_distance(current[2], previous[2])
        if step < 1e-6 and turn > 1e-6:
            append_goal(previous)
            j = i
            while j+1 < len(poses) and np.linalg.norm(poses[j+1, :2]-current[:2]) < 1e-6:
                j += 1
            append_goal(poses[j])
            travel = 0.
            i = j+1
            continue
        if turn > 1e-6:
            append_goal(previous)
            append_goal(current)
            travel = 0.
        else:
            travel += step
            if travel >= spacing:
                append_goal(current)
                travel = 0.
        i += 1
    append_goal(poses[-1])
    if len(goals)+2 >= len(compressed)-1:
        return None
    if any(np.linalg.norm(b[:2]-a[:2]) > 1.
           for a, b in zip([poses[0], *goals], goals)):
        return None
    return goals


def room_checkpoint_has_usable_progress(result, goal, next_goal):
    """A nearby intermediate stop can seed another fully checked nav call."""
    if not (result.get('alternative_candidate_reached') and result.get('movement_performed')):
        return False
    try:
        actual = np.asarray(result.get('final_pose'), dtype=float)
    except (ValueError, TypeError):
        return False
    return bool(actual.shape == (3,) and np.all(np.isfinite(actual))
                and np.linalg.norm(actual[:2]-np.asarray(goal)[:2]) <= .2
                and np.linalg.norm(np.asarray(next_goal)[:2]-actual[:2]) <= 1.)


def follow_room_route(route):
    goals = _room_route_checkpoints(route)
    if goals is None:
        return navigate_to_pose(route)
    for index, goal in enumerate(goals):
        result = navigate_to_pose(goal.tolist())
        if not result.get('requested_goal_reached'):
            if (index+1 < len(goals)
                    and room_checkpoint_has_usable_progress(result, goal, goals[index+1])):
                # This is only an intermediate route checkpoint. The public
                # tool explicitly permits the caller to recover from a reached
                # alternative. Ask it to plan/check the next short leg from
                # the actual pose; never mark this missed goal as reached.
                _log('Nearby intermediate stop reached; plan the next route checkpoint')
                continue
            # Retain all original metadata. The navigator replans from the
            # current measured pose if the prepared route origin is stale.
            return navigate_to_pose(route)
    return result


def enter_room(room, observe=False):
    if not have('get_room_context'):
        return True
    context = get_room_context()
    if context.get('current_room') == room:
        return True
    destination = room+'.transfer'
    if observe:
        points = context.get('destinations_world_xyyaw', {}).get(room, {})
        viewpoints = sorted(name for name in points if name.startswith('observation'))
        if viewpoints:
            destination = room+'.'+viewpoints[0]
    route = get_room_navigation_route(destination)
    if not route.get('success') and destination != room+'.transfer':
        route = get_room_navigation_route(room+'.transfer')
    if not route.get('success'):
        _log(f'Room route unavailable: {route}')
        return False
    result = follow_room_route(route)
    return bool(result.get('requested_goal_reached'))


def cup_axis_from_public_rim(points):
    """Fit a round cup rim without including its handle in the body centre."""
    points = np.asarray(points, dtype=float)
    if len(points) < 16 or np.ptp(points[:, 2]) < .04:
        return None
    rim = points[points[:, 2] >= np.percentile(points[:, 2], 75)]
    xy = rim[:, :2]
    origin = np.median(xy, axis=0)
    local = xy-origin
    radius = float(np.clip(.5*np.linalg.norm(np.ptp(local, axis=0)), .02, .055))
    result = least_squares(
        lambda p: np.linalg.norm(local-p[:2], axis=1)-p[2],
        [0., 0., radius], bounds=([-.07, -.07, .015], [.07, .07, .06]),
        loss='soft_l1', f_scale=.003, max_nfev=100)
    centre = origin+result.x[:2]
    angles = np.sort(np.arctan2(xy[:, 1]-centre[1], xy[:, 0]-centre[0]))
    coverage = 2*math.pi-float(np.diff(np.r_[angles, angles[0]+2*math.pi]).max())
    if (not result.success or result.x[2] > .043 or
            float(np.median(np.abs(result.fun))) > .003 or coverage < math.pi/3):
        return None
    return centre


def cup_topdown_avoiding_protrusion(points, centre, fallback):
    """Keep the jaw away from one coherent protrusion outside the visible rim.

    A cup handle need not dominate the whole-cloud PCA. Require a qualified
    rim and several consistent radial outliers before changing its wrist.
    Missing/ambiguous evidence keeps the original orientation.
    """
    try:
        points = np.asarray(points,dtype=float)
        centre = np.asarray(centre,dtype=float)
        if (points.ndim != 2 or points.shape[1] != 3 or len(points) < 16
                or centre.shape != (2,) or not np.all(np.isfinite(np.r_[points.ravel(),centre]))
                or np.ptp(points[:,2]) < .04):
            return fallback
        radial = points[:,:2]-centre
        distance = np.linalg.norm(radial,axis=1)
        rim = points[:,2] >= np.percentile(points[:,2],75)
        radius = float(np.median(distance[rim]))
        outside = distance > radius+.008
        if not .015 <= radius <= .043 or int(outside.sum()) < 4:
            return fallback
        vector = np.mean(radial[outside]/distance[outside,None],axis=0)
        coherence = float(np.linalg.norm(vector))
        ratio = float(np.median(distance[outside])/radius)
        if coherence < .8 or not 1.15 <= ratio <= 2.5:
            return fallback
        protrusion = vector/coherence
        old_jaw = Rotation.from_quat(to_xyzw(fallback)).apply([0.,1.,0.])
        if abs(float(np.dot(old_jaw[:2],protrusion))) <= .35:
            return fallback
        jaw = np.array([-protrusion[1],protrusion[0],0.])
        if np.dot(jaw,old_jaw) < 0.:
            jaw = -jaw
        approach = np.array([0.,0.,-1.])
        return _quat_wxyz_from_matrix(np.column_stack((approach,jaw,np.cross(approach,jaw))))
    except (ValueError,RuntimeError,TypeError):
        return fallback


def cup_visible_handle_contact(points, centre, legacy_vertical):
    """Offer a measured upper handle when it lies across the body's jaw."""
    try:
        points=np.asarray(points,dtype=float);centre=np.asarray(centre,dtype=float)
        if (points.ndim!=2 or points.shape[1]!=3 or len(points)<16 or centre.shape!=(2,)
                or not np.all(np.isfinite(np.r_[points.ravel(),centre])) or np.ptp(points[:,2])<.04):
            return None
        radial=points[:,:2]-centre;distance=np.linalg.norm(radial,axis=1)
        rim=points[:,2]>=np.percentile(points[:,2],75)
        radius=float(np.median(distance[rim]));outside=distance>radius+.008
        if not .015<=radius<=.043 or int(outside.sum())<6:
            return None
        vector=np.mean(radial[outside]/distance[outside,None],axis=0)
        coherence=float(np.linalg.norm(vector));ratio=float(np.median(distance[outside])/radius)
        if coherence<.8 or not 1.15<=ratio<=2.5:
            return None
        jaw=Rotation.from_quat(to_xyzw(legacy_vertical)).apply([0.,1.,0.])[:2]
        if abs(float(np.dot(jaw/np.linalg.norm(jaw),vector/coherence)))<.7:
            return None
        protrusion=points[outside]
        upper=protrusion[protrusion[:,2]>=np.percentile(protrusion[:,2],60)]
        return np.median(upper,axis=0) if len(upper)>=3 else None
    except (ValueError,RuntimeError,TypeError):
        return None


def cup_top_tilts(vertical, forward, degrees=25.):
    jaw = Rotation.from_quat(to_xyzw(vertical)).apply([0.,1.,0.])
    return sorted((rotate_wxyz(vertical,jaw,math.radians(degrees)),
                   rotate_wxyz(vertical,jaw,math.radians(-degrees))),
        key=lambda q:-float(np.dot(_approach_vector(q)[:2],forward[:2])))


def reachable_cup_top_wrists(grasp, vertical, legacy_vertical, forward, arm):
    """Select up to two wrists using existing fixed-carriage public IK.

    A handle-free jaw can require a tilt the current arm cannot reach.
    Screen gentler tilts and the previous jaw before any physical approach.
    No joint state, lift target, planner, or collision rule is changed here.
    """
    changed_jaw = (Rotation.from_quat(to_xyzw(vertical)).inv()*
                   Rotation.from_quat(to_xyzw(legacy_vertical))).magnitude() > 1e-6
    candidates = ([*cup_top_tilts(vertical,forward,10.),vertical,
                   *cup_top_tilts(vertical,forward)] if changed_jaw else
                  [*cup_top_tilts(vertical,forward),
                   *cup_top_tilts(vertical,forward,10.),vertical])
    candidates += cup_top_tilts(legacy_vertical,forward)
    tested = []; feasible = []
    for quaternion in candidates:
        rotation = Rotation.from_quat(to_xyzw(quaternion))
        if any((rotation.inv()*old).magnitude() < 1e-6 for old in tested):
            continue
        tested.append(rotation)
        pregrasp = np.asarray(grasp)-.08*_approach_vector(quaternion)
        try:
            for position in (pregrasp,grasp):
                solution = np.asarray(solve_ik(position,quaternion,arm=arm,include_lift=False),dtype=float)
                if solution.shape != (20,) or not np.all(np.isfinite(solution)):
                    raise ValueError('Public IK did not return a finite20D solution')
        except (ValueError,RuntimeError,TypeError):
            continue
        feasible.append(np.asarray(quaternion,dtype=float).copy())
        if len(feasible) == 2:
            break
    return feasible


def recover_cup_geometry_from_current_crop(name, previous):
    """Reacquire a disturbed cup using current RGB-D and its last public cloud.

    A weak full-frame mask proposes one crop, never a motion target. The crop
    must pass the normal SAM score and public 3-D continuity checks before its
    mask is projected in the unchanged full camera frame.
    """
    if not all(have(tool) for tool in (
            'get_env_observation', 'segment_sam3_text_prompt', 'get_object_pose')):
        return None
    try:
        old = np.asarray(previous['points'], dtype=float)
        if (old.ndim != 2 or old.shape[1] != 3 or len(old) < 4
                or not np.all(np.isfinite(old))):
            return None
        old_size = float(np.linalg.norm(np.ptp(old, axis=0)))
        if old_size <= 1e-6:
            return None
        rgb, _ = get_env_observation()
        rgb = np.asarray(rgb)
        height, width = rgb.shape[:2]
        proposals = []
        for item in segment_sam3_text_prompt(rgb, 'cup'):
            score = float(item.get('score', 0.))
            mask = np.asarray(item['mask'], dtype=bool)
            if np.isfinite(score) and mask.shape == (height, width) and mask.sum() >= 4:
                proposals.append((score, mask))
        if not proposals:
            return None
        windows = set()
        # A high semantic score is only a crop proposal. It must not hide a
        # lower-ranked cup that agrees with the last public3D observation.
        # Bound the extra work and avoid evaluating the same crop twice.
        for _, proposal in sorted(proposals,key=lambda entry:entry[0],reverse=True)[:3]:
            yy, xx = np.nonzero(proposal)
            cx, cy = .5*(xx.min()+xx.max()), .5*(yy.min()+yy.max())
            half = max(24., float(max(np.ptp(xx)+1, np.ptp(yy)+1)))
            x0, x1 = max(0, int(np.floor(cx-half))), min(width, int(np.ceil(cx+half)))
            y0, y1 = max(0, int(np.floor(cy-half))), min(height, int(np.ceil(cy+half)))
            window=(x0,x1,y0,y1)
            if window in windows:continue
            windows.add(window)
            crop = rgb[y0:y1, x0:x1]
            candidates = segment_sam3_text_prompt(crop, 'cup')
            for item in sorted(candidates, key=lambda entry: float(entry.get('score', 0.)), reverse=True)[:10]:
                score = float(item.get('score', 0.))
                mask = np.asarray(item['mask'], dtype=bool)
                if (not np.isfinite(score) or score < .10 or mask.shape != crop.shape[:2]
                        or mask.sum() < 4):
                    continue
                selected = np.zeros((height, width), dtype=bool)
                selected[y0:y1, x0:x1] = mask
                try:
                    position, quaternion, extent, points, _ = get_object_pose(
                        name, return_bbox_extent=True, mask=selected)
                except (ValueError,RuntimeError,TypeError):
                    continue
                if position is None or points is None:
                    continue
                points = np.asarray(points, dtype=float)
                position = np.asarray(position, dtype=float)
                if (points.ndim != 2 or points.shape[1] != 3 or len(points) < 4
                        or position.shape != (3,) or not np.all(np.isfinite(points))
                        or not np.all(np.isfinite(position))):
                    continue
                size = float(np.linalg.norm(np.ptp(points, axis=0)))
                delta = np.mean(points, axis=0)-np.mean(old, axis=0)
                if (not .5*old_size <= size <= 1.8*old_size
                        or np.linalg.norm(delta) > max(.12, 1.5*old_size)
                        or abs(delta[2]) > max(.04, float(np.ptp(old[:, 2])))):
                    continue
                _log('Recovered disturbed cup from a qualified current crop and public geometry continuity')
                return {'name': name, 'position': position,
                        'quaternion_wxyz': np.asarray(quaternion, dtype=float),
                        'extent': None if extent is None else np.asarray(extent, dtype=float),
                        'points': points, 'approximate': False}
    except (ValueError, RuntimeError, TypeError, KeyError) as error:
        _log(f'Current cup crop unavailable: {error}')
    return None


def _open_top_grasp(name, arm_preference, extents=None, incremental_lift=False,
                    geometry_query=None, refine_contact=False, planned_contact=False):
    """Self-computed top-down grasp (used when the sampler's poses are unusable)."""
    if not _prepare_bowl_working_height(name, arm_preference):
        return None
    working_lift = (float(get_current_joint_positions()[3])
                    if have('move_lift') and have('get_current_joint_positions') else None)
    fixed_cup = bool(incremental_lift and 'cup' in name and _has_fixed_lift_grasp_tools())
    last_public_geometry = None
    disturbed_failure = False
    vertical_contact_retry = False
    deeper_contact = False
    depth_retry_quaternion = None
    crop_used = False
    screened_quaternions = []
    reactive_handle = bool(refine_contact and fixed_cup and geometry_query is not None)
    body_attempts = {}
    handle_tried = set()
    contact_kind = 'body'
    def current_candidates(candidate_arm):
        nonlocal last_public_geometry, crop_used, screened_quaternions, contact_kind
        screened_quaternions = []
        contact_kind = 'body'
        if fixed_cup and not _prepare_fixed_grasp_working_height(candidate_arm):
            return None
        geometry = (geometry_query or geometry_of)(name)
        if (geometry is None and fixed_cup and disturbed_failure
                and last_public_geometry is not None and not crop_used):
            crop_used = True
            geometry = recover_cup_geometry_from_current_crop(name, last_public_geometry)
        if geometry is None:
            return None
        last_public_geometry = geometry
        forward = normalize_xy(geometry['position'][:2]-get_robot_position()[0][:2])
        vertical = topdown_for_points(geometry['points'], forward)
        legacy_vertical = np.asarray(vertical,dtype=float).copy()
        grasp = geometry['position'].copy()
        centre = None
        if 'cup' in name:
            centre = cup_axis_from_public_rim(geometry['points'])
            if centre is not None:
                grasp[:2] = centre
        # Pinch just below the visible surface. A small tilt avoids Lift2's
        # vertical wrist singularity; local Y closes across the observed width.
        grasp[2] -= .008
        if fixed_cup and centre is not None:
            # A partial-view OBB centre is well below an upright cup's lip.
            # Pinch its visible upper body so the fingers need less depth
            # inside the drawer. Keep the measured rim axis and same wrist.
            # Use the body-engaging lip contact first. A failed vertical
            # approach can try a shallower current lip with the same wrist;
            # the contact controller now stops at confirmed TCP agreement
            # instead of pressing until its joint-tracking budget expires.
            lip_inset = .004 if vertical_contact_retry else .012
            if deeper_contact and geometry_query is not None and not vertical_contact_retry:
                # A confirmed empty/slipped/visibly stationary cup needs a
                # different body contact, not the same shallow lip again.
                # Bound the deeper attempt by its current observed height.
                height = float(np.percentile(geometry['points'][:,2],95)
                               -np.percentile(geometry['points'][:,2],5))
                lip_inset = min(.024, max(.012, .4*height))
            grasp[2] = max(grasp[2], float(np.percentile(geometry['points'][:, 2], 95))-lip_inset)
            if refine_contact:
                vertical = cup_topdown_avoiding_protrusion(geometry['points'],centre,vertical)
        def handle_candidate():
            nonlocal screened_quaternions,contact_kind
            if not reactive_handle or candidate_arm in handle_tried or centre is None:
                return None
            target=cup_visible_handle_contact(geometry['points'],centre,legacy_vertical)
            if target is None:
                return None
            handle_tried.add(candidate_arm)
            wrists=reachable_cup_top_wrists(target,legacy_vertical,legacy_vertical,forward,candidate_arm)
            if not wrists:
                return None
            screened_quaternions=wrists;contact_kind='handle'
            return target,wrists,legacy_vertical,geometry,False
        if reactive_handle and body_attempts.get(candidate_arm,0)>0:
            alternative=handle_candidate()
            if alternative is not None:
                return alternative
        if reactive_handle and body_attempts.get(candidate_arm,0)>=2:
            return grasp,[],vertical,geometry,False
        quaternions = cup_top_tilts(vertical,forward)
        if refine_contact and fixed_cup:
            screened_quaternions = reachable_cup_top_wrists(
                grasp,vertical,legacy_vertical,forward,candidate_arm)
            quaternions = screened_quaternions
            if not quaternions:
                alternative=handle_candidate()
                if alternative is not None:
                    return alternative
        depth_target_retry = bool(fixed_cup and centre is not None
                                  and (vertical_contact_retry or deeper_contact))
        return grasp, quaternions, vertical, geometry, depth_target_retry
    observed = current_candidates(arm_preference)
    if observed is None:
        return None
    grasp, quaternions, vertical, geometry, depth_target_retry = observed
    for arm in dict.fromkeys((arm_preference, 1-arm_preference)):
        if have('grasp_object'):
            for attempt in range(3 if reactive_handle else 2):
                if attempt or arm != arm_preference:
                    observed = current_candidates(arm)
                    if observed is None:
                        return None
                    grasp, quaternions, vertical, geometry, depth_target_retry = observed
                if not quaternions:
                    break
                candidate_index=(body_attempts.get(arm,0) if contact_kind=='body' else 0) if reactive_handle else attempt
                if reactive_handle and contact_kind=='body':
                    body_attempts[arm]=candidate_index+1
                # Keep the prior reached wrist for a small vertical miss.
                # A fresh cloud can flip an equivalent PCA axis or put the
                # opposite tilt first; neither calls for another wrist roll.
                # Position still comes from the newly observed cup lip.
                quaternion = (depth_retry_quaternion.copy()
                    if depth_target_retry and depth_retry_quaternion is not None
                        and not(refine_contact and deeper_contact and not vertical_contact_retry)
                    else quaternions[min(candidate_index,len(quaternions)-1)])
                pregrasp = grasp - .08 * _approach_vector(quaternion)
                fixed = fixed_cup or _can_fixed_lift_grasp(name)
                # Skip numerically impossible wrists before the atomic tool
                # opens/moves the hand. Its own collision planner still makes
                # the final feasibility decision for every executed grasp.
                if have('solve_ik') and not fixed:
                    try:
                        solve_ik(pregrasp, quaternion, arm=arm, include_lift=not fixed)
                    except (ValueError, RuntimeError):
                        continue
                if fixed:
                    if reactive_handle and contact_kind=='handle':
                        _log('Body grasp unavailable; try the currently observed cup handle with the original jaw')
                    reuse_screen = bool(refine_contact and any(
                        (Rotation.from_quat(to_xyzw(quaternion)).inv()*
                         Rotation.from_quat(to_xyzw(q))).magnitude() < 1e-6 for q in screened_quaternions))
                    held, result = _fixed_lift_grasp_attempt((pregrasp, quaternion),
                        (grasp, quaternion), name, arm, geometry,
                        **({'planned_contact':True}if planned_contact else{}),
                        **({'geometry_query':geometry_query} if geometry_query is not None else {}),
                        **({'refine_contact':True} if refine_contact else {}),
                        **({'endpoint_screened':True} if reuse_screen else {}))
                    if fixed_cup:
                        _log(f'fixed-lift top cup arm={arm}: {result}')
                        middle = grasp.copy(); middle[2] = float(geometry['position'][2])-.008
                        if (held is None and contact_kind=='body' and result.get('failure_phase') == 'fixed_lift_screen'
                                and grasp[2] > middle[2]+1e-6):
                            # Only a read-only IK rejection can reuse this
                            # observation for the original lower target. A
                            # physical failure must obtain fresh geometry.
                            middle_pre = middle-.08*_approach_vector(quaternion)
                            held, result = _fixed_lift_grasp_attempt((middle_pre, quaternion),
                                (middle, quaternion), name, arm, geometry,
                                **({'planned_contact':True}if planned_contact else{}),
                                **({'geometry_query':geometry_query} if geometry_query is not None else {}),
                                **({'refine_contact':True} if refine_contact else {}))
                            _log(f'fixed-lift original-height top cup arm={arm}: {result}')
                    if held is not None:
                        if reactive_handle:
                            held['contact_kind']=contact_kind
                        return held
                    if fixed_cup and not result.get('success'):
                        # Contact approaches can disturb/occlude a cup before
                        # closing, too. Recovery still requires a current RGB-D
                        # crop with the existing score and identity gates.
                        disturbed_failure |= bool(result.get('pregrasp_reached')
                                                  or result.get('gripper_closed'))
                        if contact_kind=='handle':
                            vertical_contact_retry=False;deeper_contact=False;depth_retry_quaternion=None
                            continue
                        # Retain an aligned wrist after a small vertical miss.
                        # A failed pinch/lift can instead try the deeper lip
                        # contact. Both use newly observed position and retain
                        # all original contact/lift/identity acceptance gates.
                        vertical_contact_retry = bool(
                            result.get('failure_phase') == 'fixed_lift_contact'
                            and .008 <= result.get('contact_vertical_residual_m', -1.) <= .025
                            # A current support-qualified cup observation can
                            # retry an aligned13--20mm lateral miss with the
                            # reached wrist. This only selects a fresh,
                            # shallower attempt; contact acceptance remains
                            # the original15mm/7deg measured gate.
                            and result.get('contact_horizontal_residual_m', 1.) <= (
                                .020 if geometry_query is not None else .012)
                            and result.get('contact_orientation_error_rad', math.pi) <= math.radians(7.))
                        deeper_contact = bool(result.get('gripper_closed') and
                            result.get('failure_phase') in ('contact_check', 'carriage_lift',
                                'cup_lift_compensation', 'object_visibly_not_lifted'))
                        depth_retry_quaternion = (np.asarray(quaternion, dtype=float).copy()
                            if vertical_contact_retry or deeper_contact else None)
                else:
                    result = grasp_object((pregrasp, to_xyzw(quaternion)),
                        (grasp, to_xyzw(quaternion)), name, arm=arm)
                if result.get('success'):
                    return {'arm': arm, 'index': 'tilted_topdown', 'grasp': (grasp, quaternion),
                            'lift_done': True, 'source_geometry': geometry}
                if RECOVER_GRASP_FAILURE and not fixed:
                    if not _recover_free_grasp(result, arm, working_lift):
                        return None
            continue
        quaternion = vertical
        pregrasp = grasp + np.array([0.0, 0.0, .08])
        open_gripper(arm=arm)
        if not try_move_to(pregrasp, quaternion, arm=arm):
            continue
        if not try_move_to(grasp, quaternion, arm=arm, max_steps=80):
            continue
        if close_gripper(arm=arm) is False:
            continue
        try:
            held = bool(check_object_in_hand(arm=arm))
        except Exception as error:
            _log(f"check_object_in_hand failed after fallback close: {error!r}")
            held = False
        if held:
            return {"arm": arm, "index": "topdown", "grasp": (grasp, quaternion),
                    "source_geometry": geometry}
    return None


# --------------------------------------------------------------------------
# Family programs
# --------------------------------------------------------------------------


def horizontal_receiving_floor(points, inside):
    """Find a supported horizontal patch in the lower visible box interior."""
    if len(points) < 20 or not np.all(np.isfinite(points)):
        return None
    low, high = np.percentile(points[:, 2], [5, 95])
    _, indices = cKDTree(points).query(points, k=min(12, len(points)))
    neighbors = points[indices]
    centered = neighbors-neighbors.mean(axis=1, keepdims=True)
    covariance = np.einsum('nki,nkj->nij', centered, centered)/(neighbors.shape[1]-1)
    values, axes = np.linalg.eigh(covariance)
    normals = axes[:, :, 0]
    keep = (inside & (points[:, 2] <= low+.5*(high-low))
            & (np.abs(normals[:, 2]) >= math.cos(math.radians(15.)))
            & (values[:, 1] >= 4e-6) & (values[:, 0] <= .1*values[:, 1]))
    flat = points[keep]
    if len(flat) < 20:
        return None
    flat = flat[np.argsort(flat[:, 2])]
    groups = np.split(flat, np.flatnonzero(np.diff(flat[:, 2]) > .015)+1)
    floors = []
    for group in groups:
        if len(group) < 20 or np.ptp(np.percentile(group[:, 2], [5, 95])) > .015:
            continue
        # A strip of wall pixels is not a horizontal receiving surface.
        if np.linalg.eigvalsh(np.cov(group[:, :2].T))[0] < 2.5e-5:
            continue
        floors.append(float(np.median(group[:, 2])))
    return max(floors) if floors else None


def receiving_floor(target, center_from_bounds=False):
    """Find a visible floor inside a front-open box using its public cloud.

    The median of all cabinet pixels is often on the rear wall. Excluding
    the observed horizontal boundary separates the interior floor from walls
    and the supporting counter around the box.
    """
    points = target['points']
    origin = np.median(points[:, :2], axis=0)
    _, axes = np.linalg.eigh(np.cov(points[:, :2].T))
    coordinates = (points[:, :2]-origin) @ axes
    lower, upper = np.percentile(coordinates, [2, 98], axis=0)
    centre = origin + .5*(lower+upper) @ axes.T
    inset = .15*(upper-lower)
    inside = np.all((coordinates >= lower+inset) &
                    (coordinates <= upper-inset), axis=1)
    if center_from_bounds:
        # A cabinet mask can include its support and the vertical front lip.
        # Taking the lowest interior pixels then puts the insertion wrist
        # below the visible shelf. Prefer a genuine horizontal patch while
        # retaining the full observed footprint for the insertion centre.
        horizontal = horizontal_receiving_floor(points, inside)
        if horizontal is not None:
            _log(f'Visible horizontal receiving surface z={horizontal:.3f}m')
            return centre, horizontal
    interior = points[inside]
    if len(interior) >= 10:
        floor_z = float(np.percentile(interior[:, 2], 10))
        floor = interior[interior[:, 2] <= floor_z+.012]
        if len(floor) >= 4:
            # A front-open cabinet can expose only a front/side floor patch.
            # Its roof/outer faces still reveal the complete XY footprint.
            # Use that observed centre for insertion while retaining the
            # measured interior floor height; a visible patch is not a centre.
            floor_xy = centre if center_from_bounds else np.median(floor[:, :2], axis=0)
            return floor_xy, float(np.median(floor[:, 2]))
    # This is an observed bounding-box centre, not the median of a rear wall.
    return centre, float(np.percentile(points[:, 2], 10))


def observe_inside_floor(container_name, target):
    """Qualify an interior-floor point from the current public RGB-D frame."""
    if not all(have(name) for name in ('get_env_observation','point_prompt_molmo',
            'segment_sam3_text_prompt','get_object_pose')):
        return None
    try:
        bounds = np.asarray(target['points'],dtype=float)
        if (bounds.ndim != 2 or bounds.shape[1] != 3 or len(bounds) < 12
                or not np.all(np.isfinite(bounds))):
            return None
        low, high = np.percentile(bounds[:,2],[5,95])
        if high-low < .06:
            return None
        rgb, _ = get_env_observation()
        rgb = np.asarray(rgb);height,width=rgb.shape[:2]
        query = 'centre of the bottom shelf inside the '+container_name
        point = point_prompt_molmo(rgb,query).get(query)
        if (point is None or len(point) != 2 or not np.all(np.isfinite(point))
                or not(0 <= point[0] < width and 0 <= point[1] < height)):
            return None
        x,y=int(point[0]),int(point[1])
        for item in sorted(segment_sam3_text_prompt(rgb,container_name),
                key=lambda entry:float(entry.get('score',0.)),reverse=True)[:6]:
            score=float(item.get('score',0.));body=np.asarray(item['mask'],dtype=bool)
            if (not math.isfinite(score) or score < .05 or body.shape != rgb.shape[:2]
                    or int(body.sum()) < 20 or not body[y,x]):
                continue
            selected=np.zeros((height,width),dtype=bool)
            selected[max(0,y-2):y+3,max(0,x-2):x+3]=True
            selected &= body
            if int(selected.sum()) < 9:
                continue
            _,_,_,points,_=get_object_pose(container_name+' inside floor',
                return_bbox_extent=True,mask=selected)
            if points is None:
                continue
            points=np.asarray(points,dtype=float)
            if (points.ndim != 2 or points.shape[1] != 3 or len(points) < 6
                    or not np.all(np.isfinite(points)) or np.ptp(points[:,2]) > .025):
                continue
            values,axes=np.linalg.eigh(np.cov(points.T))
            if (values[1] < 2.5e-6 or values[0] > .1*values[1]
                    or abs(float(axes[2,0])) < math.cos(math.radians(15.))):
                continue
            center=np.median(points,axis=0)
            lower,upper=np.percentile(bounds[:,:2],[2,98],axis=0)
            if (np.any(center[:2] < lower-.03) or np.any(center[:2] > upper+.03)
                    or not low-.025 <= center[2] <= low+.6*(high-low)):
                continue
            _log('Current semantic point and horizontal depth patch qualify the cabinet interior floor')
            return center[:2],float(center[2])
    except (ValueError,RuntimeError,TypeError,KeyError) as error:
        _log(f'Current interior floor unavailable: {error}')
    return None


def grasp_and_place_into(object_name, container_name, arm=ARM_PRIMARY, top_down=True,
                         drop_clearance=0.10, lift_after=True, destination=None,
                         refine_contact=False, semantic_floor=False, base_staged_entry=False):
    """Pick ``object_name`` up and put it into/onto ``container_name``."""

    source = ensure_visible(object_name)
    if source is None:
        return False
    target = destination if destination is not None else geometry_of(container_name)
    grasp_options = {'refine_contact':True} if refine_contact else {}
    if base_staged_entry:
        held=_execute_grasp(object_name,arm,prefer_top_down=False,
            refine_contact=True,base_cup_approach=True)
    elif top_down and 'bowl' not in object_name:
        held = (_open_top_grasp(object_name, arm, **grasp_options)
                or _execute_grasp(object_name, arm, prefer_top_down=True, **grasp_options))
    else:
        held = (_execute_grasp(object_name, arm, prefer_top_down=top_down, **grasp_options)
                or _open_top_grasp(object_name, arm, **grasp_options))
    if held is None:
        _log(f"could not grasp {object_name!r}")
        return False
    source = held.get('source_geometry') or source
    if lift_after and not held.get("lift_done", False):
        lift_arm(arm=held["arm"])
    save_current_observation("after_grasp")

    target = target if target is not None else ensure_visible(container_name)
    if target is None:
        _log(f"could not see {container_name!r} after grasping")
        return False
    placement = {}
    if 'cup' in object_name:
        # Keep an acquired thin-wall pinch through transport. A large arm
        # sweep with simultaneous carriage replanning can shed the cup even
        # though the original measured lift retained it. Use the existing
        # checked base alignment and fixed-height arm planner, preserving the
        # wrist and the front-open container's original entry geometry.
        held['fixed_grasp_transport'] = True
        if refine_contact and not top_down:
            held['clear_front_entry_transport'] = True
        if base_staged_entry and not top_down:
            held['base_staged_front_transport']=True
        placement['strict_orientation'] = True
    pinch_into_box = 'can' in object_name and 'storage box' in container_name
    if pinch_into_box:
        # The acquired can pinch is already above the visible box rim. Keep
        # its wrist while shifting the chassis, then lower into the interior;
        # a large reorientation to reach an unnecessary extra-high waypoint
        # caused repeatable slips in the public transport traces.
        held['preserve_pinch'] = True
        placement['strict_orientation'] = True
    if not top_down or pinch_into_box:
        centre, height = receiving_floor(target,
            center_from_bounds=not top_down and 'cabinet' in container_name)
        placement.update(target_center=centre, support_height=height)
        if semantic_floor:
            observed_floor = observe_inside_floor(container_name,target)
            if observed_floor is not None:
                # A small visible floor patch need not be the cabinet's
                # footprint centre. Preserve the full observed XY bounds.
                placement['support_height'] = observed_floor[1]
    return place_held(held, source, target['points'], top_down=top_down,
                      clearance=drop_clearance, **placement)


def advance_carry_base(distance, arm):
    """Try a shorter checked approach when a full carry return is blocked."""
    initial, _, yaw = get_robot_position()
    initial = np.asarray(initial, dtype=float)[:2]
    forward = np.array([math.cos(yaw), math.sin(yaw)])
    for fraction in (1., .5, .25):
        current = np.asarray(get_robot_position()[0], dtype=float)[:2]
        remaining = float(distance)-float(np.dot(current-initial, forward))
        if remaining <= .01:
            return True
        result = navigate_relative(forward_m=remaining*fraction)
        if have('check_object_in_hand') and not check_object_in_hand(arm=arm):
            return False
        if result.get('success'):
            return True
    return False


def front_entry_direction(points, center_xy, base_xy):
    """Use a visible box's short footprint axis, facing away from the base."""
    ray = normalize_xy(np.asarray(center_xy)-np.asarray(base_xy))
    xy = np.asarray(points, dtype=float)[:, :2]
    if len(xy) < 4:
        return ray
    values, axes = np.linalg.eigh(np.cov(xy.T))
    if values[-1] <= 1.5*max(float(values[0]), 1e-12):
        return ray
    normal = np.r_[axes[:, 0], 0.]
    return normal if np.dot(normal, ray) >= 0. else -normal


def insert_held_with_base(release, quaternion, arm, maximum_advance=.20):
    """Recover missing arm reach with bounded checked translations, same wrist."""
    if not np.isfinite(maximum_advance) or not 0. < maximum_advance <= .20:
        raise ValueError('Front-entry recovery advance must be within(0,.20]m')
    if not all(have(name) for name in ('solve_ik', 'move_hand', 'navigate_relative',
                                       'get_current_eef_pose', 'check_object_in_hand')):
        return False
    release = np.asarray(release, dtype=float)
    quaternion = np.asarray(quaternion, dtype=float)
    if (release.shape != (3,) or quaternion.shape != (4,)
            or not np.all(np.isfinite(release)) or not np.all(np.isfinite(quaternion))
            or np.linalg.norm(quaternion) < 1e-8):
        raise ValueError('Front-entry recovery needs a finite target pose')
    desired = Rotation.from_quat(to_xyzw(quaternion))
    advanced = 0.
    anchor = None
    initial_distance = None
    direction = None
    for _ in range(int(math.ceil(maximum_advance/.02))+1):
        if not check_object_in_hand(arm=arm):
            return False
        tcp, actual_q = get_current_eef_pose(arm=arm)
        tcp = np.asarray(tcp, dtype=float)
        orientation_error = float((Rotation.from_quat(actual_q).inv()*desired).magnitude())
        if abs(float(release[2]-tcp[2])) > .015 or orientation_error > math.radians(7.):
            return False
        delta = release-tcp
        if np.linalg.norm(delta) <= .015:
            return True
        if anchor is None:
            anchor = tcp.copy()
            initial_distance = float(np.linalg.norm(delta[:2]))
            direction = delta[:2]/max(initial_distance, 1e-12)
        try:
            solve_ik(release, quaternion, arm=arm, include_lift=True)
            reachable = True
        except (RuntimeError, ValueError):
            reachable = False
        if reachable:
            # An already-reachable command may have failed against geometry.
            # Do not drive the same pose again without evidence of a reach
            # deficit; let the caller try its outside-wrist recovery instead.
            if advanced == 0.:
                return False
            if not move_hand((release, to_xyzw(quaternion)), arm=arm, allow_lift=True):
                return False
            if not check_object_in_hand(arm=arm):
                return False
            final, final_q = get_current_eef_pose(arm=arm)
            return bool(np.linalg.norm(np.asarray(final)-release) <= .015 and
                (Rotation.from_quat(final_q).inv()*desired).magnitude() <= math.radians(7.))
        step = min(.02, maximum_advance-advanced, initial_distance-advanced)
        if step <= 1e-6:
            return False
        waypoint = tcp.copy()
        # Keep cumulative targets so each navigator's small terminal residual
        # is corrected on the next leg instead of losing it every2cm.
        waypoint[:2] = anchor[:2]+(advanced+step)*direction
        if not _continue_pull_with_base(waypoint, arm):
            return False
        advanced += step
    return False


def finish_front_cup_reach_with_base(release, quaternion, arm):
    """Restore arm reach, then require the full fixed-lift placement planner.

    Only public fixed-lift IK rejection permits advancing the retained cup.
    A reachable endpoint with a rejected trajectory is not a reach deficit.
    """
    if not all(have(name)for name in('solve_ik','move_hand','navigate_relative',
            'get_robot_position','get_current_eef_pose','check_object_in_hand')):
        return False
    release=np.asarray(release,dtype=float)
    if release.shape!=(3,)or not np.all(np.isfinite(release)):return False
    advanced=0.
    for _ in range(7):
        if not check_object_in_hand(arm=arm):return False
        actual,actual_q=get_current_eef_pose(arm=arm)
        actual=np.asarray(actual,dtype=float);actual_q=np.asarray(actual_q,dtype=float)
        if (actual.shape!=(3,)or actual_q.shape!=(4,)
                or not np.all(np.isfinite(np.r_[actual,actual_q]))
                or abs(float(release[2]-actual[2]))>.015
                or np.linalg.norm(release[:2]-actual[:2])>.30
                or(Rotation.from_quat(actual_q).inv()*Rotation.from_quat(to_xyzw(quaternion))).magnitude()>math.radians(7.)):
            return False
        try:
            solution=np.asarray(solve_ik(release,quaternion,arm=arm,include_lift=False),dtype=float)
            if solution.shape!=(20,)or not np.all(np.isfinite(solution)):return False
            # A reachable rejected path must stop. A base shift may only
            # recover a previously confirmed lack of arm reach.
            return bool(advanced>0. and move_hand((release,to_xyzw(quaternion)),
                arm=arm,allow_lift=False))
        except (ValueError,RuntimeError):
            pass
        if advanced>=.12-1e-9:return False
        delta=release-actual;distance=float(np.linalg.norm(delta[:2]))
        if distance<=.015:return False
        amount=min(.02,.12-advanced,distance)
        target=actual.copy();target[:2]+=amount*delta[:2]/distance
        if not move_tcp_with_checked_base(target,quaternion,arm,step_m=.02,
                maximum_distance=.025):return False
        advanced+=amount
    return False


def finish_cup_entry_with_planner(release, quaternion, arm):
    """Finish one short retained-cup miss with the unchanged arm planner."""
    if not all(have(name)for name in ('move_hand','get_current_eef_pose','check_object_in_hand')):
        return False
    if not check_object_in_hand(arm=arm):
        return False
    release=np.asarray(release,dtype=float);actual,q=get_current_eef_pose(arm=arm)
    actual=np.asarray(actual,dtype=float);q=np.asarray(q,dtype=float)
    if (release.shape!=(3,)or actual.shape!=(3,)or q.shape!=(4,)
            or not np.all(np.isfinite(np.r_[release,actual,q]))):
        return False
    desired=Rotation.from_quat(to_xyzw(quaternion))
    if (np.linalg.norm(release-actual)>.08
            or(Rotation.from_quat(q).inv()*desired).magnitude()>math.radians(7.)):
        return False
    if not move_hand((release,to_xyzw(quaternion)),arm=arm,allow_lift=False):
        return False
    final,final_q=get_current_eef_pose(arm=arm)
    final=np.asarray(final,dtype=float);final_q=np.asarray(final_q,dtype=float)
    return bool(check_object_in_hand(arm=arm)
        and final.shape==(3,)and final_q.shape==(4,)
        and np.all(np.isfinite(np.r_[final,final_q]))
        and np.linalg.norm(np.asarray(final)-release)<=.015
        and(Rotation.from_quat(final_q).inv()*desired).magnitude()<=math.radians(7.))


def insert_cup_with_checked_base(release, quaternion, arm, planned_completion=False):
    """Translate a level held cup into the opening without extending its arm.

    Return None when this short, same-wrist translation is inapplicable.
    Failed navigation can opt into one short retained-cup planner completion.
    """
    if not all(have(name) for name in ('navigate_relative', 'get_robot_position',
            'get_current_eef_pose', 'check_object_in_hand')):
        return None
    release = np.asarray(release, dtype=float)
    def failed_translation():
        return finish_cup_entry_with_planner(release,quaternion,arm) if planned_completion else False
    desired = Rotation.from_quat(to_xyzw(quaternion))
    tcp, current_q = get_current_eef_pose(arm=arm)
    anchor = np.asarray(tcp, dtype=float)
    distance = float(np.linalg.norm(release[:2]-anchor[:2]))
    if (distance > .30 or abs(float(release[2]-anchor[2])) > .015
            or (Rotation.from_quat(current_q).inv()*desired).magnitude() > math.radians(7.)):
        return None
    if not check_object_in_hand(arm=arm):
        return False
    if np.linalg.norm(release-anchor) <= .015:
        return True
    # Leave room for the navigator's terminal residual within the existing
    # short-translation helper's4cm bound. Targets are cumulative, so small
    # terminal errors cannot accumulate into a missed insertion.
    steps = max(1, int(math.ceil(distance/.024)))
    for index in range(steps):
        current, current_q = get_current_eef_pose(arm=arm)
        if (abs(float(np.asarray(current)[2]-release[2])) > .015
                or (Rotation.from_quat(current_q).inv()*desired).magnitude() > math.radians(7.)):
            return failed_translation()
        waypoint = anchor.copy()
        waypoint[:2] += (index+1)/steps*(release[:2]-anchor[:2])
        if not _continue_pull_with_base(waypoint, arm, max_corrections=2):
            return failed_translation()
    final, final_q = get_current_eef_pose(arm=arm)
    reached=bool(check_object_in_hand(arm=arm)
        and np.linalg.norm(np.asarray(final)-release) <= .015
        and (Rotation.from_quat(final_q).inv()*desired).magnitude() <= math.radians(7.))
    return reached or failed_translation()


def lower_cup_at_entry(release, arm):
    """Try lowering the checked25mm entry clearance to5mm before opening.

    A blocked lowering may keep the already checked entry pose; its measured
    limits must still leave the observed cup envelope above the shelf. This
    does not claim that the object is supported or that a task is complete.
    """
    release=np.asarray(release,dtype=float)
    actual,q=get_current_eef_pose(arm=arm)
    actual=np.asarray(actual,dtype=float);q=np.asarray(q,dtype=float)
    if (release.shape!=(3,)or actual.shape!=(3,)or q.shape!=(4,)
            or not np.all(np.isfinite(np.r_[release,actual,q]))
            or np.linalg.norm(actual-release)>.015):
        return False
    desired=Rotation.from_quat(q)
    if have('move_lift')and have('get_current_joint_positions'):
        lift=float(get_current_joint_positions()[3]);target=lift-(actual[2]-(release[2]-.02))
        if math.isfinite(target)and 0.<=target<=.46:
            move_lift(target)
            actual,q=get_current_eef_pose(arm=arm)
            actual=np.asarray(actual,dtype=float);q=np.asarray(q,dtype=float)
    return bool(actual.shape==(3,)and q.shape==(4,)
        and np.all(np.isfinite(np.r_[actual,q]))
        and np.linalg.norm(actual[:2]-release[:2])<=.015
        and release[2]-.025<=actual[2]<=release[2]+.015
        and(Rotation.from_quat(q).inv()*desired).magnitude()<=math.radians(7.))


def withdraw_open_front_cup(arm, keep_open_command=False):
    """Keep the open command and retreat along the measured finger axis."""
    if not all(have(name)for name in ('move_hand','get_current_eef_pose','get_current_joint_positions','open_gripper')):
        return False
    fingers=np.asarray(get_current_joint_positions(),dtype=float)[16+2*arm:18+2*arm]
    if fingers.shape!=(2,)or not np.all(np.isfinite(fingers)):
        return False
    if not keep_open_command and np.any(fingers<.042)and open_gripper(arm=arm)is False:
        return False
    actual,q=get_current_eef_pose(arm=arm)
    actual=np.asarray(actual,dtype=float);q=np.asarray(q,dtype=float)
    if actual.shape!=(3,)or q.shape!=(4,)or not np.all(np.isfinite(np.r_[actual,q])):
        return False
    orientation=Rotation.from_quat(q)
    target=actual-.08*orientation.apply([1.,0.,0.])
    if not move_hand((target,q),arm=arm,allow_lift=False):
        return False
    final,final_q=get_current_eef_pose(arm=arm)
    final=np.asarray(final,dtype=float);final_q=np.asarray(final_q,dtype=float)
    return bool(final.shape==(3,)and final_q.shape==(4,)
        and np.all(np.isfinite(np.r_[final,final_q]))
        and np.linalg.norm(np.asarray(final)-target)<=.015
        and(Rotation.from_quat(final_q).inv()*orientation).magnitude()<=math.radians(7.))


def front_entry_carry_retreat(approach, tcp, yaw):
    """Clear the measured outside approach before a sideways cup transfer."""
    approach=np.asarray(approach,dtype=float);tcp=np.asarray(tcp,dtype=float)
    if (approach.shape!=(3,) or tcp.shape!=(3,)
            or not np.all(np.isfinite(np.r_[approach,tcp,yaw]))):
        return None
    forward=np.array([math.cos(yaw),math.sin(yaw)])
    distance=max(.15,-float(np.dot(approach[:2]-tcp[:2],forward))+.03)
    return distance if distance<=.35 else None


def place_held(held, source, target_points, top_down=True, clearance=.04,
               strict_orientation=None, transport_obstacle_z=None,
               target_center=None, support_height=None):
    """Keep the successful wrist orientation and compensate object/TCP offset."""
    points = np.asarray(target_points)
    arm = held['arm']
    preserve_pinch = bool(held.get('preserve_pinch', False))
    clear_front_entry = bool(held.get('clear_front_entry_transport',False) and not top_down)
    base_staged_front = bool(held.get('base_staged_front_transport',False) and clear_front_entry)
    base_alignment_done = False
    fixed_transport = (preserve_pinch or held.get('fixed_grasp_transport', False)
                       or 'bowl' in source.get('name', ''))
    grasp_position, quaternion = held['grasp']
    tcp, _ = get_current_eef_pose(arm=arm)
    tcp = np.asarray(tcp, dtype=float)
    carry_height = float(tcp[2])
    floor_z = (float(np.percentile(points[:, 2], 10)) if support_height is None
               else float(support_height))
    rim_z = float(np.percentile(points[:, 2], 90))
    center_xy = (np.median(points[:, :2], axis=0) if target_center is None
                 else np.asarray(target_center, dtype=float)[:2])
    base_xy = np.asarray(get_robot_position()[0][:2], dtype=float)
    forward = (normalize_xy(center_xy-base_xy) if top_down
               else front_entry_direction(points, center_xy, base_xy))
    lateral_axis = [-forward[1], forward[0], 0.]
    orientations = [quaternion]
    # If the source wrist posture cannot reach the receiving container, try
    # a front-down and a horizontal placement. Recompute the object's envelope
    # for each rotation, rather than reusing an upright-object offset.
    if strict_orientation is None:
        strict_orientation = STRICT_PLACE_ORIENTATION
    if not strict_orientation:
        orientations += [rotate_wxyz(horizontal_wxyz(forward), lateral_axis, pitch)
                         for pitch in ((math.radians(25), 0.) if top_down else (0.,))]
    local_points = Rotation.from_quat(to_xyzw(quaternion)).inv().apply(source['points']-grasp_position)
    clearance_local_points = local_points
    if clear_front_entry:
        try:
            earlier = np.asarray(held.get('cup_contact_shape_local_points',[]),dtype=float)
            if (earlier.ndim==2 and earlier.shape[1]==3 and len(earlier)>=4
                    and np.all(np.isfinite(earlier))):
                clearance_local_points = np.concatenate((local_points,earlier))
        except (ValueError,TypeError):
            pass
    observed_grasp_radius = (float(np.percentile(np.linalg.norm(local_points, axis=1), 99))
                             if preserve_pinch else None)
    def targets(q):
        offsets = Rotation.from_quat(to_xyzw(q)).apply(local_points)
        clearance_offsets = Rotation.from_quat(to_xyzw(q)).apply(clearance_local_points)
        landing_xy = center_xy-np.median(offsets[:, :2], axis=0)
        # A sparse visible cup base can lie well below the fifth percentile.
        # During front entry every observed lower point must clear the shelf;
        # otherwise the nominal25mm margin can still command penetration.
        bottom = float(np.min(clearance_offsets[:,2]) if clear_front_entry
                       else np.percentile(offsets[:,2],5))
        release_surface = rim_z if top_down and support_height is None else floor_z
        release = np.array([*landing_xy, release_surface-bottom+.025])
        approach = release.copy()
        if preserve_pinch:
            # A friction pinch can rotate within the pads. Account for the
            # observed cloud's radial extent instead of assuming that its
            # original vertical offset remains rigid during chassis motion.
            # Release still uses the observed floor and selected wrist.
            approach[2] = max(carry_height,
                rim_z+max(-bottom, observed_grasp_radius)+.025)
        elif top_down:
            approach[2] += max(0., clearance)
        else:
            # Start outside the observed front boundary, accounting for the
            # held object's leading extent. A fixed10cm retreat from the
            # container centre can still put the object inside a deep box.
            front = float(np.percentile(points[:, :2] @ forward[:2], 2))
            leading = float(np.max(clearance_offsets[:, :2] @ forward[:2]))
            front_margin = .20 if base_staged_front else max(clearance,.025)
            retreat = max(max(clearance,.10),
                float(np.dot(release[:2],forward[:2]))+leading-front+front_margin)
            approach -= retreat*forward
        if transport_obstacle_z is not None:
            # A receiving tabletop can be below the lip of the source bin.
            # Do not descend into that lip while moving sideways out of it.
            approach[2] = max(approach[2], carry_height,
                float(transport_obstacle_z)-np.percentile(offsets[:, 2], 5))
        return approach, release
    def approach_candidates(candidates):
        for q in candidates:
            approach, release = targets(q)
            if clear_front_entry and base_alignment_done:
                # Keep a retained pinch through the final outside alignment.
                # The existing helper requires the same measured wrist,
                # a <=30cm translation, contact and checked navigation. None
                # means inapplicable; a physical failure ends this attempt.
                reached=insert_cup_with_checked_base(approach,q,arm,planned_completion=True)
                if reached is not None:
                    return (q,approach,release) if reached else None
            reached = bool(move_hand((approach, to_xyzw(q)), arm=arm,
                allow_lift=not fixed_transport)) if have('move_hand') else try_move_to(approach,q,arm=arm)
            if reached:
                return q, approach, release
        return None
    # Preserve the acquired pinch before considering a large wrist rotation.
    # Repositioning the chassis is often safer than rotating a slippery object
    # merely because its receiving container is laterally beyond arm reach.
    approach, release = targets(quaternion)
    if base_staged_front:
        # Make room before any lateral transfer or placement-arm movement.
        # The20cm clearance is between the carried envelope and the observed
        # cabinet mouth; chassis clearance remains the navigator's decision.
        current,_=get_current_eef_pose(arm=arm);current=np.asarray(current,dtype=float)
        distance=max(.30,float(np.dot(current[:2]-approach[:2],forward[:2]))+.05)
        retreat=current-distance*forward
        if not move_tcp_with_checked_base(retreat,quaternion,arm,step_m=.05):return False
    if (transport_obstacle_z is not None or fixed_transport) and approach[2] > tcp[2] + .008:
        if fixed_transport and have('move_lift') and have('get_current_joint_positions'):
            lift = float(get_current_joint_positions()[3])
            target_lift = min(.46, lift+float(approach[2]-tcp[2]))
            if target_lift > lift+.005:
                lift_reached = (raise_held_lift(target_lift, arm)
                                if have('check_object_in_hand') else move_lift(target_lift))
                if not lift_reached:
                    return False
                if have('check_object_in_hand') and not check_object_in_hand(arm=arm):
                    _log('Object slipped during carriage clearance lift')
                    return False
                tcp, _ = get_current_eef_pose(arm=arm)
                tcp = np.asarray(tcp, dtype=float)
        if approach[2] > tcp[2] + .008:
            raised = tcp.copy(); raised[2] = approach[2]
            raised_ok = (bool(move_hand((raised, to_xyzw(quaternion)), arm=arm,
                                       allow_lift=False))
                         if preserve_pinch and have('move_hand') else
                         try_move_to(raised, quaternion, arm=arm, max_steps=100,
                                     include_lift=not fixed_transport))
            if not raised_ok:
                return False
        if have('check_object_in_hand') and not check_object_in_hand(arm=arm):
            _log('Object slipped while clearing source container')
            return False
    if base_staged_front:
        current,_=get_current_eef_pose(arm=arm);current=np.asarray(current,dtype=float)
        side=np.array([-forward[1],forward[0],0.])
        lateral_target=current+float(np.dot(approach-current,side))*side
        if not move_tcp_with_checked_base(lateral_target,quaternion,arm,step_m=.05):return False
        outside=approach.copy();outside[2]=current[2]
        if not move_tcp_with_checked_base(outside,quaternion,arm,step_m=.04):return False
        # Approach in2cm base steps with the arm fixed, leaving5cm of mouth
        # clearance before the final fully collision-planned arm insertion.
        near=outside+.15*forward
        if not move_tcp_with_checked_base(near,quaternion,arm,step_m=.02,maximum_distance=.20):return False
        if (not move_hand((release,to_xyzw(quaternion)),arm=arm,allow_lift=False)
                and not finish_front_cup_reach_with_base(release,quaternion,arm)):
            return False
        actual,actual_q=get_current_eef_pose(arm=arm)
        actual=np.asarray(actual,dtype=float);actual_q=np.asarray(actual_q,dtype=float)
        if (actual.shape!=(3,)or actual_q.shape!=(4,)or not np.all(np.isfinite(np.r_[actual,actual_q]))
                or not check_object_in_hand(arm=arm)or np.linalg.norm(actual-release)>.015
                or(Rotation.from_quat(actual_q).inv()*Rotation.from_quat(to_xyzw(quaternion))).magnitude()>math.radians(7.)):
            return False
        if not lower_cup_at_entry(release,arm)or open_gripper(arm=arm)is False:return False
        return withdraw_open_front_cup(arm,keep_open_command=True)
    landing_xy = release[:2]
    tcp, _ = get_current_eef_pose(arm=arm)
    _, _, yaw = get_robot_position()
    lateral = float(np.dot(landing_xy-np.asarray(tcp)[:2], [-math.sin(yaw), math.cos(yaw)]))
    # A thin-wall pinch can survive the lift yet slip during a long sideways
    # arm sweep. Use the existing checked chassis alignment first for that
    # large transfer, keeping the same wrist, clearance and contact checks.
    carry_with_base = ((fixed_transport or source.get('name') == 'banana')
                       and abs(lateral) > .25 and have('navigate_relative'))
    selected = None if carry_with_base else approach_candidates(orientations[:1])
    if (selected is None or carry_with_base) and abs(lateral) > .18 and have('navigate_relative'):
        if have('check_object_in_hand') and not check_object_in_hand(arm=arm):
            return False
        current_tcp, _ = get_current_eef_pose(arm=arm)
        current_tcp = np.asarray(current_tcp, dtype=float)
        if not top_down and current_tcp[2] < carry_height-.008:
            # A failed approach can still move the arm down or sideways.
            # Restore the known carrying height before chassis translation;
            # dragging from the failed endpoint can lose a retained cup.
            restored = current_tcp.copy(); restored[2] = carry_height
            reached = (bool(move_hand((restored, to_xyzw(quaternion)), arm=arm,
                                      allow_lift=not fixed_transport))
                       if have('move_hand') else try_move_to(restored, quaternion,
                           arm=arm, include_lift=not fixed_transport))
            if not reached:
                return False
            if have('check_object_in_hand') and not check_object_in_hand(arm=arm):
                return False
            current_tcp, _ = get_current_eef_pose(arm=arm)
            if np.asarray(current_tcp)[2] < carry_height-.008:
                return False
        _, _, yaw = get_robot_position()
        lateral = float(np.dot(landing_xy-np.asarray(current_tcp)[:2],
                               [-math.sin(yaw), math.cos(yaw)]))
    if (selected is None or carry_with_base) and abs(lateral) > .18 and have('navigate_relative'):
        retreat_distance=.15
        if clear_front_entry:
            current_tcp,_=get_current_eef_pose(arm=arm)
            _,_,current_yaw=get_robot_position()
            retreat_distance=front_entry_carry_retreat(approach,current_tcp,current_yaw)
            if retreat_distance is None:
                return False
        back = navigate_relative(forward_m=-retreat_distance)
        if not back.get('success'):
            if clear_front_entry:
                return False
            _log('Carry retreat unavailable; try reaching from the current pose')
        else:
            steps = int(math.ceil(abs(lateral)/.18))
            for _ in range(steps):
                nav = navigate_relative(lateral_m=lateral/steps)
                if have('check_object_in_hand') and not check_object_in_hand(arm=arm):
                    return False
                if not nav.get('success'):
                    _log('Carry alignment stopped; use its measured partial progress')
                    break
            # The receiving approach can be behind the source's old forward
            # position. Restoring the full retreat then pushes a held object
            # past that approach and into the container before arm alignment.
            current_tcp, _ = get_current_eef_pose(arm=arm)
            _, _, current_yaw = get_robot_position()
            approach, _ = targets(quaternion)
            forward_remaining = float(np.dot(approach[:2]-np.asarray(current_tcp)[:2],
                [math.cos(current_yaw), math.sin(current_yaw)]))
            return_distance = min(retreat_distance, max(0., forward_remaining))
            if not advance_carry_base(return_distance, arm):
                _log('Carry forward return unavailable; try placement from the current pose')
        if have('check_object_in_hand') and not check_object_in_hand(arm=arm):
            return False
        base_alignment_done = True
        selected = approach_candidates(orientations[:1])
    if selected is None and not strict_orientation:
        selected = approach_candidates(orientations[1:])
    if selected is None:
        return False
    if have('check_object_in_hand') and not check_object_in_hand(arm=arm):
        _log('Object slipped during transport; do not report placement complete')
        return False
    quaternion, approach, release = selected
    lowered = False
    if not top_down and 'cup' in source.get('name', ''):
        inserted = insert_cup_with_checked_base(release, quaternion, arm,
            **({'planned_completion':True}if clear_front_entry else{}))
        if inserted is False:
            return False
        lowered = inserted is True
    if fixed_transport and have('move_lift') and not lowered:
        actual, _ = get_current_eef_pose(arm=arm)
        actual = np.asarray(actual, dtype=float)
        lift = float(get_current_joint_positions()[3])
        delta = float(actual[2]-release[2])
        if np.linalg.norm(actual[:2]-release[:2]) <= .015 and delta >= 0.:
            target_lift = lift-delta
            if 0. <= target_lift <= .46:
                lowered = bool(move_lift(target_lift))
                final, _ = get_current_eef_pose(arm=arm)
                lowered = lowered and np.linalg.norm(np.asarray(final)-release) <= .015
    if not lowered and not try_move_to(release, quaternion, arm=arm, max_steps=160,
                                      include_lift=not fixed_transport):
        # Reaching the point outside a front-open container does not prove
        # that this wrist can enter it. Recover outside before trying the
        # existing alternate placement wrist; never rotate a held object
        # while still blocked in the opening.
        alternates = [q for q in orientations[1:]
                      if abs(float(np.dot(q, quaternion))) < 1.-1e-6]
        can_translate = all(have(name) for name in ('navigate_relative', 'solve_ik',
                                                     'get_current_eef_pose'))
        can_reorient = not strict_orientation and bool(alternates)
        if (top_down or fixed_transport or not (can_translate or can_reorient)
                or not have('move_hand') or not have('check_object_in_hand')
                or not check_object_in_hand(arm=arm)):
            return False
        _log('Container entry blocked; retreat outside before entry recovery')
        if not move_hand((approach, to_xyzw(quaternion)), arm=arm, allow_lift=True):
            return False
        if not check_object_in_hand(arm=arm):
            return False
        entered = insert_held_with_base(release, quaternion, arm)
        if not entered:
            if not check_object_in_hand(arm=arm):
                return False
            if not can_reorient:
                return False
            current, current_q = get_current_eef_pose(arm=arm)
            if (np.linalg.norm(np.asarray(current)-approach) > .015 or
                    (Rotation.from_quat(current_q).inv()*Rotation.from_quat(to_xyzw(quaternion))).magnitude() > math.radians(7.)):
                if not move_hand((approach, to_xyzw(quaternion)), arm=arm, allow_lift=True):
                    return False
                if not check_object_in_hand(arm=arm):
                    return False
            selected = approach_candidates(alternates)
            if selected is None or not check_object_in_hand(arm=arm):
                return False
            quaternion, approach, release = selected
            if not try_move_to(release, quaternion, arm=arm, max_steps=160,
                               include_lift=True):
                return False
    if preserve_pinch and have('check_object_in_hand') and not check_object_in_hand(arm=arm):
        _log('Can contact lost before commanded release')
        return False
    if clear_front_entry and not lower_cup_at_entry(release,arm):
        return False
    if open_gripper(arm=arm) is False:
        return False
    if clear_front_entry:
        return withdraw_open_front_cup(arm,keep_open_command=True)
    try_move_to(approach, quaternion, arm=arm)
    return True


def grasp_out_and_place_on(object_name, container_name, surface_name, arm=ARM_PRIMARY,
                           top_down=True, clearance=0.25, destination=None,
                           recover_bowl_transport=False, geometry_query=None,
                           refine_contact=False, recover_cup_transport=False,
                           planned_contact=False):
    """Take ``object_name`` out of ``container_name`` and set it on ``surface_name``."""

    source = (ensure_visible(object_name, geometry_query=geometry_query)
              if geometry_query is not None else ensure_visible(object_name))
    if source is None:
        return False
    surface = destination if destination is not None else geometry_of(surface_name)
    container = geometry_of(container_name)
    query_options = {'geometry_query':geometry_query} if geometry_query is not None else {}
    if refine_contact:
        query_options['refine_contact'] = True
    if planned_contact:
        query_options['planned_contact'] = True
    if top_down and 'bowl' not in object_name:
        held = (_open_top_grasp(object_name, arm, incremental_lift=True, **query_options)
                or _execute_grasp(object_name, arm, prefer_top_down=True, **query_options))
    else:
        held = (_execute_grasp(object_name, arm, prefer_top_down=top_down, **query_options)
                or _open_top_grasp(object_name, arm, **query_options))
    if held is None:
        _log(f"could not grasp {object_name!r}")
        return False
    source = held.get('source_geometry') or source
    cup_transport = 'cup' in object_name
    if cup_transport:
        held['fixed_grasp_transport'] = True
    if not held.get("lift_done", False):
        lift_arm(arm=held["arm"])
    save_current_observation("after_grasp")

    surface = surface if surface is not None else ensure_visible(surface_name)
    if surface is None:
        _log(f"could not see {surface_name!r}")
        return False
    points = surface["points"]
    if container is not None:
        keep = np.linalg.norm(points[:, :2] - container["position"][None, :2], axis=1) > clearance
        if int(keep.sum()) >= 10:
            points = points[keep]
    # Keep only the tabletop near its front edge, not the median of a whole
    # table (which may be beyond the arm's reach).
    top_z = np.percentile(points[:, 2], 90)
    top = points[points[:, 2] > top_z-.03]
    if len(top) >= 10:
        points = top
    base_xy = np.asarray(get_robot_position()[0][:2])
    distances = np.linalg.norm(points[:, :2]-base_xy, axis=1)
    points = points[distances <= np.percentile(distances, 30)]
    obstacle_z = (float(np.percentile(container['points'][:, 2], 95)) + .03
                  if container is not None else None)
    placed = place_held(held, source, points, top_down=True,
                        transport_obstacle_z=obstacle_z,
                        **({'strict_orientation': True} if cup_transport else {}))
    recovery_enabled = ((recover_bowl_transport and 'bowl' in object_name)
                        or (recover_cup_transport and cup_transport))
    if (placed or not recovery_enabled
            or not _has_fixed_lift_grasp_tools()
            or check_object_in_hand(arm=held['arm'])):
        return placed
    # An early transport slip need not end a300s program with most of its
    # budget unused. Only an observed empty hand permits this one recovery:
    # clear both arms, restore the ordinary working height and obtain a new
    # checked dock and fresh source/container/support geometry. Never reuse
    # the dropped object's old pose, recursively retry, or release a held bowl.
    _log('Object contact lost during transport; try one fresh acquisition and placement')
    for selected_arm in (held['arm'], 1-held['arm']):
        if open_gripper(arm=selected_arm) is False or not home(selected_arm):
            return False
    prepared = (_prepare_fixed_grasp_working_height(arm) if cup_transport
                else _prepare_bowl_working_height(object_name, arm))
    if (not prepared or not navigate_to(object_name, surface_name=surface_name,
            **({'geometry_query':geometry_query}if geometry_query is not None else{}))):
        return False
    return grasp_out_and_place_on(object_name, container_name, surface_name,
        arm=arm, top_down=top_down, clearance=clearance, destination=None,
        recover_bowl_transport=False, **query_options)


def _continue_pull_with_base(waypoint, arm, require_contact=True, max_corrections=0):
    """Finish a short wrist translation through checked base motion.

    Pulling requires retained grasp contact. A palm push can use the same
    measured-wrist motion without claiming that an object is held.
    """
    if not have('navigate_relative') or (require_contact and not check_object_in_hand(arm=arm)):
        return False
    tcp, _ = get_current_eef_pose(arm=arm)
    previous_error = None
    for correction in range(1+max_corrections):
        delta = np.asarray(waypoint,dtype=float)-np.asarray(tcp,dtype=float)
        if (not np.all(np.isfinite(delta)) or abs(float(delta[2])) > .015
                or np.linalg.norm(delta[:2]) > .04):
            return False
        _, _, yaw = get_robot_position()
        c, s = math.cos(yaw), math.sin(yaw)
        result = navigate_relative(forward_m=float(c*delta[0]+s*delta[1]),
                                   lateral_m=float(-s*delta[0]+c*delta[1]))
        final, _ = get_current_eef_pose(arm=arm)
        if not result.get('success') or (require_contact and not check_object_in_hand(arm=arm)):
            return False
        error = float(np.linalg.norm(np.asarray(final)-waypoint))
        if not math.isfinite(error):
            return False
        if error <= .015:
            return True
        # Body arrival can leave a compliant arm outside its payload gate.
        # Trim measured short residuals; stop on blocked/lost/stalled motion.
        if previous_error is not None and error >= previous_error-.001:
            return False
        previous_error = error
        tcp = final
    return False


def align_open_swing_contact(grasp, quaternion, arm):
    """Finish a short failed contact approach with verified open jaws."""
    if not all(have(name) for name in ('get_current_joint_positions',
            'get_current_eef_pose', 'get_robot_position', 'navigate_relative')):
        return False
    fingers = np.asarray(get_current_joint_positions(), dtype=float)[16+2*arm:18+2*arm]
    if (fingers.shape != (2,) or not np.all(np.isfinite(fingers))
            or np.any(fingers < .042)):
        return False
    desired = Rotation.from_quat(to_xyzw(quaternion))
    _, current_q = get_current_eef_pose(arm=arm)
    if (Rotation.from_quat(current_q).inv()*desired).magnitude() > math.radians(7.):
        return False
    if not _continue_pull_with_base(np.asarray(grasp, dtype=float), arm, require_contact=False):
        return False
    _, final_q = get_current_eef_pose(arm=arm)
    return bool((Rotation.from_quat(final_q).inv()*desired).magnitude() <= math.radians(7.))


def current_articulation_observation(object_name, previous=None, stationary_handle=False):
    """Use a matching current-view panel/handle pair without a camera search."""
    panel = geometry_of(object_name)
    handle = geometry_of(object_name+' handle')
    if (panel is not None and object_name == 'microwave door'
            and (handle is None or not handle_fits_panel(panel, handle))):
        handle = observe_microwave_handle(panel)
    if panel is None or handle is None or not handle_fits_panel(panel, handle):
        return previous
    if previous is not None and previous[0] is not None:
        before = np.median(previous[0]['points'], axis=0)
        after = np.median(panel['points'], axis=0)
        if np.linalg.norm(after-before) > .20:
            _log('Current articulation panel changed identity/location; retain prior observation')
            return previous
    if previous is not None and previous[1] is not None:
        prior_span = np.ptp(previous[1]['points'], axis=0)
        current_span = np.ptp(handle['points'], axis=0)
        prior_bar = prior_span[2] > 1.8*max(float(prior_span[0]), float(prior_span[1]), .008)
        if (prior_bar and np.linalg.norm(current_span[:2]) >
                2.*max(float(np.linalg.norm(prior_span[:2])), .008)):
            _log('Closer handle cloud widened beyond prior vertical bar; retain prior pair')
            return previous
        if stationary_handle and prior_bar and object_name == 'microwave door':
            # Before the first door contact, a changed camera view can expose
            # a subset of the same bar; it cannot justify replacing it with
            # the adjacent control panel. Compare surfaces rather than their
            # medians, which can shift substantially when a long bar is cropped.
            distances, _ = cKDTree(previous[1]['points']).query(handle['points'])
            if float(np.mean(distances <= .03)) < .5:
                _log('Precontact handle surface changed beyond prior bar; retain prior pair')
                return previous
    return panel, handle


def reobserve_pull_handle(name):
    """Recover a weak current-frame handle mask for a continuity-checked retry."""
    current = geometry_of(name)
    if current is not None:
        return current
    try:
        selected = select_visible_mask(name, verify_point=True, min_score=.02)
        if selected is None:
            return None
        position, quaternion, extent, points, _ = get_object_pose(
            name, return_bbox_extent=True, mask=selected)
        if position is None or points is None or len(points) < 4:
            return None
        return {'name': name, 'position': np.asarray(position, dtype=float),
                'quaternion_wxyz': np.asarray(quaternion, dtype=float),
                'extent': None if extent is None else np.asarray(extent, dtype=float),
                'points': np.asarray(points, dtype=float), 'approximate': False}
    except Exception as error:
        _log(f'Current handle reacquisition failed: {error!r}')
        return None


def observed_drawer_pull_direction(panel, handle, base_xy, grasp):
    """Prefer a clearly visible vertical panel normal over an oblique base ray."""
    ray = normalize_xy(np.asarray(base_xy)-np.asarray(grasp)[:2])
    points = np.asarray(panel['points'], dtype=float)
    if len(points) >= 4:
        span = np.ptp(points, axis=0)
        values, axes = np.linalg.eigh(np.cov(points[:, :2].T))
        if (span[2] > .06 and np.linalg.norm(span[:2]) > .10
                and values[-1] > 9.*max(float(values[0]), 1e-12)):
            normal = np.array([*axes[:, 0], 0.])
            return normal if np.dot(normal, ray) >= 0 else -normal
    if handle is not None and len(handle['points']) >= 4:
        values, axes = np.linalg.eigh(np.cov(handle['points'][:, :2].T))
        span = np.ptp(handle['points'], axis=0)
        horizontal_bar = float(np.linalg.norm(span[:2])) > 2.*float(span[2])
        if horizontal_bar and values[-1] > 4.*max(float(values[0]), 1e-12):
            normal = np.array([-axes[1, -1], axes[0, -1], 0.])
            return normal if np.dot(normal, ray) >= 0 else -normal
    return ray


def align_open_jaws_to_pull_handle(grasp, quaternion, handle, arm):
    """Align a near-contact pinch using checked XY motion before closing.

    A short contact approach can stall after an IK branch change while the
    open vertical jaws are still close to a small knob. Preserve that actual
    wrist pose and correct only XY through the public base tool. The knob
    must fit within the published88mm jaw aperture with5mm clearance. This
    permits a physical close attempt; it does not certify motion or a grasp.
    """
    if handle is None or not all(have(name) for name in (
            'navigate_relative', 'get_current_eef_pose', 'get_robot_position',
            'get_current_joint_positions')):
        return False
    tcp, actual_q = get_current_eef_pose(arm=arm)
    tcp = np.asarray(tcp, dtype=float)
    actual = Rotation.from_quat(actual_q)
    desired = Rotation.from_quat(to_xyzw(quaternion))
    jaw_axis = actual.apply([0., 1., 0.])
    if abs(float(jaw_axis[2])) < .95 or (actual.inv()*desired).magnitude() > math.radians(7.):
        return False
    delta = np.asarray(grasp, dtype=float)-tcp
    points = np.asarray(handle['points'], dtype=float)
    if len(points) < 4 or not np.all(np.isfinite(points)) or not np.all(np.isfinite(delta)):
        return False
    jaw_clearance = .044-.5*float(np.ptp(points @ jaw_axis))-.005
    if jaw_clearance < 0. or np.linalg.norm(delta[:2]) > .04 or abs(float(delta[2])) > jaw_clearance:
        return False
    waypoint = np.array([grasp[0], grasp[1], tcp[2]], dtype=float)
    if not _continue_pull_with_base(waypoint, arm, require_contact=False):
        return False
    # Contact during the stalled approach can have displaced an open finger.
    # Reapply the existing open command before testing a physical pinch.
    open_gripper(arm=arm)
    final, final_q = get_current_eef_pose(arm=arm)
    final = np.asarray(final, dtype=float)
    rotation = Rotation.from_quat(final_q)
    jaw_axis = rotation.apply([0., 1., 0.])
    fingers = np.asarray(get_current_joint_positions(), dtype=float)[16+2*arm:18+2*arm]
    if len(fingers) != 2 or not np.all(np.isfinite(fingers)):
        return False
    clearance = float(np.min(fingers))-.5*float(np.ptp(points @ jaw_axis))-.005
    residual = np.asarray(grasp, dtype=float)-final
    return bool(clearance >= 0. and abs(float(jaw_axis[2])) >= .95
                and (rotation.inv()*desired).magnitude() <= math.radians(7.)
                and np.linalg.norm(residual[:2]) <= .015
                and abs(float(np.dot(residual, jaw_axis))) <= clearance)


def pull_open(object_name, distance, arm=ARM_PRIMARY, segments=(0.5, 0.75, 1.0), observed=None):
    """Grasp a drawer/basket panel and pull it open by ``distance`` metres."""

    if 'air fryer' in object_name and have('get_object_pose'):
        observed = current_articulation_observation(object_name, observed)
    target = observed[0] if observed is not None else None
    target = target if target is not None else ensure_visible(object_name)
    if target is None:
        _log(f"could not see {object_name!r}")
        return False
    base_xy = np.asarray(get_robot_position()[0][:2], dtype=float)
    handle = observed[1] if observed is not None else None
    if handle is not None and not handle_fits_panel(target, handle):
        # The panel can be found only after a camera search has changed the
        # selected drawer. A handle cached before that search is not paired
        # with the newly observed panel merely because both are drawers.
        _log('Cached handle does not fit the observed drawer panel; reacquire')
        handle = None
    handle = handle if handle is not None else geometry_of(f'{object_name} handle')
    if handle is not None and not handle_fits_panel(target, handle):
        _log('Current handle does not fit the observed drawer panel')
        handle = None
    grasp = np.median(handle['points'], axis=0) if handle else front_grasp_point(target["points"], base_xy)
    pull_xy = observed_drawer_pull_direction(target, handle, base_xy, grasp)
    forward = -pull_xy
    original_handle = grasp.copy()
    quaternion = horizontal_wxyz(forward)
    if 'air fryer' not in object_name.lower():
        quaternion = rotate_wxyz(quaternion, forward, math.pi/2)
    pregrasp = grasp - np.array([0.08 * forward[0], 0.08 * forward[1], 0.0])
    maximum_physical_pull = 0.
    precontact_retreat_used = False
    def read_compatible_handle():
        fresh = reobserve_pull_handle(f'{object_name} handle')
        if fresh is None:
            return None
        point = np.median(fresh['points'], axis=0)
        displacement = point-original_handle
        along = float(np.dot(displacement, pull_xy))
        across = float(np.linalg.norm(displacement-along*pull_xy))
        if (across > .06 or along < -.06
                or along > min(float(distance), maximum_physical_pull)+.06):
            _log('Reobserved handle is inconsistent with the physical pull; stop')
            return None
        return fresh, point, along
    for attempt, candidate_arm in enumerate((arm, arm, 1 - arm)):
        completed_distance = 0.
        if attempt:
            refreshed = read_compatible_handle()
            if refreshed is None:
                # The handle may already have moved. Do not reach blindly for
                # its initial location after a failed physical pull.
                break
            fresh, grasp, along = refreshed
            # Re-localization without a physical pull is not opening progress.
            # It may refine a coarse initial depth estimate by a few cm.
            if maximum_physical_pull == 0.:
                original_handle = grasp.copy()
            else:
                completed_distance = max(0., along)
            if completed_distance >= float(distance):
                return True
            if attempt == 1:
                grasp = grasp - .015 * forward
            pregrasp = grasp - .08 * forward
        open_gripper(arm=candidate_arm)
        staged = try_move_to(pregrasp, quaternion, arm=candidate_arm, include_lift=False)
        if (not staged and not precontact_retreat_used
                and have('navigate_relative') and have('move_hand')):
            # A failed close-range reach can leave the knob below the camera
            # and the elbow cramped against the torso. Clear the arm and
            # obtain one wider view before planning another contact approach.
            precontact_retreat_used = True
            if not home(candidate_arm):
                return False
            back = navigate_relative(forward_m=-.18)
            if back.get('success') or back.get('movement_performed'):
                refreshed = read_compatible_handle()
                if refreshed is not None:
                    handle, grasp, along = refreshed
                    if maximum_physical_pull == 0.:
                        original_handle = grasp.copy()
                    else:
                        completed_distance = max(0., along)
                    if completed_distance >= float(distance):
                        return True
                    if attempt == 1:
                        grasp = grasp-.015*forward
                    pregrasp = grasp-.08*forward
                    staged = bool(move_hand((pregrasp, to_xyzw(quaternion)),
                                            arm=candidate_arm, allow_lift=False))
                    _log(f'Pull precontact wider-view recovery staged={staged}')
        if not staged:
            home(candidate_arm)
            continue
        if not try_move_to(grasp, quaternion, arm=candidate_arm, max_steps=80, include_lift=False):
            if not align_open_jaws_to_pull_handle(grasp, quaternion, handle, candidate_arm):
                home(candidate_arm)
                continue
        closed = close_gripper(arm=candidate_arm)
        if closed is False or not check_object_in_hand(arm=candidate_arm):
            open_gripper(arm=candidate_arm)
            home(candidate_arm)
            continue
        anchor, _ = get_current_eef_pose(arm=candidate_arm)
        anchor = np.asarray(anchor, dtype=float)
        remaining = float(distance) - completed_distance
        moved = 0.0
        # Keep the successful pinch configuration while withdrawing the base.
        # Repeated elbow retraction near the torso can stall and disturb the
        # handle before the old base fallback is reached.
        pull_with_base = have('navigate_relative')
        count = max(1, int(math.ceil(remaining/.02)))
        for fraction in np.linspace(1./count, 1., count):
            step = remaining * fraction
            waypoint = anchor + step * pull_xy
            if pull_with_base:
                reached = _continue_pull_with_base(waypoint, candidate_arm)
                if not reached:
                    if not check_object_in_hand(arm=candidate_arm):
                        break
                    # A blocked chassis route does not prohibit a short arm
                    # pull while contact remains verified. Do not repeatedly
                    # try that same blocked base route on subsequent steps.
                    reached = try_move_to(waypoint, quaternion, arm=candidate_arm,
                                         max_steps=60, settle_steps=3, include_lift=False)
                    pull_with_base = False
            else:
                reached = try_move_to(waypoint, quaternion, arm=candidate_arm,
                                     max_steps=60, settle_steps=3, include_lift=False)
                if not reached:
                    # A near-body arm pull can stall against the torso well
                    # before exhausting the execution-step limit. Withdraw
                    # the chassis instead of repeatedly retracting the elbow.
                    reached = _continue_pull_with_base(waypoint, candidate_arm)
                    pull_with_base = reached
            if not reached:
                _log(f"pull stopped at {moved:.3f} m")
                break
            maximum_physical_pull = max(maximum_physical_pull, completed_distance+step)
            if not check_object_in_hand(arm=candidate_arm):
                _log(f'handle slipped after {step:.3f}m; reacquire from the current view')
                break
            moved = step
        open_gripper(arm=candidate_arm)
        if moved >= remaining * 0.99:
            return True
        home(candidate_arm)
    return False


def push_closed(object_name, distance, arm=ARM_PRIMARY, segments=(0.4, 0.7, 1.0),
                observed=None, prefer_fixed_height=False, fixed_height_recovery=False,
                fixed_push_after_contact=False, base_first_push=False):
    """Grasp a drawer/basket panel and push it back to the closed pose."""

    target = observed if observed is not None else ensure_visible(object_name)
    if target is None:
        return False
    observation_lift = None
    if (fixed_height_recovery and have('get_current_joint_positions')
            and have('move_lift')):
        measured = np.asarray(get_current_joint_positions(), dtype=float)
        if measured.size >= 4 and np.isfinite(measured[3]) and 0. <= measured[3] <= .46:
            observation_lift = float(measured[3])
    base_xy = np.asarray(get_robot_position()[0][:2], dtype=float)
    grasp = front_grasp_point(target["points"], base_xy)
    push_xy = normalize_xy(grasp[:2] - base_xy)
    quaternion = horizontal_wxyz(push_xy)
    pregrasp = grasp - np.array([0.08 * push_xy[0], 0.08 * push_xy[1], 0.0])
    backed_off = False
    for candidate_arm in (arm, 1 - arm):
        open_gripper(arm=candidate_arm)
        fixed_stage = False
        try:
            staged = (bool(move_hand((pregrasp, to_xyzw(quaternion)), arm=candidate_arm))
                      if have('move_hand') else try_move_to(pregrasp, quaternion, arm=candidate_arm))
        except (ValueError, RuntimeError) as error:
            _log(f'Push pregrasp rejected arm={candidate_arm}: {error}')
            staged = False
        if not staged:
            staged, used_backoff = _stage_door_pregrasp(
                pregrasp, quaternion, candidate_arm, allow_backoff=not backed_off)
            backed_off = backed_off or used_backoff
            fixed_stage = staged
        if not staged:
            home(candidate_arm)
            continue
        # A free-space planner can coordinate the carriage to reach the
        # panel. During a constrained basket push, hold that measured height
        # and use short contact moves rather than a long coupled IK stroke.
        fixed_stage = fixed_stage or prefer_fixed_height
        if not try_move_to(grasp, quaternion, arm=candidate_arm, max_steps=80,
                           include_lift=not fixed_stage):
            home(candidate_arm)
            continue
        close_gripper(arm=candidate_arm)
        # Free-space staging/contact may need coordinated platform travel.
        # After reaching contact, an opted-in basket push must instead keep
        # that reached carriage height throughout short horizontal moves.
        fixed_stage = fixed_stage or fixed_push_after_contact
        push_height = float(grasp[2])
        if (fixed_height_recovery or prefer_fixed_height) and have('get_current_eef_pose'):
            seated, _ = get_current_eef_pose(arm=candidate_arm)
            seated = np.asarray(seated, dtype=float)
            if (seated.shape == (3,) and np.all(np.isfinite(seated))
                    and abs(float(seated[2]-grasp[2])) <= (.025 if fixed_push_after_contact else .015)):
                # A horizontal push starts from the actually accepted contact
                # height, rather than repeatedly pressing toward a rejected
                # nominal Z. Keep the original cumulative XY endpoints.
                push_height = float(seated[2])
        moved = 0.0
        fractions = segments
        if fixed_stage:
            count = max(1, int(math.ceil(float(distance)/.02-1e-12)))
            fractions = np.linspace(1./count, 1., count)
        # Translate the reached contact posture before an arm IK push can
        # bend it upward. The same public navigation/height/pose checks still
        # apply. If the chassis route is blocked, keep the original short arm
        # push as a fallback rather than retrying that blocked route each leg.
        push_with_base = bool(base_first_push and have('navigate_relative'))
        for fraction in fractions:
            step = float(distance) * fraction
            waypoint = grasp + np.array([step * push_xy[0], step * push_xy[1], 0.0])
            waypoint[2] = push_height
            if push_with_base:
                reached = _continue_pull_with_base(waypoint, candidate_arm, require_contact=False)
                if not reached and base_first_push:
                    reached = (move_grasp_contact_with_feedback(waypoint, quaternion, candidate_arm)
                               if fixed_push_after_contact else
                               try_move_to(waypoint, quaternion, arm=candidate_arm,
                                           max_steps=80, include_lift=not fixed_stage))
                    push_with_base = False
            else:
                reached = (move_grasp_contact_with_feedback(waypoint, quaternion, candidate_arm)
                           if fixed_push_after_contact else
                           try_move_to(waypoint, quaternion, arm=candidate_arm,
                                       max_steps=80, include_lift=not fixed_stage))
                if not reached and fixed_stage:
                    reached = _continue_pull_with_base(waypoint, candidate_arm, require_contact=False)
                    push_with_base = reached
            if not reached:
                break
            moved = step
        open_gripper(arm=candidate_arm)
        if moved >= float(distance) * 0.99:
            return True
        # The other arm cannot stage through a first arm left extended at
        # the basket after a stalled push. Clear that posture before handoff;
        # keep the original cumulative push target for the partly moved panel.
        if candidate_arm == arm and not home(candidate_arm):
            return False
    if fixed_height_recovery:
        # Keep the original coordinated two-arm strategy first. Pinning the
        # carriage from the outset can make an otherwise reachable contact
        # fail. Only after that strategy fails, clear the last arm and use a
        # current compatible surface for one bounded fixed-height recovery.
        if not home(1-arm):
            return False
        if observation_lift is not None:
            # Coordinated pushes can lower the head camera enough to crop
            # the housing out. Reobserve from the original measured height
            # only after both arms have cleared the object.
            current_lift = float(get_current_joint_positions()[3])
            if not np.isfinite(current_lift):
                return False
            if abs(current_lift-observation_lift) > .005:
                if not move_lift(observation_lift):
                    return False
                restored = float(get_current_joint_positions()[3])
                if not np.isfinite(restored) or abs(restored-observation_lift) > .01:
                    return False
        fresh = geometry_of(object_name)
        if fresh is None:
            return False
        old_points = np.asarray(target['points'], dtype=float)
        points = np.asarray(fresh['points'], dtype=float)
        if (len(points) < 4 or not np.all(np.isfinite(points))
                or not np.all(np.isfinite(old_points))):
            return False
        old_size = float(np.linalg.norm(np.ptp(old_points, axis=0)))
        size = float(np.linalg.norm(np.ptp(points, axis=0)))
        if old_size <= 1e-6 or not .5*old_size <= size <= 1.8*old_size:
            return False
        current_base = np.asarray(get_robot_position()[0][:2], dtype=float)
        current_contact = front_grasp_point(points, current_base)
        delta = current_contact-grasp
        along = float(np.dot(delta[:2], push_xy[:2]))
        lateral = float(np.linalg.norm(delta[:2]-along*push_xy[:2]))
        new_axis = normalize_xy(current_contact[:2]-current_base)
        if (along < -float(distance) or along > float(distance)+.03 or lateral > .06
                or abs(float(delta[2])) > .05
                or np.dot(new_axis, push_xy) < math.cos(math.radians(20.))):
            _log('Current push surface does not agree with the previous linear push')
            return False
        if along < -.03:
            # A failed push/retreat can draw the basket out again. Do not
            # assume monotonic progress, but require the currently observed
            # upper housing to match its previous public surface before
            # accepting this backwards movement as the same fixture.
            upper_z = float(np.percentile(old_points[:, 2], 65))
            old_upper = old_points[old_points[:, 2] >= upper_z]
            new_upper = points[points[:, 2] >= upper_z]
            if len(old_upper) < 12 or len(new_upper) < 12:
                return False
            distances, _ = cKDTree(old_upper).query(new_upper)
            if float(np.mean(distances <= .03)) < .5:
                _log('Backwards push surface lacks matching current upper housing')
                return False
        remaining = float(distance)-along
        if remaining <= .01:
            # Surface translation alone cannot establish task completion.
            return False
        _log(f'Current push surface signed progress {along:.3f}m; '
             f'try fixed-height recovery for remaining {remaining:.3f}m')
        return push_closed(object_name, remaining, arm=arm, segments=segments,
                           observed=fresh, prefer_fixed_height=True,
                           fixed_push_after_contact=fixed_push_after_contact,
                           **({'base_first_push':True} if base_first_push else {}))
    return False


def microwave_external_frame_masks(rgb, body_mask):
    """Find an opaque door frame adjoining but extending outside its housing."""
    yy, xx = np.nonzero(body_mask)
    if len(xx) < 12:
        return []
    bbox = np.zeros(body_mask.shape, dtype=bool)
    bbox[yy.min():yy.max()+1, xx.min():xx.max()+1] = True
    near = binary_dilation(bbox, iterations=max(3, int(.08*np.ptp(xx))))
    components, count = label(np.asarray(rgb).max(axis=2) < 65)
    selected = []
    for index in range(1, count+1):
        component = components == index
        ys, _ = np.nonzero(component)
        outside = component & ~bbox
        if (outside.sum() < 12 or not (component & near).any()
                or outside.sum() < .25*component.sum() or np.ptp(ys) < .85*np.ptp(yy)):
            continue
        selected.append(outside)
    return sorted(selected, key=lambda mask: -int(mask.sum()))[:3]


def microwave_push_scene_from_points(points, body_points):
    """Infer a vertical leaf and its free-edge contact from public clouds."""
    points = np.asarray(points, dtype=float)
    body_points = np.asarray(body_points, dtype=float)
    if len(points) < 20 or len(body_points) < 4:
        return None
    zmin, zmax = np.percentile(body_points[:, 2], [2, 98])
    body_center = np.median(body_points, axis=0)
    radius = 1.5*float(np.linalg.norm(np.ptp(body_points[:, :2], axis=0)))+.04
    keep = ((points[:, 2] >= zmin-.04) & (points[:, 2] <= zmax+.04)
            & (np.linalg.norm(points[:, :2]-body_center[:2], axis=1) <= radius))
    points = points[keep]
    if len(points) < 20:
        return None
    indices = np.unique(np.linspace(0, len(points)-1, min(20, len(points)), dtype=int))
    best = None
    for offset, i in enumerate(indices):
        for j in indices[offset+1:]:
            axis = points[j, :2]-points[i, :2]
            length = float(np.linalg.norm(axis))
            if length < .10:
                continue
            normal = np.array([-axis[1], axis[0]])/length
            candidate = points[np.abs((points[:, :2]-points[i, :2]) @ normal) <= .015]
            if (len(candidate) < 20 or np.ptp(candidate[:, 2]) < .08
                    or np.linalg.norm(np.ptp(candidate[:, :2], axis=0)) < .10):
                continue
            if best is None or len(candidate) > len(best):
                best = candidate
    if best is None or len(best) < .35*len(points):
        return None
    values, axes = np.linalg.eigh(np.cov(best[:, :2].T))
    if values[-1] <= 9.*max(float(values[0]), 1e-12):
        return None
    center = np.median(best, axis=0)
    width = axes[:, -1]
    projection = (best[:, :2]-center[:2]) @ width
    if np.dot(body_center[:2]-center[:2], width) >= 0:
        edge = best[projection <= np.percentile(projection, 20)]
    else:
        edge = best[projection >= np.percentile(projection, 80)]
    low, high = np.percentile(best[:, 2], [25, 75])
    contact = edge[(edge[:, 2] >= low) & (edge[:, 2] <= high)]
    if len(contact) < 4:
        return None
    return ({'name': 'microwave door panel', 'points': best, 'position': center,
             'closing_reference': body_center[:2]},
            {'name': 'visible door frame push contact', 'points': contact,
             'position': np.median(contact, axis=0)})


def observe_microwave_closing_panel():
    """Closing can push a visible leaf even when its handle faces away."""
    try:
        rgb, _ = get_env_observation()
        detections = segment_sam3_text_prompt(rgb, 'microwave body')
        if not detections:
            return None
        body = max(detections, key=lambda item: float(item.get('score', 0.)))
        if float(body.get('score', 0.)) < .05:
            return None
        body_mask = np.asarray(body['mask'], dtype=bool)
        _, _, _, body_points, _ = get_object_pose('microwave body',
            return_bbox_extent=True, mask=body_mask)
        if body_points is None or len(body_points) < 4:
            return None
        for mask in microwave_external_frame_masks(rgb, body_mask):
            try:
                _, _, _, points, _ = get_object_pose('open microwave door',
                    return_bbox_extent=True, mask=mask)
                if points is None:
                    continue
                scene = microwave_push_scene_from_points(points, body_points)
            except (ValueError, RuntimeError):
                continue
            if scene is not None:
                return scene
        # A partly closed leaf can project inside the housing's image box.
        # Keep the exterior-component strategy first, then reuse the same
        # current RGB and existing semantic opaque-frame/plane checks.
        mask = select_microwave_frame_mask(rgb=rgb)
        if mask is not None:
            _, _, _, points, _ = get_object_pose('open microwave door',
                return_bbox_extent=True, mask=mask)
            if points is not None:
                scene = microwave_push_scene_from_points(points, body_points)
                if scene is not None:
                    _log('Use the current semantic opaque microwave frame for closing')
                    return scene
    except (ValueError, RuntimeError) as error:
        _log(f'Visible microwave closing frame unavailable: {error}')
    return None


def closing_scene_matches_original_leaf(previous, current):
    """Bound a fresh closing target by the original public leaf envelope."""
    try:
        before = np.asarray(previous[0]['points'], dtype=float)
        after = np.asarray(current[0]['points'], dtype=float)
        old_handle = np.asarray(previous[1]['points'], dtype=float)
        new_handle = np.asarray(current[1]['points'], dtype=float)
        if any(p.ndim != 2 or p.shape[1] != 3 or len(p) < 4
               or not np.all(np.isfinite(p)) for p in (before, after, old_handle, new_handle)):
            return False
        if np.ptp(before[:, 2]) < .08 or np.ptp(after[:, 2]) < .08:
            return False
        grasp = np.median(old_handle, axis=0)
        _, hinge = panel_frame(before, grasp, grasp[:2])
        radius = max(float(np.percentile(np.linalg.norm(before[:, :2]-hinge, axis=1), 98)),
                     float(np.linalg.norm(grasp[:2]-hinge)))
        if radius < .05:
            return False
        radial = np.linalg.norm(after[:, :2]-hinge, axis=1)
        low, high = np.percentile(before[:, 2], [2, 98])
        compatible = ((radial <= radius+.10) & (after[:, 2] >= low-.08)
                      & (after[:, 2] <= high+.08))
        contact = np.median(new_handle, axis=0)
        return bool(np.mean(compatible) >= .9
            and np.linalg.norm(contact[:2]-hinge) <= radius+.10
            and low-.08 <= contact[2] <= high+.08)
    except (ValueError, TypeError, KeyError, IndexError):
        return False


def prefer_brown_closing_contact(scene):
    """Try a measured leaf push when an alleged handle covers a whole panel.

    A backside handle may be invisible while a text/point mask includes the
    leaf itself. Keep compact knobs and narrow vertical bars unchanged. For
    an ambiguous broad cloud, the existing public leaf/housing observer can
    choose a pushing edge and housing-based closing direction before docking.
    """
    if (scene is None or 'closing_reference' in scene[0]
            or scene[0].get('closing_contact_checked', False)):
        return scene
    try:
        points = np.asarray(scene[1]['points'], dtype=float)
        if (points.ndim != 2 or points.shape[1] != 3 or len(points) < 4
                or not np.all(np.isfinite(points))):
            return scene
        span = np.ptp(points, axis=0)
        compact = float(np.max(span)) <= .08
        vertical_bar = (float(np.max(span[:2])) <= .08
                        and span[2] > 2.*max(float(np.max(span[:2])), .008))
        if compact or vertical_bar:
            return scene
        panel_points = np.asarray(scene[0]['points'], dtype=float)
        if (panel_points.ndim == 2 and panel_points.shape[1] == 3
                and len(panel_points) >= 4 and np.all(np.isfinite(panel_points))):
            values = np.linalg.eigvalsh(np.cov(panel_points[:,:2].T))
            panel_span = np.ptp(panel_points, axis=0)
            if (panel_span[2] > .08 and np.linalg.norm(panel_span[:2]) > .10
                    and values[-1] > 9.*max(float(values[0]),1e-12)):
                # The original leaf separation already found a coherent
                # vertical pushing surface. A broad mask on that plane must
                # not force a different, potentially undockable leaf target.
                return scene
        # Runner and grasp retries can share this same saved observation.
        # One failed refinement must not repeat its segmentation at each arm
        # candidate. A newly observed scene receives its own bounded check.
        scene[0]['closing_contact_checked'] = True
        current = observe_cabinet_closing_panel('brown cabinet door', previous=scene)
        if current is not None and closing_scene_matches_original_leaf(scene, current):
            _log('Broad handle mask: use a current compatible leaf push before closing')
            return current
    except (ValueError, RuntimeError, TypeError, KeyError) as error:
        _log(f'Broad closing contact refinement unavailable: {error}')
    # No unmeasured edge is invented when the current view is inconclusive.
    # Keep the original bounded strategy and its ordinary feedback gates.
    return scene


def observe_cabinet_closing_panel(object_name, previous=None):
    """Locate a handle-free pushing contact on a current visible cabinet leaf."""
    if not all(have(name) for name in ('get_env_observation',
            'segment_sam3_text_prompt', 'get_object_pose')):
        return None
    try:
        rgb, _ = get_env_observation()
        body_name = object_name[:-5] if object_name.endswith(' door') else object_name
        bodies = sorted(segment_sam3_text_prompt(rgb, body_name),
                        key=lambda item: float(item.get('score', 0.)), reverse=True)
        leaves = None
        for body in bodies[:3]:
            body_mask = np.asarray(body['mask'], dtype=bool)
            if (float(body.get('score', 0.)) < .05 or body_mask.shape != rgb.shape[:2]
                    or int(body_mask.sum()) < 20):
                continue
            if leaves is None:
                leaves = sorted(segment_sam3_text_prompt(rgb, 'open '+object_name+' panel'),
                                key=lambda item: float(item.get('score', 0.)), reverse=True)
            for item in leaves[:6]:
                mask = np.asarray(item['mask'], dtype=bool)
                if (float(item.get('score', 0.)) < .05 or mask.shape != body_mask.shape
                        or int(mask.sum()) < 20):
                    continue
                union = max(1, int(np.count_nonzero(mask | body_mask)))
                if np.count_nonzero(mask & body_mask)/union >= .95:
                    continue
                if np.count_nonzero(mask & binary_dilation(body_mask, iterations=3)) < 4:
                    continue
                housing_mask = body_mask & ~mask
                if int(housing_mask.sum()) < 20:
                    continue
                try:
                    _, _, _, points, _ = get_object_pose(
                        object_name, return_bbox_extent=True, mask=mask)
                    _, _, _, housing, _ = get_object_pose(
                        body_name+' housing', return_bbox_extent=True, mask=housing_mask)
                    if points is None or housing is None:
                        continue
                    points, housing = np.asarray(points, dtype=float), np.asarray(housing, dtype=float)
                    if any(p.ndim != 2 or p.shape[1] != 3 or len(p) < 20
                           or not np.all(np.isfinite(p)) for p in (points, housing)):
                        continue
                    scene = microwave_push_scene_from_points(points, housing)
                except (ValueError, RuntimeError):
                    continue
                if scene is None:
                    continue
                # An open leaf's free edge must extend beyond the separate
                # housing along its observed width. A fixed cabinet back can
                # also be a vertical plane; do not invent a door contact on it.
                _, axes = np.linalg.eigh(np.cov(scene[0]['points'][:, :2].T))
                width = axes[:, -1]
                bounds = np.percentile(housing[:, :2] @ width, [1, 99])
                edge = float(np.dot(scene[1]['position'][:2], width))
                if max(float(bounds[0]-edge), float(edge-bounds[1])) <= .03:
                    continue
                scene[0]['name'] = object_name
                scene[1]['name'] = 'visible cabinet leaf push contact'
                if previous is not None and not closing_scene_matches_original_leaf(previous, scene):
                    continue
                _log('Use the current cabinet leaf and separate housing for a closing push')
                return scene
    except (ValueError, RuntimeError) as error:
        _log(f'Visible cabinet closing leaf unavailable: {error}')
    return None


def face_original_closing_leaf(previous):
    """Turn a cleared robot toward its earlier observed fixture, then reobserve."""
    if not all(have(name) for name in ('get_robot_position', 'navigate_relative')):
        return False
    try:
        points = np.asarray(previous[0]['points'], dtype=float)
        if (points.ndim != 2 or points.shape[1] != 3 or len(points) < 4
                or not np.all(np.isfinite(points))):
            return False
        position, _, yaw = get_robot_position()
        position = np.asarray(position, dtype=float)
        if position.shape != (3,) or not np.all(np.isfinite(position)) or not math.isfinite(float(yaw)):
            return False
        delta = np.median(points[:, :2], axis=0)-position[:2]
        if np.linalg.norm(delta) < .05:
            return False
        turn = math.atan2(delta[1], delta[0])-float(yaw)
        turn = math.atan2(math.sin(turn), math.cos(turn))
        if abs(turn) < math.radians(3.):
            return True
        result = navigate_relative(delta_yaw=turn)
        return bool(result.get('success'))
    except (ValueError, RuntimeError, TypeError, KeyError) as error:
        _log(f'Original closing fixture view unavailable: {error}')
        return False


def refine_visible_closing_leaf(object_name, scene):
    """Separate a merged cabinet/leaf observation using public handle geometry."""
    panel, handle = scene
    original = np.asarray(panel['points'], dtype=float)
    if len(original) < 4:
        return scene
    eigenvalues = np.linalg.eigvalsh(np.cov(original[:, :2].T))
    if eigenvalues[-1] > 9.*max(float(eigenvalues[0]), 1e-12):
        return scene
    if not all(have(name) for name in ('get_env_observation', 'segment_sam3_text_prompt', 'get_object_pose')):
        return scene
    try:
        rgb, _ = get_env_observation()
        body_name = object_name[:-5] if object_name.endswith(' door') else object_name
        bodies = segment_sam3_text_prompt(rgb, body_name)
        if not bodies:
            return scene
        body = max(bodies, key=lambda item:float(item.get('score', 0.)))
        body_mask = np.asarray(body['mask'], dtype=bool)
        if (float(body.get('score', 0.)) < .05 or body_mask.shape != rgb.shape[:2]
                or int(body_mask.sum()) < 20):
            return scene
        handle_center = np.median(handle['points'], axis=0)
        candidates = sorted(segment_sam3_text_prompt(rgb, 'open '+object_name+' panel'),
                            key=lambda item:float(item.get('score', 0.)), reverse=True)
        choices = []
        for item in candidates[:6]:
            mask = np.asarray(item['mask'], dtype=bool)
            if (mask.shape != body_mask.shape or int(mask.sum()) < 20
                    or float(item.get('score', 0.)) < .05):
                continue
            overlap = float(np.count_nonzero(mask & body_mask))/max(1, int(np.count_nonzero(mask | body_mask)))
            if overlap >= .95:
                continue
            try:
                position, quaternion, extent, points, _ = get_object_pose(
                    object_name, return_bbox_extent=True, mask=mask)
            except (ValueError, RuntimeError):
                continue
            if position is None or points is None or len(points) < 20:
                continue
            points = np.asarray(points, dtype=float)
            span = np.ptp(points, axis=0)
            values, axes = np.linalg.eigh(np.cov(points[:, :2].T))
            if (span[2] <= .08 or np.linalg.norm(span[:2]) <= .10
                    or values[-1] <= 100.*max(float(values[0]), 1e-12)):
                continue
            center = np.median(points, axis=0)
            offset = handle_center[:2]-center[:2]
            along = float(np.dot(offset, axes[:, -1]))
            projected = (points[:, :2]-center[:2]) @ axes[:, -1]
            if (abs(float(np.dot(offset, axes[:, 0]))) > .03
                    or not float(projected.min())-.06 <= along <= float(projected.max())+.06):
                continue
            refined = {'name':object_name, 'position':np.asarray(position),
                       'quaternion_wxyz':np.asarray(quaternion), 'extent':extent,
                       'points':points, 'approximate':False}
            if handle_fits_panel(refined, handle):
                choices.append((float(item['score']), refined, mask))
        if not choices:
            return scene
        _, refined, leaf_mask = max(choices, key=lambda item:item[0])
        housing_mask = body_mask & ~leaf_mask
        if int(housing_mask.sum()) < 20:
            return scene
        _, _, _, housing, _ = get_object_pose(body_name+' housing',
            return_bbox_extent=True, mask=housing_mask)
        if housing is None or len(housing) < 20:
            return scene
        refined['closing_reference'] = np.median(housing, axis=0)[:2]
        _log('Refined merged cabinet geometry using its handle-adjacent visible leaf')
        return refined, handle
    except Exception as error:
        _log(f'Visible closing-leaf refinement unavailable: {error!r}')
        return scene


def opening_goal_faces_panel(scene, goal):
    """Check a proposed opening dock against the observed leaf's front axis."""
    try:
        points = np.asarray(scene[0]['points'],dtype=float)
        handle = np.asarray(scene[1]['points'],dtype=float)
        goal = np.asarray(goal,dtype=float)
        if (points.ndim != 2 or points.shape[1] != 3 or len(points) < 4
                or handle.ndim != 2 or handle.shape[1] != 3 or len(handle) < 4
                or goal.shape != (3,)
                or not np.all(np.isfinite(np.r_[points.ravel(),handle.ravel(),goal]))):
            return False
        values,axes = np.linalg.eigh(np.cov(points[:,:2].T))
        if values[-1] < 1e-5 or values[-1] < 4.*max(float(values[0]),1e-12):
            return False
        width = axes[:,-1]
        normal = np.array([-width[1],width[0]])
        heading = np.array([math.cos(goal[2]),math.sin(goal[2])])
        towards_handle = np.median(handle[:,:2],axis=0)-goal[:2]
        distance = float(np.linalg.norm(towards_handle))
        return bool(distance > 1e-6 and abs(float(np.dot(normal,heading))) >= math.cos(math.radians(35.))
            and float(np.dot(towards_handle/distance,heading)) >= math.cos(math.radians(35.)))
    except (ValueError,RuntimeError,TypeError,KeyError):
        return False


def approach_observed_door_contact(scene, front_facing=False, extra_standoff=0.):
    """Dock to a measured leaf/contact through the unchanged public navigator."""
    try:
        goal = get_navigation_pose(scene[0]['points'], scene[1]['points'])
        if not math.isfinite(extra_standoff)or not 0.<=extra_standoff<=.30:return False
        if extra_standoff:
            goal=np.asarray(goal,dtype=float).copy()
            if goal.shape!=(3,)or not np.all(np.isfinite(goal)):return False
            goal[:2]-=extra_standoff*np.array([math.cos(goal[2]),math.sin(goal[2])])
        if front_facing and not opening_goal_faces_panel(scene,goal):
            _log('Contact dock is not aligned with the observed leaf front; retain whole-panel docking')
            return False
        result = navigate_to_pose(goal)
    except (ValueError, RuntimeError) as error:
        _log(f'Observed closing-panel docking unavailable: {error}')
        return False
    return bool(result.get('requested_goal_reached')) if isinstance(result, dict) else bool(result)


def handle_fits_panel(panel, handle):
    """Reject a floor/table edge or whole door mistaken for its small handle."""
    points, detail = panel['points'], handle['points']
    lower, upper = np.percentile(points, [1, 99], axis=0)
    centre = np.median(detail, axis=0)
    margin = np.array([.10, .10, .04])
    if np.any(centre < lower-margin) or np.any(centre > upper+margin):
        return False
    size = np.ptp(detail, axis=0)
    panel_size = upper-lower
    # A glass-window segmentation can be shorter than its adjacent microwave
    # handle. Use the panel's larger observed face dimension for this check.
    face_size = max(float(panel_size[2]), float(np.linalg.norm(panel_size[:2])))
    return bool(size[2] <= .9*face_size+.02 and
                np.linalg.norm(size[:2]) <= .5*np.linalg.norm(panel_size[:2])+.03)


def observe_microwave_handle(panel):
    """Retry the visible dark bar when a generic handle names a button.

    This is an ordinary visual description of the public image. Preserve
    the existing mask score, bar-shape and panel compatibility checks, and
    project the selected mask from this same, unmoved camera frame.
    """
    try:
        rgb, _ = get_env_observation()
        mask = select_visible_mask('black vertical microwave door handle',
                                   vertical_bar=True, rgb=rgb)
        if mask is None:
            return None
        position, quaternion, extent, points, _ = get_object_pose(
            'microwave door handle', return_bbox_extent=True, mask=mask)
        if position is None or points is None or len(points) < 4:
            return None
        handle = {'name': 'microwave door handle',
                  'position': np.asarray(position, dtype=float),
                  'quaternion_wxyz': np.asarray(quaternion, dtype=float),
                  'extent': None if extent is None else np.asarray(extent, dtype=float),
                  'points': np.asarray(points, dtype=float), 'approximate': False}
        return handle if handle_fits_panel(panel, handle) else None
    except Exception as error:
        _log(f'Visible microwave handle unavailable: {error!r}')
        return None


def initial_microwave_closing_scene():
    """Try a current handle or push-only leaf before a full heading search."""
    current = current_articulation_observation('microwave door')
    if current is not None:
        return current
    current = observe_microwave_closing_panel()
    return current if current is not None else observe_door('microwave door', closer=True)


def observe_door(object_name, closer=False):
    """Keep public panel/handle geometry while both are still in view."""
    panel = ensure_visible(object_name)
    handle = geometry_of(object_name+' handle') if 'handle' not in object_name else panel
    if panel is not None and handle is not None and not handle_fits_panel(panel, handle):
        handle = None
    if panel is not None and handle is None and object_name == 'microwave door':
        handle = observe_microwave_handle(panel)
    if handle is None:
        handle = geometry_of('door handle')
    if panel is None or handle is None or not handle_fits_panel(panel, handle):
        if closer and have('navigate_relative'):
            # A near view can crop the leaf/handle while its text mask covers
            # the housing behind it. Obtain one wider current view rather
            # than repeatedly docking to that same ambiguous cloud.
            _log('Door handle unavailable or oversized; try one checked15cm wider view')
            result = navigate_relative(forward_m=-.15)
            if result.get('success') or result.get('movement_performed'):
                refreshed = observe_door(object_name)
                if refreshed is not None:
                    return refreshed
        if panel is not None and handle is not None:
            _log('Handle geometry does not fit its visible door panel')
        return None
    if closer and len(handle['points']) < 40:
        # A round cabinet knob can occupy only 2-3 pixels in the starting
        # view. Observe once halfway to the ordinary dock, while the low knob
        # is still in view, rather than committing to its coarse depth estimate.
        base = np.asarray(get_robot_position()[0][:2], dtype=float)
        try:
            dock = np.asarray(get_navigation_pose(panel['points'], panel['points']), dtype=float)
        except (ValueError, RuntimeError) as error:
            _log(f'closer handle view unavailable: {error}')
            return panel, handle
        if np.linalg.norm(dock[:2]-base) > .15:
            middle = np.r_[.5*(base+dock[:2]), dock[2]]
            moved = navigate_to_pose(middle)
            if moved.get('requested_goal_reached'):
                refreshed = observe_door(object_name)
                if refreshed is not None:
                    displacement = np.linalg.norm(refreshed[1]['position']-handle['position'])
                    if displacement < .15:
                        return refreshed
    return panel, handle


def _stage_door_pregrasp(pregrasp, quaternion, arm, allow_backoff=True,
                        allow_heading_recovery=False, nearer_pregrasp=None):
    """Try checked staging points, then one bounded chassis retreat."""
    def reach():
        targets = (pregrasp,) if nearer_pregrasp is None else (pregrasp, nearer_pregrasp)
        for target in targets:
            if have('move_hand'):
                try:
                    if move_hand((target, to_xyzw(quaternion)), arm=arm, allow_lift=False):
                        return True
                except (ValueError, RuntimeError) as error:
                    # Keep the planner's joint/collision rejection. A distinct
                    # optional staging point must pass the same full planner;
                    # neither measured state nor limits are clamped here.
                    _log(f'Fixed-height pregrasp rejected arm={arm}: {error}')
            elif try_move_to(target, quaternion, arm=arm, max_steps=60, include_lift=False):
                return True
        return False

    if reach():
        return True, False
    if not allow_backoff or not have('navigate_relative'):
        return False, False
    # Docking near the panel can leave a low knob across the torso. Moving
    # farther from the panel gives the elbow room without changing the world
    # grasp target, the lift contract or any planner/collision settings.
    if not home(arm):
        return False, True
    result = navigate_relative(forward_m=-.18)
    if not result.get('success'):
        return False, True
    if reach():
        return True, True
    if not allow_heading_recovery or not have('get_robot_position'):
        return False, True
    position, _, yaw = get_robot_position()
    delta = np.asarray(pregrasp)[:2]-np.asarray(position)[:2]
    lateral = float(-math.sin(yaw)*delta[0]+math.cos(yaw)*delta[1])
    side = 1. if arm == 0 else -1.
    if side*lateral >= 0.:
        return False, True
    # A cross-body reach can remain blocked after retreat. Turn the chassis
    # slightly before contact, keeping this same world-frame wrist target.
    # The existing navigator and arm planner check both ordinary motions.
    if not home(arm):
        return False, True
    result = navigate_relative(delta_yaw=-side*math.radians(15.))
    if not result.get('success'):
        return False, True
    return reach(), True


def stage_door_with_public_lift(pregrasp, quaternion, arm, nearer_pregrasp=None,
                                maximum_lift=.46):
    """Try one IK-proposed carriage height through the normal fixed planner.

    This precontact recovery is only used after the original fixed-height
    candidates have failed. An IK result proposes joint4; it never executes
    an unchecked arm solution or overrides the motion planner.
    """
    if not all(have(name) for name in ('solve_ik','move_lift',
            'get_current_joint_positions','move_hand')):
        return False,False
    current=np.asarray(get_current_joint_positions(),dtype=float)
    if current.shape!=(20,) or not np.all(np.isfinite(current)):
        return False,False
    targets=(pregrasp,) if nearer_pregrasp is None else (pregrasp,nearer_pregrasp)
    for target in targets:
        try:
            proposal=np.asarray(solve_ik(target,quaternion,arm=arm,include_lift=True),dtype=float)
        except (ValueError,RuntimeError,TypeError):
            continue
        if (proposal.shape!=(20,) or not np.all(np.isfinite(proposal))
                or not 0.<=proposal[3]<=maximum_lift<=.46 or abs(float(proposal[3]-current[3]))<=.01):
            continue
        if not home(arm):
            return False,True
        if not move_lift(float(proposal[3])):
            return False,True
        _log('Original door staging unavailable; try the carriage height proposed by public IK')
        staged,_=_stage_door_pregrasp(pregrasp,quaternion,arm,
            allow_backoff=False,nearer_pregrasp=nearer_pregrasp)
        return staged,True
    return False,False


def observed_swing_angle(reference, handle):
    """Estimate leaf rotation from two public handle observations."""
    hinge = np.asarray(reference['hinge'], dtype=float)
    before = np.median(reference['handle']['points'], axis=0)[:2]-hinge
    after = np.median(handle['points'], axis=0)[:2]-hinge
    return math.atan2(float(before[0]*after[1]-before[1]*after[0]),
                      float(np.dot(before, after)))


def swing_handle_is_continuous(panel, handle, reference):
    """Reject another fixture or robot finger during a public regrasp."""
    if not handle_fits_panel(panel, handle):
        return False
    prior = np.asarray(reference['handle']['points'], dtype=float)
    current = np.asarray(handle['points'], dtype=float)
    before, after = np.median(prior, axis=0), np.median(current, axis=0)
    prior_size, current_size = np.linalg.norm(np.ptp(prior, axis=0)), np.linalg.norm(np.ptp(current, axis=0))
    if not (.4*prior_size <= current_size <= 1.8*prior_size+.02):
        return False
    if abs(float(after[2]-before[2])) > .06:
        return False
    hinge = np.asarray(reference['hinge'], dtype=float)
    if abs(float(np.linalg.norm(after[:2]-hinge)-np.linalg.norm(before[:2]-hinge))) > .06:
        return False
    progress = reference['opening_sign']*observed_swing_angle(reference, handle)
    # A slipped leaf can lag the TCP or keep moving after release. The TCP
    # angle therefore cannot bound the leaf's current angle. Check the
    # observed physical arc against the requested opening sweep instead.
    return bool(-math.radians(10.) <= progress <= reference['requested_radians']+math.radians(30.))


def reobserve_swing_door(object_name, reference, verify_point=False):
    """Select a fresh handle candidate by public geometric continuity.

    A changed viewing angle can rank an unrelated drawer handle above the
    still-visible door handle. Project text candidates from this current
    frame, retaining the ordinary score gate and observed physical scale.
    """
    panel = geometry_of(object_name)
    if panel is None:
        return None
    try:
        rgb, _ = get_env_observation()
        queries = [object_name+' handle']
        reverse_point_checked = False
        reverse_point = None
        if verify_point:
            reverse_point_checked = True
            if not have('point_prompt_molmo'):
                return None
            query = object_name+' handle'
            reverse_point = point_prompt_molmo(rgb, query).get(query)
            if (reverse_point is None or len(reverse_point) != 2
                    or not np.all(np.isfinite(reverse_point))
                    or not (0 <= reverse_point[0] < rgb.shape[1]
                            and 0 <= reverse_point[1] < rgb.shape[0])):
                return None
        if object_name == 'microwave door':
            queries.append('black vertical microwave door handle')
        for query in queries:
            candidates = sorted(segment_sam3_text_prompt(rgb, query),
                                key=lambda item: float(item.get('score', 0.)), reverse=True)
            for item in candidates[:10]:
                mask = np.asarray(item['mask'], dtype=bool)
                if float(item.get('score', 0.)) < .05 or int(mask.sum()) < 4:
                    continue
                if verify_point:
                    if mask.shape != rgb.shape[:2]:
                        continue
                    x, y = int(reverse_point[0]), int(reverse_point[1])
                    if not mask[max(0,y-2):y+3, max(0,x-2):x+3].any():
                        continue
                try:
                    position, quaternion, extent, points, _ = get_object_pose(
                        object_name+' handle', return_bbox_extent=True, mask=mask)
                except (RuntimeError, ValueError):
                    continue
                if position is None or points is None or len(points) < 4:
                    continue
                handle = {'name': object_name+' handle', 'position': np.asarray(position, dtype=float),
                          'quaternion_wxyz': np.asarray(quaternion, dtype=float),
                          'extent': None if extent is None else np.asarray(extent, dtype=float),
                          'points': np.asarray(points, dtype=float), 'approximate': False}
                if swing_handle_is_continuous(panel, handle, reference):
                    progress = reference['opening_sign']*observed_swing_angle(reference, handle)
                    if object_name == 'microwave door' and progress < -math.radians(3.):
                        # A fixed control bar can pass coarse 3-D continuity
                        # while the visible door is already swinging open.
                        # Do not turn a contradictory backward estimate into
                        # authoritative zero progress without an independent
                        # semantic point agreeing with this same-frame mask.
                        if not reverse_point_checked:
                            reverse_point_checked = True
                            if have('point_prompt_molmo'):
                                query = object_name+' handle'
                                reverse_point = point_prompt_molmo(rgb, query).get(query)
                        if (reverse_point is None or reverse_point[0] is None or reverse_point[1] is None
                                or not (0 <= reverse_point[0] < rgb.shape[1]
                                        and 0 <= reverse_point[1] < rgb.shape[0])):
                            continue
                        x, y = int(reverse_point[0]), int(reverse_point[1])
                        if not mask[max(0,y-2):y+3,max(0,x-2):x+3].any():
                            continue
                    return panel, handle
    except Exception as error:
        _log(f'Current swinging handle unavailable: {error!r}')
    return None


def recover_empty_knob_contact(grasp, quaternion, arm, points):
    """Try two observed-height adjustments after an empty small-knob pinch.

    Contact at fully closed jaws can be a touch outside the pinch. Use the
    measured aperture as well as the public contact result before pulling.
    None leaves an inapplicable original grasp unchanged.
    """
    points = np.asarray(points, dtype=float)
    if len(points) < 4 or not np.all(np.isfinite(points)):
        return None
    span = np.ptp(points, axis=0)
    if float(np.max(span)) > .08 or np.linalg.norm(span[:2]) > .08:
        return None
    if not all(have(name) for name in ('get_current_joint_positions', 'get_current_eef_pose',
            'solve_ik', 'move_to_joint_positions', 'open_gripper', 'close_gripper',
            'check_object_in_hand')):
        return None
    def empty_aperture():
        fingers = np.asarray(get_current_joint_positions(), dtype=float)[16+2*arm:18+2*arm]
        return bool(fingers.shape == (2,) and np.all(np.isfinite(fingers))
                    and np.all(fingers <= .002))
    if not empty_aperture():
        return None
    grasp = np.asarray(grasp, dtype=float)
    tcp, current_q = get_current_eef_pose(arm=arm)
    desired = Rotation.from_quat(to_xyzw(quaternion))
    if (np.linalg.norm(np.asarray(tcp)-grasp) > .015
            or (Rotation.from_quat(current_q).inv()*desired).magnitude() > math.radians(7.)):
        return None
    upper_offset = max(0., float(np.max(points[:,2])-grasp[2])+.005)
    lower_offset = max(0., float(grasp[2]-np.min(points[:,2]))+.005)
    offsets = (min(.02, upper_offset), -min(.02, lower_offset))
    attempted = False
    for offset in offsets:
        if abs(offset) < .005:
            continue
        attempted = True
        target = grasp.copy(); target[2] += offset
        open_gripper(arm=arm)
        if not try_move_to(target, quaternion, arm=arm, max_steps=40,
                           settle_steps=3, include_lift=False):
            return False
        actual, actual_q = get_current_eef_pose(arm=arm)
        if (np.linalg.norm(np.asarray(actual)-target) > .008
                or (Rotation.from_quat(actual_q).inv()*desired).magnitude() > math.radians(7.)):
            return False
        closed = close_gripper(arm=arm)
        contact = closed is not False and bool(check_object_in_hand(arm=arm))
        empty = empty_aperture()
        if contact and not empty:
            _log(f'Recovered knob pinch at observed height offset={offset:.3f}m')
            return True
        if not empty:
            # A constrained finger is no longer an empty pinch. Do not keep
            # searching through that obstruction under the old assumption.
            return False
    return False if attempted else None


def empty_small_knob_contact(arm, points):
    """Confirm an empty small-knob pinch before opening for a fresh view."""
    points = np.asarray(points, dtype=float)
    if (len(points) < 4 or not np.all(np.isfinite(points))
            or not have('get_current_joint_positions')):
        return False
    span = np.ptp(points, axis=0)
    if float(np.max(span)) > .08 or np.linalg.norm(span[:2]) > .08:
        return False
    fingers = np.asarray(get_current_joint_positions(), dtype=float)[16+2*arm:18+2*arm]
    return bool(fingers.shape == (2,) and np.all(np.isfinite(fingers))
                and np.all(fingers <= .002))


def widen_view_from_panel(panel, distance=.15):
    """Take one checked step away from a previously observed fixture."""
    try:
        if not 0. < float(distance) <= .20:
            return False
        reference = panel.get('closing_reference')
        if reference is None:
            points = np.asarray(panel['points'], dtype=float)
            if len(points) < 4 or not np.all(np.isfinite(points)):
                return False
            reference = np.median(points[:, :2], axis=0)
        reference = np.asarray(reference, dtype=float)
        base, _, yaw = get_robot_position()
        away = np.asarray(base, dtype=float)[:2]-reference
        if reference.shape != (2,) or not np.all(np.isfinite(away)) or np.linalg.norm(away) < 1e-6:
            return False
        delta = float(distance)*away/np.linalg.norm(away)
        c, s = math.cos(yaw), math.sin(yaw)
        result = navigate_relative(forward_m=float(c*delta[0]+s*delta[1]),
                                   lateral_m=float(-s*delta[0]+c*delta[1]))
        return bool(result.get('success') or result.get('movement_performed'))
    except (ValueError, RuntimeError, TypeError, KeyError) as error:
        _log(f'Wider current panel view unavailable: {error}')
        return False


def recover_occluded_swing_view(object_name, panel, reference, arm):
    """Clear open hands and reobserve a moved leaf from one wider view.

    This does not restart a swing or refit its original hinge. The caller
    keeps its original reference and bounds this view change to once.
    """
    if not all(have(name) for name in ('get_robot_position', 'navigate_relative',
            'get_env_observation', 'segment_sam3_text_prompt', 'get_object_pose')):
        return None
    try:
        for candidate_arm in (arm, 1-arm):
            if open_gripper(arm=candidate_arm) is False or not home(candidate_arm):
                return None
        if not widen_view_from_panel(panel):
            return None
        return reobserve_swing_door(object_name, reference)
    except (ValueError, RuntimeError) as error:
        _log(f'Moved-leaf view recovery unavailable: {error}')
        return None


def redock_current_opening_contact(object_name, scene, reference, arm):
    """Reposition open hands for a moved handle and reacquire its current pose."""
    if not all(have(name)for name in('get_navigation_pose','navigate_to_pose',
            'get_env_observation','segment_sam3_text_prompt','get_object_pose')):
        return None
    for selected in(arm,1-arm):
        if open_gripper(arm=selected)is False or not home(selected):return None
    if not approach_observed_door_contact(scene,front_facing=True,extra_standoff=.10):
        return None
    # Never reuse the pre-navigation camera mask or fit a new hinge.
    return reobserve_swing_door(object_name,reference)


def contact_arm_from_observed_pose(handle_position, base_position, base_yaw,
                                    default_arm=ARM_PRIMARY, deadband=.01):
    """Prefer the shoulder on the observed contact's side of the torso."""
    try:
        handle=np.asarray(handle_position,dtype=float);base=np.asarray(base_position,dtype=float)
        yaw=float(np.asarray(base_yaw).reshape(()))
        if (handle.shape!=(3,)or base.shape!=(3,)or not math.isfinite(deadband)
                or deadband<0.0 or not np.all(np.isfinite(np.r_[handle,base,yaw]))):
            return default_arm
        delta=handle[:2]-base[:2]
        lateral=-math.sin(yaw)*delta[0]+math.cos(yaw)*delta[1]
        return default_arm if abs(lateral)<=deadband else 0 if lateral>0.0 else 1
    except (ValueError,TypeError):
        return default_arm


def swing_door(object_name, degrees, arm=ARM_PRIMARY, segments=8, direction=1.0,
               observed=None, closing_view_recovery=False, opening_view_recovery=False,
               opening_contact_refinement=False, closing_contact_refinement=False,
               opening_leaf_feedback=False, opening_contact_precision=False,
               opening_front_dock=False, opening_surface_retry=False,
               opening_wrist_confirmation=False, opening_lift_recovery=False,
               opening_planned_contact_recovery=False, opening_contact_side_arm=False,
               opening_base_contact=False):
    """Keep the original strategy first, with one opted-in fresh-view retry."""
    closing_recovery = (closing_view_recovery and direction < 0
                        and object_name in ('microwave door', 'brown cabinet door'))
    opening_recovery = (opening_view_recovery and direction > 0
                        and object_name in ('microwave door', 'green cabinet door'))
    contact_options = ({'opening_contact_refinement': True} if opening_contact_refinement else {})
    if closing_contact_refinement:
        contact_options['closing_contact_refinement'] = True
    if opening_leaf_feedback:
        contact_options['opening_leaf_feedback'] = True
    if opening_contact_precision:
        contact_options['opening_contact_precision'] = True
    if opening_surface_retry:
        contact_options['opening_surface_retry'] = True
    if opening_wrist_confirmation:
        contact_options['opening_wrist_confirmation'] = True
    if opening_planned_contact_recovery:
        contact_options['opening_planned_contact_recovery'] = True
    if opening_contact_side_arm:
        contact_options['opening_contact_side_arm'] = True
    if opening_base_contact:
        contact_options['opening_base_contact'] = True
    if not (closing_recovery or opening_recovery):
        return _swing_door_once(object_name, degrees, arm=arm, segments=segments,
                                direction=direction, observed=observed, **contact_options)
    initial = observed if observed is not None else observe_door(object_name)
    if initial is None and closing_recovery and object_name == 'brown cabinet door':
        initial = observe_cabinet_closing_panel(object_name)
    if initial is None:
        _log('Door panel and handle must both be localized')
        return False
    first_motion = {} if opening_recovery else None
    first_options = {'motion_feedback': first_motion} if opening_recovery else {}
    first_options.update(contact_options)
    if _swing_door_once(object_name, degrees, arm=arm, segments=segments,
                        direction=direction, observed=initial, **first_options):
        return True
    if opening_recovery and first_motion.get('arc_attempted', False):
        # An actual pull uses the inner routine's continuity-checked hinge
        # reference. Do not start another full swing from a refitted hinge.
        return False
    if not all(have(name) for name in ('get_robot_position', 'navigate_relative',
            'get_env_observation', 'segment_sam3_text_prompt', 'get_object_pose',
            'get_navigation_pose', 'navigate_to_pose')):
        return False
    # Original failed motions can leave the camera too close to the leaf.
    # Clear both hands before changing view, then require fresh public
    # geometry and the unchanged docking planner for one different retry.
    for candidate_arm in (arm, 1-arm):
        try:
            cleared = open_gripper(arm=candidate_arm) is not False and home(candidate_arm)
        except (ValueError, RuntimeError) as error:
            _log(f'Swing recovery hand clearance unavailable: {error}')
            return False
        if not cleared:
            return False
    if not widen_view_from_panel(initial[0]):
        return False
    if opening_recovery:
        current = observe_door(object_name)
    elif object_name == 'microwave door':
        current = observe_microwave_closing_panel()
        if current is None:
            current = observe_door(object_name)
    else:
        current = observe_door(object_name)
        if current is not None:
            current = refine_visible_closing_leaf(object_name, current)
        if current is None or not closing_scene_matches_original_leaf(initial, current):
            if not face_original_closing_leaf(initial):
                return False
            current = observe_cabinet_closing_panel(object_name, previous=initial)
            if current is None:
                current = current_articulation_observation(object_name)
                if current is not None:
                    current = refine_visible_closing_leaf(object_name, current)
        if current is not None and not closing_scene_matches_original_leaf(initial, current):
            _log('Closing retry rejected a different fixture or incompatible leaf')
            return False
    if current is None:
        return False
    front_dock = bool(opening_recovery and opening_front_dock and object_name=='green cabinet door')
    dock_options=({'front_facing':True}if front_dock else{})
    if opening_base_contact and front_dock:dock_options['extra_standoff']=.10
    docked = approach_observed_door_contact(current,**dock_options)
    if not docked and front_dock:
        docked = navigate_to(object_name,surface_name=None)
    if not docked:
        return False
    if opening_recovery:
        current = current_articulation_observation(object_name, current, stationary_handle=True)
        if current is None:
            return False
        _log(f'Retry {object_name} handle acquisition from a fresh wider view and contact dock')
        if not(opening_lift_recovery and object_name=='green cabinet door'):
            return _swing_door_once(object_name, degrees, arm=arm, segments=segments,
                                    direction=direction, observed=current, **contact_options)
        second_motion={}
        if _swing_door_once(object_name,degrees,arm=arm,segments=segments,
                direction=direction,observed=current,motion_feedback=second_motion,**contact_options):
            return True
        if second_motion.get('arc_attempted',False):
            return False
        # Both original precontact passes are exhausted. Clear the arms,
        # require compatible current geometry and re-dock before allowing
        # one IK-proposed carriage adjustment. A real pull is never reset.
        for candidate_arm in (arm,1-arm):
            if open_gripper(arm=candidate_arm)is False or not home(candidate_arm):
                return False
        current=current_articulation_observation(object_name,current,stationary_handle=True)
        if current is None:
            return False
        docked=approach_observed_door_contact(current,**dock_options)
        if not docked and front_dock:
            docked=navigate_to(object_name,surface_name=None)
        if not docked:
            return False
        current=current_articulation_observation(object_name,current,stationary_handle=True)
        if current is None:
            return False
        return _swing_door_once(object_name,degrees,arm=arm,segments=segments,
            direction=direction,observed=current,opening_lift_recovery=True,**contact_options)
    _log(f'Retry {object_name} closing from a fresh wider view with a hinge-following wrist')
    return _swing_door_once(object_name, degrees, arm=arm, segments=segments,
                            direction=direction, observed=current, closing_follow_from_start=True,
                            **contact_options)


def _swing_door_once(object_name, degrees, arm=ARM_PRIMARY, segments=8, direction=1.0,
                     observed=None, closing_follow_from_start=False, motion_feedback=None,
                     opening_contact_refinement=False, closing_contact_refinement=False,
                     opening_leaf_feedback=False, opening_contact_precision=False,
                     opening_surface_retry=False, opening_wrist_confirmation=False,
                     opening_lift_recovery=False, opening_planned_contact_recovery=False,
                     opening_contact_side_arm=False, opening_base_contact=False):
    """Follow an observed hinge arc with a held wrist and small public moves.

    Both panel normal and hinge edge come from segmented public point clouds.
    Chassis translation supplies reach while the arm keeps its grasp posture;
    no live joint geometry, task predicate or simulator state is queried.
    """
    if motion_feedback is not None:
        motion_feedback['arc_attempted'] = False
    initial = observed if observed is not None else observe_door(object_name)
    if initial is None:
        _log('Door panel and handle must both be localized')
        return False
    observed = initial
    if object_name == 'microwave door':
        position, _, yaw = get_robot_position()
        delta = np.median(initial[1]['points'], axis=0)[:2]-np.asarray(position)[:2]
        lateral = float(-math.sin(yaw)*delta[0]+math.cos(yaw)*delta[1])
        # The dock faces the whole panel, so its handle can be well across
        # the torso from the task's default arm. Try the arm on that observed
        # side first; retain the other arm and all normal planner checks.
        if abs(lateral) > .05:
            arm = 0 if lateral > 0. else 1
    elif opening_contact_side_arm and direction>0 and object_name=='green cabinet door':
        position,_,yaw=get_robot_position()
        arm=contact_arm_from_observed_pose(np.median(initial[1]['points'],axis=0),
            position,yaw,default_arm=arm)
    span = np.ptp(initial[1]['points'], axis=0)
    vertical_bar = span[2] > 1.8*max(float(span[0]), float(span[1]), .008)
    # Pinch across a long vertical handle, rather than trying to span its full
    # length with a gripper whose public maximum aperture is only 88 mm.
    knob_retreats = (.008, .025) if direction > 0 else (.025, .008)
    options = ((arm, 0., .008), (1-arm, 0., .008), (arm, 0., .025)) if vertical_bar else (
        (arm, math.pi/2, knob_retreats[0]), (arm, math.pi/2, knob_retreats[1]),
        (arm, 0., .008), (1-arm, math.pi/2, .008))
    if direction > 0 and not vertical_bar:
        # Preserve every existing candidate first. An empty round-knob pinch
        # may still be short of its observed surface after the8/25mm retreats.
        # One final surface-aligned grasp adds no hidden handle-depth estimate.
        options += ((arm, math.pi/2, 0.),)
    short_bar = bool(vertical_bar and float(np.max(span)) <= .08
                     and np.linalg.norm(span[:2]) <= .08)
    if direction > 0 and short_bar:
        # A dozen depth pixels on a small knob can have an elongated span.
        # Keep every original bar attempt first; only after those fail try
        # the existing knob wrists/standoffs. Do not reclassify successful
        # short bar grasps, including partially visible true bar handles.
        options += ((arm, math.pi/2, .008), (arm, math.pi/2, .025),
                    (1-arm, math.pi/2, .008), (arm, math.pi/2, 0.))
    if (opening_surface_retry and direction > 0 and object_name=='green cabinet door'
            and float(np.max(span)) <= .08 and np.linalg.norm(span[:2]) <= .08):
        # Preserve the first pinch. An empty or lost small-knob contact can
        # try the already supported visible-surface target before spending
        # the remaining budget on farther standoffs and another arm.
        surface = (arm,math.pi/2,0.)
        options = (options[0],surface)+tuple(option for option in options[1:] if option!=surface)
    if (direction < 0 and not vertical_bar and float(np.max(span)) <= .08
            and np.linalg.norm(span[:2]) <= .08):
        # The other arm previously tried only the closer8mm knob standoff.
        # A finger can hit the fixture before that approach finishes. After
        # the original candidates, give that arm the existing25mm standoff.
        options += ((1-arm, math.pi/2, .025),)
    backed_off = False
    backoff_observed_angle = 0.
    arc_reference = None
    reacquire = False
    empty_knob_recovery_used = False
    empty_knob_scene_refreshed = False
    reacquisition_view_used = False
    moved_contact_redock_used = False
    lift_recovery_used = False
    options=list(options)
    original_contact_options=len(options)
    late_reacquisition_used=False
    for attempt, (candidate_arm, wrist_roll, retreat) in enumerate(options):
        knob_candidate = not vertical_bar or (short_bar and bool(wrist_roll))
        # Approaching a low cabinet can put its knob below the fixed head
        # camera. Before any successful contact the panel has not moved: use
        # the earlier world-frame observation rather than localizing a nearby
        # unrelated drawer handle in the cropped close-up.
        if reacquire:
            observed = reobserve_swing_door(object_name, arc_reference)
            reacquire = False
            if (observed is None and object_name == 'green cabinet door'
                    and not reacquisition_view_used):
                # The near head view can crop a partly opened low door's
                # handle. Keep the physical arc reference; one wider view
                # must still pass all normal handle-continuity checks.
                reacquisition_view_used = True
                observed = recover_occluded_swing_view(
                    object_name, initial[0], arc_reference, candidate_arm)
            if observed is None:
                _log('No current handle agrees with the previous physical swing')
                return False
            # A changed, continuity-verified leaf pose may need elbow room
            # again. Repeated observations of the same leaf angle must not
            # grant another retreat after a static pregrasp failure.
            fresh_angle = observed_swing_angle(arc_reference, observed[1])
            if (attempt>=original_contact_options
                    and arc_reference['opening_sign']*fresh_angle<=math.radians(3.)):
                # The extra final-option recovery needs observed leaf
                # movement, not just commanded wrist motion or contact.
                return False
            if (opening_base_contact and object_name=='green cabinet door'
                    and not moved_contact_redock_used
                    and arc_reference['opening_sign']*fresh_angle>math.radians(3.)):
                moved_contact_redock_used=True
                _log('Moved handle needs a fresh checked base dock before reacquisition')
                observed=redock_current_opening_contact(object_name,observed,arc_reference,candidate_arm)
                if observed is None:return False
                fresh_angle=observed_swing_angle(arc_reference,observed[1])
            if abs(fresh_angle-backoff_observed_angle) > math.radians(3.):
                backed_off = False
                backoff_observed_angle = fresh_angle
        scene = observed
        if (scene is None and direction < 0 and object_name == 'microwave door'
                and all(have(name) for name in ('get_env_observation', 'segment_sam3_text_prompt',
                    'get_object_pose', 'get_navigation_pose', 'navigate_to_pose'))):
            # A partly pushed leaf may hide its handle. Preserve the initial
            # push-only strategy on retries, using a fresh frame and the same
            # checked docking path instead of searching only for a handle.
            fresh_push = observe_microwave_closing_panel()
            if fresh_push is not None:
                if approach_observed_door_contact(fresh_push):
                    scene = observed = fresh_push
                else:
                    _log('Fresh closing-frame docking unavailable; inspect the current handle')
        if scene is None:
            scene = observe_door(object_name)
        if scene is None and direction < 0 and object_name == 'brown cabinet door':
            scene = observe_cabinet_closing_panel(object_name, previous=initial)
        if scene is None:
            _log('Door panel and handle must both be localized')
            return False
        if direction < 0 and object_name == 'brown cabinet door':
            scene = observed = prefer_brown_closing_contact(scene)
        if (direction < 0 and object_name == 'brown cabinet door' and scene is not initial
                and not closing_scene_matches_original_leaf(initial, scene)):
            _log('Closing contact rejected an observation of a different fixture')
            return False
        panel, handle = scene
        base_xy = np.asarray(get_robot_position()[0][:2], dtype=float)
        grasp = np.median(handle['points'], axis=0)
        forward, hinge = panel_frame(panel['points'], grasp, base_xy)
        observed_angle = 0.
        if direction > 0 and arc_reference is not None:
            observed_angle = observed_swing_angle(arc_reference, handle)
            cosine, sine = math.cos(observed_angle), math.sin(observed_angle)
            rotation = np.array([[cosine, -sine], [sine, cosine]])
            # The hinge stays fixed as a rigid leaf turns. Preserve the
            # original public estimate rather than fitting a new hinge from
            # a partially occluded panel on each retry.
            hinge = arc_reference['hinge']
            forward = np.r_[rotation @ arc_reference['forward'][:2], 0.]
        quaternion = horizontal_wxyz(forward)
        if wrist_roll:
            quaternion = rotate_wxyz(quaternion, forward, wrist_roll)
        # Keep the pads around the observed protrusion. The old 25mm retreat
        # produced empty/asymmetric closures in the public-API development run.
        grasp = grasp - retreat * forward
        pregrasp = grasp - (.10 if opening_base_contact else .08) * forward
        tangent = np.array([-(grasp[1]-hinge[1]), grasp[0]-hinge[0]])
        opening_sign = 1.0 if np.dot(tangent, base_xy-grasp[:2]) >= 0 else -1.0
        sign = opening_sign * float(direction)
        remaining_radians = math.radians(float(degrees))
        if direction > 0 and arc_reference is not None:
            sign = arc_reference['opening_sign']
            progress = max(0., sign*observed_angle)
            remaining_radians = max(0., remaining_radians-progress)
            _log(f'Reobserved door rotation={math.degrees(progress):.1f}deg; '
                 f'remaining command={math.degrees(remaining_radians):.1f}deg')
            if remaining_radians <= 0.:
                return True
        if direction < 0 and 'closing_reference' in panel:
            # A push-only leaf observation identifies its housing, rather
            # than assuming that any direction away from the robot closes it.
            towards_housing = np.asarray(panel['closing_reference'])-grasp[:2]
            sign = 1.0 if np.dot(tangent, towards_housing) >= 0 else -1.0
        open_gripper(arm=candidate_arm)
        fine_opening = (opening_contact_refinement and direction > 0
                        and object_name == 'green cabinet door')
        fine_closing = (closing_contact_refinement and direction < 0
                        and object_name in ('brown cabinet door', 'microwave door'))
        fine_contact = fine_opening or fine_closing
        stage_options = ({'nearer_pregrasp': grasp-.04*forward} if fine_contact else {})
        if opening_base_contact and fine_opening:
            staged,used_backoff=_stage_door_pregrasp(pregrasp,quaternion,candidate_arm,
                allow_backoff=not backed_off,**stage_options)
            if not staged and not lift_recovery_used:
                staged,lift_recovery_used=stage_door_with_public_lift(pregrasp,quaternion,
                    candidate_arm,maximum_lift=.15,**stage_options)
        elif opening_lift_recovery and fine_opening and not lift_recovery_used:
            staged,lift_recovery_used=stage_door_with_public_lift(
                pregrasp,quaternion,candidate_arm,**stage_options)
            used_backoff=False
        else:
            staged, used_backoff = _stage_door_pregrasp(
                pregrasp, quaternion, candidate_arm,
            # Both directions can dock too close for a collision-free elbow.
            # Recovery happens before contact and is bounded to one retreat.
                allow_backoff=not backed_off and not opening_lift_recovery,
                allow_heading_recovery=direction > 0 and not backed_off
                    and not opening_lift_recovery, **stage_options)
        backed_off = backed_off or used_backoff
        if not staged:
            home(candidate_arm)
            continue
        contact_reached = (move_tcp_with_checked_base(grasp,quaternion,candidate_arm,
            require_contact=False,step_m=.02,maximum_distance=.14,
            position_tolerance=.008,final_step_lead=.005)if opening_base_contact else
            try_move_to(grasp, quaternion, arm=candidate_arm, max_steps=60, include_lift=False))
        if opening_base_contact and not contact_reached:
            home(candidate_arm)
            continue
        if not contact_reached and direction > 0 and not opening_base_contact:
            contact_reached = align_open_swing_contact(grasp, quaternion, candidate_arm)
        if ((contact_reached or opening_planned_contact_recovery)
                and opening_contact_precision and direction > 0
                and object_name == 'green cabinet door' and knob_candidate):
            if opening_base_contact:
                actual,actual_q=get_current_eef_pose(arm=candidate_arm)
            elif contact_reached:
                actual, actual_q = refine_open_contact_pose(grasp,quaternion,candidate_arm)
            else:
                actual, actual_q = get_current_eef_pose(arm=candidate_arm)
            if opening_planned_contact_recovery and not opening_base_contact:
                actual,actual_q=refine_open_contact_with_planner(grasp,quaternion,candidate_arm,
                    initial_pose=(actual,actual_q),clear_blocked_jaws=True,
                    keep_open_command=True)
            contact_reached = bool(actual.shape == (3,) and np.all(np.isfinite(actual))
                and np.linalg.norm(actual-grasp) <= .015
                and (Rotation.from_quat(actual_q).inv()*Rotation.from_quat(to_xyzw(quaternion))).magnitude()
                    <= math.radians(7.))
        if not contact_reached:
            home(candidate_arm)
            continue
        closed = close_gripper(arm=candidate_arm)
        held = closed is not False and bool(check_object_in_hand(arm=candidate_arm))
        palm_push = (direction < 0 and (object_name == 'microwave door' or fine_closing)
                     and 'closing_reference' in panel)
        if palm_push:
            # The observation selected a pushing edge, not a verified handle
            # pinch. A transient bilateral contact must not turn this palm
            # motion into a requirement to keep holding the leaf.
            held = False
        if direction > 0 and knob_candidate and not empty_knob_recovery_used:
            recovered = recover_empty_knob_contact(grasp, quaternion, candidate_arm, handle['points'])
            if recovered is not None:
                empty_knob_recovery_used = True
                held = recovered
        if direction > 0 and not held:
            refresh_empty_scene = (knob_candidate and arc_reference is None
                and not empty_knob_scene_refreshed
                and all(have(name) for name in ('get_env_observation',
                    'segment_sam3_text_prompt', 'get_object_pose'))
                and empty_small_knob_contact(candidate_arm,handle['points']))
            open_gripper(arm=candidate_arm)
            at_home = home(candidate_arm)
            if refresh_empty_scene:
                empty_knob_scene_refreshed = True
                if at_home:
                    reference = {'hinge': np.asarray(hinge, dtype=float).copy(),
                                 'forward': np.asarray(forward, dtype=float).copy(),
                                 'handle': handle, 'opening_sign': sign,
                                 'requested_radians': remaining_radians}
                    current_scene = reobserve_swing_door(object_name, reference)
                    if current_scene is not None:
                        # A free-space approach can touch the leaf even before
                        # the intended pinch. Retry from current compatible
                        # geometry, preserving its original hinge and sweep.
                        observed = current_scene
                        arc_reference = reference
                        _log('Empty knob pinch: refresh the current handle before the next grasp')
            continue
        if direction > 0 and arc_reference is None:
            arc_reference = {'hinge': np.asarray(hinge, dtype=float).copy(),
                             'forward': np.asarray(forward, dtype=float).copy(),
                             'handle': handle, 'opening_sign': sign,
                             'requested_radians': remaining_radians}
        anchor_tcp, anchor_quaternion = get_current_eef_pose(arm=candidate_arm)
        anchor_radius = np.asarray(anchor_tcp, dtype=float)[:2]-hinge
        step_limit = math.radians(6.)
        radius = float(np.linalg.norm(anchor_radius))
        if fine_contact and radius > 1e-6:
            # Translate at most2cm before aligning the retained wrist again.
            # Use the measured radius and cumulative arc; shortening each
            # chord does not shorten the requested total sweep.
            step_limit = min(step_limit, 2.*math.asin(min(1., .02/(2.*radius))))
        # Avoid spurious extra segments at exact angular boundaries.
        steps = max(1, int(math.ceil(remaining_radians/step_limit-1e-12)))
        step_angle = sign * remaining_radians/steps
        completed = 0
        attempted_motion = False
        closing_follow_wrist = bool(direction < 0 and (
            closing_follow_from_start or palm_push or fine_closing))
        green_feedback = bool(opening_leaf_feedback and object_name == 'green cabinet door')
        monitor_leaf = (direction > 0 and (object_name == 'microwave door' or green_feedback)
                        and all(have(name) for name in ('get_object_pose',
                            'get_env_observation', 'segment_sam3_text_prompt')))
        feedback_interval = 6 if green_feedback else 3
        final_observed_progress = None
        for step_index in range(steps):
            if (direction > 0 or (closing_follow_wrist and held)) and not check_object_in_hand(arm=candidate_arm):
                break
            tcp, _ = get_current_eef_pose(arm=candidate_arm)
            tcp = np.asarray(tcp, dtype=float)
            # Keep one cumulative target. Re-anchoring every short chord at
            # the measured TCP discards the navigator's millimetre residual on
            # every step and can turn a nominal 70-degree arc into only 56.
            angle = step_angle*(step_index+1)
            cosine, sine = math.cos(angle), math.sin(angle)
            rotation = np.array([[cosine, -sine], [sine, cosine]])
            next_xy = hinge + rotation @ anchor_radius
            world_delta = next_xy-tcp[:2]
            _, _, yaw = get_robot_position()
            c, ss = math.cos(yaw), math.sin(yaw)
            forward_m = c*world_delta[0] + ss*world_delta[1]
            lateral_m = -ss*world_delta[0] + c*world_delta[1]
            attempted_motion = True
            if motion_feedback is not None:
                motion_feedback['arc_attempted'] = True
            result = navigate_relative(forward_m=float(forward_m), lateral_m=float(lateral_m))
            target_quaternion = (rotate_wxyz(to_wxyz(anchor_quaternion), [0.,0.,1.], angle)
                                 if direction > 0 or closing_follow_wrist else quaternion)
            if not result.get('success'):
                waypoint = np.array([next_xy[0], next_xy[1], tcp[2]])
                if not try_move_to(waypoint, target_quaternion, arm=candidate_arm,
                                   max_steps=40, include_lift=False):
                    # A closed pinch can bind while the leaf rotates under a
                    # fixed wrist. Preserve the original closing path first;
                    # only a failed move with current held-contact feedback
                    # can switch to the same hinge-following wrist as opening.
                    # Palm pushes need no held contact and keep their path.
                    if (direction >= 0 or closing_follow_wrist or not held
                            or not check_object_in_hand(arm=candidate_arm)):
                        break
                    target_quaternion = rotate_wxyz(to_wxyz(anchor_quaternion), [0.,0.,1.], angle)
                    if not try_move_to(waypoint, target_quaternion, arm=candidate_arm,
                                       max_steps=40, include_lift=False):
                        break
                    closing_follow_wrist = True
            elif direction > 0 or closing_follow_wrist:
                # The base follower translates then rotates, so a combined
                # base goal would not maintain the held wrist's hinge path.
                # Keep its small translation and rotate the grasp at the
                # measured TCP using the existing contact-motion tools.
                current_tcp, _ = get_current_eef_pose(arm=candidate_arm)
                if direction > 0 and object_name in (
                        'brown cabinet door', 'green cabinet door', 'microwave door'):
                    wrist_reached = move_held_wrist_with_feedback(
                        current_tcp, target_quaternion, candidate_arm,
                        **({'early_angle_degrees':7.,'allow_base_completion':True} if opening_wrist_confirmation
                            and object_name=='green cabinet door' else {}))
                elif (direction < 0 and object_name in ('microwave door', 'brown cabinet door')
                      and (closing_follow_from_start or palm_push or fine_closing)):
                    # A closing palm need not report a held object. Keep
                    # the same tight pose confirmation, requiring retained
                    # contact only when this attempt actually pinched one.
                    wrist_reached = move_held_wrist_with_feedback(
                        current_tcp, target_quaternion, candidate_arm, require_contact=held)
                else:
                    wrist_reached = try_move_to(current_tcp, target_quaternion, arm=candidate_arm,
                                               max_steps=40, settle_steps=3, include_lift=False)
                if not wrist_reached:
                    break
            completed += 1
            if monitor_leaf and (completed % feedback_interval == 0 or completed == steps):
                current_scene = reobserve_swing_door(object_name, arc_reference,
                    **({'verify_point':True} if green_feedback else {}))
                if current_scene is not None:
                    actual_progress = max(0., sign*observed_swing_angle(arc_reference, current_scene[1]))
                    prior_progress = max(0., sign*observed_angle)
                    commanded_progress = prior_progress + remaining_radians*completed/steps
                    if completed == steps:
                        final_observed_progress = actual_progress
                    if (commanded_progress-actual_progress > math.radians(12.)
                            and actual_progress < .5*commanded_progress):
                        _log(f'Observed leaf lags the wrist: commanded={math.degrees(commanded_progress):.1f}deg, '
                             f'observed={math.degrees(actual_progress):.1f}deg; regrasp')
                        break
        open_gripper(arm=candidate_arm)
        if completed == steps and not (final_observed_progress is not None
                and final_observed_progress < arc_reference['requested_radians']-math.radians(6.)):
            return True
        home(candidate_arm)
        if completed or (attempted_motion and (direction > 0 or object_name == 'microwave door')):
            # A partial physical pull moved the door. The original handle and
            # panel observation cannot be reused for another grasp attempt.
            observed = None
            reacquire = direction > 0
            if (opening_base_contact and direction>0 and object_name=='green cabinet door'
                    and attempted_motion and not late_reacquisition_used
                    and attempt==len(options)-1):
                # A viable grasp found on the final candidate must still
                # have one chance to reacquire a physically moved leaf.
                # The next fresh continuity-qualified observation must show
                # >3deg progress; keep the original hinge and remaining arc.
                late_reacquisition_used=True
                options.append((candidate_arm,wrist_roll,retreat))
    return False


def approach_visible_support(surface):
    """Approach a visible support without treating its centre as the target.

    A large table's centre can be beyond every permitted radial docking pose.
    Its near visible edge is sufficient when seeking a small object on top.
    Failed candidate selection is recoverable by changing the camera view.
    """
    points = surface['points']
    base = np.asarray(get_robot_position()[0][:2], dtype=float)
    distance = np.linalg.norm(points[:, :2]-base, axis=1)
    front = points[distance <= np.percentile(distance, 20)]
    targets = (front, points) if len(front) >= 4 else (points,)
    for target_points in targets:
        try:
            goal = get_navigation_pose(points, target_points)
            result = navigate_to_pose(goal)
        except (ValueError, RuntimeError) as error:
            _log(f'visible support docking unavailable: {error}')
            continue
        if result.get('requested_goal_reached'):
            return True
    return False


def navigation_support_points(target, surface):
    """Keep observed support near the target height, excluding floor masks."""
    if surface is None:
        return target['points']
    points = np.asarray(surface['points'], dtype=float)
    # A semantic pointer can identify floor pixels as a table. Compare the
    # measured cloud to its supposed supported object before using it as a
    # docking surface. This is relative public geometry, with no world-height
    # constants or hidden furniture bounds.
    minimum_z = float(np.percentile(target['points'][:, 2], 25))-.12
    compatible = points[points[:, 2] >= minimum_z]
    return compatible if len(compatible) >= 4 else target['points']


def visible_navigation_target(target_name, surface_name=None):
    """Localize a relational target without substituting its entire support."""
    target = geometry_of(target_name)
    if target_name != 'open drawer with the apple':
        return target
    apple = geometry_of('apple')
    if apple is not None and not apple.get('approximate', False):
        return apple
    if target is None:
        return None
    support = geometry_of(surface_name) if surface_name else None
    if support is not None:
        points, table = np.asarray(target['points']), np.asarray(support['points'])
        if len(points) >= 4 and len(table) >= 4:
            target_span, support_span = np.ptp(points[:, :2], axis=0), np.ptp(table[:, :2], axis=0)
            covers_support = np.all(target_span >= .8*np.maximum(support_span, .01))
            on_tabletop = float(np.mean(np.abs(points[:, 2]-np.median(table[:, 2])) <= .015))
            if covers_support and on_tabletop >= .5:
                _log('Drawer mask covers the tabletop; obtain a distinct drawer or confirmed apple view')
                return None
    return target


def navigate_to(target_name, surface_name=None, max_rounds=3, arm=ARM_PRIMARY,
                geometry_query=None):
    """Drive the base toward ``target_name`` using segmented geometry."""

    query_target = geometry_query or (lambda name: visible_navigation_target(name, surface_name))
    for round_index in range(max_rounds):
        fully_searched_current_view = False
        target = query_target(target_name)
        surface = geometry_of(surface_name) if surface_name else None
        # Small objects can occupy only a few pixels across the room. First
        # approach their visible support, then localize the object in the
        # closer view instead of paying for repeated full-circle searches.
        if target is None and surface is not None:
            if approach_visible_support(surface):
                target = query_target(target_name)
                surface = geometry_of(surface_name)
        # Use the public room's observation route before paying for a full
        # turn search at an uninformative pose. The old order could consume
        # nearly the entire300s budget before asking for this same route.
        # A visible target or a successful support approach still goes direct.
        if target is None and round_index == 0 and have('get_room_context'):
            context = get_room_context()
            room = context.get('current_room')
            points = context.get('destinations_world_xyyaw', {}).get(room, {})
            viewpoints = sorted(point for point in points if point.startswith('observation'))
            for view_index, point in enumerate(viewpoints):
                route = get_room_navigation_route(f'{room}.{point}')
                if not route.get('success'):
                    continue
                fully_searched_current_view = False
                nav = follow_room_route(route)
                if nav.get('requested_goal_reached'):
                    target = query_target(target_name)
                    if target is None and surface_name:
                        support = geometry_of(surface_name)
                        if support is not None:
                            if approach_visible_support(support):
                                target = query_target(target_name)
                    if target is None:
                        # Search nearby headings first when another public
                        # observation destination is available. A full circle
                        # at every uninformative stop can spend the deadline
                        # before reaching the next view. Keep the original
                        # full search at the last observation destination.
                        search_turns = 2 if view_index+1 < len(viewpoints) else 8
                        if geometry_query is not None or target_name == 'open drawer with the apple':
                            target = ensure_visible(target_name, support_name=surface_name,
                                                    geometry_query=query_target,
                                                    max_turns=search_turns)
                        else:
                            target = ensure_visible(target_name, support_name=surface_name,
                                                    max_turns=search_turns)
                        fully_searched_current_view = search_turns == 8
                    if target is not None:
                        break
        if target is None and not fully_searched_current_view:
            # Inspect target and support in each view. Two separate full
            # circles can miss a table in the target-only pass even when it
            # would provide a useful closer view of the tiny object.
            if geometry_query is not None or target_name == 'open drawer with the apple':
                target = ensure_visible(target_name, support_name=surface_name,
                                        geometry_query=query_target)
            else:
                target = ensure_visible(target_name, support_name=surface_name)
        if target is None:
            _log(f"could not see navigation target {target_name!r}")
            return False
        navigation_target = target
        docking_surface = target if navigation_target is not target else None
        if surface_name:
            # Searching can rotate to another side of an L-shaped counter.
            # Its earlier partial point cloud is no longer the visible support
            # under the target, even though the furniture itself did not move.
            surface = geometry_of(surface_name)
            if surface is not None:
                docking_surface = surface
        if surface_name == 'coffee table' or target_name == 'open drawer with the apple':
            surface_points = navigation_support_points(navigation_target, docking_surface)
        else:
            surface_points = (target['points'] if docking_surface is None
                              else docking_surface['points'])
        try:
            goal = get_navigation_pose(surface_points, navigation_target["points"])
            result = navigate_to_pose(goal)
        except (ValueError, RuntimeError) as error:
            _log(f'visible target docking unavailable: {error}; seek another view')
            if round_index + 1 < max_rounds and have('find_object_base_rotate'):
                find_object_base_rotate(_PERCEPTION_LABELS.get(target_name, target_name))
            continue
        reached = bool(result.get("requested_goal_reached")) if isinstance(result, dict) else bool(result)
        _log(f"navigate round {round_index}: goal={np.round(goal, 3).tolist()} reached={reached}")
        if reached:
            if target.get('approximate'):
                refined = query_target(target_name)
                if refined is None or refined.get('approximate'):
                    _log('Approximate target approached; obtain a confirmed closer view')
                    continue
                # The first goal was derived from an uncertain depth patch.
                # Seeing the actual object now does not establish arrival at
                # its newly confirmed goal. Replan with that current cloud;
                # an already-reached result remains a normal navigator no-op.
                if surface_name == 'coffee table' or target_name == 'open drawer with the apple':
                    refined_surface = navigation_support_points(refined, docking_surface)
                else:
                    refined_surface = (refined['points'] if docking_surface is None
                                       else docking_surface['points'])
                try:
                    refined_goal = get_navigation_pose(refined_surface, refined['points'])
                    refined_result = navigate_to_pose(refined_goal)
                except (ValueError, RuntimeError) as error:
                    _log(f'Confirmed target docking unavailable: {error}')
                    continue
                refined_reached = (bool(refined_result.get('requested_goal_reached'))
                                   if isinstance(refined_result, dict) else bool(refined_result))
                _log(f'Confirmed target docking reached={refined_reached}')
                if not refined_reached:
                    continue
            save_current_observation("after_navigation")
            return True
        if round_index + 1 < max_rounds and have("find_object_base_rotate"):
            find_object_base_rotate(target_name)
    save_current_observation("after_navigation")
    return False

TASKS = {'task_01_banana_plate': ('place_into', 'banana', 'plate', 0, True), 'task_02_apple_plate': ('place_into', 'apple', 'plate', 0, True), 'task_03_bowlA_shelf': ('place_into', 'wooden bowl', 'shelf', 0, True), 'task_04_milk_shelf': ('place_into', 'milk carton', 'shelf', 0, True), 'task_05_coke_opened_basket': ('place_into', 'coke can', 'pink storage box', 0, True), 'task_06_biscuit_opeded_basket': ('place_into', 'snack box', 'storage box', 0, True), 'task_07_cup_opened_cabinet': ('place_into', 'orange cup', 'open cabinet', 0, False), 'task_08_fender_opened_cabinet': ('place_into', 'can', 'cabinet', 0, False), 'task_09_redbull_opened_drawer': ('place_into', 'energy drink can', 'drawer', 0, True), 'task_10_bowl_B_opened_drawer': ('place_into', 'pink bowl', 'drawer', 0, True), 'task_11_apple_plate': ('take_out', 'apple', 'plate', 0, True), 'task_12_banana_plate': ('take_out', 'banana', 'plate', 0, True), 'task_13_coke_shelf': ('take_out', 'soda can', 'shelf', 0, True), 'task_14_biscuit_shelf': ('take_out', 'snack box', 'shelf', 0, True), 'task_15_fender_opened_basket': ('take_out', 'drink can', 'pink storage box', 0, True), 'task_16_bowl_basket': ('take_out', 'bowl', 'pink storage box', 0, True), 'task_17_milk_opened_cabinet': ('take_out', 'milk carton', 'cabinet', 0, False), 'task_18_redbull_opened_cabinet': ('take_out', 'energy drink can', 'cabinet', 0, False), 'task_19_cup_opened_drawer': ('take_out', 'cup', 'drawer', 0, True), 'task_20_bowl_opened_drawer': ('take_out', 'pink bowl', 'drawer', 0, True), 'task_21_open_drawerA1': ('pull', 'top drawer of the chest of drawers', None, 0, None), 'task_22_open_drawerA2': ('pull', 'drawer', None, 0, None), 'task_23_open_drawerB1': ('pull', 'white bedside table drawer', None, 0, None), 'task_24_open_drawerB2': ('pull', 'drawer', None, 0, None), 'task_25_open_airfryerA': ('pull', 'air fryer', None, 0, None), 'task_26_close_drawerA1': ('push', 'drawer of the chest of drawers', None, 0, None), 'task_27_close_drawerA2': ('push', 'drawer', None, 0, None), 'task_28_close_drawerB1': ('push', 'white bedside table drawer', None, 0, None), 'task_29_close_drawerB2': ('push', 'drawer', None, 0, None), 'task_30_close_airfryerA': ('push', 'air fryer', None, 0, None), 'task_31_open_doorA1': ('swing_open', 'green cabinet door', None, 0, None), 'task_32_open_doorA2': ('swing_open', 'door handle', None, 0, None), 'task_33_open_doorB1': ('swing_open', 'brown cabinet door', None, 0, None), 'task_34_open_doorB2': ('swing_open', 'door handle', None, 0, None), 'task_35_open_microwaveA': ('swing_open', 'microwave door', None, 0, None), 'task_36_close_doorA1': ('swing_close', 'green cabinet door', None, 0, None), 'task_37_close_doorA2': ('swing_close', 'door handle', None, 0, None), 'task_38_close_doorB1': ('swing_close', 'brown cabinet door', None, 1, None), 'task_39_close_doorB2': ('swing_close', 'door handle', None, 0, None), 'task_40_close_microwaveA': ('swing_close', 'microwave door', None, 0, None), 'task_41_nav2_microwave': ('navigate', 'microwave', 'kitchen counter', 0, None), 'task_42_nav2_apple': ('navigate', 'apple', 'coffee table', 0, None), 'task_43_nav2_dining_table_with_drawer': ('navigate', 'drawer on the dining table', 'dining table', 0, None), 'task_44_nav2_apple_in_drawer': ('navigate', 'open drawer with the apple', 'coffee table', 0, None), 'task_45_nav2_opened_drawer': ('navigate', 'bedside table', None, 0, None), 'task_46_nav2_opened_door': ('navigate', 'bedside table', None, 0, None), 'task_47_nav2_apple_dining_table': ('navigate', 'apple', 'dining table', 0, None), 'task_48_nav2_pink_bowl_livingroom': ('navigate', 'pink bowl', 'coffee table', 0, None), 'task_49_nav2_task_bedroom_': ('navigate', 'table', None, 0, None), 'task_50_nav2_bed_bedroom': ('navigate', 'bed', None, 0, None)}
TAKE_OUT_SURFACE = {'plate': 'table', 'box': 'dining table', 'pink storage box': 'dining table', 'storage box': 'dining table', 'shelf': 'kitchen counter', 'cabinet': 'kitchen counter', 'drawer': 'dining table'}
NAVIGATION_ROOMS = {41: 'kitchen', 42: 'living_room', 43: 'dining_room', 44: 'living_room', 47: 'dining_room', 48: 'living_room'}

def _distance(spec, stem):
    """Command a drawer stroke, without querying its internal joint state."""
    task_id = int(stem.split('_')[1])
    return {21: 0.16, 22: 0.16, 23: 0.23, 24: 0.23, 25: 0.16, 26: 0.3, 27: 0.3, 28: 0.3, 29: 0.3, 30: 0.25}[task_id]

def _degrees(spec, stem):
    """Command an ample swing; the formal evaluator alone checks success."""
    return 90.0 if spec[0] == 'swing_open' else 100.0

def run(stem, namespace):
    """Entry point used by every ``task_XX_*.py`` file."""
    if stem not in TASKS:
        raise KeyError(f'{stem!r} is not in the runner task table')
    spec = TASKS[stem]
    family, object_name, second, arm, top_down = spec
    bind(namespace)
    print(f'[manual] {stem}: family={family} object={object_name!r} second={second!r} arm={arm}', flush=True)
    home(arm)
    task_id = int(stem.split('_')[1])
    if task_id in (1, 5, 15, 16, 19) and have('move_lift'):
        move_lift(0.34)
    if task_id == 7 and have('move_lift'):
        if move_lift(0.3) is False:
            return False
    if task_id == 31 and have('move_lift'):
        if move_lift(0.05) is False:
            return False
        if have('get_current_joint_positions'):
            joints = np.asarray(get_current_joint_positions(), dtype=float)
            if joints.shape != (20,) or not np.isfinite(joints[3]) or abs(float(joints[3]) - 0.05) > 0.015:
                return False
    elif task_id in (33, 38) and have('move_lift'):
        move_lift(0.34)
    elif 'bedside' in object_name or 'cabinet door' in object_name:
        if have('move_lift'):
            move_lift(0.05)
    observe(f'{stem}_start')
    ok = False
    if family == 'place_into':
        destination = geometry_of(second)
        support = {1: 'dining table', 5: 'dining table', 7: 'kitchen counter'}.get(task_id)
        if navigate_to(object_name, surface_name=support):
            if task_id == 7:
                if not have('navigate_relative'):
                    return False
                retreat = navigate_relative(forward_m=-0.2)
                if not isinstance(retreat, dict) or not retreat.get('success'):
                    return False
            ok = grasp_and_place_into(object_name, second, arm=arm, top_down=bool(top_down), destination=destination, **{'refine_contact': True, 'semantic_floor': True, 'base_staged_entry': True} if task_id == 7 else {})
    elif family == 'take_out':
        surface = TAKE_OUT_SURFACE.get(str(second), 'table')
        destination = geometry_of(surface)
        cup_options = {'geometry_query': make_supported_cup_query(surface)} if task_id == 19 else {}
        if navigate_to(object_name, surface_name=surface, **cup_options):
            recovery_options = {'recover_bowl_transport': True} if 'bowl' in object_name else {}
            if task_id == 19:
                recovery_options['refine_contact'] = True
                recovery_options['recover_cup_transport'] = True
                recovery_options['planned_contact'] = True
            ok = grasp_out_and_place_on(object_name, second, surface, arm=arm, top_down=bool(top_down), destination=destination, **recovery_options, **cup_options)
    elif family == 'pull':
        observed = (geometry_of(object_name), geometry_of(object_name + ' handle'))
        if navigate_to(object_name, surface_name=None):
            ok = pull_open(object_name, _distance(spec, stem), arm=arm, observed=observed)
    elif family == 'push':
        observed = geometry_of(object_name)
        if navigate_to(object_name, surface_name=None):
            ok = push_closed(object_name, _distance(spec, stem), arm=arm, observed=observed, fixed_height_recovery=object_name == 'air fryer', **{'fixed_push_after_contact': True, 'base_first_push': True} if object_name == 'air fryer' else {})
    elif family in ('swing_open', 'swing_close'):
        observed = initial_microwave_closing_scene() if family == 'swing_close' and object_name == 'microwave door' else observe_door(object_name, closer=True)
        if observed is None and family == 'swing_close' and (object_name == 'brown cabinet door'):
            observed = observe_cabinet_closing_panel(object_name)
        if observed is not None and family == 'swing_close' and (object_name == 'brown cabinet door'):
            observed = refine_visible_closing_leaf(object_name, observed)
            observed = prefer_brown_closing_contact(observed)
        push_scene = observed is not None and 'closing_reference' in observed[0]
        knob_dock = family == 'swing_open' and object_name == 'green cabinet door' and (observed is not None)
        approached = approach_observed_door_contact(observed, **{'front_facing': True, 'extra_standoff': 0.1} if knob_dock else {}) if push_scene or knob_dock else navigate_to(object_name, surface_name=None)
        if knob_dock and (not approached):
            approached = navigate_to(object_name, surface_name=None)
        if not approached and (not push_scene) and (family == 'swing_close') and (observed is not None):
            _log('Whole-door dock unavailable; try the observed closing contact')
            approached = approach_observed_door_contact(observed)
        if approached:
            if family == 'swing_open' and object_name == 'green cabinet door':
                observed = current_articulation_observation(object_name, observed, stationary_handle=True)
            if 'microwave' in object_name and (not push_scene):
                if family == 'swing_open':
                    observed = current_articulation_observation(object_name, observed, stationary_handle=True)
                else:
                    observed = current_articulation_observation(object_name, observed)
                if observed is None and family == 'swing_close':
                    fresh_push = observe_microwave_closing_panel()
                    if fresh_push is not None:
                        observed = fresh_push
                        approached = approach_observed_door_contact(fresh_push)
            if approached:
                direction = 1.0 if family == 'swing_open' else -1.0
                swing_options = {'closing_view_recovery': True} if family == 'swing_close' and object_name in ('microwave door', 'brown cabinet door') else {}
                if family == 'swing_close' and object_name == 'microwave door':
                    swing_options['closing_contact_refinement'] = True
                if family == 'swing_open' and object_name in ('microwave door', 'green cabinet door'):
                    swing_options['opening_view_recovery'] = True
                if family == 'swing_open' and object_name == 'green cabinet door':
                    swing_options['opening_contact_refinement'] = True
                    swing_options['opening_contact_precision'] = True
                    swing_options['opening_front_dock'] = True
                    swing_options['opening_surface_retry'] = True
                    swing_options['opening_wrist_confirmation'] = True
                    swing_options['opening_lift_recovery'] = True
                    swing_options['opening_planned_contact_recovery'] = True
                    swing_options['opening_leaf_feedback'] = True
                    swing_options['opening_base_contact'] = True
                ok = swing_door(object_name, _degrees(spec, stem), arm=arm, direction=direction, observed=observed, **swing_options)
    elif family == 'navigate':
        room = NAVIGATION_ROOMS.get(int(stem.split('_')[1]))
        if room is None or enter_room(room, observe=object_name in ('pink bowl', 'open drawer with the apple')):
            ok = navigate_to(object_name, surface_name=second)
    else:
        raise ValueError(f'unknown family {family!r}')
    observe(f'{stem}_done')
    print(f"MANUAL_TASK_RESULT={{'task': '{stem}', 'family': '{family}', 'ok': {ok}}}", flush=True)
    return ok
RESULT = run('task_07_cup_opened_cabinet', globals())
