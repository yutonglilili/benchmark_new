"""Batched benchmark predicates in per-environment coordinates (metres, wxyz)."""

import math

import torch

from robolab.tasks.single_skill_tasks.joint_opening import rotate

RULESET = "stable-state-2026-12-23"
NAVIGATION_MAX_DISTANCE = 0.75
MIN_COVERAGE = 0.5
SURFACE_ABOVE = 0.005
SURFACE_BELOW = 0.005
TRAY_BELOW = 0.003
EPS = 1e-6
# ARX-lift2/urdf/lift2.urdf fixed pad frames on the two sliding links.
FINGERS = (("left_link17", "left_link18"), ("right_link27", "right_link28"))
PAD_OFFSETS = ((0.05843, -0.0249, 0.), (0.05843, 0.0249, 0.))
PAD_HALF_SIZE = (0.02, 0.005, 0.015)


STABLE_SECONDS = 0.5
MAX_LINEAR_SPEED = 0.01  # m/s
MAX_ANGULAR_SPEED = 0.1  # rad/s


def settled(world, key, condition, *bodies):
    """Require a continuous interval of quiet, valid state per environment."""
    env = world.env
    tick = env.episode_length_buf
    quiet = condition.clone()
    def factory():
        start = torch.full_like(tick, -1)
        last = torch.full_like(tick, -1)

        def reset(ids):
            start[ids] = last[ids] = -1

        return dict(start=start, last=last, poses={}, __reset__=reset)

    state = world.get_or_init_predicate_state("settled::" + key, factory)
    start, last = state["start"], state["last"]
    restart = (start < 0) | (tick < last) | (tick > last + 1)
    # Compare consecutive observed poses. Solver velocities can remain nonzero
    # on resting contacts. The quaternion chord handles q and -q identically.
    dt = env.step_dt
    for name in dict.fromkeys(bodies):
        if name == "robot":
            velocity = world.get_velocity(name)
            quiet &= velocity[:, :2].norm(dim=-1) <= MAX_LINEAR_SPEED
            quiet &= velocity[:, 5].abs() <= MAX_ANGULAR_SPEED
            continue
        pos, quat = world.get_pose(name)
        norm = quat.norm(dim=-1, keepdim=True)
        quat = quat / norm.clamp_min(EPS)
        quiet &= torch.isfinite(pos).all(-1) & torch.isfinite(norm[:, 0]) & (norm[:, 0] > EPS)
        previous = state["poses"].get(name)
        if previous is not None:
            old_pos, old_quat = previous
            displacement = (pos - old_pos).norm(dim=-1)
            chord = torch.minimum((quat - old_quat).norm(dim=-1), (quat + old_quat).norm(dim=-1))
            quiet &= restart | ((displacement <= MAX_LINEAR_SPEED * dt + EPS)
                                & (chord <= 2 * math.sin(MAX_ANGULAR_SPEED * dt / 4) + EPS))
        state["poses"][name] = (pos.clone(), quat)
    start.copy_(torch.where(quiet, torch.where(restart, tick, start), -1))
    last.copy_(tick)
    return quiet & (tick - start >= math.ceil(STABLE_SECONDS / env.step_dt))


def _horizontal_axes(q):
    """Horizontal target frame. Fall back to local Y for vertical local X."""
    w, x, y, z = q.unbind(-1)
    a = torch.stack((1 - 2*(y*y + z*z), 2*(w*z + x*y)), -1)
    b = torch.stack((2*(x*y - w*z), 1 - 2*(x*x + z*z)), -1)
    axis = torch.where(a.square().sum(-1, keepdim=True) > 1e-8, a, b)
    u, v = torch.nn.functional.normalize(axis, dim=-1).unbind(-1)
    return torch.stack((u, -v, v, u), -1).reshape(-1, 2, 2)


def navigation_near(world, target, anchor=None, *, origin="robot"):
    position, _ = world.get_pose(origin)
    if anchor is None:
        corners, _ = world.get_bbox(target)
        _, q = world.get_pose(target)
    else:
        corners = position.new_tensor(anchor["corners"]).expand(position.shape[0], -1, -1)
        q = position.new_tensor(anchor["quaternion"]).expand(position.shape[0], -1)
    bounds = (corners.to(position)[..., :2] - position[:, None, :2]) @ _horizontal_axes(q.to(position))
    gap = torch.maximum(bounds.amin(1), -bounds.amax(1)).clamp_min(0)
    return torch.linalg.vector_norm(gap, dim=-1) <= NAVIGATION_MAX_DISTANCE + EPS


def placement(world, object, target, mode, held=None, *, points=None):
    """Only geometry counts. Legacy manual policies can still pass held."""
    obj = world.get_support_points(object) if points is None else points
    dst, center = world.get_bbox(target)
    _, q = world.get_pose(target)
    axes = _horizontal_axes(q.to(obj))
    local = (obj - center[:, None])[..., :2] @ axes
    bounds = (dst - center[:, None])[..., :2] @ axes
    lo, hi = local.amin(1), local.amax(1)
    overlap = (torch.minimum(hi, bounds.amax(1)) - torch.maximum(lo, bounds.amin(1))).clamp_min(0)
    if mode == "outside":
        # Disjoint footprints, including a shared edge. Merely failing "in"
        # (e.g. sitting on the lip or protruding by 51%) is insufficient.
        return (overlap <= EPS).any(-1)
    size = hi - lo
    covered = (size > EPS).all(-1) & ((overlap / size.clamp_min(EPS)).prod(-1) >= MIN_COVERAGE - EPS)
    bottom, top = obj[..., 2].amin(1), obj[..., 2].amax(1)
    floor, rim = dst[..., 2].amin(1), dst[..., 2].amax(1)
    if mode == "surface":
        vertical = (bottom >= rim - SURFACE_BELOW - EPS) & (bottom <= rim + SURFACE_ABOVE + EPS)
    elif mode in ("tray", "plate", "bin"):
        vertical = (bottom >= floor - TRAY_BELOW - EPS) & (bottom <= rim + SURFACE_ABOVE + EPS)
        if mode == "plate":
            # Reject the four empty corners of the circular plate's box.
            radius = (bounds.amax(1) - bounds.amin(1)).amin(-1) / 2
            covered &= ((lo + hi) / 2).norm(dim=-1) <= radius + EPS
        if mode == "bin":
            # A tall can may protrude, but cannot balance on the rim.
            vertical &= rim - bottom >= MIN_COVERAGE * torch.minimum(top - bottom, rim - floor) - EPS
    elif mode == "inside":
        height = top - bottom
        vertical = (height > EPS) & (torch.minimum(top, rim) - torch.maximum(bottom, floor)
                                       >= MIN_COVERAGE * height - EPS)
    else:
        raise ValueError(f"Unknown placement mode: {mode}")
    return covered & vertical


def _axes(q):
    basis = torch.eye(3, dtype=q.dtype, device=q.device)
    return rotate(q.unsqueeze(-2), basis)


def pickup(world, object):
    """Intersect the object OBB with either live finger gap using 15 separating axes."""
    robot = world.get_body("robot")
    names = robot.body_names
    indices = [names.index(name) for pair in FINGERS for name in pair]
    pos = robot.data.body_pos_w[:, indices].reshape(-1, 2, 2, 3)
    quat = robot.data.body_quat_w[:, indices].reshape(-1, 2, 2, 4)
    pads = pos + rotate(quat, pos.new_tensor(PAD_OFFSETS))
    center = pads.mean(2) - world.env.scene.env_origins[:, None]
    hand_axes = _axes(quat[:, :, 0])
    spans = ((pads[:, :, 0] - pads[:, :, 1]).unsqueeze(-2) * hand_axes).sum(-1).abs()
    radius = spans * .5 + pos.new_tensor(PAD_HALF_SIZE)

    return _intersects(world, object, center, hand_axes, radius)


def clear_of_grippers(world, object):
    """Only current geometry matters. Open fingers clear of the item are OK."""
    robot = world.get_body("robot")
    indices = [robot.body_names.index(name) for pair in FINGERS for name in pair]
    pos = robot.data.body_pos_w[:, indices]
    quat = robot.data.body_quat_w[:, indices]
    offsets = pos.new_tensor(PAD_OFFSETS * 2)
    centers = pos + rotate(quat, offsets) - world.env.scene.env_origins[:, None]
    radius = pos.new_tensor(PAD_HALF_SIZE).expand_as(centers)
    return ~_intersects(world, object, centers, _axes(quat), radius)


def _intersects(world, object, center, hand_axes, radius):
    """Batched OBB intersection with each candidate hand or individual pad."""
    corners, _ = world.get_bbox(object)
    _, q = world.get_pose(object)
    obj_axes = _axes(q.to(center))[:, None].expand_as(hand_axes)
    cross = torch.linalg.cross(hand_axes.unsqueeze(-2), obj_axes.unsqueeze(-3)).flatten(2, 3)
    axes = torch.cat((hand_axes, obj_axes, cross), 2)
    axes = torch.nn.functional.normalize(axes, dim=-1, eps=EPS)
    projection = (corners.to(center)[:, None] - center.unsqueeze(2)) @ axes.transpose(-1, -2)
    limit = ((axes @ hand_axes.transpose(-1, -2)).abs() * radius.unsqueeze(2)).sum(-1)
    gap = torch.maximum(projection.amin(2), -projection.amax(2)) - limit
    return (gap <= EPS).all(-1).any(-1)
