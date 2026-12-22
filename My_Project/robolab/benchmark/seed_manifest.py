"""Read-only helpers for generated benchmark seed files."""

from __future__ import annotations

import json
import hashlib
from pathlib import Path
from typing import Any


def load_seed_manifest(path: str | Path) -> dict[str, Any]:
    payload = json.loads(Path(path).expanduser().read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or not isinstance(payload.get("seeds"), list):
        raise ValueError(f"Invalid seed manifest: {path}")
    if payload.get("protocol_version") == "frozen_v1":
        # Frozen names its task by ID and the full base scene directory.
        name = Path(payload["base_scene_usd"]).parent.name
        parts = name.lower().split("_", 2)
        if (len(parts) != 3 or parts[0] != "task" or not parts[1].isdigit()
                or payload.get("task_id") != f"frozen_{parts[1]}"):
            raise ValueError(f"Frozen task ID and base scene disagree: {path}")
        payload.setdefault("task_name", name)
    return payload


def load_seed_result(path: str | Path, seed_id: int) -> dict[str, Any]:
    payload = load_seed_manifest(path)
    for result in payload["seeds"]:
        if int(result.get("seed_id", -1)) == int(seed_id):
            return result
    raise KeyError(f"seed_id={seed_id} is not present in {path}")


def _resolve_manifest_path(manifest_path: Path, declared: str) -> Path:
    candidate = Path(declared).expanduser()
    if candidate.is_absolute():
        return candidate.resolve()
    candidates = [parent / candidate for parent in manifest_path.parents]
    return next(
        (item.resolve() for item in candidates if item.is_file()),
        candidates[-1].resolve(),
    )


def resolve_seed_scene(path: str | Path, seed_id: int) -> Path | None:
    """Resolve and verify a v2 seed's frozen scene USD.

    Schema-v1 manifests store object poses that are applied after reset.  The
    single-skill schema-v2 manifests instead point at a complete USD per seed
    so articulated state, lighting, and navigation start pose are replayed as
    one immutable scene.  Returning ``None`` keeps the legacy path unchanged.
    """

    manifest_path = Path(path).expanduser().resolve()
    payload = load_seed_manifest(manifest_path)
    result = load_seed_result(manifest_path, seed_id)
    declared = result.get("scene_usd")
    if payload.get("schema_version") != 2 or not isinstance(declared, str):
        return None

    scene = _resolve_manifest_path(manifest_path, declared)
    if not scene.is_file():
        raise FileNotFoundError(f"seed {seed_id} scene USD does not exist: {scene}")

    expected_sha256 = result.get("scene_sha256")
    if not isinstance(expected_sha256, str) or len(expected_sha256) != 64:
        raise ValueError(f"seed {seed_id} has no valid scene_sha256 in {manifest_path}")
    digest = hashlib.sha256(scene.read_bytes()).hexdigest()
    if digest != expected_sha256:
        raise ValueError(
            f"seed {seed_id} scene SHA-256 mismatch: {digest} != {expected_sha256}"
        )
    return scene


def validate_seed_for_task(path: str | Path, seed_id: int, *, task_scene: str | Path) -> dict[str, Any]:
    """Load one seed and fail closed if it belongs to another scene."""
    manifest_path = Path(path).expanduser().resolve()
    payload = load_seed_manifest(manifest_path)
    result = load_seed_result(manifest_path, seed_id)
    expected = Path(task_scene).expanduser().resolve()
    declared = (
        payload.get("base_scene_usd")
        if payload.get("schema_version") == 2
        else payload.get("scene_usd")
    )
    if declared:
        if not isinstance(declared, str):
            raise TypeError("seed manifest scene path must be a string")
        declared_path = _resolve_manifest_path(manifest_path, declared)
        selected_scene = (
            resolve_seed_scene(manifest_path, seed_id)
            if payload.get("schema_version") == 2
            else None
        )
        accepted_scenes = {declared_path}
        if selected_scene is not None:
            accepted_scenes.add(selected_scene)
        if expected not in accepted_scenes:
            raise ValueError(
                "Seed manifest scene mismatch: task scene "
                f"{expected} is neither base scene {declared_path} nor selected "
                f"seed scene {selected_scene}"
            )
        if not declared_path.is_file():
            raise FileNotFoundError(f"seed manifest base scene does not exist: {declared_path}")
        expected_base_sha = payload.get("base_scene_sha256")
        if payload.get("schema_version") == 2:
            if not isinstance(expected_base_sha, str) or len(expected_base_sha) != 64:
                raise ValueError(f"schema-v2 seed manifest has no valid base_scene_sha256: {manifest_path}")
            actual_base_sha = hashlib.sha256(declared_path.read_bytes()).hexdigest()
            if actual_base_sha != expected_base_sha:
                raise ValueError(
                    f"seed manifest base scene SHA-256 mismatch: "
                    f"{actual_base_sha} != {expected_base_sha}"
                )
    if payload.get("schema_version") == 2:
        # Also verifies the selected immutable seed scene and its digest.
        resolve_seed_scene(manifest_path, seed_id)
    return result


def apply_seed_result(env, result: dict[str, Any], env_id: int = 0) -> None:
    """Apply stored rigid-object poses to one environment slot.

    Seed files store scene/world coordinates for slot zero.  For replicated
    environments the scene-local displacement is preserved and the target
    slot's ``env_origin`` is added, so scheduling a seed to another slot does
    not change its randomized state.
    """
    import torch

    ids = torch.tensor([env_id], device=env.device, dtype=torch.long)
    origin = env.scene.env_origins[env_id].detach().cpu().tolist()
    for name, state in result.get("object_states", {}).items():
        # Task scenes may expose a semantic alias (e.g. airfryer_basket) while
        # the offline manifest uses the logical object name (e.g. airfryer).
        asset_name = name
        try:
            asset = env.scene[asset_name]
        except (KeyError, ValueError):
            aliases = {"airfryer": "airfryer_basket", "model_apple_01": "apple"}
            asset_name = aliases.get(name, name)
            asset = env.scene[asset_name]
        if "position_delta_m" in state:
            default = asset.data.default_root_state[env_id, :3].detach().cpu().tolist()
            position = [float(default[i]) + float(state["position_delta_m"][i]) + float(origin[i]) for i in range(3)]
        else:
            position = list(state["position_world_m"])
            if env_id != 0:
                position[0] += float(origin[0])
                position[1] += float(origin[1])
                position[2] += float(origin[2])
        q = state["quaternion_wxyz"]
        if state.get("orientation_mode") == "delta":
            # Compose a small yaw delta with the asset's authored reset
            # orientation instead of replacing it with an absolute quaternion.
            base_q = asset.data.default_root_state[env_id, 3:7].detach().cpu().tolist()
            # wxyz Hamilton product: base * delta
            bw, bx, by, bz = base_q
            dw, dx, dy, dz = q
            q = [bw*dw-bx*dx-by*dy-bz*dz,
                 bw*dx+bx*dw+by*dz-bz*dy,
                 bw*dy-bx*dz+by*dw+bz*dx,
                 bw*dz+bx*dy-by*dx+bz*dw]
        pose = torch.tensor([position + q], device=env.device, dtype=torch.float32)
        asset.write_root_pose_to_sim(pose, env_ids=ids)
        asset.write_root_velocity_to_sim(torch.zeros((1, 6), device=env.device), env_ids=ids)
