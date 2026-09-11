from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from robolab.benchmark.seed_manifest import resolve_seed_scene


def _write_manifest(tmp_path: Path, scene: Path, digest: str) -> Path:
    manifest = tmp_path / "assets" / "task" / "seeds" / "manifest.json"
    manifest.parent.mkdir(parents=True, exist_ok=True)
    relative_scene = scene.relative_to(tmp_path)
    manifest.write_text(
        json.dumps(
            {
                "schema_version": 2,
                "seeds": [
                    {
                        "seed_id": 1,
                        "scene_usd": str(relative_scene),
                        "scene_sha256": digest,
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    return manifest


def test_resolve_seed_scene_verifies_project_relative_v2_scene(tmp_path: Path):
    scene = tmp_path / "assets" / "task" / "seeds" / "development" / "seed_0001.usda"
    scene.parent.mkdir(parents=True)
    scene.write_text("#usda 1.0\n", encoding="utf-8")
    digest = hashlib.sha256(scene.read_bytes()).hexdigest()
    manifest = _write_manifest(tmp_path, scene, digest)

    assert resolve_seed_scene(manifest, 1) == scene.resolve()


def test_resolve_seed_scene_rejects_hash_mismatch(tmp_path: Path):
    scene = tmp_path / "assets" / "task" / "seeds" / "development" / "seed_0001.usda"
    scene.parent.mkdir(parents=True)
    scene.write_text("#usda 1.0\n", encoding="utf-8")
    manifest = _write_manifest(tmp_path, scene, "0" * 64)

    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        resolve_seed_scene(manifest, 1)


def test_resolve_seed_scene_leaves_schema_v1_on_legacy_path(tmp_path: Path):
    manifest = tmp_path / "legacy.json"
    manifest.write_text(
        json.dumps({"schema_version": 1, "seeds": [{"seed_id": 1, "object_states": {}}]}),
        encoding="utf-8",
    )

    assert resolve_seed_scene(manifest, 1) is None
