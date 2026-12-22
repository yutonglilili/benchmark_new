"""Explicit warm-start adapter; normal outer/inner/validation/promotion remain active."""

from pathlib import Path
import ast
import hashlib
import shutil

import json
from robolab.benchmark.aspire_execution import write_json


def read_json(path):
    return json.loads(Path(path).read_text())


from robolab.benchmark.unified import ROOT

MODE = "fix_continuation24_privileged"
# Finalized ASPIRE Fix programs use the same bounded numerical runtime as
# generated Ours tools.  ``scipy`` is needed by the selected manipulation
# fixes for quaternion/rotation construction (and is available in the
# deployment environment); keeping an explicit allow-list still prevents
# arbitrary simulator/host imports from entering the continuation.
ALLOWED_IMPORTS = {"numpy", "math", "time", "traceback", "PIL", "collections", "heapq", "scipy", "json", "re", "cv2"}


def completed_fix_selection(source, catalog, requested=None):
    """Select the same completed Fix cohort for two independent experiments."""
    source = Path(source).resolve(strict=True)
    saved = read_json(source / "resolved.json")
    source_ids = {t["task_id"] for t in saved["selected_tasks"]}
    required = ("fix_code.py",) if saved["aspire"].get("independent_fix") else ("fix_code.py", "findings.md")
    states = read_json(source / "aspire/state.json")["tasks"]
    available = {t["task_id"]: t for t in catalog}
    requested = (
        list(requested)
        if requested is not None
        else [t["task_id"] for t in catalog if t.get("source_task_id", t["task_id"]) in source_ids]
    )
    if not requested or len(set(requested)) != len(requested) or set(requested) - available.keys():
        raise ValueError("unknown, duplicate or empty Fix continuation task selection")
    eligible, skipped = [], []
    for tid in requested:
        source_tid = available[tid].get("source_task_id", tid)
        if source_tid not in source_ids:
            raise ValueError("task is absent from source Fix: " + tid)
        status = states.get(source_tid, {}).get("fix", "not_started")
        if status == "running":
            raise ValueError("source Fix is still running; finish the Fix phase first: " + tid)
        if status != "complete":
            skipped.append(
                {
                    "task_id": tid,
                    "source_task_id": source_tid,
                    "fix_status": status,
                    "reason": "No completed frozen Fix; evolution was not executed.",
                }
            )
            continue
        for name in required:
            path = source / "aspire/tasks" / source_tid / "development" / name
            if not path.is_file() or path.is_symlink():
                raise ValueError("completed Fix is missing a regular frozen artifact: " + str(path))
        eligible.append(tid)
    if not eligible:
        raise ValueError("No completed Fix tasks are available for evolution")
    return {
        "source_run": str(source),
        "requested_task_ids": requested,
        "eligible_task_ids": eligible,
        "skipped_tasks": skipped,
        "scope": "Independent evolution runs reuse completed frozen Fix artifacts; skipped Fix failures are not evaluated outcomes.",
    }


def checked_copy(source, destination):
    source, destination = Path(source), Path(destination)
    if source.is_symlink() or not source.is_file():
        raise ValueError("expected regular import file")
    destination.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    if destination.exists() and hashlib.sha256(destination.read_bytes()).hexdigest() != digest:
        raise ValueError("imported Fix snapshot changed: " + str(destination))
    if not destination.exists():
        shutil.copyfile(source, destination)
    destination.chmod(0o444)
    return digest


def _without_docstrings(source):
    """Compare executable task syntax without importing simulator modules."""

    class Strip(ast.NodeTransformer):
        def visit_Module(self, node):
            self.generic_visit(node)
            if (
                node.body
                and isinstance(node.body[0], ast.Expr)
                and isinstance(node.body[0].value, ast.Constant)
                and isinstance(node.body[0].value.value, str)
            ):
                node.body.pop(0)
            return node

        visit_ClassDef = visit_Module
        visit_FunctionDef = visit_Module
        visit_AsyncFunctionDef = visit_Module

    return ast.dump(Strip().visit(ast.parse(source)), include_attributes=False)


def verify_fix_task(task, old, revision=None):
    """Verify one frozen source against the selected task before importing code."""
    tid = task["task_id"]
    source_tid = task.get("source_task_id", tid)
    old_tasks = {t["task_id"]: t for t in old["selected_tasks"]}
    if source_tid not in old_tasks:
        raise ValueError("task is absent from source Fix: " + tid)
    previous = old_tasks[source_tid]
    if any((ROOT / task[k]).resolve() != (ROOT / previous[k]).resolve() for k in ("task_file", "seed_file", "scene_usd")):
        raise ValueError("task/seed/scene identity changed from source Fix: " + tid)
    expected = old["task_assets"][source_tid]
    if hashlib.sha256((ROOT / task["seed_file"]).read_bytes()).hexdigest() != expected["seed_file"]:
        raise ValueError("task/seed changed from source Fix: " + tid)
    current = (ROOT / task["task_file"]).read_bytes()
    current_hash = hashlib.sha256(current).hexdigest()
    if current_hash == expected["task_file"]:
        if revision is not None:
            raise ValueError("unnecessary task revision declaration: " + tid)
        return None
    required = {"source_file", "source_sha256", "current_sha256", "reason"}
    if (
        not isinstance(revision, dict)
        or set(revision) != required
        or not all(isinstance(v, str) and v for v in revision.values())
        or revision["source_sha256"] != expected["task_file"]
        or revision["current_sha256"] != current_hash
    ):
        raise ValueError("task/seed changed from source Fix: " + tid)
    original = Path(revision["source_file"])
    if original.is_symlink() or not original.is_file():
        raise ValueError("task revision requires a regular historical source: " + tid)
    original_bytes = original.read_bytes()
    if hashlib.sha256(original_bytes).hexdigest() != expected["task_file"]:
        raise ValueError("historical task source checksum mismatch: " + tid)
    if _without_docstrings(original_bytes) != _without_docstrings(current):
        raise ValueError("task revision changes executable syntax: " + tid)
    return revision | {
        "source_file": str(original.resolve()),
        "seed_sha256": expected["seed_file"],
        "comparison": "executable AST identical after removing docstrings",
    }


def _task_source_revisions(source, config, old):
    """Accept explicitly recorded documentation-only revisions; seeds stay exact.

    Historical code and findings remain historical. Shared runtime/predicate
    revisions are recorded by the new run's source manifest and require fresh
    baseline and candidate execution, never reuse of historical scores.
    """
    declared = config.get("backend_trial", {}).get("task_source_revisions", {})
    selected = {t["task_id"] for t in config["selected_tasks"]}
    if not isinstance(declared, dict) or declared.keys() - selected:
        raise ValueError("task revisions must name selected tasks only")
    revisions = {}
    for task in config["selected_tasks"]:
        tid = task["task_id"]
        revision = verify_fix_task(task, old, declared.get(tid))
        if revision is not None:
            revisions[tid] = revision
    return revisions


def prepare_fix(source, output, config):
    """Copy finalized Fix code/findings and the matching final Fix skill snapshot."""
    source, output = Path(source).resolve(strict=True), Path(output).resolve()
    path = output / "import_manifest.json"
    selected = [t["task_id"] for t in config["selected_tasks"]]
    old = read_json(source / "resolved.json")
    if config.get('series'):
        from .skill_evidence import verify_fixes
        if any(old.get('series',{}).get(k)!=config['series'].get(k) for k in ('suite','schema_version','protocol','template')) or old['task_assets'] != config['task_assets'] or old['seeds'] != config['seeds']:
            raise ValueError('Incompatible series Fix import')
        verify_fixes(source, config)
    if path.exists():
        value = read_json(path)
        if (
            value["source_run"] != str(source)
            or value["task_ids"] != selected
            or value["development_seeds"] != config["seeds"]["development"]
        ):
            raise ValueError("Fix import identity changed; use another experiment directory")
        revisions = _task_source_revisions(source, config, old)
        if value.get("task_source_revisions", {}) != revisions:
            raise ValueError("Fix task revision identity changed; use another experiment directory")
        for name, expected in value["files"].items():
            if hashlib.sha256((output / name).read_bytes()).hexdigest() != expected:
                raise ValueError("Fix import bytes changed: " + name)
        return value
    state = read_json(source / "aspire/state.json")["tasks"]
    revisions = _task_source_revisions(source, config, old)
    independent = old["aspire"].get("independent_fix", False)
    if independent:
        # An independent Fix never promotes. The live library may already
        # contain later Evo findings. Import only the bound input version.
        snapshots = []
        for task in config["selected_tasks"]:
            source_id = task.get("source_task_id", task["task_id"])
            actor = source / "aspire/tasks" / source_id / "actors/fix"
            manifest = read_json(actor / "turn_001/input-manifest.json")
            snapshots.append((manifest["skill_version"], manifest["skill_files_sha256"]))
        version, hashes = snapshots[0]
        if not hashes or any(snapshot != snapshots[0] for snapshot in snapshots):
            raise ValueError("Independent Fix tasks must share one initial skill snapshot")
        skill_root = source / "aspire/skill-library/versions" / version
        promotion_id = None
    else:
        records = [read_json(p) for p in (source / "aspire/promotions").rglob("record.json")]
        last = max((r for r in records if r.get("stage", "fix") == "fix"), key=lambda r: r["completed_at"])
        skill_root = source / "aspire/skill-library/working"
        hashes = {str(Path(k).relative_to("skill-library/working")): v for k,v in last["skill_sha256_after"].items()}
        promotion_id = last["promotion_id"]
    files, entries = {}, {}

    def copy(origin, target):
        files[str(target.relative_to(output))] = checked_copy(origin, target)

    copy(source / "resolved.json", output / "imported/source_resolved.json")
    for tid, revision in revisions.items():
        copy(revision["source_file"], output / "imported/task_source_revisions" / f"{tid}.py")
    for name, expected in hashes.items():
        origin = skill_root / name
        if hashlib.sha256(origin.read_bytes()).hexdigest() != expected:
            raise ValueError("source skill library differs from the Fix snapshot")
        copy(origin, output / "imported/skills" / name)
    for task in config["selected_tasks"]:
        tid = task["task_id"]
        source_tid = task.get("source_task_id", tid)
        if state.get(source_tid, {}).get("fix") != "complete":
            raise ValueError("unfinished source Fix: " + tid)
        origin = source / "aspire/tasks" / source_tid / "development"
        destination = output / "imported/tasks" / tid
        copy(origin / "fix_code.py", destination / "fix_code.py")
        if config.get('series'):
            for name in ('fix_code.py.context.json','fix-development.json'):
                copy(origin/name,destination/name)
            entries[tid] = dict(code=str((destination/'fix_code.py').relative_to(output)),findings=None)
            continue
        if not independent:
            copy(origin / "findings.md", destination / "findings.md")
        tree = ast.parse((destination / "fix_code.py").read_text())
        # Fix files often carry the public evidence and API paths in their
        # module/function docstrings.  Those are documentation, not runtime
        # dependencies; only executable string constants are subject to the
        # external-file dependency guard below.
        docstrings = set()
        for parent in ast.walk(tree):
            if (
                isinstance(parent, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
                and parent.body
            ):
                first = parent.body[0]
                if (
                    isinstance(first, ast.Expr)
                    and isinstance(first.value, ast.Constant)
                    and isinstance(first.value.value, str)
                ):
                    docstrings.add(first.value)
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                modules = (
                    [node.module or ""] if isinstance(node, ast.ImportFrom) else [a.name for a in node.names]
                )
                if any(m.split(".")[0] not in ALLOWED_IMPORTS for m in modules):
                    raise ValueError("undeclared Fix runtime dependency: " + tid)
            if (
                isinstance(node, ast.Constant)
                and node not in docstrings
                and isinstance(node.value, str)
                and any(p in node.value for p in ("/home/", "/tmp/", "inputs/", "outputs/"))
            ):
                raise ValueError("Fix needs an explicit file dependency adapter: " + tid)
        entries[tid] = {
            "code": str((destination / "fix_code.py").relative_to(output)),
            "findings": None if independent else str((destination / "findings.md").relative_to(output)),
        }
    value = {
        "mode": MODE,
        "source_run": str(source),
        "task_ids": selected,
        "files": files,
        "tasks": entries,
        "task_source_revisions": revisions,
        "development_seeds": list(config["seeds"]["development"]),
        "fix_library_promotion": promotion_id,
        "fix_skill_version": version if independent else None,
        "calibration_independent": False,
        "scope": "Warm start from finalized Fix/development knowledge. No Evo or held-out material imported. Fresh baseline executes on current seeds.",
    }
    write_json(path, value)
    return value
