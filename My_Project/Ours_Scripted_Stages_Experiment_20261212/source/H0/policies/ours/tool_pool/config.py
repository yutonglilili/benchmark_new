"""Parameters used by the current Ours execution path."""
from copy import deepcopy
from pathlib import Path
from .storage import read_json

DEFAULTS = read_json(Path(__file__).with_name("defaults.json"))
PROTOCOL = DEFAULTS["protocol_id"]
from .delivery import DIRECTIONS, MIN_PROBLEMS, MAX_PROBLEMS, MAX_INNER_ROUNDS, NEW_CANDIDATES, MAX_PROGRAMS


def resolve_config(value, dev_seeds):
    if len(set(dev_seeds)) != 12 or len(dev_seeds) != 12:
        raise ValueError("Ours uses the twelve development seeds")
    unknown = value.keys() - DEFAULTS.keys()
    if unknown:
        raise ValueError("unknown Ours parameters: " + ", ".join(sorted(unknown)))
    cfg = deepcopy(DEFAULTS)
    cfg.update(value)
    if cfg['stage_workflow'] not in ('files', 'scripted_v1'):
        raise ValueError('stage_workflow must be files or scripted_v1')
    if cfg["protocol_id"] != PROTOCOL:
        raise ValueError("this controller runs " + PROTOCOL)
    for key in ("task_batch_size", "max_outer_rounds", "max_inner_rounds", "agent_stage_seconds"):
        if type(cfg[key]) is not int or cfg[key] < 1:
            raise ValueError(key + " must be positive")
    if cfg["max_inner_rounds"] > MAX_INNER_ROUNDS:
        raise ValueError("max_inner_rounds must be at most " + str(MAX_INNER_ROUNDS))
    order = cfg["development_task_order"]
    if not isinstance(order, list) or len(order) != len(set(order)):
        raise ValueError("task order must contain distinct task IDs")
    return cfg
