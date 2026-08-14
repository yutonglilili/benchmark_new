#!/usr/bin/env python3
"""Validate standalone paths, Python syntax, task assets, and text USD references."""

from __future__ import annotations

import ast
import re
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
TEXT_USD_SUFFIXES = {".usd", ".usda"}
REQUIRED = (
    "pyproject.toml",
    "robolab/constants.py",
    "robolab/tasks/bread_plate.py",
    "robolab/registrations/full_scene.py",
    "robolab/inference/websocket_policy.py",
    "robolab/core/execution/scripted_skill.py",
    "robolab/eval/agent.py",
    "lift2_teleop/collect_episodes.py",
    "lift2_teleop/collect_waypoints.py",
    "lift2_teleop/replay_episodes.py",
    "policies/pi0_family/evaluate_lift2.py",
    "assets/lyt_scenes/scene_1_task_1.usda",
    "assets/robots/ARX-lift2/usd/lift2/lift2.usda",
)
TASK_ASSETS = {
    "bread_plate.py": ("assets/lyt_scenes/scene_1_task_1.usda",),
    "cup_from_rack_scripted.py": (
        "assets/lyt_scenes/scene_1_task_1.usda",
        "assets/skill_library/waypoint/cup_from_rack_mixed.json",
    ),
    "open_fridge_scripted.py": (
        "assets/lyt_scenes/scene_1_task_1.usda",
        "assets/skill_library/waypoint/open_fridge_capture_v5_fixed_exact.json",
    ),
    "apple_banana_to_plate_scripted.py": ("assets/lyt_scenes/goat_2.usda",),
}
ASSET_REFERENCE = re.compile(r"@([^@]+)@")
MDL_TEXTURE_REFERENCE = re.compile(r'texture_2d\("([^"?]+)"')


def check_python(errors: list[str]) -> None:
    for path in ROOT.rglob("*.py"):
        if any(part in {".venv", "__pycache__"} for part in path.parts):
            continue
        try:
            ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        except (SyntaxError, UnicodeDecodeError) as error:
            errors.append(f"Python parse failed: {path.relative_to(ROOT)}: {error}")


def check_source_paths(errors: list[str]) -> None:
    for path in [*ROOT.rglob("*.py"), *ROOT.rglob("*.sh")]:
        if any(part in {".venv", "__pycache__"} for part in path.parts):
            continue
        if path.resolve() == Path(__file__).resolve():
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        # Compose the sentinels so a repository-wide text search does not flag
        # this validator as the only occurrence it is designed to detect.
        for forbidden in ("/" + "home/", "../" + "openpi", "Robo" + "Lab/"):
            if forbidden in text:
                errors.append(f"External source path {forbidden!r}: {path.relative_to(ROOT)}")


def check_usd_references(errors: list[str], warnings: list[str]) -> None:
    remote = set()
    for path in (ROOT / "assets").rglob("*"):
        if path.suffix.lower() not in TEXT_USD_SUFFIXES or not path.is_file():
            continue
        raw = path.read_bytes()
        if not raw.startswith(b"#usda"):
            continue
        text = raw.decode("utf-8", errors="ignore")
        for reference in ASSET_REFERENCE.findall(text):
            if len(reference) > 2048 or any(ord(char) < 32 for char in reference):
                continue
            if reference.startswith(("http://", "https://")):
                remote.add(reference)
                continue
            if reference.startswith("gltf/"):
                continue  # Isaac Sim built-in MDL module.
            if reference.startswith("/"):
                errors.append(f"Absolute USD reference: {path.relative_to(ROOT)} -> {reference}")
                continue
            if "/" not in reference and not reference.startswith((".", "..")):
                continue  # Isaac Sim built-in MDL module.
            target = (path.parent / reference).resolve()
            if not target.exists():
                errors.append(f"Missing USD reference: {path.relative_to(ROOT)} -> {reference}")
    if remote:
        warnings.append(
            f"{len(remote)} remote NVIDIA material references remain; geometry and local textures are bundled"
        )

    for path in (ROOT / "assets").rglob("*.mdl"):
        text = path.read_text(encoding="utf-8", errors="ignore")
        for reference in MDL_TEXTURE_REFERENCE.findall(text):
            if reference.startswith(("http://", "https://")):
                continue
            if not (path.parent / reference).resolve().exists():
                errors.append(f"Missing MDL texture: {path.relative_to(ROOT)} -> {reference}")


def main() -> int:
    errors: list[str] = []
    warnings: list[str] = []
    for relative in REQUIRED:
        if not (ROOT / relative).exists():
            errors.append(f"Missing required path: {relative}")
    for task, assets in TASK_ASSETS.items():
        if not (ROOT / "robolab" / "tasks" / task).exists():
            errors.append(f"Missing task: {task}")
        for asset in assets:
            if not (ROOT / asset).exists():
                errors.append(f"Missing task asset: {task} -> {asset}")
    check_python(errors)
    check_source_paths(errors)
    check_usd_references(errors, warnings)
    for warning in warnings:
        print(f"WARNING: {warning}")
    if errors:
        for error in errors:
            print(f"ERROR: {error}")
        print(f"Validation failed with {len(errors)} error(s).")
        return 1
    print("Validation passed: project paths, Python syntax, task assets, and local USD references are consistent.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
