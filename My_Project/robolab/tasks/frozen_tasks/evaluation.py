"""Batched Frozen predicates. No Isaac imports, per-environment temporal state."""

from itertools import permutations

import torch

from robolab.tasks.benchmark_geometry import (
    clear_of_grippers,
    navigation_near,
    pickup,
    placement,
    settled,
)
from robolab.tasks.combo_skill_tasks.progress_recording import make_observer
from robolab.tasks.single_skill_tasks.joint_opening import (
    joint_open,
    joint_closed,
    joint_geometry,
    rotate,
)


def matching_count(matrix):
    """Maximum number of distinct cup/plate pairs, without a prescribed permutation."""
    return torch.stack([matrix[:, range(3), p].sum(-1) for p in permutations(range(3))], -1).amax(-1)


def geometry(world, name):
    points = world.get_support_points(name)
    lo, hi = points.amin(1), points.amax(1)
    return (lo + hi) / 2, lo[:, 2], hi[:, 2]


def footprint(world, obj, target):
    box, _ = world.get_bbox(target)
    points = world.get_support_points(obj)
    lo, hi = points.amin(1)[:, :2], points.amax(1)[:, :2]
    overlap = (torch.minimum(hi, box.amax(1)[:, :2]) - torch.maximum(lo, box.amin(1)[:, :2])).clamp_min(0)
    return (overlap / (hi - lo).clamp_min(1e-6)).prod(-1) >= 0.5


def placed(world, number, obj, target, mode):
    # Dimensions below refer to fixed, verified shelves/trays in these scenes.
    if mode == "either":
        return any_drawer(world, obj)
    if mode == "surface" and number != 57:
        return placement(world, obj, target, mode)
    center, bottom, top = geometry(world, obj)
    box, dst = world.get_bbox(target)
    lo, hi = box.amin(1), box.amax(1)
    xy = center[:, :2]
    if mode == "beside":
        distance = torch.maximum(lo[:, :2] - xy, xy - hi[:, :2]).clamp_min(0).norm(dim=-1)
        if number in (41, 51):
            supported = placement(world, obj, "table" if number == 41 else "desk", "surface")
        else:
            supported = (bottom - (0.838 if number == 49 else 0.834)).abs() <= 0.015
        return supported & (distance <= 0.20) & (distance >= 0.01)
    if mode == "drip_tray":
        return ((xy - xy.new_tensor([8.784, -0.961])).norm(dim=-1) <= 0.063) & (
            (bottom - 0.885).abs() <= 0.01
        )
    if mode == "burner":
        return footprint(world, obj, target) & (bottom >= 0.840) & (bottom <= 0.885)
    if mode in ("bookshelf", "surface"):
        levels = [0.230, 0.736, 1.232, 1.757] if mode == "bookshelf" else [1.045]
        supported = (bottom[:, None] - bottom.new_tensor(levels)).abs().amin(1) <= 0.008
        return footprint(world, obj, target) & supported
    if mode == "inside":
        inside = placement(world, obj, target, "inside")
        # Reject items balanced on the casing or sitting in front of the door.
        inside &= ((xy >= lo[:, :2] + 0.015) & (xy <= hi[:, :2] - 0.015)).all(-1)
        if target == "microwave":
            return inside & (bottom >= 0.90) & (top <= (1.125 if number == 60 else 1.18))
        return inside & (bottom >= 0.145) & (top <= 1.695)
    if mode == "bowl":
        return placement(world, obj, target, "plate") & (bottom < hi[:, 2] - 0.005)
    if mode == "bin" and target in ("basket", "drawer", "pot", "sink"):
        # Open trays and baskets may contain tall objects above the rim.
        return placement(world, obj, target, "bin") & ((xy >= lo[:, :2]) & (xy <= hi[:, :2])).all(-1)
    return placement(world, obj, target, mode)


def any_drawer(world, obj):
    return placement(world, obj, "upper", "bin") | placement(world, obj, "lower", "bin")


def hanging(world, ref):
    # The natural cup has no handle. A peg tip must enter the inverted cup.
    center, bottom, _ = geometry(world, "cup")
    _, q = world.get_pose("cup")
    axis = rotate(q, q.new_tensor(ref["cup_axis"]).expand(len(q), -1))
    offsets = center.new_tensor(ref["pegs"])[None] - center[:, None]
    depth = (offsets * axis[:, None]).sum(-1)
    radial = (offsets - depth[..., None] * axis[:, None]).norm(dim=-1)
    return (
        (axis[:, 2] < -0.25)
        & (bottom > 0.87)
        & ((radial < 0.032) & (depth > -0.05) & (depth < 0.035)).any(-1)
    )


def condition(world, number, spec, refs):
    kind, obj = spec["kind"], spec["object"]
    if kind == "navigate":
        return navigation_near(world, obj, anchor=refs["navigation_anchors"][obj])
    if kind == "grasp":
        return pickup(world, obj)
    if kind == "place":
        return placed(world, number, obj, spec["target"], spec["mode"])
    if kind == "open":
        result = joint_open(world, obj, refs[obj])
        other = spec.get("other")
        return result | joint_open(world, other, refs[other]) if other else result
    if kind == "close":
        result = joint_closed(world, obj, refs[obj])
        other = spec.get("other")
        if other:
            result &= joint_closed(world, other, refs[other])
        return result
    if kind == "hang":
        return hanging(world, refs)
    if kind == "detach":
        return placement(world, obj, "rack", "outside") | (
            geometry(world, obj)[1] > geometry(world, "rack")[2]
        )
    if kind == "uncover":
        return placement(world, obj, "pot", "outside") | (
            geometry(world, obj)[1] > geometry(world, "pot")[2] + 0.03
        )
    if kind == "extract":
        source = spec["source"]
        return placement(world, obj, source, "outside") | (
            geometry(world, obj)[1] > geometry(world, source)[2]
        )
    if kind == "push":
        chair, base, _ = geometry(world, obj)
        _, q = world.get_pose(obj)
        up = rotate(q, q.new_tensor(refs["chair_axis"]).expand(len(q), -1))
        # The left bay is open. The right side contains the desk's pedestal.
        return (
            ((chair[:, 0] - 7.27).abs() < 0.22)
            & (chair[:, 1] < 4.02)
            & (chair[:, 1] > 3.55)
            & (base.abs() < 0.09)
            & (up[:, 2] > 0.94)
        )
    raise ValueError(kind)


def track(world, key, plan, current, observer_factory=None):
    """Strict event order, live final states and independent resets.

    As with composed tasks, access steps such as grasping are diagnostic.
    Completing the required outcomes can infer access, never ordered events.
    """
    tick = world.env.episode_length_buf
    names = tuple(plan)
    flags = torch.stack([current[n] for n in names], -1).bool()

    def init():
        done = torch.zeros_like(flags)
        prev = torch.zeros_like(flags)
        last = torch.full_like(tick, -1)
        observer = observer_factory() if observer_factory else None

        def reset(ids):
            done[ids] = False
            prev[ids] = False
            last[ids] = -1
            if observer is not None:
                observer.reset(ids)

        return dict(done=done, prev=prev, last=last, observer=observer, __reset__=reset)

    state = world.get_or_init_predicate_state("frozen::" + key, init)
    done = state["done"]
    fresh = tick != state["last"]
    # Keep the physical close edge separate from its content guard. An item
    # leaving a cabinet later cannot turn a pre-existing close into a new one.
    physical = flags.clone()
    for j, spec in enumerate(plan.values()):
        if spec.get("kind") == "close" and not spec.get("final"):
            for dep in spec["requires"]:
                flags[:, j] &= current[dep]
        if spec.get("outside"):
            flags[:, j] &= current["extract_" + spec["outside"]]
    reached = flags.clone()
    dependencies = {name: spec.get("requires", []) for name, spec in plan.items()}
    final = []
    for j, (name, spec) in enumerate(plan.items()):
        if spec.get("final"):
            final.append(j)
        if dependencies[name]:
            # A state reached too soon has to be established again in order.
            reached[:, j] &= ~state["prev"][:, j]
            for dep in dependencies[name]:
                i = names.index(dep)
                prior = done[:, i]
                # A moving loaded drawer may settle in the same frame as its
                # contents. It must still close after an observed open state.
                if spec["kind"] == "close" and plan[dep]["kind"] == "place":
                    prior = prior | (reached[:, i] & (state["last"] >= 0))
                reached[:, j] &= prior
                if plan[dep].get("final"):
                    reached[:, j] &= flags[:, i]
    done |= reached & fresh[:, None]
    state["prev"].copy_(torch.where(fresh[:, None], physical, state["prev"]))
    state["last"].copy_(tick)
    success = (done[:, final] & flags[:, final]).all(-1)
    # A completed outcome subsumes its preparatory actions only.
    for j, spec in enumerate(plan.values()):
        if (
            not spec.get("final")
            and not spec.get("requires")
            and spec["kind"] in ("navigate", "open", "grasp", "uncover")
        ):
            done[:, j] |= success
    observer = state["observer"]
    if observer is not None:
        observer.observe(names, flags, done, success, tick, dependencies, None)
    return {name: done[:, j].clone() for j, name in enumerate(names)}, success


def evaluate(world, key, plan, refs):
    number = int(key.split("_")[1])
    current = {}
    matches = None
    for name, spec in plan.items():
        kind, obj = spec["kind"], spec["object"]
        if kind == "match":
            if matches is None:
                pairs = []
                for i in range(1, 4):
                    cup = f"cup{i}"
                    clear = clear_of_grippers(world, cup)
                    row = []
                    for j in range(1, 4):
                        plate = f"plate{j}"
                        ok = placement(world, cup, plate, "plate") & clear
                        row.append(settled(world, f"{key}:{cup}:{plate}", ok, cup, plate))
                    pairs.append(torch.stack(row, -1))
                matches = matching_count(torch.stack(pairs, 1))
            current[name] = matches >= int(name[-1])
            continue
        if kind == "turn":
            # Count only a fresh quarter turn while the cup remains in the oven.
            angle = joint_geometry(world, obj, refs[obj]).opening
            inside = current["cup_inside_microwave"] & current["close_loaded"]

            def init():
                start = torch.full_like(angle, float("nan"))

                def reset(ids):
                    start[ids] = float("nan")

                return dict(start=start, __reset__=reset)

            start = world.get_or_init_predicate_state(key + "::turn", init)["start"]
            start[~inside] = float("nan")
            first = inside & start.isnan()
            start[first] = angle[first]
            change = ((angle - start + 180) % 360 - 180).abs()
            valid = inside & ((change - 90).abs() <= 5) & clear_of_grippers(world, obj)
            current[name] = settled(world, key + ":" + name, valid, obj)
            continue
        value = condition(world, number, spec, refs)
        # Removal from the rack counts while the cup is still in the hand.
        # The separate table placement must be released and stable.
        if kind != "detach" and (spec.get("final") or kind in ("place", "close")):
            bodies = [obj]
            if kind == "close" and spec.get("other"):
                bodies.append(spec["other"])
                value &= clear_of_grippers(world, spec["other"])
            if kind == "place":
                bodies.append(spec["target"])
                if spec["mode"] == "either":
                    bodies.append("lower")
            value &= clear_of_grippers(world, obj)
            value = settled(world, key + ":" + name, value, *bodies)
        current[name] = value
    return track(world, key, plan, current, lambda: make_observer(key, plan))
