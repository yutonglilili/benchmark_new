"""Optional local checks over exactly the published stage files; no simulator.

Run: python inputs/self_test.py A2 outputs/submission
Import load_case, load_module and bind_recorded_reads for numerical checks.
Passing these structural checks does not prove algorithm or effect quality.
"""
import argparse
import importlib.util
import json
from pathlib import Path
import sys
from types import SimpleNamespace

from ours_delivery import critic_config, pool_proposal, python_entries, text_list
from ours_critic_api import make_api, effect_event
from ours_public_api import InputUnavailable, FROZEN_READS
from public_codec import restore_public

INPUTS = Path(__file__).resolve().parent
sys.path.insert(0, str(INPUTS / "dependencies"))


def read_json(path):
    return json.loads(Path(path).read_text())


def load_case(path, parameters=None):
    record = read_json(INPUTS / path)
    case = dict(record, inputs=restore_public(read_json(INPUTS / record["inputs_ref"]["file"])),
                context=restore_public(read_json(INPUTS / record["context_ref"]["file"])))
    refs = restore_public(read_json(INPUTS / record["references_ref"]["file"])) if "references_ref" in record else {}
    return SimpleNamespace(**case), make_api(refs, parameters or {})


def load_module(path):
    path = Path(path).resolve()
    spec = importlib.util.spec_from_file_location("self_test_" + path.stem, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def bind_recorded_reads(module, context):
    """Replay only the exact saved public read; actions cannot run here."""
    from copy import deepcopy
    from functools import partial
    from tool_runtime import same_value

    def replay(name, *args, **kwargs):
        if (name not in FROZEN_READS or name != context["operation"]
                or not same_value(list(args), context["args"])
                or not same_value(kwargs, context["kwargs"])):
            raise InputUnavailable("no matching public read at this capture: " + name)
        return deepcopy(context["observation"])

    packet = read_json(INPUTS / "stage_context.json")
    catalog = read_json(INPUTS / packet["formal_tools_file"])
    names = [entry["name"] for entry in catalog.values() if entry.get("locked")]
    public = SimpleNamespace(**{name: partial(replay, name) for name in names})
    for target in [module, *(m for n, m in list(sys.modules.items()) if n.startswith("tool_"))]:
        target.public = public
        for name in names:
            setattr(target, name, getattr(public, name))


def check(role, directory):
    directory = Path(directory)
    def obj(name):
        value = read_json(directory / name)
        if not isinstance(value, dict):
            raise ValueError(name + " must contain an object")
        return value
    if role == "A1":
        target = obj("target.json")
        if not target.get("defer"):
            if not isinstance(target.get("objective"), str):
                raise ValueError("objective must be text")
            text_list(target.get("context_operations"), "context_operations")
            python_entries((directory / "prepare_inputs.py").read_text(), ("prepare_inputs",))
    elif role == "A2":
        critic_config(obj("critic.json"))
        python_entries((directory / "critic.py").read_text(), ("evaluate", "check_effect"))
    elif role == "A3":
        for name in text_list(obj("submit.json").get("candidates"), "candidates"):
            python_entries((directory / name / "tool.py").read_text(), ("run",))
            if not isinstance(read_json(directory / name / "card.json"), dict):
                raise ValueError("card.json must contain an object")
    elif role == "A4":
        folders = [p for p in directory.iterdir() if p.is_dir()]
        if not folders:
            raise ValueError("no program folders")
        for folder in folders:
            python_entries((folder / "policy.py").read_text(), ("run_task",))
    elif role == "A5":
        return pool_proposal(obj("pool_update.json"))[1]
    return []


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("role", choices=["A1", "A2", "A3", "A4", "A5"])
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    print(json.dumps(dict(format_ok=True, warnings=check(args.role, args.directory))))
