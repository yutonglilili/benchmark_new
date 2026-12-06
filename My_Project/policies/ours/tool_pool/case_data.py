"""Pure published-case loading. No tool, critic or worker execution."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import NamedTuple
from public_codec import restore_public
from dependency_core import DependencyError

INPUTS = Path(__file__).resolve().parent

class CaseRead(NamedTuple):
    case: object
    api: object
    diagnostics: dict


def public_case(case):
    hidden = {"source", "refs", "inputs_ref", "context_ref", "references_ref", "snapshot_file", "case_ref", "source_ref"}
    return {key: value for key, value in case.items() if key not in hidden}


def read_json(path):
    from ours_storage import load_json
    return load_json(path)


def declared_path(name):
    """Resolve only a published declaration; never discover arbitrary input files."""
    relative = Path(name)
    path = INPUTS / relative
    if (relative.is_absolute() or ".." in relative.parts or path.is_symlink()
            or not path.resolve().is_relative_to(INPUTS.resolve()) or not path.is_file()):
        raise DependencyError("invalid or missing declared input: " + str(name))
    return path


def read_reference(ref):
    import hashlib
    data = declared_path(ref["file"]).read_bytes()
    if ref.get("sha256") and hashlib.sha256(data).hexdigest() != ref["sha256"]:
        raise DependencyError("published reference integrity failure: "+ref["file"])
    return json.loads(data)


def load_case(path, parameters=None):
    try:
        record = read_json(declared_path(path))
        case = dict(record, inputs=restore_public(read_reference(record["inputs_ref"])),
                    context=restore_public(read_reference(record["context_ref"])))
    except (OSError,ValueError,KeyError,TypeError) as exc:
        raise DependencyError("fixed case/payload could not be decoded: " + str(path)) from exc
    return CaseRead(SimpleNamespace(**public_case(case)), None, dict(case_file="inputs/" + path))


def load_prepared_case(problem_id, case_ref, critic_json=None):
    """Bind an A12 critic to its own frozen problem preview without an epoch."""
    if problem_id not in ("p01", "p02", "p03"):
        raise ValueError("problem_id must select p01..p03")
    from ours_storage import load_json
    from ours_delivery import normalize_critic
    from ours_critic_api import make_api
    from published_references import PublishedEvidence, resolve_published

    try:
        packet = read_json(INPUTS / "stage_context.json")
        if not isinstance(packet,dict):raise TypeError("stage context must be an object")
        prepared=read_json(INPUTS / "prepared" / problem_id / "bundle.json")
        if not isinstance(prepared,dict):raise TypeError("prepared bundle must be an object")
        packet = dict(packet, **{k:v for k,v in prepared.items() if k in ("preview", "input_schemas")})
        entries = [row for row in packet.get("preview", []) if row["case_ref"] == case_ref]
        profiles = read_json(INPUTS / packet["reference_profiles_file"])
        if not isinstance(profiles,dict):raise TypeError("reference profiles must be an object")
        if any(not isinstance(p,dict) or not {"semantic","frame","unit"}<=p.keys() for p in profiles.values()):
            raise TypeError("invalid fixed reference profile")
        primary_q, scene_binding = prepared["target"]["primary_Q"], packet.get("scene_entity_binding")
    except (OSError,ValueError,KeyError,TypeError) as exc:
        raise DependencyError("fixed stage/prepared/reference materials could not be loaded") from exc
    if len(entries) != 1:
        raise ValueError("preview case_ref must identify exactly one indexed case: " + case_ref)
    entry = entries[0]
    try:
        record = read_json(INPUTS / entry["file"])
        if not isinstance(record,dict):raise TypeError("preview case must be an object")
        case = load_case(entry["file"]).case
        facts = read_json(INPUTS / record["snapshot_file"]) if record.get("snapshot_file") else None
        if record.get("snapshot_file") and not isinstance(facts,dict):raise TypeError("snapshot must be an object")
        capture_id = record["capture_id"]
        execution_id = record["execution_id"]
        if facts is not None and (facts["execution_id"] != execution_id or facts["call_id"] != capture_id):
            raise DependencyError("preview snapshot execution/capture identity mismatch")
    except (OSError,ValueError,KeyError,TypeError) as exc:
        raise DependencyError("fixed preview materials could not be loaded") from exc
    critic_path = Path(critic_json or ("outputs/submission/problems/" + problem_id + "/critic.json"))
    if not critic_path.is_absolute():
        critic_path = INPUTS.parent / critic_path
    # These declarations are Agent drafts, not trusted packet data.
    config = normalize_critic(load_json(critic_path), profiles, primary_q, scene_binding)
    try:
        evidence = PublishedEvidence(facts, INPUTS)
        references = {spec["id"]: resolve_published(spec, case.context, evidence, capture_id, packet)
                      for spec in config["references"]}
    except (OSError,ValueError,KeyError) as exc:
        raise DependencyError("fixed snapshot/reference integrity failure") from exc
    assets = {}
    for ref in references.values():
        for name, path in ref.pop("asset_files", {}).items():
            if name in assets and Path(assets[name]).read_bytes() != Path(path).read_bytes():
                raise ValueError("incompatible historical models in one case")
            assets[name] = path
    for path in assets.values():
        folder = str(Path(path).parent)
        if folder not in sys.path:
            sys.path.insert(0, folder)
    decoded = restore_public(references)
    diagnostics = dict(case_ref=case_ref, case_file="inputs/"+entry["file"], config=config,
        references=references, assets=assets,
        unavailable={key: ref.get("reason", "unavailable") for key, ref in references.items() if not ref["available"]},
        snapshot_file="inputs/"+record["snapshot_file"] if record.get("snapshot_file") else None)
    return CaseRead(case, make_api(decoded, config["parameters"]), diagnostics)

