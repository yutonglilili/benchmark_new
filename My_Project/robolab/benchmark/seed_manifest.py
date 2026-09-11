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
    return payload


def load_seed_result(path: str | Path, seed_id: int) -> dict[str, Any]:
    payload = load_seed_manifest(path)
    for result in payload["seeds"]:
        if int(result.get("seed_id", -1)) == int(seed_id):
            return result
    raise KeyError(f"seed_id={seed_id} is not present in {path}")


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

    scene = Path(declared).expanduser()
    if not scene.is_absolute():
        # Generated paths are project-root relative.  Find the nearest parent
        # that resolves the declared path instead of relying on process cwd.
        candidates = [parent / scene for parent in manifest_path.parents]
        scene = next((candidate for candidate in candidates if candidate.is_file()), candidates[-1])
    scene = scene.resolve()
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
    result = load_seed_result(manifest_path, seed_id)
    expected = Path(task_scene).expanduser().resolve()
    declared = load_seed_manifest(manifest_path).get("scene_usd")
    if declared:
        declared_path = Path(declared)
        if not declared_path.is_absolute():
            # Generated manifests live under <project>/configs/benchmark/seeds.
            declared_path = (manifest_path.parents[3] / declared_path).resolve()
        if declared_path != expected:
            raise ValueError(
                f"Seed manifest scene mismatch: {declared_path} != task scene {expected}"
            )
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
