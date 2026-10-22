#!/usr/bin/env python3
"""Build a task-independent, physics-light USD scene.

The script is intended to run with Isaac Sim's Python (the interpreter that
provides ``pxr``). It composes payloads/references and applies path-based rules
without changing the source USD. Render meshes are left intact;
``static_proxy`` freezes the authored collision meshes in place.  It does not
invent an aggregate AABB, since that would fill cavities and create air walls.

Example::

    /isaac-sim/python.sh scripts/assets/optimize_usd_scene.py \
        --input assets/lyt_scenes/scene_1_open_microwave.usda \
        --output assets/lyt_scenes/optimized/scene_1_open_microwave.usda \
        --rules configs/usd_optimization_rules.json \
        --task-file robolab/tasks/open_microwave.py

Use ``--dry-run`` first. By default the output is a small override layer that
references the input scene. Pass ``--flatten`` only when a standalone file is
required.
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import re
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable


@dataclass(frozen=True)
class Rule:
    action: str
    pattern: re.Pattern[str]
    name: str


VALID_ACTIONS = {"visual_only", "static_proxy", "articulated", "dynamic"}


def _load_rules(path: Path) -> list[Rule]:
    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() == ".json":
        payload = json.loads(text)
    else:
        try:
            import yaml
        except ImportError as exc:  # pragma: no cover - depends on runtime
            raise RuntimeError("Non-JSON rules require PyYAML; use the provided JSON rules file") from exc
        payload = yaml.safe_load(text) or {}
    if not isinstance(payload, dict):
        raise ValueError("Rules file must contain a mapping")
    rules: list[Rule] = []
    for action, entries in payload.items():
        if action == "defaults":
            continue
        if action not in VALID_ACTIONS:
            raise ValueError(f"Unknown action {action!r}; expected one of {sorted(VALID_ACTIONS)}")
        if entries is None:
            continue
        if isinstance(entries, str):
            entries = [entries]
        if not isinstance(entries, list):
            raise ValueError(f"Rule list for {action!r} must be a list")
        for index, expression in enumerate(entries):
            if isinstance(expression, dict):
                expression = expression.get("match")
            if not isinstance(expression, str) or not expression:
                raise ValueError(f"Rule {action}[{index}] must be a non-empty regex or mapping with match")
            rules.append(Rule(action, re.compile(expression), f"{action}[{index}]"))
    return rules


def _action_for(
    path: str,
    source_layers: Iterable[str],
    rules: Iterable[Rule],
    dynamic_targets: Iterable[str] = (),
) -> Rule | None:
    # First matching rule wins.  Put dynamic exceptions before broad static
    # rules in the rules file. Expressions may match the composed prim path or
    # any payload/reference layer that contributes to that prim.
    if any(_under(path, target) for target in dynamic_targets):
        return Rule("dynamic", re.compile(re.escape(path)), "--dynamic-target")
    subjects = (path, *source_layers)
    for rule in rules:
        if any(rule.pattern.search(subject) for subject in subjects):
            # Articulated assets are frozen unless a target subtree was
            # explicitly selected above.
            if rule.action == "articulated":
                return Rule("static_proxy", rule.pattern, f"{rule.name}:frozen")
            return rule
    return None


def _source_layers(stage) -> dict[str, list[str]]:
    result: dict[str, list[str]] = {}
    for prim in stage.TraverseAll():
        if not prim.IsValid() or not prim.IsActive():
            continue
        identifiers: list[str] = []
        for spec in prim.GetPrimStack():
            layer = spec.layer
            value = str(layer.realPath or layer.identifier)
            if value and value not in identifiers:
                identifiers.append(value)
        result[str(prim.GetPath())] = identifiers
    return result


def _safe_literal(node: ast.AST, names: dict[str, Any]) -> Any:
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name) and node.id in names:
        return names[node.id]
    if isinstance(node, ast.Dict):
        return {
            _safe_literal(key, names): _safe_literal(value, names)
            for key, value in zip(node.keys, node.values, strict=True)
        }
    if isinstance(node, ast.List):
        return [_safe_literal(item, names) for item in node.elts]
    if isinstance(node, ast.Tuple):
        return tuple(_safe_literal(item, names) for item in node.elts)
    raise ValueError("expression is not a supported literal")


def _targets_from_task_file(path: Path) -> list[str]:
    """Read OBJECT_PRIM_PATHS without importing or executing task code."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    names: dict[str, Any] = {}
    for node in tree.body:
        value_node = None
        target_name = None
        if (
            isinstance(node, ast.Assign)
            and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Name)
        ):
            target_name = node.targets[0].id
            value_node = node.value
        elif (
            isinstance(node, ast.AnnAssign)
            and isinstance(node.target, ast.Name)
        ):
            target_name = node.target.id
            value_node = node.value
        if value_node is None:
            continue
        try:
            value = _safe_literal(value_node, names)
        except (ValueError, TypeError) as exc:
            if target_name == "OBJECT_PRIM_PATHS":
                raise ValueError(
                    f"OBJECT_PRIM_PATHS in {path} must use literals or prior constants"
                ) from exc
            continue
        if target_name != "OBJECT_PRIM_PATHS":
            names[target_name] = value
            continue
        mapping = value
        if not isinstance(mapping, dict) or not all(
            isinstance(key, str) and isinstance(item, str)
            for key, item in mapping.items()
        ):
            raise ValueError(
                f"OBJECT_PRIM_PATHS in {path} must resolve to string prim paths"
            )
        return list(mapping.values())
    raise ValueError(f"No module-level OBJECT_PRIM_PATHS found in task file: {path}")


_SIMULATION_APP = None


def _require_pxr():
    """Load USD bindings after Isaac Sim has initialized its extension path.

    Isaac Sim 5.x's conda interpreter contains the ``pxr`` package, but its
    import path is populated by ``SimulationApp`` startup.  Importing ``pxr``
    directly from a normal conda process therefore fails even though the
    interpreter is the correct one.  Starting a headless app also makes the
    command work with ``/home/lyt/miniconda3/envs/lyt_isaac50/bin/python``.
    """
    global _SIMULATION_APP
    try:
        from isaacsim import SimulationApp
        if _SIMULATION_APP is None:
            _SIMULATION_APP = SimulationApp({"headless": True})
        from pxr import Gf, Sdf, Usd, UsdGeom, UsdPhysics
    except ModuleNotFoundError as exc:
        if exc.name in {"pxr", "isaacsim"}:
            raise RuntimeError(
                "Isaac Sim Python bindings are unavailable. Use "
                "/home/lyt/miniconda3/envs/lyt_isaac50/bin/python (or "
                "/isaac-sim/python.sh) to run this script."
            ) from exc
        raise
    return Gf, Sdf, Usd, UsdGeom, UsdPhysics


def _under(path: str, root: str) -> bool:
    return path == root or path.startswith(root.rstrip("/") + "/")


def _disable_subtree(prim, UsdGeom, UsdPhysics, excluded_roots: set[str] | None = None) -> Counter:
    counts = Counter()
    excluded_roots = excluded_roots or set()
    for node in prim.GetStage().TraverseAll():
        if not node.IsValid() or not node.IsActive():
            continue
        node_path = str(node.GetPath())
        if not _under(node_path, str(prim.GetPath())):
            continue
        if any(_under(node_path, excluded) for excluded in excluded_roots):
            continue
        if node.IsA(UsdGeom.Mesh):
            api = UsdPhysics.CollisionAPI(node)
            if api:
                api.CreateCollisionEnabledAttr().Set(False)
                counts["collision_disabled"] += 1
        rigid = UsdPhysics.RigidBodyAPI(node)
        if rigid:
            rigid.CreateRigidBodyEnabledAttr().Set(False)
            counts["rigid_disabled"] += 1
        if node.IsA(UsdPhysics.Joint):
            joint = UsdPhysics.Joint(node)
            joint.CreateJointEnabledAttr().Set(False)
            counts["joints_disabled"] += 1
    return counts


def _freeze_exact_subtree(prim, UsdGeom, UsdPhysics, excluded_roots: set[str] | None = None) -> Counter:
    """Make a non-interactive asset static without replacing its geometry."""
    counts = _disable_subtree(prim, UsdGeom, UsdPhysics, excluded_roots)
    excluded_roots = excluded_roots or set()
    for node in prim.GetStage().TraverseAll():
        path = str(node.GetPath())
        if not node.IsValid() or not node.IsActive() or not _under(path, str(prim.GetPath())):
            continue
        if any(_under(path, excluded) for excluded in excluded_roots):
            continue
        if node.IsA(UsdGeom.Mesh) and UsdPhysics.CollisionAPI(node):
            UsdPhysics.CollisionAPI(node).CreateCollisionEnabledAttr().Set(True)
            counts["collision_meshes_retained"] += 1
        if node.HasAPI(UsdPhysics.ArticulationRootAPI):
            node.RemoveAPI(UsdPhysics.ArticulationRootAPI)
            counts["articulation_roots_removed"] += 1
    return counts


def _world_aabb(prim, Usd, UsdGeom, excluded_roots: set[str] | None = None):
    cache = UsdGeom.BBoxCache(
        Usd.TimeCode.Default(),
        includedPurposes=[UsdGeom.Tokens.default_, UsdGeom.Tokens.render, UsdGeom.Tokens.proxy],
    )
    excluded_roots = excluded_roots or set()
    lower = upper = None
    for node in prim.GetStage().TraverseAll():
        node_path = str(node.GetPath())
        if not node.IsValid() or not node.IsActive() or not node.IsA(UsdGeom.Boundable):
            continue
        if not _under(node_path, str(prim.GetPath())):
            continue
        if any(_under(node_path, excluded) for excluded in excluded_roots):
            continue
        # Bounds of a parent include its excluded descendants. Only consume
        # Mesh leaves here so dynamic/visual exceptions can be removed exactly.
        if not node.IsA(UsdGeom.Mesh):
            continue
        box = cache.ComputeWorldBound(node).ComputeAlignedRange()
        if box.IsEmpty():
            continue
        node_lower, node_upper = box.GetMin(), box.GetMax()
        if lower is None:
            lower = [float(node_lower[0]), float(node_lower[1]), float(node_lower[2])]
            upper = [float(node_upper[0]), float(node_upper[1]), float(node_upper[2])]
        else:
            lower = [
                min(float(lower[0]), float(node_lower[0])),
                min(float(lower[1]), float(node_lower[1])),
                min(float(lower[2]), float(node_lower[2])),
            ]
            upper = [
                max(float(upper[0]), float(node_upper[0])),
                max(float(upper[1]), float(node_upper[1])),
                max(float(upper[2]), float(node_upper[2])),
            ]
    if lower is None or upper is None:
        return None
    return lower, upper


def _matrix_to_root(prim, Usd, UsdGeom):
    root = prim.GetStage().GetDefaultPrim()
    cache = UsdGeom.XformCache(Usd.TimeCode.Default())
    root_world = cache.GetLocalToWorldTransform(root)
    return root_world.GetInverse()


def _make_box_mesh(parent, name: str, lower, upper, root_from_world, Gf, UsdGeom, UsdPhysics):
    """Create a non-rendered, triangle-mesh-compatible collision box.

    Collision proxies must never participate in normal RGB rendering.  USD
    visibility does not disable PhysX collision, while it prevents the raw,
    unmaterialed box from occluding the referenced render asset.  Isaac Sim's
    Physics Debug Visualization can still display the collider when needed.
    """
    stage = parent.GetStage()
    path = parent.GetPath().AppendChild(name)
    mesh = UsdGeom.Mesh.Define(stage, path)
    # Transform the eight world-space corners into the default-prim frame. A
    # single box remains cheap for PhysX and is accepted by current CuRobo code.
    corners_world = [
        Gf.Vec3d(x, y, z)
        for x in (float(lower[0]), float(upper[0]))
        for y in (float(lower[1]), float(upper[1]))
        for z in (float(lower[2]), float(upper[2]))
    ]
    points = [root_from_world.Transform(corner) for corner in corners_world]
    mesh.CreatePointsAttr().Set(points)
    mesh.CreateFaceVertexCountsAttr().Set([4] * 6)
    mesh.CreateFaceVertexIndicesAttr().Set([
        0, 1, 3, 2, 4, 6, 7, 5, 0, 4, 5, 1,
        2, 3, 7, 6, 0, 2, 6, 4, 1, 5, 7, 3,
    ])
    mesh.CreateSubdivisionSchemeAttr().Set(UsdGeom.Tokens.none)
    imageable = UsdGeom.Imageable(mesh.GetPrim())
    imageable.CreateVisibilityAttr().Set(UsdGeom.Tokens.invisible)
    imageable.CreatePurposeAttr().Set(UsdGeom.Tokens.guide)
    collision = UsdPhysics.CollisionAPI.Apply(mesh.GetPrim())
    collision.CreateCollisionEnabledAttr().Set(True)
    mesh_collision = UsdPhysics.MeshCollisionAPI.Apply(mesh.GetPrim())
    mesh_collision.CreateApproximationAttr().Set("convexHull")
    return mesh.GetPrim()


def _process(
    input_path: Path,
    output_path: Path,
    rules: list[Rule],
    dry_run: bool,
    flatten: bool,
    dynamic_targets: Iterable[str] = (),
) -> dict[str, Any]:
    Gf, Sdf, Usd, UsdGeom, UsdPhysics = _require_pxr()
    source_stage = Usd.Stage.Open(str(input_path), Usd.Stage.LoadAll)
    if source_stage is None:
        raise RuntimeError(f"Failed to open USD: {input_path}")
    source_default_prim = source_stage.GetDefaultPrim()
    if not source_default_prim:
        raise RuntimeError("Input stage must have a default prim")
    source_default_path = source_default_prim.GetPath()
    source_layers = _source_layers(source_stage)
    if flatten:
        stage = Usd.Stage.Open(source_stage.Flatten())
    else:
        overlay = Sdf.Layer.CreateAnonymous("optimized_scene.usda")
        overlay.subLayerPaths = [str(input_path.resolve())]
        # Preserve stage-level viewport/camera metadata (and any other
        # authoring metadata) so opening the override in the GUI has the same
        # coordinate framing and initial view as the source scene.  Without
        # this, the composed geometry is unchanged but Kit falls back to a
        # different default camera, which can feel like an axis/orientation
        # change when orbiting.
        overlay.customLayerData = dict(source_stage.GetRootLayer().customLayerData)
        stage = Usd.Stage.Open(overlay, Usd.Stage.LoadAll)
        if stage is not None:
            stage.SetDefaultPrim(stage.GetPrimAtPath(source_default_path))
    if stage is None or not stage.GetDefaultPrim():
        raise RuntimeError("Failed to compose optimization stage")
    # Author stage metadata through UsdGeom before exporting.  Sdf.Layer no
    # longer exposes SetField in the USD version bundled with Isaac Sim 5.0.
    # Keeping these metrics in the override layer preserves the source scene's
    # coordinate convention when it is opened on its own.
    UsdGeom.SetStageUpAxis(stage, UsdGeom.GetStageUpAxis(source_stage))
    UsdGeom.SetStageMetersPerUnit(stage, UsdGeom.GetStageMetersPerUnit(source_stage))

    stats: Counter[str] = Counter()
    matched: list[dict[str, Any]] = []
    proxies = []
    default_prim = stage.GetDefaultPrim()
    proxy_scope = None
    root_from_world = _matrix_to_root(default_prim, Usd, UsdGeom)
    dynamic_targets = tuple(str(target).rstrip("/") for target in dynamic_targets)
    active_paths = {str(prim.GetPath()) for prim in stage.TraverseAll() if prim.IsValid() and prim.IsActive()}
    missing_targets = [target for target in dynamic_targets if target not in active_paths]
    if missing_targets:
        raise ValueError(f"Dynamic target prims not found in composed stage: {missing_targets}")

    # Snapshot prims because proxy creation mutates the stage traversal. Match
    # first so a dynamic child can override a broad static parent rule.
    prims = [prim for prim in stage.TraverseAll() if prim.IsValid() and prim.IsActive()]
    all_matches: list[tuple[Any, Rule]] = []
    for prim in prims:
        prim_path = str(prim.GetPath())
        rule = _action_for(
            prim_path,
            source_layers.get(prim_path, ()),
            rules,
            dynamic_targets,
        )
        if rule is not None and prim != default_prim:
            all_matches.append((prim, rule))

    # A rule normally targets an asset root. Descendants that happen to match
    # the same broad regex are suppressed, while a dynamic child is retained as
    # an intentional exception to a static parent.
    matches: list[tuple[Any, Rule]] = []
    for prim, rule in sorted(all_matches, key=lambda item: len(str(item[0].GetPath()).split("/"))):
        path = str(prim.GetPath())
        ancestors = [
            (candidate, candidate_rule)
            for candidate, candidate_rule in matches
            if _under(path, str(candidate.GetPath()))
        ]
        if ancestors:
            _, nearest_rule = max(ancestors, key=lambda item: len(str(item[0].GetPath())))
            # Keep only a dynamic exception below a non-dynamic parent. Once
            # that exception root is kept, its own descendants are suppressed.
            if rule.action != "dynamic" and not (
                rule.action == "visual_only"
                and nearest_rule.action in {"static_proxy", "articulated"}
            ) or nearest_rule.action == "dynamic":
                continue
        matches.append((prim, rule))
        matched.append({
            "prim_path": path,
            "source_layers": source_layers.get(path, []),
            "action": rule.action,
            "rule": rule.name,
        })

    dynamic_roots = {
        str(prim.GetPath()) for prim, rule in matches if rule.action == "dynamic"
    }
    match_by_path = {str(prim.GetPath()): rule for prim, rule in matches}
    for prim in prims:
        rule = match_by_path.get(str(prim.GetPath()))
        if rule is None:
            continue
        stats["matched_roots"] += 1
        if rule.action == "dynamic":
            stats["dynamic_roots"] += 1
            continue
        prim_path = str(prim.GetPath())
        excluded = {path for path in dynamic_roots if path != prim_path and _under(path, prim_path)}
        disabled = _disable_subtree(prim, UsdGeom, UsdPhysics, excluded)
        stats.update(disabled)
        if rule.action == "visual_only":
            stats["visual_only_roots"] += 1
            continue
        # Static/articulated rules retain authored Mesh collision geometry.
        # An aggregate AABB is deliberately not generated: it would occupy
        # empty cabinet/appliance interiors and can eject task objects.
        stats.update(_freeze_exact_subtree(prim, UsdGeom, UsdPhysics, excluded))
        stats["static_exact_mesh_roots"] += 1

    # Assets authored with RigidBodyAPI are dynamic by default in PhysX.  A
    # scene-only optimization must freeze every non-whitelisted body, even if
    # its visual asset had no matching A/B rule; otherwise lights, chairs,
    # shelves, appliance parts, etc. can fall or topple as soon as Play starts.
    for node in stage.TraverseAll():
        if not node.IsValid() or not node.IsActive():
            continue
        path = str(node.GetPath())
        if any(_under(path, target) for target in dynamic_roots):
            continue
        rb = UsdPhysics.RigidBodyAPI(node)
        if rb and rb.GetRigidBodyEnabledAttr().Get() is not False:
            rb.CreateRigidBodyEnabledAttr().Set(False)
            stats["non_target_rigid_bodies_frozen"] += 1
        if node.HasAPI(UsdPhysics.ArticulationRootAPI):
            node.RemoveAPI(UsdPhysics.ArticulationRootAPI)
            stats["non_target_articulation_roots_removed"] += 1
        if node.IsA(UsdPhysics.Joint) and not any(_under(path, target) for target in dynamic_roots):
            j = UsdPhysics.Joint(node)
            if j.GetJointEnabledAttr().Get() is not False:
                j.CreateJointEnabledAttr().Set(False)
                stats["non_target_joints_disabled"] += 1

    report = {
        "input": str(input_path.resolve()),
        "output": str(output_path.resolve()),
        "flattened": bool(flatten),
        "dynamic_targets": list(dynamic_targets),
        "rules": [{"name": r.name, "action": r.action, "pattern": r.pattern.pattern} for r in rules],
        "stats": dict(stats),
        "matched": matched,
    }
    if not dry_run:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        stage.GetRootLayer().Export(str(output_path))
        if not flatten:
            relative_input = os.path.relpath(
                input_path.resolve(), output_path.parent.resolve()
            )
            exported_layer = Sdf.Layer.FindOrOpen(str(output_path))
            if exported_layer is None:
                raise RuntimeError(f"Failed to reopen exported layer: {output_path}")
            exported_layer.subLayerPaths = [Path(relative_input).as_posix()]
            exported_layer.Save()
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--rules", required=True, type=Path)
    parser.add_argument("--dry-run", action="store_true", help="Only report matches and counts")
    parser.add_argument(
        "--report",
        type=Path,
        help="Write the JSON audit report to this file (recommended with --dry-run)",
    )
    parser.add_argument(
        "--flatten",
        action="store_true",
        help="Produce a large standalone stage instead of an override layer",
    )
    parser.add_argument(
        "--dynamic-target",
        action="append",
        default=[],
        help="Composed prim path to keep dynamic; may be repeated",
    )
    parser.add_argument(
        "--task-file",
        type=Path,
        help="Read dynamic targets from the task's literal OBJECT_PRIM_PATHS",
    )
    args = parser.parse_args(argv)
    if not args.input.is_file():
        parser.error(f"input USD does not exist: {args.input}")
    if not args.rules.is_file():
        parser.error(f"rules file does not exist: {args.rules}")
    if args.task_file is not None and not args.task_file.is_file():
        parser.error(f"task file does not exist: {args.task_file}")
    if not args.dry_run and args.output is None:
        parser.error("--output is required unless --dry-run is used")
    try:
        dynamic_targets = list(args.dynamic_target)
        if args.task_file is not None:
            dynamic_targets.extend(_targets_from_task_file(args.task_file))
        dynamic_targets = list(dict.fromkeys(dynamic_targets))
        report = _process(
            args.input,
            args.output or args.input.with_suffix(".optimized.usda"),
            _load_rules(args.rules),
            args.dry_run,
            args.flatten,
            dynamic_targets,
        )
    except (RuntimeError, ValueError, OSError, re.error) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2, ensure_ascii=False))
    if args.report is not None:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(
            json.dumps(report, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
    if _SIMULATION_APP is not None:
        _SIMULATION_APP.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
