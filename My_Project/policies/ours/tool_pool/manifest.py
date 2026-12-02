"""Freeze the actual Fix, public API, dependency and native execution identities."""

import json
from pathlib import Path
import subprocess

from .native import sha_file
from .storage import identity, publish_bytes, read_json


def deployment_facts(python):
    program = """import importlib.metadata as m,json,platform,sys
versions={d.metadata.get('Name','').lower():d.version for d in m.distributions() if d.metadata.get('Name')}
print(json.dumps({'dependencies':versions,'environment':{'python':sys.version,'platform':platform.platform()},
 'simulator':{k:v for k,v in versions.items() if k.startswith('isaacsim')}}))"""
    result = subprocess.run([str(python), "-B", "-c", program], check=True, capture_output=True, text=True)
    facts = json.loads(result.stdout)
    if not facts["simulator"]:
        raise ValueError("deployment environment has no verifiable Isaac Sim package versions")
    return facts


def frozen_fix(initial):
    """Resolve imported local Python modules from the source Fix's frozen public import directory."""
    import ast
    from importlib.util import resolve_name

    info = {"path": str(initial), "sha256": sha_file(initial), "public_files": {}}
    sidecar = initial.with_name(initial.name + ".context.json")
    if not sidecar.exists():
        return info
    context = read_json(sidecar)
    directory = Path(context["import_directory"]).resolve(strict=True)
    workspace = Path(context["working_directory"]).resolve(strict=True)
    if not directory.is_relative_to(workspace):
        raise ValueError("Fix import directory outside the frozen workspace")
    pending = [(initial, "")]
    while pending:
        source, package = pending.pop()
        imports = set()
        for n in ast.walk(ast.parse(source.read_bytes())):
            if isinstance(n, ast.Import):
                imports.update(a.name for a in n.names)
            elif isinstance(n, ast.ImportFrom):
                base = resolve_name("." * n.level + (n.module or ""), package) if n.level else n.module
                imports.add(base)
                imports.update(base + "." + a.name for a in n.names if a.name != "*")
        for module in sorted(imports):
            parts = module.split(".")
            for depth in range(1, len(parts) + 1):
                prefix = parts[:depth]
                rel = Path(*prefix) / "__init__.py"
                if not (directory / rel).is_file():
                    rel = Path(*prefix).with_suffix(".py")
                local = directory / rel
                if not local.is_file() or str(rel) in info["public_files"]:
                    continue
                if not local.resolve().is_relative_to(workspace):
                    raise ValueError("Fix imports a module outside its public snapshot")
                info["public_files"][str(rel)] = {"path": str(local), "sha256": sha_file(local)}
                pending.append((local, ".".join(prefix if rel.name == "__init__.py" else prefix[:-1])))
    return info


def current_task_inputs(task):
    from robolab.benchmark.unified import ROOT, verify_current_tasks

    verify_current_tasks([task])
    paths = {key: (ROOT / task[key]).resolve(strict=True) for key in ("task_file", "seed_file", "scene_usd")}
    return {key: {"path": str(path), "sha256": sha_file(path)} for key, path in paths.items()}


def _selected_fix_program(run, source_id):
    if read_json(run / "aspire/state.json")["tasks"].get(source_id, {}).get("fix") != "complete":
        raise ValueError("initial Fix is not a completed frozen source task: " + source_id)
    path = run / "aspire/tasks" / source_id / "development/fix_code.py"
    if path.is_symlink() or not path.is_file():
        raise ValueError("missing regular completed Fix: " + str(path))
    final_replay = read_json(path.with_name("fix-development.json"))["candidates"]
    if len(final_replay) != 1 or final_replay[0]["code_sha256"] != sha_file(path):
        raise ValueError("Fix code differs from the final ASPIRE Fix replay: " + source_id)
    return path


def import_fix(config, task, run, directory):
    source_id = task.get("source_task_id", task["task_id"])
    source = frozen_fix(_selected_fix_program(run, source_id))
    initial = publish_bytes(directory / "fix_code.py", Path(source["path"]).read_bytes())
    manifest = make_task_manifest(config, task, initial)
    manifest["initial"]["public_files"] = {
        name: dict(path=str(publish_bytes(directory / "public" / name, Path(spec["path"]).read_bytes())),
                   sha256=spec["sha256"])
        for name, spec in source["public_files"].items()
    }
    manifest["fix_source"] = dict(run=str(run), task=source_id, program=source,
                                  source_inputs=read_json(run / "resolved.json")["task_assets"][source_id])
    return manifest


def public_tool_catalog(tool_ids=None):
    """Build the initial stage-facing API catalog from shared interface contracts."""
    from robolab.agent_tools import create_default_registry
    from robolab.benchmark.unified import ROOT

    registry = create_default_registry()
    contracts = read_json(ROOT / "configs/agent_tools/contracts/lift2_tool_contract.json")["tools"]
    interface_fields = {
        "parameters", "returns", "quaternion", "frame", "units", "joint_order", "index_ranges",
        "defaults", "bounds", "constraints", "failure", "failure_semantics", "low_score",
        "no_graspnet_result", "alternative_candidates", "mask", "geometry_scope", "stable_fields",
        "object_name", "success", "field_scope", "result_fields", "map_image_geometry", "destination",
        "rooms", "streams", "artifacts", "coverage", "scope", "offset_translation",
        "pregrasp_distance_bounds_m", "graspnet_top_k_bounds", "grasp_depth_adjustment_bounds_m",
    }
    entries = []
    selected = sorted(registry.ids) if tool_ids is None else tool_ids
    for tid in selected:
        spec = registry.definition(tid).spec
        contract = {k: v for k, v in contracts[spec.public_name].items() if k in interface_fields}
        if spec.public_name == "get_object_pose":
            contract["return_geometry"] = "World position (3,), WXYZ quaternion (4,), optional extent (3,), world points (N,3), OBB. Lengths in metres."
        elif spec.public_name == "get_navigation_pose":
            contract["input_geometry"] = "Both arguments are segmented world-frame point clouds, each shaped (N,3), in metres."
        entries.append(dict(tool_id=tid, name=spec.public_name, signature=spec.python_signature,
                            side_effect=spec.side_effect, contract=contract))
    return entries


def physical_checksums(config):
    from robolab.benchmark.unified import ROOT
    from robolab.benchmark.model_runtime import NATIVE_LS_SOURCES

    physical_sources = {}
    for name, digest in config["source_sha256"].items():
        if name.startswith(
            (
                "robolab/agent_tools/",
                "robolab/core/",
                "robolab/robots/",
                "robolab/services/",
                "robolab/eval/",
                "robolab/registrations/",
                "policies/ours/privileged/",
                "policies/ASPIRE/aspire/sim/cap/",
            )
        ) or name in {
            *NATIVE_LS_SOURCES,
            "robolab/benchmark/aspire_execution.py",
            "robolab/benchmark/readonly_evidence.py",
            "robolab/benchmark/landlock_exec.py",
            "robolab/benchmark/policy_execution.py",
            "policies/ours_family/execution.py",
            "policies/ours/resident.py",
            "policies/ours/runtime.py",
            "policies/ours/inner/evidence.py",
            "policies/ours/inner/measurements.py",
            "policies/ours/tool_pool/native.py",
            "policies/ours/tool_pool/monitor.py",
            "policies/ours/tool_pool/runtime_public.py",
            "policies/ours/tool_pool/facts.py",
            "policies/ours/tool_pool/checksums.py",
            "policies/ours/tool_pool/historical_ik.py",
            "policies/ours/tool_pool/robot_job.py",
            "policies/ours/tool_pool/resident_slots.py",
            "policies/ours/tool_pool/context_index.py",
            "policies/aspire_family/persistent_evaluate.py",
            "policies/aspire_family/evaluate.py",
            "configs/agent_tools/lift2_curobo.yaml",
            "policies/capx_family/lift2_capx.yaml",
            "policies/ASPIRE/aspire/sim/env_configs/lift2/lift2_agent.yaml",
        }:
            physical_sources[name] = digest
    scorer = {
        name: digest
        for name, digest in config["source_sha256"].items()
        if name.startswith(("robolab/eval/", "robolab/tasks/"))
    }
    for name, expected in (physical_sources | scorer).items():
        if sha_file(ROOT / name) != expected:
            raise ValueError("resolved physical source changed: " + name)
    return physical_sources, scorer


def make_task_manifest(config, task, initial_file):
    from robolab.benchmark.unified import ROOT
    from robolab.agent_tools import (
        read_literal_agent_tools,
        read_literal_task_instruction,
    )

    from .task_assets import asset_spec

    task_inputs = current_task_inputs(task)
    initial = Path(initial_file)
    if initial.is_symlink() or not initial.is_file():
        raise ValueError("initial Fix must be a regular completed program")
    initial = initial.resolve(strict=True)
    facts = deployment_facts(config["deployment"]["python"])
    seeds = read_json(ROOT / task["seed_file"])
    if "base_scene_sha256" in seeds and seeds["base_scene_sha256"] != task_inputs["scene_usd"]["sha256"]:
        raise ValueError("selected base scene differs from its seed manifest")
    assets = {}
    for name in (task["scene_usd"], task["seed_file"]):
        assets[name] = sha_file(ROOT / name)
    for seed in seeds["seeds"]:
        path = ROOT / seed["scene_usd"]
        actual = sha_file(path)
        if actual != seed["scene_sha256"]:
            raise ValueError("seed scene differs from the original seed manifest")
        assets[seed["scene_usd"]] = actual
    # Freeze the task's standalone assets and their registered dependencies.
    from .task_assets import task_asset_files
    for name in task_asset_files(task.get("source_task_id", task["task_id"])):
        assets["assets/" + name] = sha_file(ROOT / "assets" / name)
    apis = public_tool_catalog(read_literal_agent_tools(ROOT / task["task_file"]))
    physical_sources, scorer = physical_checksums(config)
    return {
        "task_id": task["task_id"],
        "task_inputs": task_inputs,
        "dev_seeds": config["seeds"]["development"],
        "initial": frozen_fix(initial),
        "public_api": apis,
        "task_instruction": read_literal_task_instruction(ROOT / task["task_file"], "default"),
        "dependency_lock": facts["dependencies"],
        "dependency_lock_hash": identity(facts["dependencies"]),
        "environment_version": identity(facts["environment"]),
        "simulator_version": facts["simulator"],
        "assets_hash": identity(assets),
        "asset_checksums": assets,
        "agent_assets": asset_spec(task.get("source_task_id", task["task_id"]), assets),
        "public_runtime_hash": identity(physical_sources),
        "runtime_source_checksums": physical_sources,
        "scorer_source_checksums": scorer,
        "scorer_version": identity(scorer),
        "execution_rng_policy": {
            "seed_source": "native_seed_manifest",
            "seed_manifest_sha256": task_inputs["seed_file"]["sha256"],
        },
        "execution_config_hash": native_config_hash(config, task, "ours_development"),
        "execution_protocol_hash": identity(
            {
                "protocol": "public_native_resident_trial_ownership_v3",
                "trusted_terminal": "native_single_trial_v1",
                "selection_attempt": "earliest_trusted_attempt_v1",
                "execution_seconds": config["runtime"]["execution_seconds"][task["tier"]],
            }
        ),
    }


def native_config_hash(config, task, phase):
    from robolab.benchmark.unified import ROOT

    return identity(
        {
            "execution_seconds": config["runtime"]["execution_seconds"][task["tier"]],
            "evaluation_mode": config["runtime"]["evaluation_mode"],
            "record_agent_evidence": config["runtime"]["record_agent_evidence"],
            "record_video": bool(config["runtime"]["record_video"] and phase == "ours_heldout"),
            "capture_privileged_facts": phase == "ours_development",
            "services": config["services"],
            "services_config": sha_file(ROOT / config["services"]["config"]),
        }
    )


def verify_task_manifest(manifest, config, task):
    if manifest["task_id"] != task["task_id"] or manifest["dev_seeds"] != config["seeds"]["development"]:
        raise RuntimeError("task or development cohort changed")
    if manifest["task_inputs"] != current_task_inputs(task):
        raise RuntimeError("frozen task inputs changed")
    for spec in (manifest["initial"], *manifest["initial"].get("public_files", {}).values()):
        if sha_file(spec["path"]) != spec["sha256"]:
            raise RuntimeError("frozen Fix source changed: " + spec["path"])
    for path, digest in (manifest["runtime_source_checksums"] | manifest["scorer_source_checksums"]).items():
        from robolab.benchmark.unified import ROOT
        if sha_file(ROOT / path) != digest:
            raise RuntimeError("physical execution source changed: " + path)
    for name, digest in manifest["asset_checksums"].items():
        if sha_file(ROOT / name) != digest:
            raise RuntimeError("task asset changed: " + name)


def refresh_execution_manifest(manifest, config, task):
    """Keep frozen task/Fix/scorer inputs while stamping the current repaired executor."""
    sources, _ = physical_checksums(config)
    facts = deployment_facts(config["deployment"]["python"])
    current = dict(manifest, runtime_source_checksums=sources, public_runtime_hash=identity(sources),
        dependency_lock=facts["dependencies"], dependency_lock_hash=identity(facts["dependencies"]),
        environment_version=identity(facts["environment"]), simulator_version=facts["simulator"],
        execution_config_hash=native_config_hash(config, task, "ours_development"))
    verify_task_manifest(current, config, task)
    return current
