from copy import deepcopy
from fractions import Fraction
from pathlib import Path
from .storage import read_json

DEFAULTS = read_json(Path(__file__).with_name("defaults.json"))
PROTOCOL = DEFAULTS["protocol_id"]
DIRECTIONS = tuple(DEFAULTS["Q_values"])


def resolve_config(value, dev_seeds):
    if len(set(dev_seeds)) != 12 or len(dev_seeds) != 12 or any(type(s) != int for s in dev_seeds):
        raise ValueError("tool-pool development requires 12 distinct integer seeds")
    cfg = deepcopy(DEFAULTS)
    # These are experiment inputs. Method constants cannot silently drift between runs.
    configurable = {"pool_scope_id", "development_task_order", "sampling_seed", "direction_round_allocation"}
    for k, v in value.items():
        if k not in cfg or (k not in configurable and cfg[k] != v):
            raise ValueError(f"unsupported tool-pool setting {k}={v!r}")
        if k == "direction_round_allocation":
            limits = {
                "low_failure_rate",
                "high_failure_rate",
                "min_known_coverage",
                "min_known_seed_fraction",
            }
            for key, entry in v.items():
                if key not in cfg[k] or key not in limits and entry != cfg[k][key]:
                    raise ValueError(f"invalid round allocation: {key}")
                cfg[k][key] = entry
        else:
            cfg[k] = v
    a = cfg["direction_round_allocation"]
    low, high, coverage, seeds = [
        Fraction(str(a[k]))
        for k in ("low_failure_rate", "high_failure_rate", "min_known_coverage", "min_known_seed_fraction")
    ]
    if not (0 <= low < high <= 1 and 0 < coverage <= 1 and 0 < seeds <= 1):
        raise ValueError("invalid direction thresholds")
    if not isinstance(cfg["pool_scope_id"], str) or not cfg["pool_scope_id"].strip():
        raise ValueError("empty pool scope")
    if type(cfg["sampling_seed"]) != int:
        raise ValueError("sampling_seed must be an integer")
    # An unspecified order is filled from the selected task manifest before publication.
    if "development_task_order" not in value:
        cfg["development_task_order"] = []
    order = cfg["development_task_order"]
    if not isinstance(order, list) or any(not isinstance(t, str) for t in order) or len(order) != len(set(order)):
        raise ValueError("invalid task order")
    return cfg
