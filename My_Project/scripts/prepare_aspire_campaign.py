#!/usr/bin/env python3
"""Prepare a fresh ASPIRE campaign tree; never starts a trial or service."""
from __future__ import annotations

import argparse, hashlib, json, shutil
from pathlib import Path

from robolab.benchmark.campaign_manifest import load_campaign_manifest


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("manifest", type=Path)
    ap.add_argument("campaign_root", type=Path)
    ap.add_argument("--service-config", type=Path, required=True)
    ap.add_argument("--model", default=None)
    ap.add_argument("--resume", action="store_true")
    args = ap.parse_args()
    manifest = load_campaign_manifest(args.manifest)
    root = args.campaign_root.expanduser().resolve()
    if root.exists() and any(root.iterdir()) and not args.resume:
        raise SystemExit(f"campaign root is non-empty; pass --resume explicitly: {root}")
    root.mkdir(parents=True, exist_ok=True)
    project = Path(__file__).resolve().parents[1]
    # Copy inputs, never mutate the source manifest or skill library.
    shutil.copy2(manifest.path, root / "manifest.yaml")
    skill_src = project / "policies/ASPIRE/aspire/sim/.claude/lift2/skills"
    skill_dst = root / "skill-library-working"
    if not skill_dst.exists():
        shutil.copytree(skill_src, skill_dst)
    for name in ("stage1", "stage2", "promotions", "reports"):
        (root / name).mkdir(exist_ok=True)
    for task in manifest.tasks:
        for partition, ids in task.instances.items():
            stage = "stage1" if partition == "development" else "stage2"
            for instance_id in ids:
                d = root / stage / task.task_id / f"instance_{instance_id}"
                d.mkdir(parents=True, exist_ok=True)
                summary = d / "instance-summary.md"
                if not summary.exists():
                    summary.write_text(f"# {partition.title()} summary: {task.task_id} / instance {instance_id}\n\nStatus: pending\n", encoding="utf-8")
    protocol = {
        "schema_version": manifest.schema_version,
        "suite": manifest.suite,
        "manifest": str(manifest.path),
        "manifest_sha256": sha256(manifest.path),
        "service_config": str(args.service_config.resolve()),
        "service_config_sha256": sha256(args.service_config.resolve()),
        "model": args.model or manifest.protocol.get("model", "haiku"),
        "tasks": [{"task_id": t.task_id, "task_file": str(t.task_file), "scene_usd": str(t.scene_usd) if t.scene_usd else None, "seed_file": str(t.seed_file) if t.seed_file else None, "instances": {k: list(v) for k, v in t.instances.items()}} for t in manifest.tasks],
        "execution": manifest.execution,
        "protocol": manifest.protocol,
    }
    (root / "protocol-manifest.json").write_text(json.dumps(protocol, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    state = root / "campaign-state.md"
    if not state.exists():
        state.write_text("# ASPIRE Campaign State\n\nStatus: preflight-approved\n\nArtifacts are created by native Coordinator/Actor/evaluator only.\n", encoding="utf-8")
    print(f"Prepared campaign root: {root}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
