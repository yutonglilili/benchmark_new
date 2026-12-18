"""Tensor predicates and reset-safe milestone tracking; no simulator imports.

World poses use wxyz quaternions. Milestones are historical; final predicates
are always checked live. Later outcomes imply their own prerequisites.
"""

import torch


from robolab.tasks.benchmark_geometry import navigation_near, pickup, placement
from robolab.tasks.single_skill_tasks.joint_opening import conjugate, joint_open, joint_closed, multiply, rotate


def progress(world, key, conditions, dependencies, final_names, tick, guards=None, observer_factory=None, gated=()):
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
    final = torch.stack([conditions[n] for n in final_names], -1).all(-1)
    reached = current.clone()
    for name in gated:
        for dep in dependencies.get(name, ()):
            reached[:, names.index(name)] &= state["done"][:, names.index(dep)]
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
    state["done"] |= (reached | final[:, None]) & fresh[:, None]
    state["tick"].copy_(tick)
    if state["observer"] is not None:
        state["observer"].observe(names, current, state["done"], final, tick, dependencies, guards)
    return {name: state["done"][:, i].clone() for i, name in enumerate(names)}, final
