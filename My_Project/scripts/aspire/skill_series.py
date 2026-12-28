"""Run exactly one registered suite or a read-only inspection."""

import argparse
import fcntl
import json
import os
import subprocess
import urllib.request
from pathlib import Path
import sys
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts import benchmark
from robolab.benchmark import skill_series as ss, skill_evidence as ev, series_audit as audit
from robolab.benchmark.frozen_bundle import build
from robolab.benchmark.storage import output_path


def argv(root, unit, workers_per_task=None, gpus=None):
    suite = unit.split("-")[0]
    args = [
        "run",
        "--architecture",
        "capx" if suite == "frozen" else "aspire",
        "--config",
        str(ss.preset(suite)),
        "--output",
        str(ss.output(root, unit)),
        "--series-manifest",
        str(root / "series.json"),
    ]
    if suite == "combo":
        args += ["--evo-skill-library", str(root / "single/aspire/skill-library/frozen")]
    if suite == "frozen":
        kind = unit.split("-")[1]
        args += ["--frozen-condition", kind]
        args += ["--evaluation-seeds", *map(str, ss.FORMAL_FROZEN_EVALUATION_SEEDS)]
        if kind != "none":
            args += ["--frozen-bundle", str(root / "bundles" / kind)]
    if workers_per_task is not None:
        args += ["--workers-per-task", str(workers_per_task)]
    if gpus is not None:
        args += ["--gpus", *map(str, gpus)]
    return args


def hardware():
    command = [
        "nvidia-smi",
        "--query-gpu=index,uuid,memory.free,utilization.gpu",
        "--format=csv,noheader,nounits",
    ]
    try:
        return {
            row.split(",")[0]: row
            for row in subprocess.check_output(command, text=True, timeout=20).splitlines()
        }
    except (OSError, subprocess.SubprocessError):
        return {}


def preflight(root, aspire_library_source=None, gpus=None):
    if aspire_library_source is not None:
        source = aspire_library_source.expanduser().resolve(strict=True)
        if source.is_symlink() or not source.is_dir():
            raise ss.Pending("Aspire library source must be a real directory")
        aspire_library_source = source
    configs = ss.series_configs()
    protocol = ss.declaration(configs, True)
    path = root / "series.json"
    previous = ev.read(path) if path.exists() else {}
    source_record = None
    if aspire_library_source is not None:
        source_snapshot = ev.snapshot(aspire_library_source)
        source_record = {
            "path": str(aspire_library_source),
            "snapshot": source_snapshot,
            "version": ev.version(source_snapshot),
        }
    manifest = dict(
        schema_version=1,
        series_id=previous.get("series_id", uuid.uuid4().hex),
        protocol=protocol,
        sha256=ev.key(protocol),
        commands={u: argv(root, u) for u in ss.UNITS},
    )
    if source_record is not None:
        manifest["inputs"] = {"aspire_library_source": source_record}
    if previous and previous != manifest:
        raise ValueError("Existing series changed")
    from scripts.validation.check_skill_series import run_samples

    run_samples()
    services = {}
    devices = hardware()
    from robolab.benchmark.model_runtime import verified_codex

    for suite, cfg in configs.items():
        effective_groups = [[g] for g in gpus] if (gpus is not None and suite == "frozen") else cfg["runtime"]["gpu_groups"]
        checked_gpus = list(gpus) if (gpus is not None and suite == "frozen") else benchmark.physical_gpu_ids(cfg["runtime"])
        row = dict(gpus=effective_groups, services=cfg["services"], deployment=cfg["deployment"])
        try:
            row["codex"] = verified_codex(cfg["model"], benchmark.environment(cfg, root))
            row.update(status="ready", health=benchmark.check(cfg))
            if any(str(i) not in devices for i in checked_gpus):
                raise RuntimeError("GPU unavailable")
        except Exception as e:
            row.update(status="not_deployed", reason=type(e).__name__)
        for service in ("sam3", "contact_graspnet", "molmo"):
            url = cfg["services"][service].removesuffix("/v1") + "/health"
            try:
                opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                with opener.open(url, timeout=4) as r:
                    payload = r.read(65536)
                    try:
                        version = json.loads(payload).get("version")
                    except (ValueError, AttributeError):
                        version = None
                    row[service] = dict(status=r.status, version=version)
            except OSError:
                row[service] = dict(status="unavailable")
        services[suite] = row
    report = dict(
        series_id=manifest["series_id"],
        static="passed",
        temporary_samples="passed",
        services=services,
        gpus=devices,
        inputs={k: "pending_source" for k in ("S", "C", "ours")},
    )
    if aspire_library_source is not None:
        report["inputs"]["aspire_library_source"] = source_record
    ev.put(path, manifest, once=True)
    if not (root / "preflight.json").exists():
        ev.put(root / "preflight.json", report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if all(v["status"] == "ready" for v in services.values()) else 2


def status(root):
    if not (root / "series.json").exists():
        print("Run preflight first")
        return
    manifest = ev.read(root / "series.json")
    result = {}
    next_command = None
    for unit in ss.UNITS:
        p = ss.output(root, unit)
        frozen = unit.startswith("frozen")
        state = p / ("capx-state.json" if frozen else "aspire/state.json")
        rows = ev.read(state)["tasks"] if state.exists() else {}
        if frozen:
            seed_count = len(manifest["protocol"]["presets"]["frozen"]["seeds"]["evaluation"])
            task_count = len(manifest["protocol"]["presets"]["frozen"]["task_order"])
            total = task_count * seed_count
        else:
            total = 24 if unit == "single" else 10
        values = [r.get("status" if frozen else "evo", "pending") for r in rows.values()]
        done = values.count("complete") + values.count("trial_timeout")
        missing = 0
        for r in rows.values():
            if frozen and r.get("status") in ("complete", "trial_timeout"):
                if not r.get("receipt") or not (p / r["receipt"]).with_name("trial.json").exists():
                    missing += 1
        timeouts = values.count("trial_timeout")
        failures = sum(v in ("failed", "infrastructure_failed", "infrastructure_blocked") for v in values)
        if not frozen:
            failures += sum(r.get("fix") in ("failed", "infrastructure_blocked") for r in rows.values())
            for receipt in (p / "private_evidence/trials").glob("*/*/trial.json"):
                trial = ev.read(receipt)
                info = trial.get("result") or {}
                if trial["selected_attempt"]:
                    timeouts += int(
                        bool(
                            info.get("timed_out")
                            or info.get("policy_timed_out")
                            or "timeout" in str(info.get("terminal_reason", "")).lower()
                        )
                    )
                    missing += int(any(not (receipt.parent / n).is_file() for n in trial["evidence"]))
            if (p / "resolved.json").exists():
                cfg = ev.read(p / "resolved.json")
                for tid, r in rows.items():
                    if r.get("evo") == "complete":
                        try:
                            audit.check_task(p, cfg, tid)
                        except (OSError, KeyError, ValueError, RuntimeError):
                            missing += 1
        sealed = (p / "seal.json").exists()
        if sealed:
            try:
                audit.verify(p)
            except (OSError, ValueError, KeyError):
                missing += 1
        runtime = benchmark.run_status(p)["status"] if (p / "run.json").exists() else "pending"
        result[unit] = dict(
            complete=done,
            pending=total - done,
            fix=sum(r.get("fix") == "complete" for r in rows.values()),
            timeouts=timeouts,
            infrastructure_failed=failures,
            last_library=ev.read(p / "private_evidence/final-index.json")["version"]
            if (p / "private_evidence/final-index.json").exists()
            else None,
            missing_evidence=missing + values.count("unresolved"),
            sealed=sealed,
            status=runtime,
        )
        if not next_command and sealed and missing:
            next_command = "audit --scope " + ("all" if unit == "frozen-ours" else "aspire")
        if not next_command and not sealed:
            next_command = "status" if runtime == "running" else unit
    action = next_command or "audit --scope all"
    if next_command in ss.UNITS and (ss.output(root, next_command) / "resolved.json").exists():
        action += " --resume"
    if next_command == "frozen-ours":
        action += ' --ours-source "$OURS_COMBO_RUN"'
    print(
        json.dumps(
            dict(units=result, next=f'bash scripts/aspire/skill_series.sh {action} --root "{root}"'), indent=2
        )
    )


def run(root, args):
    unit = args.action
    dest = ss.output(root, unit)
    manifest = ev.read(root / "series.json")
    if unit == "frozen-ours" and args.ours_source and (root / "bindings/ours.json").exists():
        if str(args.ours_source.resolve()) != ev.read(root / "bindings/ours.json")["source"]:
            raise ValueError("Cannot replace Ours source")
    if (dest / "seal.json").exists():
        seal = audit.verify(dest)
        if (
            seal["series_id"] != manifest["series_id"]
            or seal["suite"] != unit
            or seal["protocol"] != ev.key(manifest["protocol"])
        ):
            raise ValueError("Wrong unit or run")
        print("Verified existing seal", unit)
        return 0
    if dest.exists() and any(dest.iterdir()) and not args.resume:
        raise ValueError("Existing run requires --resume")
    manifest = ss.registered(root)
    if unit == "combo":
        audit.verify(root / "single")
    if unit in ("frozen-aspire", "frozen-ours"):
        kind = unit.split("-")[1]
        lock = root / "bindings" / (kind + ".json")
        if kind == "aspire":
            recorded_source = manifest.get("inputs", {}).get("aspire_library_source", {})
            if args.aspire_library_source:
                source = args.aspire_library_source.resolve(strict=True)
                if source.is_symlink() or not source.is_dir():
                    raise ss.Pending("Aspire library source must be a real directory")
                if recorded_source and str(source) != recorded_source.get("path"):
                    raise ValueError("Cannot replace the preflight Aspire library source")
                external_source = True
            elif lock.exists() and ev.read(lock).get("external_source"):
                source = Path(ev.read(lock)["source"]).resolve(strict=True)
                external_source = True
            elif manifest.get("inputs", {}).get("aspire_library_source"):
                source = Path(
                    manifest["inputs"]["aspire_library_source"]["path"]
                ).resolve(strict=True)
                if source.is_symlink() or not source.is_dir():
                    raise ss.Pending("Recorded Aspire library source is unavailable")
                external_source = True
            else:
                audit.verify(root / "combo")
                source = root / "combo/aspire/skill-library/frozen"
                external_source = False
        elif args.ours_source:
            source = args.ours_source.resolve(strict=True)
            external_source = False
        elif lock.exists():
            source = Path(ev.read(lock)["source"])
            external_source = False
        else:
            raise ss.Pending("Pass --ours-source for the first binding")
        if lock.exists() and ev.read(lock)["source"] != str(source):
            raise ValueError("Frozen source cannot change")
        bundle = root / "bundles" / kind
        h = build(bundle, kind, source, manifest["series_id"])
        binding = dict(source=str(source), bundle_sha256=h)
        if kind == "aspire" and external_source:
            binding["external_source"] = True
        ev.put(lock, binding, once=True)
    if (dest / "run.json").exists() and benchmark.run_status(dest)["status"] == "complete":
        audit.seal(dest)
        return 0
    cfg = ss.config(unit.split("-")[0])
    devices = hardware()
    checked_gpus = list(args.gpus) if args.gpus is not None else benchmark.physical_gpu_ids(cfg["runtime"])
    if any(str(i) not in devices for i in checked_gpus):
        raise ss.Pending("Configured GPU unavailable")
    try:
        benchmark.check(cfg)
    except (OSError, RuntimeError, ValueError) as exc:
        raise ss.Pending("Deployment not ready for " + unit + ": " + type(exc).__name__) from exc
    ss.maps(cfg, True)
    # The series-only source flag is consumed above while creating the sealed
    # bundle. The nested benchmark entry point must receive only its own flags.
    command = argv(root, unit, args.workers_per_task, args.gpus)
    if args.dry_run:
        command[0] = "plan"
        print(json.dumps({"status": "validated", "command": command}, ensure_ascii=False, indent=2))
        return benchmark.main(command)
    rc = benchmark.main(command + (["--resume"] if args.resume else []))
    if rc:
        return 3
    audit.seal(dest)
    audit.verify(dest)
    return 0


def main(argv_=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["preflight", "status", "audit", *ss.UNITS])
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--workers-per-task", type=int,
                        help="Deployment worker override for a targeted resume")
    parser.add_argument("--gpus", type=int, nargs='+',
                        help="GPU groups for a targeted resume, one GPU id per group")
    parser.add_argument("--dry-run", action="store_true",
                        help="Bind and validate the run without starting simulation")
    parser.add_argument("--scope", choices=["aspire", "all"], default="aspire")
    parser.add_argument("--ours-source", type=Path)
    parser.add_argument(
        "--aspire-library-source",
        type=Path,
        help="External frozen Aspire library directory for frozen-aspire",
    )
    args = parser.parse_args(argv_)
    root = args.root.expanduser().resolve()
    if args.ours_source and args.action != "frozen-ours":
        parser.error("Only frozen-ours accepts a source")
    if args.aspire_library_source and args.action not in ("preflight", "frozen-aspire"):
        parser.error("Only preflight and frozen-aspire accept --aspire-library-source")
    if args.resume and args.action not in ss.UNITS:
        parser.error("Only run commands accept --resume")
    if args.dry_run and args.action not in ss.UNITS:
        parser.error("Only run commands accept --dry-run")
    try:
        if args.action == "status":
            status(root)
            return 0
        if args.action == "audit":
            if not (root / "series.json").exists():
                raise ss.Pending("Run preflight first")
            report = root / "audit" / (args.scope + ".json")
            try:
                pairs = audit.audit(root, args.scope)
            except Exception as exc:
                ev.put(report, dict(status="incomplete", error=str(exc)))
                raise
            units = {}
            unresolved = []
            for unit in ss.UNITS[: 4 if args.scope == "aspire" else 5]:
                directory = ss.output(root, unit)
                seal = ev.read(directory / "seal.json")
                entries = {}
                for name in ("entries", "sources", "trials", "requests"):
                    path = directory / "private_evidence/index" / (name + ".jsonl")
                    entries[name] = dict(path=str(path.relative_to(root)), sha256=ev.digest(path))
                    with path.open() as stream:
                        for line_number, line in enumerate(stream, 1):
                            row = json.loads(line)
                            if (
                                "unresolved" in (row.get("match_status"), row.get("status"))
                                or row.get("usage_status") == "unknown_or_partial"
                                or row.get("evidence_status") in ("partial", "interrupted")
                            ):
                                unresolved.append(
                                    dict(unit=unit, index=name, line=line_number, task_id=row["task_id"])
                                )
                units[unit] = dict(index=entries, terminal_counts=seal["terminal_counts"])
            ev.put(
                report, dict(status="verified", pairs=pairs, units=units, unresolved=unresolved, missing=[])
            )
            print("Verified pairs:", len(pairs))
            return 0
        if args.action == "preflight":
            if root.exists() and any(root.iterdir()) and not (root / "series.json").is_file():
                raise ValueError("Use a fresh series root")
            root.mkdir(parents=True, exist_ok=True)
        elif not (root / "preflight.json").exists():
            raise ss.Pending("Run preflight first")
        elif output_path(root) != root:
            raise ValueError("Use a canonical benchmark output path")
        lock = os.open(root, os.O_RDONLY)
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return (
                preflight(root, args.aspire_library_source, args.gpus)
                if args.action == "preflight"
                else run(root, args)
            )
        finally:
            os.close(lock)
    except ss.Pending as exc:
        print(exc, file=sys.stderr)
        return 2
    except (
        OSError,
        RuntimeError,
        KeyError,
        ValueError,
        TypeError,
        subprocess.SubprocessError,
        AssertionError,
    ) as exc:
        print(type(exc).__name__, exc, file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
