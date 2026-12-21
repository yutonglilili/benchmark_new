"""Tensor predicates and reset-safe milestone tracking; no simulator imports.

World poses use wxyz quaternions. Milestones are historical; final predicates
are always checked live. Later outcomes imply their own prerequisites.
"""

import torch


from robolab.tasks.benchmark_geometry import navigation_near, placement
from robolab.tasks.single_skill_tasks.joint_opening import conjugate, joint_open, joint_closed, multiply, rotate


# Interior wall planes in the target rigid frame (metres). Z is measured
# from the bottom of the target bound. The microwave control panel and
# drawer front/handle are outside the cavity. Both cabinet sizes use the
# same mesh, with different scale. The placement surface may be recessed.
CAVITIES = {
    # xmin, xmax, ymin, ymax, lowest floor, highest support, ceiling
    "cabinet": (-.165, .165, -.165, .178, .012, .014, .251),
    # Both items may stack within this compartment. Only their outer limits matter.
    "large_cabinet": (-.176, .176, -.165, .178, .013, .288, .288),
    "microwave": (-.262, .129, -.370, -.030, .044, .063, .310),
    "drawer": (-.194, .221, -.339, -.008, .003, .014, .108),
}


def placed(world, spec):
    obj, target, mode = spec["object"], spec["target"], spec["mode"]
    points = world.get_support_points(obj)
    if mode == "shelf":
        valid = (placement(world, obj, target, "inside", points=points)
                 & placement(world, obj, "shelf", "surface", points=points))
    elif mode in CAVITIES or mode == "trashcan":
        pos, quat = world.get_pose(target)
        corners, _ = world.get_bbox(target)
        local = rotate(conjugate(quat)[:, None], points - pos[:, None])
        floor = rotate(conjugate(quat)[:, None], corners - pos[:, None])[..., 2].amin(1)
        lo, hi = local.amin(1), local.amax(1)
        bottom, top = lo[:, 2] - floor, hi[:, 2] - floor
        eps = .005
        if mode == "trashcan":
            # Allow two cans to stack. The open body ends below the lip.
            radius = local[..., :2].norm(dim=-1).amax(1)
            valid = (radius <= .167 + eps) & (bottom >= -eps) & (top <= .478 + eps)
        else:
            x0, x1, y0, y1, z0, z1, ceiling = CAVITIES[mode]
            valid = ((lo[:, 0] >= x0 - eps) & (hi[:, 0] <= x1 + eps)
                     & (lo[:, 1] >= y0 - eps) & (hi[:, 1] <= y1 + eps)
                     & (bottom >= z0 - eps) & (bottom <= z1 + eps)
                     & (top <= ceiling + eps))
    else:
        valid = placement(world, obj, target, mode, points=points)
    if spec.get("source"):
        valid &= placement(world, obj, spec["source"], "outside", points=points)
    return valid


def progress(world, key, conditions, dependencies, final_names, tick, guards=None, observer_factory=None, gated=(), success=None):
    """One update per environment/step, with partial-reset support.

    Final conditions must coexist now, even if met earlier.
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
    # A door already closed at reset must not award progress for its contents.
    complete = torch.stack([conditions[n] for n in final_names], -1).all(-1)
    final = complete if success is None else success
    reached = current.clone()
    for name in gated:
        for dep in dependencies.get(name, ()):
            reached[:, names.index(name)] &= state["done"][:, names.index(dep)] | current[:, names.index(dep)]
    for name, mask in (guards or {}).items():
        reached[:, names.index(name)] &= mask
    # Stages are declared in topological order. Never infer a required
    # final state (e.g. a closed source drawer) from a later placement.
    for i in reversed(range(len(names))):
        for dep in dependencies.get(names[i], ()):
            j = names.index(dep)
            if j >= i:
                raise ValueError(f"Invalid stage order: {dep} must precede {names[i]}")
            if dep not in final_names:
                reached[:, j] |= reached[:, i]
    state["done"] |= (reached | complete[:, None]) & fresh[:, None]
    state["tick"].copy_(tick)
    if state["observer"] is not None:
        state["observer"].observe(names, current, state["done"], final, tick, dependencies, guards)
    return {name: state["done"][:, i].clone() for i, name in enumerate(names)}, final
