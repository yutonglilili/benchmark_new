"""Registration and strict identity checks for the skill series."""

import os
import subprocess
import json
from pathlib import Path
import yaml

from .unified import ROOT, resolve, capx_protocol
from .skill_evidence import read, key, template, version, digest, snapshot
from robolab.agent_tools.task_file import read_literal_agent_tools, read_literal_task_instruction

PRESETS = {
    "single": ("aspire24_single_skill_deepseek_v4_1_flash_20261110", "single_skill_tasks", "task", 1, 24, 4),
    "combo": ("aspire10_combo_deepseek_v4_1_flash_20261112", "combo_tasks", "combo", 25, 34, 3),
    "frozen": ("frozen_eval", "frozen_tasks", "frozen", 35, 64, 4),
}
UNITS = ("single", "combo", "frozen-none", "frozen-aspire", "frozen-ours")
# The formal Aspire frozen replay covers the first half of the published
# held-out cohort. The full 25--48 cohort remains the default for direct
# CAP-X callers and regression tests.
FORMAL_FROZEN_EVALUATION_SEEDS = tuple(range(25, 37))
PROTOCOL = dict(
    schema_version=1,
    display_chars=8192,
    retrieval="unique-english-intersection-v1",
    conditions=["none", "aspire", "ours"],
    units=list(UNITS),
)


class Pending(RuntimeError):
    pass


def preset(suite):
    return ROOT / "configs/benchmark" / (PRESETS[suite][0] + ".yaml")


def output(root, unit):
    return root / unit if unit in PRESETS else root / "frozen" / unit.split("-")[1]


def config(suite, evaluation_seeds=None):
    return resolve(
        preset(suite),
        "capx" if suite == "frozen" else "aspire",
        evaluation_seeds=evaluation_seeds,
    )


def series_configs():
    """Resolve exactly the configurations used by the registered series."""
    return {
        suite: config(
            suite,
            FORMAL_FROZEN_EVALUATION_SEEDS if suite == "frozen" else None,
        )
        for suite in PRESETS
    }


def protocol(c, suite):
    _, catalog, prefix, start, end, slots = PRESETS[suite]
    frozen = suite == "frozen"
    ids = [f"{prefix}_{i:02}" for i in range(start, end + 1)]
    runtime = c["runtime"]
    model = c["model"]
    seeds = dict(
        development=[] if frozen else list(range(1, 13)),
        validation=[] if frozen else list(range(13, 25)),
        evaluation=list(c["seeds"]["evaluation"] if frozen else range(25, 49)),
    )
    path = f"configs/benchmark/{catalog}.yaml"
    doc = yaml.safe_load((ROOT / path).read_text())
    if (
        c["tasks"] != path
        or doc["tasks"] != c["selected_tasks"]
        or doc.get("evaluation_only", False) != frozen
        or [t["task_id"] for t in c["selected_tasks"]] != ids
        or c["seeds"] != seeds
        or "initial_skills" in c
        or c["architecture"] != ("capx" if frozen else "aspire")
        or len(runtime["gpu_groups"]) != slots
        or runtime["workers_per_task"] != 4
        or runtime["execution_seconds"]["single_skill"] != 300
        or runtime["execution_seconds"]["composed_skill"] != 600
        or (model.get("profile"), model["provider"], model["name"])
        != ("codex_deepseek", "codex_cli", "deepseek-flash")
    ):
        raise ValueError("Wrong series configuration: " + suite)
    if frozen and c["seeds"]["evaluation"] not in (
        list(range(25, 49)),
        list(FORMAL_FROZEN_EVALUATION_SEEDS),
    ):
        raise ValueError("Unsupported frozen evaluation seed cohort")
    from .model_runtime import resolve_model

    if model != resolve_model({"profile": "codex_deepseek"}):
        raise ValueError("Unexpected model override")
    if frozen:
        if any(
            set(read_literal_agent_tools(ROOT / t["task_file"])) & {"list_skills", "call_skill", "read_skill"}
            for t in c["selected_tasks"]
        ):
            raise ValueError("Skill interface conflict")
        if c["capx"] != capx_protocol(c["selected_tasks"][0]["task_file"]) or c["capx"] != dict(
            model_request_seconds=200,
            trial_timeout_seconds=3600,
            composed_skill_trial_timeout_seconds=3600,
            max_rounds=10,
            trial_attempts=1,
            parallel_samples=1,
            synthesis=False,
            image_differencing=False,
            visual_feedback=True,
            feedback_cameras=["head_camera", "left_wrist_camera", "right_wrist_camera"],
        ):
            raise ValueError("Unexpected Frozen budget")
    elif any(
        c["aspire"].get(k) != v
        for k, v in dict(independent_fix=True, fix_rounds=2, candidates=8, generations=5).items()
    ):
        raise ValueError("Unexpected ASPIRE search settings")
    return dict(
        model=model,
        method=c["capx"] if frozen else c["aspire"],
        seeds=seeds,
        task_order=ids,
        slots=slots,
        runtime={
            k: v
            for k, v in runtime.items()
            if k not in ("gpu_groups", "reserved_gpu_ids", "navigation_cache_seed_dir")
        },
        services_sha256=digest(ROOT / c["services"]["config"]),
        sources=c["source_sha256"],
        tasks=c["task_assets"],
        catalog=digest(ROOT / path),
    )


def assets(c):
    from .seed_manifest import load_seed_manifest

    out = {}
    for t in c["selected_tasks"]:
        seed = load_seed_manifest(ROOT / t["seed_file"])
        path = ROOT / t["task_file"]
        base = ROOT / t["scene_usd"]
        if (
            Path(seed["base_scene_usd"]) != Path(t["scene_usd"])
            or digest(base) != seed["base_scene_sha256"]
            or seed["task_name"].lower() != path.stem.lower()
        ):
            raise ValueError(f"Wrong base scene: {path}")
        expected = sum((c["seeds"][k] for k in ("development", "validation", "evaluation")), [])
        observed = [r["seed_id"] for r in seed["seeds"]]
        if "frozen_tasks" in Path(t["task_file"]).parts:
            if observed != list(range(25, 49)) or not set(expected) <= set(observed):
                raise ValueError(f"Wrong frozen seed manifest: {path}")
        elif observed != expected:
            raise ValueError(f"Wrong seed order: {path}")
        records = {}
        requested = set(expected)
        for row in seed["seeds"]:
            if row["seed_id"] not in requested:
                continue
            scene = ROOT / row["scene_usd"]
            if digest(scene) != row["scene_sha256"] or not scene.resolve().is_relative_to(
                base.parent.resolve()
            ):
                raise ValueError(f"Wrong seed scene: {scene}")
            records[str(row["seed_id"])] = dict(record=key(row), scene=row["scene_sha256"])
        out[t["task_id"]] = dict(
            instruction=read_literal_task_instruction(path),
            api=list(read_literal_agent_tools(path)),
            base=seed["base_scene_sha256"],
            records=records,
        )
    return out


def assets_tree(configs):
    # Resolve local USD sublayers and referenced assets without opening Isaac.
    todo = [ROOT / t["scene_usd"] for c in configs for t in c["selected_tasks"]]
    executable = os.getenv("ROBOLAB_USD_PYTHON", "/home/lyt/miniconda3/bin/python")
    result = subprocess.run(
        [executable, str(ROOT / "scripts/aspire/series_usd.py")],
        check=True,
        input=json.dumps(list(map(str, todo))),
        capture_output=True,
        text=True,
    )
    paths, external = json.loads(result.stdout)
    local = {os.path.relpath(p, ROOT): digest(p) for p in paths}
    return dict(local=local, external_or_builtin=external)


def maps(cfg, verify):
    directory = Path(cfg["runtime"]["navigation_cache_seed_dir"])
    manifest = directory / "static_seed_manifest.json"
    if not manifest.is_file():
        raise Pending(f"Missing map directory {directory}")
    data = read(manifest)
    if not data["file_sha256"]:
        raise ValueError("Empty map cache")
    for name, h in data["file_sha256"].items():
        if not (directory / name).is_file() or (verify and digest(directory / name) != h):
            raise ValueError(f"Missing or modified map: {name}")
    return digest(manifest)


def declaration(configs, verify=False):
    recipes = {s: protocol(c, s) for s, c in configs.items()}
    extras = [
        "scripts/aspire/series_usd.py",
        "configs/frozen_scene_assets.json",
        "configs/agent_tools/contracts/lift2_tool_contract.json",
        "policies/ours/tool_pool/defaults.json",
        "policies/ours/tool_pool/batch.py",
        "policies/ours/tool_pool/delivery.py",
        "scripts/aspire/skill_series.sh",
        "scripts/aspire/skill_series.py",
        "scripts/aspire/run_fix_continuation.py",
        "policies/ours/runtime.py",
        *[
            "policies/ours/tool_pool/" + n + ".py"
            for n in (
                "manifest",
                "config",
                "runtime_public",
                "validation",
                "storage",
                "dependency_core",
                "ours_public_api",
            )
        ],
    ]
    extras.extend(str(p.relative_to(ROOT)) for p in (ROOT / "robolab/tasks/frozen_tasks").glob("*.py"))
    return dict(
        PROTOCOL,
        presets=recipes,
        template=template()[1],
        assets={s: assets(c) for s, c in configs.items()},
        deps=assets_tree(configs.values()),
        maps={s: maps(c, verify) for s, c in configs.items()},
        extra={n: digest(ROOT / n) for n in extras},
    )


def registered(root, verify=False):
    manifest = read(root / "series.json")
    current = declaration(series_configs(), verify)
    if current != manifest["protocol"] and not _compatible_runtime_protocol(current, manifest["protocol"]):
        raise ValueError("Series protocol, assets or code changed")
    # The series may be resumed after a launcher-only repair. The experiment
    # identity remains the registered manifest. Only the orchestration files
    # below are allowed to differ for this compatibility path.
    if current != manifest["protocol"] and manifest["sha256"] != key(manifest["protocol"]):
        raise ValueError("Corrupt registered series protocol")
    if current == manifest["protocol"] and manifest["sha256"] != key(current):
        raise ValueError("Corrupt registered series protocol")
    return manifest


_RUNTIME_REPAIR_FILES = {
    "scripts/aspire/skill_series.py",
    "scripts/benchmark.py",
    "robolab/benchmark/unified.py",
    "robolab/benchmark/skill_series.py",
    "robolab/benchmark/series_audit.py",
}


def _compatible_runtime_protocol(current, registered):
    """Permit only launcher/audit repairs when resuming a sealed identity."""
    import copy

    a, b = copy.deepcopy(current), copy.deepcopy(registered)
    def scrub(value):
        if isinstance(value, dict):
            for name in list(value):
                if name in _RUNTIME_REPAIR_FILES:
                    value.pop(name, None)
                else:
                    scrub(value[name])
        elif isinstance(value, list):
            for item in value:
                scrub(item)

    scrub(a)
    scrub(b)
    return a == b


def bind(c, path, run, condition, bundle, evo):
    from .frozen_bundle import load_bundle

    if path.name != "series.json" or not run:
        raise ValueError("Missing series manifest or output")
    root = path.resolve().parent
    manifest = registered(root)
    suite = "frozen" if condition else ("combo" if evo else "single")
    unit = "frozen-" + condition if condition else suite
    suite_protocol = protocol(c, suite)
    registered_suite_protocol = manifest["protocol"]["presets"][suite]
    if run.resolve() != output(root, unit) or (
        suite_protocol != registered_suite_protocol
        and not _compatible_runtime_protocol(suite_protocol, registered_suite_protocol)
    ):
        raise ValueError("Series unit or protocol mismatch")
    if bool(bundle) != (condition in ("aspire", "ours")) or (evo and condition):
        raise ValueError("Incompatible library and condition")
    blank = version(manifest["protocol"]["template"])
    info = dict(
        schema_version=1,
        series_id=manifest["series_id"],
        run_id=key([manifest["series_id"], unit]),
        suite=unit,
        protocol=manifest["sha256"],
        condition=condition,
        origin=blank,
        template=blank,
        bundle_sha256=None,
        display_chars=manifest["protocol"]["display_chars"],
    )
    if evo:
        from .series_audit import verify

        upstream = verify(root / "single")
        if upstream["series_id"] != manifest["series_id"] or upstream["suite"] != "single":
            raise ValueError("Wrong single run")
        if evo.absolute() != root / "single/aspire/skill-library/frozen" or evo.is_symlink():
            raise ValueError("Wrong S")
        c["evo_skill_library"] = str(evo.resolve())
        info["origin"] = version(snapshot(evo))
    if bundle:
        if bundle.absolute() != root / "bundles" / condition:
            raise ValueError("Unexpected bundle path")
        lock = read(root / "bindings" / (condition + ".json"))
        if condition == "aspire":
            if lock.get("external_source"):
                source = Path(lock["source"]).resolve(strict=True)
                if source.is_symlink() or not source.is_dir():
                    raise ValueError("Invalid external Aspire source")
                c["series_external_source"] = str(source)
                info["origin"] = version(snapshot(source))
            else:
                from .series_audit import verify

                if verify(root / "combo")["series_id"] != manifest["series_id"] or lock["source"] != str(
                    root / "combo/aspire/skill-library/frozen"
                ):
                    raise ValueError("Wrong combination source")
        data = load_bundle(bundle, condition, lock["bundle_sha256"])
        private = read(bundle.parent / (condition + "-source.json"))
        if key(private["private"]) != data["source_sha256"] or private["path"] != lock["source"]:
            raise ValueError("Unverifiable library source")
        if data["series_id"] != manifest["series_id"]:
            raise ValueError("Cross-series bundle")
        info["bundle_sha256"] = lock["bundle_sha256"]
        c["frozen_bundle"] = str(bundle.resolve())
    c["series"] = info
    if condition:
        c["frozen_assets"] = manifest["protocol"]["assets"]["frozen"]
    return c
