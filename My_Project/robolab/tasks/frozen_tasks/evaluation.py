"""Batched Frozen predicates. No Isaac imports, per-environment temporal state."""

from itertools import permutations
from math import cos, radians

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
    if mode == "cover":
        return lid_on_pot(world)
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
            return supported & (distance <= 0.25 + 1e-6)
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


def outside(world, obj, source):
    return placement(world, obj, source, "outside") | (geometry(world, obj)[1] > geometry(world, source)[2])


def hanging(world, ref):
    """A peg must support the cup, without prescribing the cup orientation."""
    center, bottom, top = geometry(world, "cup")
    pegs = center.new_tensor(ref["pegs"])[None]
    radial = (pegs[:, :, :2] - center[:, None, :2]).norm(dim=-1)
    supported = (
        (radial < 0.032)
        & (pegs[:, :, 2] >= bottom[:, None] - 0.005)
        & (pegs[:, :, 2] <= top[:, None] + 0.005)
    )
    return (bottom > 0.87) & supported.any(-1)


def drawer_placements(world, key, obj):
    # Evaluate each candidate independently so the unused drawer may move.
    results = []
    for drawer in ("upper", "lower"):
        valid = placement(world, obj, drawer, "bin") & clear_of_grippers(world, obj)
        results.append(settled(world, f"{key}:{obj}:{drawer}", valid, obj, drawer))
    return torch.stack(results, -1)


def lid_on_pot(world):
    # Both parts of kitchenware006 have local +Z up. Compare the live mesh
    # centers, since the two USD origins are near the bottom of the pot.
    pot = geometry(world, "pot")[0]
    lid = geometry(world, "lid")[0]
    z = pot.new_tensor([0, 0, 1]).expand_as(pot)
    up = rotate(world.get_pose("pot")[1], z)
    normal = rotate(world.get_pose("lid")[1], z)
    offset = lid - pot
    height = (offset * up).sum(-1)
    radial = (offset - height[:, None] * up).norm(dim=-1)
    # The center of a seated lid is about 69 mm above the pot center.
    return (
        (radial <= 0.025)
        & ((height - 0.069).abs() <= 0.012)
        & (up[:, 2] >= cos(radians(15)))
        & ((normal * up).sum(-1) >= cos(radians(12)))
    )


def chair_under_desk(world):
    # model_chair faces local -Y. Use the seat, not the asymmetrical
    # wheelbase or backrest, to measure insertion under the fixed desk.
    pos, q = world.get_pose("chair")
    seat = pos + rotate(q, pos.new_tensor([0.002, -0.042, 0.48]).expand_as(pos))
    front = rotate(q, pos.new_tensor([0, -1, 0]).expand_as(pos))
    up = rotate(q, pos.new_tensor([0, 0, 1]).expand_as(pos))
    edge = seat + 0.253 * front
    # The opening runs from the left leg (6.703) to the pedestal (7.769).
    # Leave half a cushion on each side of the center and allow mild yaw.
    left, right, lip = 6.703, 7.769, 3.847
    bottom = geometry(world, "chair")[1]
    return (
        (seat[:, 0] >= left + 0.25)
        & (seat[:, 0] <= right - 0.25)
        & (edge[:, 0] >= left + 0.15)
        & (edge[:, 0] <= right - 0.15)
        & (edge[:, 1] <= lip - 0.15)
        & (seat[:, 1] >= lip - 0.26)
        & ((bottom - 0.030).abs() <= 0.025)
        & (up[:, 2] >= cos(radians(15)))
        & (-front[:, 1] >= cos(radians(40)))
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
        return outside(world, obj, spec["source"])
    if kind == "push":
        return chair_under_desk(world)
    raise ValueError(kind)


def track(world, key, plan, current, observer_factory=None, credit_guards=None):
    """Separate progress guards, explicitly ordered events and live goals."""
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
    # A closed source at reset earns no credit. For independent outcomes
    # these guards affect partial progress only, never the success predicate.
    physical = flags.clone()
    reached = flags.clone()
    for name, guard in (credit_guards or {}).items():
        reached[:, names.index(name)] &= guard
    if "quarter_turn" in plan:
        loaded = current["cup_inside_microwave"] & current["close_loaded"]
        reached[:, names.index("close_loaded")] &= loaded
        reached[:, names.index("quarter_turn")] &= loaded
        turned = done[:, names.index("quarter_turn")]
        for name in ("reopen_door", "close_door"):
            reached[:, names.index(name)] &= turned
    dependencies = {name: spec.get("requires", []) for name, spec in plan.items()}
    final = []
    required = []
    next_prev = physical.clone()
    for j, (name, spec) in enumerate(plan.items()):
        if spec.get("final"):
            final.append(j)
        if spec.get("required_once") or (spec.get("final") and dependencies[name]):
            required.append(j)
        if dependencies[name]:
            # A state reached too soon has to be established again in order.
            # Once prior milestones are already done after an observed open
            # state, a 1-2 frame lag while the closed container's contents
            # finish settling must not lock out closure credit.
            blocked = state["prev"][:, j]
            reached[:, j] &= ~blocked
            all_prior = torch.ones_like(fresh)
            for dep in dependencies[name]:
                i = names.index(dep)
                prior = done[:, i]
                # A moving loaded drawer may settle in the same frame as its
                # contents. It must still close after an observed open state.
                if spec["kind"] == "close" and plan[dep]["kind"] == "place":
                    prior = prior | (reached[:, i] & (state["last"] >= 0))
                all_prior &= prior
                if plan[dep].get("final"):
                    reached[:, j] &= flags[:, i]
            reached[:, j] &= all_prior
            next_prev[:, j] = physical[:, j] & (~all_prior | blocked)
    done |= reached & fresh[:, None]
    state["prev"].copy_(torch.where(fresh[:, None], next_prev, state["prev"]))
    state["last"].copy_(tick)
    success = flags[:, final].all(-1)
    if required:
        success &= done[:, required].all(-1)
    # A valid final result implies the optional access milestones. It cannot
    # supply a missing historical checkpoint or a required ordered outcome.
    done |= success[:, None]
    observer = state["observer"]
    if observer is not None:
        observer.observe(names, flags, done, success, tick, dependencies, None)
    return {name: done[:, j].clone() for j, name in enumerate(names)}, success


def evaluate(world, key, plan, refs):
    number = int(key.split("_")[1])
    current = {}
    matches = None
    credit_guards = {}
    raw = {}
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
        if spec.get("mode") == "either":
            current[name] = drawer_placements(world, key, obj).any(-1)
            continue
        if kind == "turn":
            angle = joint_geometry(world, obj, refs[obj]).opening

            def init():
                start = torch.full_like(angle, float("nan"))

                def reset(ids):
                    start[ids] = float("nan")

                return dict(start=start, __reset__=reset)

            # Measure net rotation from the seed's reset angle. The loaded
            # microwave and the angle must coincide in one stable interval.
            start = world.get_or_init_predicate_state(key + "::turn", init)["start"]
            start.copy_(torch.where(start.isnan(), angle, start))
            change = ((angle - start + 180) % 360 - 180).abs()
            valid = raw["cup_inside_microwave"] & raw["close_loaded"] & ((change - 90).abs() <= 5)
            valid &= clear_of_grippers(world, obj)
            current[name] = settled(world, key + ":" + name, valid, "cup", "microwave", "door", obj)
            continue
        value = condition(world, number, spec, refs)
        if spec.get("mode") == "cover":
            # The lid starts on the empty pot. Only a loaded pot earns
            # replacement credit. The terminal condition remains unordered.
            credit_guards[name] = current["corn_bin_pot"]
        if spec.get("outside"):
            credit_guards[name] = outside(world, spec["outside"], spec["source"])
        # Removal from the rack counts while the cup is still in the hand.
        # The separate table placement must be released and stable.
        if kind != "detach" and (spec.get("final") or kind in ("place", "close")):
            bodies = [obj]
            if kind == "close" and spec.get("other"):
                bodies.append(spec["other"])
                value &= clear_of_grippers(world, spec["other"])
            if kind == "place":
                bodies.append(spec["target"])
            value &= clear_of_grippers(world, obj)
            raw[name] = value
            value = settled(world, key + ":" + name, value, *bodies)
        current[name] = value
    return track(world, key, plan, current, lambda: make_observer(key, plan), credit_guards)
