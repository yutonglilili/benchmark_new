"""Weights in percentage points. 'requires' is temporal."""


def nav(obj, weight):
    return ("reach_" + obj, dict(kind="navigate", object=obj, weight=weight))


def grip(obj, weight):
    return ("grasp_" + obj, dict(kind="grasp", object=obj, weight=weight))


def access(obj, weight, other=None):
    return ("open_" + obj, dict(kind="open", object=obj, other=other, weight=weight))


def goal(obj, target, mode, weight, *requires, final=True):
    return (
        obj + "_" + mode + "_" + target,
        dict(
            kind="place",
            object=obj,
            target=target,
            mode=mode,
            weight=weight,
            final=final,
            requires=list(requires),
        ),
    )


def event(name, kind, obj, weight, *requires, final=True):
    return (name, dict(kind=kind, object=obj, weight=weight, requires=list(requires), final=final))


def close(obj, weight, *requires, other=None, outside=None, name=None, final=True):
    # A source can be closed as soon as its item has left, even before delivery.
    return (
        name or "close_" + obj,
        dict(
            kind="close",
            object=obj,
            other=other,
            outside=outside,
            weight=weight,
            requires=list(requires),
            final=final,
        ),
    )


def extract(obj, source, weight, *requires):
    return (
        "extract_" + obj,
        dict(kind="extract", object=obj, source=source, weight=weight, requires=list(requires), final=False),
    )


PLANS = {
    35: [
        grip("stapler", 15),
        goal("stapler", "box", "bin", 30),
        grip("knife", 20),
        goal("knife", "box", "bin", 35),
    ],
    36: [
        access("basket", 25),
        grip("potato", 15),
        goal("potato", "basket", "bin", 40),
        close("basket", 20, "potato_bin_basket"),
    ],
    37: [
        event("clear_rack", "detach", "cup", 60),
        goal("cup", "table", "surface", 40, "clear_rack"),
    ],
    38: [nav("fridge", 25), event("open_upper_door", "open", "door", 75)],
    39: [
        access("drawer", 25),
        grip("charger", 20),
        goal("charger", "drawer", "bin", 40),
        close("drawer", 15, "charger_bin_drawer"),
    ],
    40: [
        nav("oats", 8),
        grip("oats", 10),
        nav("fridge", 10),
        goal("oats", "fridge", "inside", 24),
        grip("apple", 8),
        goal("apple", "fridge", "inside", 20),
        close("upper", 20, "oats_inside_fridge", "apple_inside_fridge", other="lower", name="close_fridge"),
    ],
    41: [nav("remote", 12), grip("remote", 23), nav("table", 20), goal("remote", "flowers", "beside", 45)],
    42: [
        nav("cabinet", 10),
        access("drawer", 20),
        extract("cube", "drawer", 15),
        close("drawer", 15, "extract_cube", outside="cube"),
        nav("shelf", 10),
        goal("cube", "shelf", "bookshelf", 30, "extract_cube"),
    ],
    43: [
        nav("bread", 5),
        grip("bread", 10),
        nav("microwave", 5),
        access("door", 20),
        goal("bread", "microwave", "inside", 35),
        close("door", 25, "bread_inside_microwave"),
    ],
    44: [
        nav("table", 10),
        grip("sardines", 12),
        nav("shelf", 14),
        goal("sardines", "shelf", "surface", 26),
        grip("catfood", 12),
        goal("catfood", "shelf", "surface", 26),
    ],
    45: [
        nav("shelf", 5),
        grip("cube", 8),
        nav("cabinet", 5),
        access("upper", 14, "lower"),
        goal("cube", "upper", "either", 18),
        nav("desk", 5),
        grip("wipes", 10),
        goal("wipes", "upper", "either", 20),
        close("upper", 15, "cube_either_upper", "wipes_either_upper", other="lower", name="close_drawers"),
    ],
    46: [
        nav("fryer", 10),
        access("basket", 20),
        extract("apple", "basket", 15),
        close("basket", 15, "extract_apple", outside="apple"),
        nav("plate", 10),
        goal("apple", "plate", "plate", 30, "extract_apple"),
    ],
    47: [
        event("uncover", "uncover", "lid", 15, final=False),
        grip("corn", 12),
        goal("corn", "pot", "bin", 25, "uncover"),
        grip("pot", 13),
        goal("pot", "stove", "burner", 35, "corn_bin_pot"),
    ],
    48: [
        nav("shelf", 8),
        grip("sheep", 13),
        nav("basket", 10),
        goal("sheep", "basket", "bin", 24),
        nav("table", 8),
        grip("dinosaur", 13),
        goal("dinosaur", "basket", "bin", 24),
    ],
    49: [
        nav("fridge", 8),
        extract("milk", "fridge", 12),
        close("lower", 15, "extract_milk", other="upper", outside="milk", name="close_fridge"),
        nav("machine", 8),
        goal("milk", "machine", "beside", 20, "extract_milk"),
        grip("cup", 10),
        goal("cup", "machine", "drip_tray", 27, "milk_beside_machine"),
    ],
    50: [
        nav("apple", 12),
        grip("apple", 12),
        nav("bowl", 18),
        goal("apple", "bowl", "bowl", 22),
        grip("pear", 13),
        goal("pear", "bowl", "bowl", 23),
    ],
    51: [nav("juice", 15), grip("juice", 22), nav("desk", 23), goal("juice", "mouse", "beside", 40)],
    52: [
        nav("cabinet", 10),
        access("drawer", 20),
        extract("candle", "drawer", 15),
        close("drawer", 15, "extract_candle", outside="candle"),
        nav("table", 15),
        goal("candle", "table", "surface", 25, "extract_candle"),
    ],
    53: [
        nav("dishwasher", 8),
        access("door", 14),
        access("rack", 12),
        extract("plate", "dishwasher", 16),
        close("rack", 10, "extract_plate", outside="plate"),
        close("door", 12, "close_rack", outside="plate"),
        nav("table", 8),
        goal("plate", "table", "surface", 20, "extract_plate"),
    ],
    54: [
        nav("table", 5),
        grip("bowl", 9),
        nav("dishwasher", 6),
        access("upper", 15, "lower"),
        goal("bowl", "upper", "either", 18),
        nav("cup", 6),
        grip("cup", 8),
        goal("cup", "upper", "either", 18),
        close("upper", 15, "bowl_either_upper", "cup_either_upper", other="lower", name="close_drawers"),
    ],
    55: [
        nav("clock", 7),
        grip("clock", 9),
        goal("clock", "nightstand", "surface", 18),
        event("push_chair", "push", "chair", 27),
        grip("cube", 9),
        nav("table", 11),
        goal("cube", "table", "surface", 19, "clock_surface_nightstand", "push_chair"),
    ],
    56: [
        nav("can", 7),
        grip("can", 9),
        nav("trash", 10),
        goal("can", "trash", "bin", 17),
        event("close_laptop", "close", "screen", 20),
        grip("remote", 10),
        nav("box", 10),
        goal("remote", "box", "bin", 17),
    ],
    57: [
        nav("apple", 6),
        grip("apple", 9),
        nav("fridge", 8),
        access("upper", 12),
        goal("apple", "fridge", "inside", 17),
        extract("soda", "fridge", 13, "apple_inside_fridge"),
        close(
            "upper",
            12,
            "apple_inside_fridge",
            "extract_soda",
            other="lower",
            outside="soda",
            name="close_fridge",
        ),
        nav("desk", 7),
        goal("soda", "desk", "surface", 16, "extract_soda"),
    ],
    58: [
        nav("machine", 10),
        nav("table", 15),
        *[event(f"match_{i}", "match", f"cup{i}", 25) for i in (1, 2, 3)],
    ],
    59: [
        nav("drawer", 7),
        extract("ball", "drawer", 15),
        close("drawer", 16, "extract_ball", outside="ball"),
        nav("basket", 9),
        goal("ball", "basket", "bin", 17, "close_drawer"),
        nav("trash", 10),
        goal("can1", "trash", "bin", 13),
        goal("can2", "trash", "bin", 13),
    ],
    60: [
        nav("table", 5),
        grip("cup", 6),
        nav("microwave", 5),
        access("door", 10),
        goal("cup", "microwave", "inside", 14, final=False),
        close("door", 8, "cup_inside_microwave", name="close_loaded", final=False),
        event("quarter_turn", "turn", "knob", 16, "close_loaded", final=False),
        event("reopen_door", "open", "door", 7, "quarter_turn", final=False),
        extract("cup", "microwave", 7, "reopen_door"),
        close("door", 6, "extract_cup", outside="cup"),
        nav("desk", 5),
        goal("cup", "desk", "surface", 11, "extract_cup"),
    ],
    61: [
        nav("cabinet", 6),
        access("right", 12, "left"),
        extract("detergent", "cabinet", 10),
        close("right", 10, "extract_detergent", other="left", outside="detergent", name="close_cabinet"),
        nav("sink", 7),
        goal("detergent", "sink", "beside", 14, "extract_detergent"),
        grip("brush", 6),
        goal("brush", "sink", "bin", 12, "detergent_beside_sink"),
        nav("dinosaur", 7),
        goal("dinosaur", "sink", "bin", 16, "brush_bin_sink"),
    ],
    62: [
        nav("fryer", 7),
        access("basket", 15),
        extract("apple", "basket", 10),
        close("basket", 10, "extract_apple", outside="apple"),
        goal("apple", "plate", "plate", 18, "extract_apple"),
        grip("plate", 8),
        nav("table", 10),
        goal("plate", "table", "surface", 22, "apple_plate_plate"),
    ],
    63: [
        nav("cabinet", 7),
        access("drawer", 14),
        extract("bowl", "drawer", 10),
        close("drawer", 10, "extract_bowl", outside="bowl"),
        nav("table", 10),
        goal("bowl", "table", "surface", 16, "extract_bowl"),
        nav("banana", 7),
        grip("banana", 8),
        goal("banana", "bowl", "bowl", 18, "bowl_surface_table"),
    ],
    64: [
        nav("cup", 8),
        grip("cup", 12),
        nav("rack", 12),
        event("hang_cup", "hang", "cup", 28),
        nav("remote", 7),
        grip("remote", 9),
        nav("box", 8),
        goal("remote", "box", "bin", 16, "hang_cup"),
    ],
}


def stages(number):
    plan = dict(PLANS[number])
    if len(plan) != len(PLANS[number]) or sum(s["weight"] for s in plan.values()) != 100:
        raise ValueError(f"Invalid stage weights for Frozen {number}")
    for name, spec in plan.items():
        if spec.get("outside") and "extract_" + spec["outside"] not in plan:
            raise ValueError(f"Missing extraction for {name}")
        if any(list(plan).index(dep) >= list(plan).index(name) for dep in spec.get("requires", ())):
            raise ValueError(f"Invalid dependency for {name}")
    return plan
