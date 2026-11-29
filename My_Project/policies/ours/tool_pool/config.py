"""Parameters used by the current Ours execution path."""
from copy import deepcopy
from pathlib import Path
from .storage import read_json

DEFAULTS = read_json(Path(__file__).with_name("defaults.json"))
PROTOCOL = DEFAULTS["protocol_id"]
DIRECTIONS = ("perception", "navigation", "manipulation", "motion", "recovery")


def resolve_config(value, dev_seeds):
    if len(set(dev_seeds)) != 12 or len(dev_seeds) != 12:
        raise ValueError("Ours uses the twelve development seeds")
    unknown = value.keys() - DEFAULTS.keys()
    if unknown:
        raise ValueError("unknown Ours parameters: " + ", ".join(sorted(unknown)))
    cfg = deepcopy(DEFAULTS)
    for key, entry in value.items():
        if key == "direction_round_allocation":
            if entry.keys() - cfg[key].keys():
                raise ValueError("unknown direction allocation parameter")
            cfg[key].update(entry)
        else:
            cfg[key] = entry
    if cfg["protocol_id"] != PROTOCOL:
        raise ValueError("this controller runs " + PROTOCOL)
    for key in ("task_batch_size", "max_outer_rounds", "agent_stage_seconds"):
        if type(cfg[key]) is not int or cfg[key] < 1:
            raise ValueError(key + " must be positive")
    for key, entry in cfg["direction_round_allocation"].items():
        if type(entry) not in (int, float) or not 0 <= entry <= 1:
            raise ValueError("invalid direction allocation parameter " + key)
    order = cfg["development_task_order"]
    if not isinstance(order, list) or len(order) != len(set(order)):
        raise ValueError("task order must contain distinct task IDs")
    return cfg
