"""Batched benchmark predicates in per-environment coordinates (metres, wxyz)."""

import math

import torch

from robolab.tasks.single_skill_tasks.joint_opening import rotate

RULESET = "stable-state-2026-12-18"
NAVIGATION_MAX_DISTANCE = 1.0
MIN_COVERAGE = 0.5
SURFACE_ABOVE = 0.02
SURFACE_BELOW = 0.06
TRAY_BELOW = 0.01
EPS = 1e-6
# ARX-lift2/urdf/lift2.urdf fixed pad frames on the two sliding links.
FINGERS = (("left_link17", "left_link18"), ("right_link27", "right_link28"))
PAD_OFFSETS = ((0.05843, -0.0249, 0.), (0.05843, 0.0249, 0.))
PAD_HALF_SIZE = (0.02, 0.005, 0.015)


STABLE_SECONDS = 0.5
MAX_LINEAR_SPEED = 0.02  # m/s
MAX_ANGULAR_SPEED = 0.2  # rad/s


def settled(world, key, condition, *bodies):
    """Require a continuous interval of quiet, valid state per environment."""
    env = world.env
    tick = env.episode_length_buf
    quiet = condition.clone()
    for name in bodies:
        velocity = world.get_velocity(name)
        quiet &= velocity[:, :3].norm(dim=-1) <= MAX_LINEAR_SPEED
        quiet &= velocity[:, 3:].norm(dim=-1) <= MAX_ANGULAR_SPEED

    def factory():
        start = torch.full_like(tick, -1)
        last = torch.full_like(tick, -1)

        def reset(ids):
            start[ids] = last[ids] = -1

        return dict(start=start, last=last, __reset__=reset)

    state = world.get_or_init_predicate_state("settled::" + key, factory)
    start, last = state["start"], state["last"]
    restart = (start < 0) | (tick < last) | (tick > last + 1)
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


def placement(world, object, target, mode, held=None):
    """Only geometry counts. Legacy manual policies can still pass held."""
    obj, _ = world.get_bbox(object)
    dst, center = world.get_bbox(target)
    _, q = world.get_pose(target)
    axes = _horizontal_axes(q.to(obj))
    local = (obj - center[:, None])[..., :2] @ axes
    bounds = (dst - center[:, None])[..., :2] @ axes
    lo, hi = local.amin(1), local.amax(1)
    overlap = (torch.minimum(hi, bounds.amax(1)) - torch.maximum(lo, bounds.amin(1))).clamp_min(0)
    size = hi - lo
    covered = (size > EPS).all(-1) & ((overlap / size.clamp_min(EPS)).prod(-1) >= MIN_COVERAGE - EPS)
    bottom, top = obj[..., 2].amin(1), obj[..., 2].amax(1)
    floor, rim = dst[..., 2].amin(1), dst[..., 2].amax(1)
    if mode == "surface":
        vertical = (bottom >= rim - SURFACE_BELOW - EPS) & (bottom <= rim + SURFACE_ABOVE + EPS)
    elif mode == "tray":
        vertical = (bottom >= floor - TRAY_BELOW - EPS) & (bottom <= rim + SURFACE_ABOVE + EPS)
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

    corners, _ = world.get_bbox(object)
    _, q = world.get_pose(object)
    obj_axes = _axes(q.to(pos))[:, None].expand_as(hand_axes)
    cross = torch.linalg.cross(hand_axes.unsqueeze(-2), obj_axes.unsqueeze(-3)).flatten(2, 3)
    axes = torch.cat((hand_axes, obj_axes, cross), 2)
    axes = torch.nn.functional.normalize(axes, dim=-1, eps=EPS)
    projection = (corners.to(pos)[:, None] - center.unsqueeze(2)) @ axes.transpose(-1, -2)
    limit = ((axes @ hand_axes.transpose(-1, -2)).abs() * radius.unsqueeze(2)).sum(-1)
    gap = torch.maximum(projection.amin(2), -projection.amax(2)) - limit
    return (gap <= EPS).all(-1).any(-1)
