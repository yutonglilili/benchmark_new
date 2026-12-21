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


def close(obj, weight, *requires, other=None, outside=None, name=None, final=True, source=None):
    # A source can be closed as soon as its item has left, even before delivery.
    return (
        name or "close_" + obj,
        dict(
            kind="close",
            object=obj,
            other=other,
            outside=outside,
            source=source or obj,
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
        goal("stapler", "box", "bin", 45),
        goal("knife", "box", "bin", 55),
    ],
    36: [
        access("basket", 25),
        goal("potato", "basket", "bin", 55),
        close("basket", 20, "potato_bin_basket"),
    ],
    37: [
        event("clear_rack", "detach", "cup", 60),
        goal("cup", "table", "surface", 40, "clear_rack"),
    ],
    38: [nav("fridge", 25), event("open_upper_door", "open", "door", 75)],
    39: [
        access("drawer", 25),
        goal("charger", "drawer", "bin", 60),
        close("drawer", 15, "charger_bin_drawer"),
    ],
    40: [
        nav("oats", 10),
        nav("fridge", 10),
        goal("oats", "fridge", "inside", 35),
        goal("apple", "fridge", "inside", 25),
        close("upper", 20, "oats_inside_fridge", "apple_inside_fridge", other="lower", name="close_fridge"),
    ],
    41: [
        nav("remote", 10),
        nav("table", 20),
        goal("remote", "flowers", "beside", 70),
    ],
    42: [
        nav("cabinet", 10),
        access("drawer", 20),
        close("drawer", 15, outside="cube"),
        nav("shelf", 10),
        goal("cube", "shelf", "bookshelf", 45),
    ],
    43: [
        nav("bread", 5),
        nav("microwave", 5),
        access("door", 20),
        goal("bread", "microwave", "inside", 45),
        close("door", 25, "bread_inside_microwave"),
    ],
    44: [
        nav("table", 10),
        nav("shelf", 10),
        goal("sardines", "shelf", "surface", 40),
        goal("catfood", "shelf", "surface", 40),
    ],
    45: [
        nav("shelf", 5),
        nav("desk", 5),
        nav("cabinet", 5),
        access("upper", 15, "lower"),
        goal("cube", "upper", "either", 30),
        goal("wipes", "upper", "either", 40),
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
        goal("corn", "pot", "bin", 30),
        goal("lid", "pot", "cover", 25),
        goal("pot", "stove", "burner", 30),
    ],
    48: [
        nav("shelf", 10),
        nav("table", 10),
        nav("basket", 10),
        goal("sheep", "basket", "bin", 35),
        goal("dinosaur", "basket", "bin", 35),
    ],
    49: [
        nav("fridge", 10),
        close("lower", 15, other="upper", outside="milk", source="fridge", name="close_fridge"),
        nav("machine", 10),
        goal("milk", "machine", "beside", 30),
        goal("cup", "machine", "drip_tray", 35),
    ],
    50: [
        nav("apple", 10),
        nav("bowl", 20),
        goal("apple", "bowl", "bowl", 35),
        goal("pear", "bowl", "bowl", 35),
    ],
    51: [
        nav("juice", 15),
        nav("desk", 25),
        goal("juice", "mouse", "beside", 60),
    ],
    52: [
        nav("cabinet", 10),
        access("drawer", 20),
        close("drawer", 15, outside="candle"),
        nav("table", 15),
        goal("candle", "table", "surface", 40),
    ],
    53: [
        nav("dishwasher", 10),
        access("door", 20),
        close("door", 20, outside="plate", source="dishwasher"),
        nav("table", 10),
        goal("plate", "table", "surface", 40),
    ],
    54: [
        nav("table", 5),
        nav("dishwasher", 5),
        access("upper", 15, "lower"),
        goal("bowl", "upper", "either", 25),
        nav("cup", 5),
        grip("cup", 10),
        goal("cup", "upper", "either", 20),
        close("upper", 15, "bowl_either_upper", "cup_either_upper", other="lower", name="close_dishwasher"),
    ],
    55: [
        nav("clock", 5),
        goal("clock", "nightstand", "surface", 25),
        event("push_chair", "push", "chair", 30),
        nav("table", 10),
        goal("cube", "table", "surface", 30),
    ],
    56: [
        nav("can", 5),
        nav("trash", 10),
        goal("can", "trash", "bin", 25),
        event("close_laptop", "close", "screen", 20),
        nav("box", 10),
        goal("remote", "box", "bin", 30),
    ],
    57: [
        nav("apple", 5),
        nav("fridge", 10),
        access("upper", 15),
        goal("apple", "fridge", "inside", 25),
        close("upper", 10, other="lower", outside="soda", source="fridge", name="close_fridge"),
        nav("desk", 10),
        goal("soda", "desk", "surface", 25),
    ],
    58: [
        nav("machine", 10),
        nav("table", 15),
        *[event(f"match_{i}", "match", f"cup{i}", 25) for i in (1, 2, 3)],
    ],
    59: [
        nav("drawer", 5),
        close("drawer", 15, outside="ball"),
        nav("basket", 10),
        goal("ball", "basket", "bin", 30),
        nav("trash", 10),
        goal("can1", "trash", "bin", 15),
        goal("can2", "trash", "bin", 15),
    ],
    60: [
        nav("table", 5),
        nav("microwave", 5),
        access("door", 10),
        goal("cup", "microwave", "inside", 20, final=False),
        close("door", 10, name="close_loaded", final=False),
        ("quarter_turn", dict(kind="turn", object="knob", weight=20, required_once=True, final=False)),
        event("reopen_door", "open", "door", 5, final=False),
        close("door", 5, outside="cup", source="microwave"),
        nav("desk", 5),
        goal("cup", "desk", "surface", 15),
    ],
    61: [
        nav("cabinet", 5),
        access("right", 15, "left"),
        close("right", 10, other="left", outside="detergent", source="cabinet", name="close_cabinet"),
        nav("sink", 5),
        goal("detergent", "sink", "beside", 25),
        goal("brush", "sink", "bin", 15),
        nav("dinosaur", 5),
        goal("dinosaur", "sink", "bin", 20),
    ],
    62: [
        nav("fryer", 5),
        access("basket", 15),
        close("basket", 10, outside="apple"),
        goal("apple", "plate", "plate", 25),
        nav("table", 10),
        goal("plate", "table", "surface", 35),
    ],
    63: [
        nav("cabinet", 5),
        access("drawer", 15),
        close("drawer", 10, outside="bowl"),
        nav("table", 10),
        goal("bowl", "table", "surface", 25),
        nav("banana", 5),
        goal("banana", "bowl", "bowl", 30),
    ],
    64: [
        nav("cup", 10),
        nav("rack", 10),
        event("hang_cup", "hang", "cup", 40),
        nav("remote", 5),
        nav("box", 10),
        goal("remote", "box", "bin", 25),
    ],
}


def stages(number):
    plan = dict(PLANS[number])
    weights = [s["weight"] for s in plan.values()]
    if (
        len(plan) != len(PLANS[number])
        or any(type(w) is not int or w <= 0 or w % 5 for w in weights)
        or sum(weights) != 100
    ):
        raise ValueError(f"Invalid stage weights for Frozen {number}")
    for name, spec in plan.items():
        if any(list(plan).index(dep) >= list(plan).index(name) for dep in spec.get("requires", ())):
            raise ValueError(f"Invalid dependency for {name}")
    return plan
