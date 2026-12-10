"""Pure published-case loading. No tool, critic or worker execution."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import NamedTuple
if __package__:
    from ..runtime import restore_public
    from .dependency_core import DependencyError
    from .storage import load_json
else:
    from public_codec import restore_public
    from dependency_core import DependencyError
    from ours_storage import load_json

INPUTS = Path(__file__).resolve().parent

class CaseRead(NamedTuple):
    case: object
    api: object
    diagnostics: dict


if __package__:
    from .ours_public_api import public_context
else:
    from ours_public_api import public_context


def public_case(case):
    hidden = {"source", "refs", "inputs_ref", "context_ref", "references_ref", "snapshot_file", "case_ref", "source_ref", "binding_manifest", "source_context_refs"}
    return {key: public_context(value) if key == "context" else value
            for key, value in case.items() if key not in hidden}


def read_json(path):
    return load_json(path)


def declared_path(name, *, inputs_root=None):
    """Resolve only a published declaration; never discover arbitrary input files."""
    relative = Path(name)
    root = Path(inputs_root) if inputs_root is not None else INPUTS
    path = root / relative
    if (relative.is_absolute() or ".." in relative.parts or path.is_symlink()
            or not path.resolve().is_relative_to(root.resolve()) or any(p.is_symlink() for p in (path,*path.parents) if p.is_relative_to(root)) or not path.is_file()):
        raise DependencyError("invalid or missing declared input: " + str(name))
    return path


def read_reference(ref, *, inputs_root=None):
    import hashlib
    data = declared_path(ref["file"], inputs_root=inputs_root).read_bytes()
    if ref.get("sha256") and hashlib.sha256(data).hexdigest() != ref["sha256"]:
        raise DependencyError("published reference integrity failure: "+ref["file"])
    return json.loads(data)


def load_case(path, parameters=None, *, inputs_root=None):
    try:
        record = read_json(declared_path(path, inputs_root=inputs_root))
        case = dict(record, inputs=restore_public(read_reference(record["inputs_ref"], inputs_root=inputs_root)),
                    context=restore_public(read_reference(record["context_ref"], inputs_root=inputs_root)))
    except (OSError,ValueError,KeyError,TypeError) as exc:
        raise DependencyError("fixed case/payload could not be decoded: " + str(path)) from exc
    return CaseRead(SimpleNamespace(**public_case(case)), None, dict(case_file="inputs/" + path))


def prepared_bundle(inputs_root, problem_id=None):
    """The public alias must match this issued goal and current flat draft."""
    root=Path(inputs_root)
    problem=read_json(declared_path('problem.json',inputs_root=root))
    if problem_id not in (None,problem['id']):
        raise ValueError('problem differs from issued A1 goal')
    bundle=read_json(declared_path('prepared/'+problem['id']+'/bundle.json',inputs_root=root))
    submission=root.parent/'outputs/submission'
    target=submission/'target.json';preparer=submission/'prepare_inputs.py'
    if any(p.is_symlink() for p in (target,preparer,submission,submission.parent)):
        raise ValueError('indirect evaluation draft')
    import hashlib
    current=read_json(target)
    if (bundle['problem']!=problem or
            {k:v for k,v in current.items() if k not in ('Q','primary_Q','target_id')} !=
            {k:v for k,v in bundle['target'].items() if k not in ('Q','primary_Q','target_id')} or
            hashlib.sha256(preparer.read_bytes()).hexdigest()!=bundle['prepare_sha256']):
        raise ValueError('preparation_stale: current target/preparer differs from published preparation')
    return bundle


def load_prepared_case(problem_id, case_ref, critic_json=None, *, inputs_root=None,
                       include_reference_diagnostics=True, make_critic_api=True):
    """Bind an A2 critic to its own frozen problem preview without an epoch."""
    if problem_id not in ("p01", "p02", "p03"):
        raise ValueError("problem_id must select p01..p03")
    if __package__:
        from .delivery import normalize_critic
        from .ours_critic_api import make_api
        from .published_references import PublishedEvidence, resolve_published
    else:
        from ours_delivery import normalize_critic
        from ours_critic_api import make_api
        from published_references import PublishedEvidence, resolve_published
    root = Path(inputs_root) if inputs_root is not None else INPUTS
    problem = read_json(root / "problem.json")
    if problem["id"] != problem_id:
        raise ValueError("problem differs from issued A1 goal")
    def declared(name):return declared_path(name,inputs_root=root)

    try:
        packet = read_json(declared("stage_context.json"))
        if not isinstance(packet,dict):raise TypeError("stage context must be an object")
        prepared=prepared_bundle(root,problem_id)
        if not isinstance(prepared,dict):raise TypeError("prepared bundle must be an object")
        packet = dict(packet, **{k:v for k,v in prepared.items() if k in ("preview", "input_schemas")})
        entries = [row for row in packet.get("preview", []) if row["case_ref"] == case_ref]
        profiles = read_json(declared(packet["reference_profiles_file"]))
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
        record = read_json(declared(entry["file"]))
        if not isinstance(record,dict):raise TypeError("preview case must be an object")
        case = load_case(entry["file"],inputs_root=root).case
        facts = read_json(declared(record["snapshot_file"])) if record.get("snapshot_file") else None
        if record.get("snapshot_file") and not isinstance(facts,dict):raise TypeError("snapshot must be an object")
        capture_id = record["capture_id"]
        execution_id = record["execution_id"]
        if facts is not None and (facts["execution_id"] != execution_id or facts["call_id"] != capture_id):
            raise DependencyError("preview snapshot execution/capture identity mismatch")
    except (OSError,ValueError,KeyError,TypeError) as exc:
        raise DependencyError("fixed preview materials could not be loaded") from exc
    diagnostics = dict(case_ref=case_ref, case_file="inputs/"+entry["file"],
        preparation_contract=prepared["preparation_contract"], preparation_version=prepared["version"],
        snapshot_file="inputs/"+record["snapshot_file"] if record.get("snapshot_file") else None)
    if not include_reference_diagnostics:
        return CaseRead(case,None,diagnostics)
    critic_path = Path(critic_json or ("outputs/submission/critic.json"))
    if not critic_path.is_absolute():
        critic_path = root.parent / critic_path
    # A native Host read must not follow a model-created draft symlink.
    if any(p.is_symlink() for p in (critic_path,*critic_path.parents)
                                  if p.is_relative_to(root.parent)):
        raise DependencyError("indirect critic draft path")
    # These declarations are Agent drafts, not trusted packet data.
    if not make_critic_api and not critic_path.exists():
        return CaseRead(case,None,dict(diagnostics,reference_diagnostics=dict(status="not_configured")))
    try:
        config = normalize_critic(load_json(critic_path), profiles, primary_q, scene_binding)
    except (ValueError,TypeError,KeyError) as exc:
        if make_critic_api:raise
        return CaseRead(case,None,dict(diagnostics,reference_diagnostics=dict(status="invalid_configuration",error=str(exc))))
    try:
        evidence = PublishedEvidence(facts, root)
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
    for path in assets.values() if make_critic_api else ():
        folder = str(Path(path).parent)
        if folder not in sys.path:
            sys.path.insert(0, folder)
    decoded = restore_public(references)
    diagnostics = dict(diagnostics, config=config, reference_diagnostics=dict(status="available"),
        references=references, assets=assets,
        unavailable={key: ref.get("reason", "unavailable") for key, ref in references.items() if not ref["available"]},
        snapshot_file="inputs/"+record["snapshot_file"] if record.get("snapshot_file") else None)
    return CaseRead(case, make_api(decoded, config["parameters"]) if make_critic_api else None, diagnostics)

