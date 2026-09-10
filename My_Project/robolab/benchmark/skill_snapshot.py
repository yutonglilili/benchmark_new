"""Validate immutable ASPIRE skill-library snapshot references."""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class SkillSnapshotReference:
    path: Path
    snapshot_id: str
    snapshot_manifest_sha256: str
    content_tree_sha256: str


def file_sha256(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


def snapshot_content_sha256(path: Path) -> str:
    """Hash snapshot content without the self-describing manifest."""
    digest = sha256()
    all_items = sorted(path.rglob("*"))
    symlinks = [item for item in all_items if item.is_symlink()]
    if symlinks:
        raise ValueError(f"skill snapshot must not contain symlinks: {symlinks[0]}")
    content_files = [
        item
        for item in all_items
        if item.is_file() and item.relative_to(path).as_posix() != "snapshot-manifest.json"
    ]
    if not content_files:
        raise ValueError("skill snapshot must contain at least one skill file")
    for item in content_files:
        relative = item.relative_to(path).as_posix()
        digest.update(relative.encode("utf-8"))
        digest.update(b"\0")
        digest.update(item.read_bytes())
    return digest.hexdigest()


def load_skill_snapshot_reference(
    raw: Any, *, project_root: Path
) -> SkillSnapshotReference:
    if not isinstance(raw, dict):
        raise TypeError("skill snapshot reference must be a mapping")
    expected_fields = {
        "path",
        "snapshot_manifest_sha256",
        "content_tree_sha256",
    }
    missing = expected_fields - set(raw)
    unknown = set(raw) - expected_fields
    if missing:
        raise ValueError(f"skill snapshot reference is missing fields: {sorted(missing)}")
    if unknown:
        raise ValueError(f"skill snapshot reference has unsupported fields: {sorted(unknown)}")

    source = Path(str(raw["path"])).expanduser()
    source = (source if source.is_absolute() else project_root / source).resolve()
    if not source.is_dir():
        raise FileNotFoundError(f"skill snapshot directory does not exist: {source}")
    manifest_path = source / "snapshot-manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"skill snapshot manifest does not exist: {manifest_path}")

    requested_manifest_hash = str(raw["snapshot_manifest_sha256"])
    requested_content_hash = str(raw["content_tree_sha256"])
    actual_manifest_hash = file_sha256(manifest_path)
    actual_content_hash = snapshot_content_sha256(source)
    if requested_manifest_hash != actual_manifest_hash:
        raise ValueError("skill snapshot manifest hash does not match the referenced snapshot")
    if requested_content_hash != actual_content_hash:
        raise ValueError("skill snapshot content hash does not match the referenced snapshot")

    try:
        payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"invalid skill snapshot manifest: {exc}") from exc
    snapshot_id = payload.get("snapshot_id")
    if payload.get("schema_version") != 1 or not isinstance(snapshot_id, str) or not snapshot_id:
        raise ValueError("skill snapshot manifest has an invalid schema or snapshot_id")
    if payload.get("content_tree_sha256") != actual_content_hash:
        raise ValueError("skill snapshot manifest content_tree_sha256 is invalid")
    return SkillSnapshotReference(
        path=source,
        snapshot_id=snapshot_id,
        snapshot_manifest_sha256=actual_manifest_hash,
        content_tree_sha256=actual_content_hash,
    )


def skill_snapshot_reference_to_dict(
    reference: SkillSnapshotReference,
) -> dict[str, str]:
    return {
        "path": str(reference.path),
        "snapshot_id": reference.snapshot_id,
        "snapshot_manifest_sha256": reference.snapshot_manifest_sha256,
        "content_tree_sha256": reference.content_tree_sha256,
    }


__all__ = [
    "SkillSnapshotReference",
    "file_sha256",
    "load_skill_snapshot_reference",
    "skill_snapshot_reference_to_dict",
    "snapshot_content_sha256",
]
