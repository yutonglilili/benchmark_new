"""Stateless batch reader for this stage's registered facts and real cases.

CLI: python inputs/packet_reader.py --sections objective results tools
     python inputs/packet_reader.py --cases case_01 case_02 [--problem-id p01]
Full arrays require --full. No arbitrary file paths, Q expansion or host reads.
"""
import argparse
import json
from pathlib import Path
from typing import NamedTuple

INPUTS = Path(__file__).resolve().parent


class CaseRead(NamedTuple):
    case: object
    api: object
    diagnostics: dict


def read_case(case_id, *, problem_id=None, critic_json=None):
    from self_test import load_case, load_prepared_case
    packet = json.loads((INPUTS / "stage_context.json").read_text())
    role = json.loads((INPUTS / "task_packet.json").read_text())["role"]
    if problem_id is not None:
        if role != "A12":
            raise ValueError("only A12 can select a prepared problem")
        return load_prepared_case(problem_id, case_id, critic_json)
    if role != "A3":
        raise ValueError("only A3 has a frozen case index; A12 needs problem_id")
    rows = packet.get("cases", [])
    entries = [r for r in rows if case_id in (r["case_id"], r["case_ref"])]
    if len(entries) != 1:
        raise ValueError("case ID is not registered in this stage")
    return load_case(entries[0]["file"])


def compact(value, *, full=False):
    import numpy as np
    if isinstance(value, np.ndarray):
        if full:
            from public_codec import encode
            return encode(value)
        result = dict(type="ndarray", dtype=str(value.dtype), shape=list(value.shape), sample=value.flat[:6].tolist())
        if value.size and value.dtype.kind in "biuf":
            finite = value[np.isfinite(value)]
            result.update(finite_count=int(finite.size), minimum=finite.min().item() if finite.size else None,
                          maximum=finite.max().item() if finite.size else None)
        return result
    if isinstance(value, dict):
        return {k:compact(v, full=full) for k,v in value.items()}
    if isinstance(value, (tuple, list)):
        if full or len(value) <= 8:
            return [compact(v, full=full) for v in value]
        return dict(type=type(value).__name__, length=len(value), sample=[compact(v) for v in value[:4]])
    return value


def read_sections(names, fields=None):
    packet = json.loads((INPUTS / "task_packet.json").read_text())
    result = {}
    for name in names:
        if name not in packet["facts"]:
            raise ValueError("unregistered section: " + name)
        row = packet["facts"][name]
        if fields:
            value = row["value"]
            if not isinstance(value, dict) or set(fields) - value.keys():
                raise ValueError("missing required field in " + name)
            row = dict(row, value={k:value[k] for k in fields})
        result[name] = row
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sections", nargs="+", default=[])
    parser.add_argument("--fields", nargs="+")
    parser.add_argument("--cases", nargs="+", default=[])
    parser.add_argument("--problem-id", choices=["p01", "p02", "p03"])
    parser.add_argument("--full", action="store_true")
    args = parser.parse_args()
    result = dict(sections=read_sections(args.sections, args.fields), cases=[])
    for name in args.cases:
        loaded = read_case(name, problem_id=args.problem_id)
        result["cases"].append(dict(id=name, case=compact(vars(loaded.case), full=args.full),
                                    diagnostics=compact(loaded.diagnostics, full=args.full)))
    print(json.dumps(result, ensure_ascii=False, allow_nan=False))
