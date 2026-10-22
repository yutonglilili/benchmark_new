#!/usr/bin/env python3
"""Freeze one ASPIRE campaign skill tree and hash its experimental inputs."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _tree_files(root: Path) -> list[Path]:
    return sorted(path for path in root.rglob("*") if path.is_file())


def _tree_manifest(root: Path) -> tuple[list[dict[str, str]], str]:
    rows = [
        {"path": path.relative_to(root).as_posix(), "sha256": _sha256(path)}
        for path in _tree_files(root)
    ]
    digest = hashlib.sha256()
    for row in rows:
        digest.update(row["path"].encode("utf-8"))
        digest.update(b"\0")
        digest.update(row["sha256"].encode("ascii"))
        digest.update(b"\0")
    return rows, digest.hexdigest()


def freeze_snapshot(
    source: Path,
    destination: Path,
    manifest_path: Path,
    contract_inputs: Iterable[Path],
    *,
    metadata: dict[str, str] | None = None,
) -> dict:
    source = source.expanduser().resolve()
    destination = destination.expanduser().resolve()
    manifest_path = manifest_path.expanduser().resolve()
    inputs = [path.expanduser().resolve() for path in contract_inputs]
    if not source.is_dir() or not _tree_files(source):
        raise FileNotFoundError(f"working skill tree is missing or empty: {source}")
    if manifest_path.exists():
        existing = json.loads(manifest_path.read_text())
        files, tree_hash = _tree_manifest(destination)
        if not destination.is_dir() or files != existing['frozen_files'] or tree_hash != existing['frozen_tree_sha256']:
            raise RuntimeError("frozen skill tree does not match its manifest")
        if _tree_manifest(source) != (files, tree_hash):
            raise RuntimeError("working skills changed after freezing")
        return existing
    for path in inputs:
        if not path.is_file():
            raise FileNotFoundError(path)

    destination.parent.mkdir(parents=True, exist_ok=True)
    if not destination.exists():
        staging = destination.with_name(destination.name + ".tmp")
        if staging.exists():
            for path in staging.rglob("*"):
                path.chmod(0o755 if path.is_dir() else 0o644)
            staging.chmod(0o755)
            shutil.rmtree(staging)
        shutil.copytree(source, staging)
        source_files, source_tree_sha256 = _tree_manifest(source)
        staged_files, staged_tree_sha256 = _tree_manifest(staging)
        if staged_files != source_files or staged_tree_sha256 != source_tree_sha256:
            raise RuntimeError("staged frozen skill tree differs from working source")
        for path in _tree_files(staging):
            path.chmod(path.stat().st_mode & 0o555)
        for path in sorted(
            (item for item in staging.rglob("*") if item.is_dir()),
            reverse=True,
        ):
            path.chmod(0o555)
        staging.chmod(0o555)
        staging.replace(destination)
    files, tree_sha256 = _tree_manifest(destination)
    source_files, source_tree_sha256 = _tree_manifest(source)
    if files != source_files or tree_sha256 != source_tree_sha256:
        raise RuntimeError("published frozen skill tree differs from working source")
    for path in _tree_files(destination):
        path.chmod(path.stat().st_mode & 0o555)
    for path in sorted(
        (item for item in destination.rglob("*") if item.is_dir()),
        reverse=True,
    ):
        path.chmod(0o555)
    destination.chmod(0o555)

    result = {
        "schema_version": 1,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source": str(source),
        "frozen_directory": str(destination),
        "frozen_tree_sha256": tree_sha256,
        "frozen_files": files,
        "contract_inputs": [
            {"path": str(path), "sha256": _sha256(path)} for path in inputs
        ],
        "metadata": dict(sorted((metadata or {}).items())),
    }
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = manifest_path.with_name(manifest_path.name + ".tmp")
    temporary.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(manifest_path)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--destination", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--contract-input", type=Path, nargs="+", required=True)
    parser.add_argument(
        "--metadata",
        action="append",
        default=[],
        metavar="KEY=VALUE",
        help="Frozen campaign metadata; may be repeated.",
    )
    args = parser.parse_args()
    metadata: dict[str, str] = {}
    for item in args.metadata:
        key, separator, value = item.partition("=")
        if not separator or not key:
            parser.error(f"--metadata requires KEY=VALUE, got: {item!r}")
        if key in metadata:
            parser.error(f"duplicate metadata key: {key}")
        metadata[key] = value
    result = freeze_snapshot(
        args.source,
        args.destination,
        args.manifest,
        args.contract_input,
        metadata=metadata,
    )
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
