#!/usr/bin/env python3
"""Install or locally rebuild static navigation map caches & Kit RTX warm cache for Frozen evaluation."""

from __future__ import annotations

import glob
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
PROJECT_ROOT = HERE.parent
REPO_TOP = PROJECT_ROOT.parent
sys.path.insert(0, str(PROJECT_ROOT))


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(4 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def is_lfs_pointer(path: Path) -> bool:
    if not path.is_file() or path.stat().st_size > 1024:
        return False
    head = path.read_bytes()[:120]
    return head.startswith(b"version https://git-lfs.github.com/spec/v1")


def ensure_lfs_pulled(archives: list[dict], need_map_archives: bool) -> None:
    targets = [
        row["archive"]
        for row in archives
        if need_map_archives or row["name"] == "kit_5.0_rtx_20261218"
    ]
    missing_or_pointer = [
        name for name in targets if not (HERE / name).is_file() or is_lfs_pointer(HERE / name)
    ]
    if missing_or_pointer:
        include_arg = ",".join(f"My_Project/deployment_caches/{n}" for n in missing_or_pointer)
        print(f"[install_caches] Pulling Git LFS archives: {missing_or_pointer}", flush=True)
        subprocess.run(
            ["git", "lfs", "pull", f"--include={include_arg}"],
            cwd=REPO_TOP,
            check=True,
        )
    for row in archives:
        if not need_map_archives and row["name"] != "kit_5.0_rtx_20261218":
            continue
        p = HERE / row["archive"]
        if not p.is_file() or is_lfs_pointer(p):
            raise RuntimeError(f"Git LFS archive still not materialized: {p}")
        actual = sha256_file(p)
        if actual != row["archive_sha256"]:
            raise RuntimeError(f"Archive SHA-256 mismatch for {p.name}: expected {row['archive_sha256']}, got {actual}")


def verify_map_dir(directory: Path, expected_manifest_sha: str | None = None) -> bool:
    manifest_path = directory / "static_seed_manifest.json"
    if not manifest_path.is_file():
        return False
    if expected_manifest_sha and sha256_file(manifest_path) != expected_manifest_sha:
        return False
    data = json.loads(manifest_path.read_text())
    file_hashes = data.get("file_sha256", {})
    if not file_hashes:
        return False
    return all((directory / fname).is_file() for fname in file_hashes)


def extract_archive(archive_path: Path, outputs_root: Path, target_name: str) -> None:
    dest = outputs_root / target_name
    if dest.exists():
        shutil.rmtree(dest)
    print(f"[install_caches] Extracting {archive_path.name} -> {dest} ...", flush=True)
    subprocess.run(
        ["tar", "-C", str(outputs_root), "-xzf", str(archive_path)],
        check=True,
    )


def build_local_map_cache(outputs_root: Path, target_name: str, catalogs: list[str]) -> None:
    dest = outputs_root / target_name
    if verify_map_dir(dest):
        print(f"[install_caches] Local map cache already valid: {dest}", flush=True)
        return
    if dest.exists():
        shutil.rmtree(dest)
    py_exe = Path(sys.executable).resolve()
    env_root = py_exe.parents[1]
    env = dict(
        os.environ,
        OPENBLAS_NUM_THREADS="1",
        OMP_NUM_THREADS="1",
        PXR_WORK_THREAD_LIMIT="2",
    )
    usd_matches = glob.glob(str(env_root / "lib/python*/site-packages/isaacsim/extscache/omni.usd.libs-*"))
    if usd_matches:
        usd_dir = usd_matches[0]
        env["PYTHONPATH"] = f"{PROJECT_ROOT}:{usd_dir}" + (f":{env['PYTHONPATH']}" if env.get("PYTHONPATH") else "")
        env["LD_LIBRARY_PATH"] = f"{usd_dir}/bin:{env_root}/lib" + (
            f":{env['LD_LIBRARY_PATH']}" if env.get("LD_LIBRARY_PATH") else ""
        )
    else:
        env["PYTHONPATH"] = str(PROJECT_ROOT) + (f":{env['PYTHONPATH']}" if env.get("PYTHONPATH") else "")

    if len(catalogs) == 1:
        cmd = [str(py_exe), "-B", "scripts/assets/build_navigation_cache.py", "--catalog", catalogs[0], str(dest)]
    else:
        cmd = [str(py_exe), "-B", "scripts/assets/build_navigation_cache.py", str(dest)]
    print(f"[install_caches] Building local-path map cache {dest} via {' '.join(cmd)} ...", flush=True)
    subprocess.run(cmd, cwd=PROJECT_ROOT, env=env, check=True)
    if not verify_map_dir(dest):
        raise RuntimeError(f"Built map cache failed manifest verification: {dest}")


def main() -> None:
    manifest = json.loads((HERE / "manifest.json").read_text())
    outputs_root = Path(manifest["canonical_outputs_root"])
    try:
        outputs_root.mkdir(parents=True, exist_ok=True)
    except PermissionError as exc:
        raise SystemExit(
            f"Cannot create {outputs_root} ({exc}). Run once with sudo:\n"
            f"  sudo mkdir -p {outputs_root} && sudo chown -R $(whoami):$(id -gn) /data-training/lyt"
        )

    same_project_path = PROJECT_ROOT.resolve().as_posix() == manifest["canonical_project_path"]
    print(
        f"[install_caches] Local project path: {PROJECT_ROOT.resolve().as_posix()} "
        f"(matches canonical {manifest['canonical_project_path']}: {same_project_path})",
        flush=True,
    )

    ensure_lfs_pulled(manifest["archives"], need_map_archives=same_project_path)
    by_name = {row["name"]: row for row in manifest["archives"]}

    # 1. Install Kit RTX warm shader cache
    kit_dest = outputs_root / "kit_5.0_rtx_20261218"
    if not (kit_dest / "shadercache").is_dir():
        extract_archive(HERE / by_name["kit_5.0_rtx_20261218"]["archive"], outputs_root, "kit_5.0_rtx_20261218")
    else:
        print(f"[install_caches] Kit RTX cache already installed: {kit_dest}", flush=True)

    # 2. Install or rebuild the 3 static navigation map caches
    if same_project_path:
        for name in (
            "navigation_frozen_v4_20261229",
            "navigation_cache_v5_furniture_20261219",
            "navigation_cache_v5_combo_20261221",
        ):
            row = by_name[name]
            dest = outputs_root / name
            if verify_map_dir(dest, row["static_seed_manifest_sha256"]):
                print(f"[install_caches] Map cache already installed & verified: {dest}", flush=True)
            else:
                extract_archive(HERE / row["archive"], outputs_root, name)
                if not verify_map_dir(dest, row["static_seed_manifest_sha256"]):
                    raise RuntimeError(f"Extracted map cache failed verification: {dest}")
    else:
        print(
            "[install_caches] Project path differs from /home/lyt/benchmark_new/My_Project; "
            "building local-path-keyed static navigation caches from local USD assets (~3-4 min on CPU)...",
            flush=True,
        )
        build_local_map_cache(outputs_root, "navigation_frozen_v4_20261229", ["configs/benchmark/frozen_tasks.yaml"])
        build_local_map_cache(outputs_root, "navigation_cache_v5_combo_20261221", ["configs/benchmark/single_skill_tasks.yaml", "configs/benchmark/combo_tasks.yaml"])
        if not verify_map_dir(outputs_root / "navigation_cache_v5_furniture_20261219"):
            print("[install_caches] Mirroring navigation_cache_v5_combo_20261221 -> navigation_cache_v5_furniture_20261219 ...", flush=True)
            shutil.copytree(
                outputs_root / "navigation_cache_v5_combo_20261221",
                outputs_root / "navigation_cache_v5_furniture_20261219",
            )

    print("[install_caches] ALL CACHES READY.", flush=True)


if __name__ == "__main__":
    main()
