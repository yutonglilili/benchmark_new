"""Freeze the actual Fix, public API, dependency and native execution identities."""

import json
from pathlib import Path
import subprocess

from .native import sha_file
from .storage import identity, read_json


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


def make_task_manifest(config, task, initial_file):
    from robolab.benchmark.unified import ROOT
    from robolab.agent_tools import (
        create_default_registry,
        read_literal_agent_tools,
        read_literal_task_instruction,
    )

    initial = Path(initial_file).resolve(strict=True)
    if initial.is_symlink() or not initial.is_file():
        raise ValueError("initial Fix must be a regular completed program")
    facts = deployment_facts(config["deployment"]["python"])
    seeds = read_json(ROOT / task["seed_file"])
    assets = {}
    for name in (task["scene_usd"], task["seed_file"]):
        assets[name] = sha_file(ROOT / name)
    for seed in seeds["seeds"]:
        path = ROOT / seed["scene_usd"]
        actual = sha_file(path)
        if actual != seed["scene_sha256"]:
            raise ValueError("seed scene differs from the original seed manifest")
        assets[seed["scene_usd"]] = actual
    # Freeze the shared asset trees as well as the seed layers. Absolute USD
    # references can point outside the per-task scene folder. No asset metadata
    # or held-out state is supplied to generative stages.
    for path in sorted((ROOT / "assets").rglob("*")):
        if path.is_file():
            assets[str(path.relative_to(ROOT))] = sha_file(path)
    registry = create_default_registry()
    contract = read_json(ROOT / "configs/agent_tools/contracts/lift2_tool_contract.json")
    apis = []
    for tid in read_literal_agent_tools(ROOT / task["task_file"]):
        spec = registry.definition(tid).spec
        apis.append(
            {
                "tool_id": tid,
                "name": spec.public_name,
                "signature": spec.python_signature,
                "summary": spec.summary,
                "contract": contract["tools"][spec.public_name],
            }
        )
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
            "robolab/benchmark/aspire_execution.py",
            "robolab/benchmark/readonly_evidence.py",
            "robolab/benchmark/landlock_exec.py",
            "robolab/benchmark/policy_execution.py",
            "policies/ours_family/execution.py",
            "policies/ours/resident.py",
            "policies/ours/runtime.py",
            "policies/ours/inner/evidence.py",
            "policies/ours/tool_pool/native.py",
            "policies/ours/tool_pool/monitor.py",
            "policies/ours/tool_pool/runtime_public.py",
            "policies/ours/tool_pool/facts.py",
            "policies/ours/tool_pool/historical_ik.py",
            "policies/ours/tool_pool/robot_job.py",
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
    return {
        "task_id": task["task_id"],
        "dev_seeds": config["seeds"]["development"],
        "initial": frozen_fix(initial),
        "public_api": apis,
        "task_instruction": read_literal_task_instruction(ROOT / task["task_file"], "default"),
        "thresholds": task.get("thresholds", {}),
        "coverage_profiles": task.get("coverage_profiles", {}),
        "dependency_lock": facts["dependencies"],
        "dependency_lock_hash": identity(facts["dependencies"]),
        "environment_version": identity(facts["environment"]),
        "simulator_version": facts["simulator"],
        "assets_hash": identity(assets),
        "asset_checksums": assets,
        "public_runtime_hash": identity(physical_sources),
        "runtime_source_checksums": physical_sources,
        "scorer_source_checksums": scorer,
        "scorer_version": identity(scorer),
        "execution_rng_policy": {
            "seed_source": "native_seed_manifest",
            "seed_manifest_sha256": sha_file(ROOT / task["seed_file"]),
        },
        "execution_config_hash": native_config_hash(config, task, "ours_development"),
        "execution_protocol_hash": identity(
            {
                "protocol": "public_native_active_policy_v1",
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
    """Verify current physical inputs before any cached trial can be reused."""
    from robolab.benchmark.unified import ROOT

    if manifest["task_id"] != task["task_id"] or manifest["dev_seeds"] != config["seeds"]["development"]:
        raise ValueError("frozen task or development cohort changed")
    for field, digest_field in (
        ("asset_checksums", "assets_hash"),
        ("runtime_source_checksums", "public_runtime_hash"),
        ("scorer_source_checksums", "scorer_version"),
    ):
        recorded = manifest[field]
        if not recorded or identity(recorded) != manifest[digest_field]:
            raise ValueError("manifest lacks complete original physical identities: " + field)
        for name, checksum in recorded.items():
            path = ROOT / name
            if not path.is_file() or sha_file(path) != checksum:
                raise ValueError("physical execution input changed; use a new experiment: " + name)
    facts = deployment_facts(config["deployment"]["python"])
    if (
        identity(facts["dependencies"]) != manifest["dependency_lock_hash"]
        or facts["dependencies"] != manifest["dependency_lock"]
        or identity(facts["environment"]) != manifest["environment_version"]
        or facts["simulator"] != manifest["simulator_version"]
    ):
        raise ValueError("deployment dependency, simulator or environment identity changed")
    if native_config_hash(config, task, "ours_development") != manifest["execution_config_hash"]:
        raise ValueError("native execution configuration changed; use a new experiment")
