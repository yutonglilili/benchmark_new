#!/usr/bin/env python3
"""Prepare a fresh ASPIRE campaign tree; never starts a trial or service."""
from __future__ import annotations

import argparse, hashlib, json, shutil, sys, tempfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from robolab.benchmark.campaign_manifest import load_campaign_manifest
from robolab.benchmark.skill_snapshot import (
    skill_snapshot_reference_to_dict,
    snapshot_content_sha256,
)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def make_tree_writable(path: Path) -> None:
    for item in path.rglob("*"):
        item.chmod(0o755 if item.is_dir() else 0o644)
    path.chmod(0o755)


def resume_protocol_contract(protocol: dict) -> dict:
    """Project the immutable experiment inputs used for a resume comparison.

    ``preflight_report_sha256`` changes when the campaign controller receives
    a reliability-only repair.  It is provenance, rather than an experiment
    input, so it must not strand an interrupted campaign.  Every actual
    protocol field (including manifest, task, seed, model, service and
    execution contracts) remains compared exactly.
    """
    contract = dict(protocol)
    contract.pop("preflight_report_sha256", None)
    return contract


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("manifest", type=Path)
    ap.add_argument("campaign_root", type=Path)
    ap.add_argument("--service-config", type=Path, required=True)
    ap.add_argument("--model", default=None)
    ap.add_argument("--resume", action="store_true")
    args = ap.parse_args()
    manifest = load_campaign_manifest(args.manifest)
    if args.model is not None and args.model != manifest.protocol["model"]:
        raise SystemExit("--model must match the model pinned by the manifest")
    root = args.campaign_root.expanduser().resolve()
    if root.exists() and any(root.iterdir()) and not args.resume:
        raise SystemExit(f"campaign root is non-empty; pass --resume explicitly: {root}")
    root.mkdir(parents=True, exist_ok=True)
    protocol_path = root / "protocol-manifest.json"
    prior_entries = [
        path for path in root.iterdir()
        if path.name not in {"controller.lock", "preflight-report.json"}
    ]
    partial_skill_prepare = (
        args.resume
        and not protocol_path.is_file()
        and bool(prior_entries)
        and {path.name for path in prior_entries} <= {"skill-library"}
    )
    if args.resume and prior_entries and not protocol_path.is_file() and not partial_skill_prepare:
        raise SystemExit("cannot resume campaign without protocol-manifest.json")
    project = PROJECT_ROOT
    # Copy inputs once. Resume must prove the immutable campaign contract is
    # identical instead of refreshing it from mutable source files.
    repository_seed = project / "policies/ASPIRE/aspire/sim/.claude/lift2/skills"
    skill_src = (
        manifest.initial_skill_snapshot.path
        if manifest.initial_skill_snapshot is not None
        else repository_seed
    )
    skill_dst = root / "skill-library" / "working"
    if not skill_dst.exists():
        skill_dst.parent.mkdir(parents=True, exist_ok=True)
        # Frozen snapshots intentionally have read-only files *and directories*.
        # Build a writable copy in a sibling staging directory, remove the
        # source-only manifest there, validate it, and publish atomically.
        with tempfile.TemporaryDirectory(
            prefix=".working-prepare-", dir=skill_dst.parent
        ) as temporary:
            staged = Path(temporary) / "working"
            shutil.copytree(skill_src, staged)
            make_tree_writable(staged)
            # A snapshot manifest describes the immutable source directory. It
            # is provenance, not mutable skill content for the next campaign.
            (staged / "snapshot-manifest.json").unlink(missing_ok=True)
            if (
                manifest.initial_skill_snapshot is not None
                and snapshot_content_sha256(staged)
                != manifest.initial_skill_snapshot.content_tree_sha256
            ):
                raise RuntimeError("copied initial skill snapshot content hash mismatch")
            staged.replace(skill_dst)
    elif partial_skill_prepare:
        # Recover roots produced by the old non-atomic implementation, which
        # could fail after copytree while trying to unlink a manifest inside a
        # read-only copied directory.
        make_tree_writable(skill_dst)
        (skill_dst / "snapshot-manifest.json").unlink(missing_ok=True)
        if (
            manifest.initial_skill_snapshot is not None
            and snapshot_content_sha256(skill_dst)
            != manifest.initial_skill_snapshot.content_tree_sha256
        ):
            raise RuntimeError("partially copied initial skill snapshot content hash mismatch")
    source_record = (
        {
            "kind": "campaign_snapshot",
            **skill_snapshot_reference_to_dict(manifest.initial_skill_snapshot),
        }
        if manifest.initial_skill_snapshot is not None
        else {
            "kind": "repository_seed",
            "path": str(repository_seed),
            "content_tree_sha256": snapshot_content_sha256(repository_seed),
        }
    )
    source_record_path = root / "skill-library" / "source-snapshot.json"
    if source_record_path.is_file():
        if json.loads(source_record_path.read_text(encoding="utf-8")) != source_record:
            raise SystemExit("resume initial skill snapshot provenance differs")
    else:
        source_record_path.write_text(
            json.dumps(source_record, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    for name in ("promotions", "reports", "tasks"):
        (root / name).mkdir(exist_ok=True)
    for task in manifest.tasks:
        task_root = root / "tasks" / task.task_id
        task_root.mkdir(parents=True, exist_ok=True)
        for partition, ids in task.instances.items():
            for instance_id in ids:
                (task_root / partition / f"seed_{instance_id:02d}").mkdir(parents=True, exist_ok=True)
    protocol = {
        "schema_version": manifest.schema_version,
        "suite": manifest.suite,
        "manifest": str(manifest.path),
        "manifest_sha256": sha256(manifest.path),
        "service_config": str(args.service_config.resolve()),
        "service_config_sha256": sha256(args.service_config.resolve()),
        "preflight_report_sha256": (
            sha256(root / "preflight-report.json")
            if (root / "preflight-report.json").is_file()
            else None
        ),
        "model": args.model or manifest.protocol["model"],
        "tasks": [{"task_id": t.task_id, "task_file": str(t.task_file), "scene_usd": str(t.scene_usd) if t.scene_usd else None, "seed_file": str(t.seed_file) if t.seed_file else None, "instances": {k: list(v) for k, v in t.instances.items()}} for t in manifest.tasks],
        "execution": manifest.execution,
        "protocol": manifest.protocol,
        "experiment": manifest.experiment,
        "initial_skill_snapshot": source_record,
    }
    campaign_manifest_path = root / "manifest.yaml"
    if protocol_path.exists() or campaign_manifest_path.exists():
        if not args.resume or not protocol_path.is_file() or not campaign_manifest_path.is_file():
            raise SystemExit("campaign has partial immutable manifest artifacts")
        existing = json.loads(protocol_path.read_text(encoding="utf-8"))
        if resume_protocol_contract(existing) != resume_protocol_contract(protocol):
            raise SystemExit("resume contract differs from protocol-manifest.json")
        if sha256(campaign_manifest_path) != protocol["manifest_sha256"]:
            raise SystemExit("campaign manifest copy hash changed")
    else:
        shutil.copy2(manifest.path, campaign_manifest_path)
        protocol_path.write_text(
            json.dumps(protocol, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    print(f"Prepared campaign root: {root}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
