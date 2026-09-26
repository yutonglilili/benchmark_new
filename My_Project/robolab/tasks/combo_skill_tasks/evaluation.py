"""Tensor predicates and reset-safe milestone tracking; no simulator imports.

World poses use wxyz quaternions. Milestones are historical; final predicates
are always checked live. Dependencies must hold on an earlier simulation step.
"""

import torch


def conjugate(q):
    return q * q.new_tensor([1, -1, -1, -1])


def multiply(a, b):
    aw, av = a[..., :1], a[..., 1:]
    bw, bv = b[..., :1], b[..., 1:]
    return torch.cat((aw * bw - (av * bv).sum(-1, keepdim=True),
                      aw * bv + bw * av + torch.linalg.cross(av, bv)), -1)


def rotate(q, v):
    qv = q[..., 1:].expand_as(v)
    t = 2 * torch.linalg.cross(qv, v)
    return v + q[..., :1] * t + torch.linalg.cross(qv, t)


def pickup(world, object, initial_height, held):
    """Contact plus a 3 cm lift; merely touching/pushing is insufficient."""
    _, center = world.get_bbox(object)
    return held & (center[:, 2] >= initial_height + .03)


def navigation_near(world, target, max_distance=.6, anchor=None):
    """Base centre within 60 cm of the target's yaw-oriented XY footprint.

Source visits use seed-authored anchors so a carried object cannot follow the
robot and manufacture a source visit. Delivery visits use current geometry.
Height is ignored; this checks arrival, not path planning or reachability.
"""
    position, _ = world.get_pose("robot")
    if anchor is None:
        corners, center = world.get_bbox(target)
        _, q = world.get_pose(target)
    else:
        corners = position.new_tensor(anchor["corners"]).unsqueeze(0).expand(position.shape[0], -1, -1)
        center = corners.mean(1)
        q = position.new_tensor(anchor["quaternion"]).expand(position.shape[0], -1)
    corners = torch.as_tensor(corners, device=position.device, dtype=position.dtype)
    center = torch.as_tensor(center, device=position.device, dtype=position.dtype)
    q = q.to(position)
    w, x, y, z = q.unbind(-1)
    yaw = torch.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z))
    c, s = yaw.cos(), yaw.sin()
    delta = corners[..., :2] - center[:, None, :2]
    local_corners = torch.stack((c[:, None] * delta[..., 0] + s[:, None] * delta[..., 1],
                                 -s[:, None] * delta[..., 0] + c[:, None] * delta[..., 1]), -1)
    offset = position[:, :2] - center[:, :2]
    local_robot = torch.stack((c * offset[:, 0] + s * offset[:, 1],
                               -s * offset[:, 0] + c * offset[:, 1]), -1)
    lower, upper = local_corners.amin(1), local_corners.amax(1)
    gap = torch.maximum(lower - local_robot, local_robot - upper).clamp_min(0)
    return torch.linalg.vector_norm(gap, dim=-1) <= max_distance


def placement(world, object, target, mode, held):
    """Released, slow object within target footprint/volume, never above it.

All geometry is expressed in the target's orientation, so rotated seeds do
not enlarge the accepted footprint. Containers use their shell OBB, not an
unbounded open-top convex hull. This is geometric acceptance, not a collision
or interior-mesh feasibility test.
"""
    corners, _ = world.get_bbox(object)
    target_corners, center = world.get_bbox(target)
    _, q = world.get_pose(target)
    device = q.device
    corners = torch.as_tensor(corners, device=device, dtype=q.dtype)
    target_corners = torch.as_tensor(target_corners, device=device, dtype=q.dtype)
    center = torch.as_tensor(center, device=device, dtype=q.dtype)
    inverse = conjugate(q).unsqueeze(1)
    local = rotate(inverse, corners - center.unsqueeze(1))
    bounds = rotate(inverse, target_corners - center.unsqueeze(1))
    lo, hi = local.amin(1), local.amax(1)
    tlo, thi = bounds.amin(1), bounds.amax(1)
    xy = ((lo[:, :2] >= tlo[:, :2] - .01)
          & (hi[:, :2] <= thi[:, :2] + .01)).all(-1)
    if mode == "surface":
        vertical = (lo[:, 2] >= thi[:, 2] - .02) & (lo[:, 2] <= thi[:, 2] + .02)
    elif mode == "tray":
        vertical = (lo[:, 2] >= tlo[:, 2] - .01) & (lo[:, 2] <= thi[:, 2] + .02)
    elif mode == "inside":
        vertical = (lo[:, 2] >= tlo[:, 2] - .01) & (hi[:, 2] <= thi[:, 2] + .01)
    else:
        raise ValueError(f"Unknown placement mode: {mode}")
    slow = torch.linalg.vector_norm(world.get_velocity(object)[..., :3], dim=-1) <= .10
    return xy & vertical & slow & ~held


def joint_open(world, object, fixed, reference, threshold):
    """Opening relative to a USD-derived closed pose, independent of first call."""
    pos, q = world.get_pose(object)
    fixed_pos, fixed_q = world.get_pose(fixed)
    local_pos = rotate(conjugate(fixed_q), pos - fixed_pos)
    local_q = multiply(conjugate(fixed_q), q)
    if reference["revolute"]:
        closed_q = q.new_tensor(reference["closed_quaternion"]).expand_as(q)
        angle = torch.rad2deg(2 * torch.acos(
            (local_q * closed_q).sum(-1).abs().clamp(0, 1)))
        return angle >= threshold
    offset = local_pos - pos.new_tensor(reference["closed_position"])
    axis = pos.new_tensor(reference["axis"])
    travel = (offset * axis).sum(-1)
    transverse = torch.linalg.vector_norm(offset - travel.unsqueeze(-1) * axis, dim=-1)
    return (travel.abs() >= threshold) & (transverse <= .02)


def joint_closed(world, object, fixed, reference, tolerance):
    """Live distance to the seed-derived closed pose (metres or degrees)."""
    pos, q = world.get_pose(object)
    base_pos, base_q = world.get_pose(fixed)
    if reference["revolute"]:
        local_q = multiply(conjugate(base_q), q)
        target = q.new_tensor(reference["closed_quaternion"])
        residual = torch.rad2deg(2 * torch.acos((local_q * target).sum(-1).abs().clamp(0, 1)))
    else:
        local_pos = rotate(conjugate(base_q), pos - base_pos)
        residual = torch.linalg.vector_norm(local_pos - pos.new_tensor(reference["closed_position"]), dim=-1)
    return residual <= tolerance


def progress(world, key, conditions, dependencies, final_names, tick, guards=None, observer_factory=None):
    """One update per environment/step, with partial-reset support.

Returns historical milestones and live overall success. Final conditions
must coexist now, even if their corresponding milestones were met earlier.
"""
    names = tuple(conditions)
    current = torch.stack([conditions[name].bool() for name in names], -1)
    count = current.shape[0]

    def factory():
        state = {"done": torch.zeros_like(current),
                 "tick": torch.full((count,), -1, device=current.device, dtype=torch.long)}
        state["observer"] = observer_factory() if observer_factory else None

        def reset(ids):
            state["done"][ids] = False
            state["tick"][ids] = -1
            if state["observer"] is not None:
                state["observer"].reset(ids)

        state["__reset__"] = reset
        return state

    state = world.get_or_init_predicate_state(key, factory)
    fresh = tick != state["tick"]
    before = state["done"].clone()
    for i, name in enumerate(names):
        eligible = current[:, i] & fresh
        if guards is not None and name in guards:
            eligible = eligible & guards[name]
        for dep in dependencies.get(name, ()):
            eligible = eligible & before[:, names.index(dep)]
        state["done"][:, i] |= eligible
    state["tick"][fresh] = tick[fresh]
    final = state["done"].all(-1)
    for name in final_names:
        final = final & conditions[name]
    if state["observer"] is not None:
        state["observer"].observe(names, current, state["done"], final, tick, dependencies, guards)
    return {name: state["done"][:, i].clone() for i, name in enumerate(names)}, final
