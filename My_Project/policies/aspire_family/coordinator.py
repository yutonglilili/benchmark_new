"""Campaign-level coordinator for the RoboLab ASPIRE family.

The original ASPIRE repository keeps the simulator trial runner separate from
the paper-level coordinator.  This module is the thin campaign layer for
My_Project: it schedules task/instance jobs, persists state, creates frozen
skill snapshots, and invokes the unchanged ASPIRE trial runner in subprocesses.
CaP-X is deliberately not imported here.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _safe(value: str) -> str:
    return "".join(c if c.isalnum() or c in "._-" else "_" for c in value).strip("._-") or "task"


@dataclass
class TaskSpec:
    task_id: str
    task_file: Path
    debug_instances: list[Any] = field(default_factory=lambda: [1])
    validation_instances: list[Any] = field(default_factory=list)
    heldout_instances: list[Any] = field(default_factory=list)


class CampaignCoordinator:
    """Durable, restartable coordinator for task-level ASPIRE protocols."""

    def __init__(self, campaign_file: Path, *, model: str, resume: bool = True) -> None:
        self.campaign_file = campaign_file.resolve()
        self.model = model
        self.resume = resume
        self.spec = self._load_yaml(self.campaign_file)
        self.name = str(self.spec.get("campaign", self.campaign_file.stem))
        stamp = str(self.spec.get("run_timestamp") or datetime.now().strftime("run_%Y%m%d_%H%M%S"))
        root_cfg = self.spec.get("output_dir")
        self.root = Path(root_cfg).expanduser() if root_cfg else PROJECT_ROOT / "outputs" / self.name / model / stamp
        self.root = self.root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.state_path = self.root / "campaign_state.json"
        self.manifest_path = self.root / "manifest.json"
        skill_cfg = self.spec.get("skill_library", {}) or {}
        self.skill_path = Path(skill_cfg.get("path", self.root / "skills" / "library.json")).expanduser()
        if not self.skill_path.is_absolute():
            self.skill_path = (self.root / self.skill_path).resolve()
        self.snapshot_dir = self.root / "skills"
        self.snapshot_dir.mkdir(parents=True, exist_ok=True)
        self.tasks = self._parse_tasks(self.spec.get("tasks", []))
        if not self.tasks:
            raise ValueError("campaign must contain at least one task")
        missing = [f"{t.task_id}: {t.task_file}" for t in self.tasks if not t.task_file.is_file()]
        if missing:
            raise FileNotFoundError("Campaign task files not found:\n" + "\n".join(missing))
        self.state = self._load_state()
        self._write_manifest()

    @staticmethod
    def _load_yaml(path: Path) -> dict[str, Any]:
        try:
            from omegaconf import OmegaConf
            data = OmegaConf.to_container(OmegaConf.load(path), resolve=True)
            return dict(data or {})
        except Exception:
            import yaml  # type: ignore
            return dict(yaml.safe_load(path.read_text(encoding="utf-8")) or {})

    def _parse_tasks(self, raw: Any) -> list[TaskSpec]:
        if isinstance(raw, dict):
            raw = [dict(v, task_id=k) if isinstance(v, dict) else {"task_id": k, "task_file": v}
                   for k, v in raw.items()]
        result: list[TaskSpec] = []
        for i, item in enumerate(raw or []):
            if isinstance(item, str):
                item = {"task_file": item}
            task_file = Path(str(item.get("task_file", ""))).expanduser()
            if not task_file.is_absolute():
                task_file = (PROJECT_ROOT / task_file).resolve()
            task_id = str(item.get("task_id") or task_file.stem or f"task_{i:03d}")
            result.append(TaskSpec(
                task_id=task_id,
                task_file=task_file,
                debug_instances=list(item.get("debug_instances", item.get("instances", [1])) or []),
                validation_instances=list(item.get("validation_instances", []) or []),
                heldout_instances=list(item.get("heldout_instances", []) or []),
            ))
        return result

    def _load_state(self) -> dict[str, Any]:
        if self.resume and self.state_path.is_file():
            return json.loads(self.state_path.read_text(encoding="utf-8"))
        return {
            "campaign": self.name,
            "model": self.model,
            "created_at": _now(),
            "updated_at": _now(),
            "protocol": str(self.spec.get("protocol", "skill_build")),
            "skill_path": str(self.skill_path),
            "skill_snapshot": None,
            "tasks": {t.task_id: {"status": "pending"} for t in self.tasks},
        }

    def _save_state(self) -> None:
        self.state["updated_at"] = _now()
        tmp = self.state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(tmp, self.state_path)

    def _write_manifest(self) -> None:
        manifest = {
            "campaign": self.name,
            "protocol": self.spec.get("protocol", "skill_build"),
            "model": self.model,
            "campaign_file": str(self.campaign_file),
            "project_root": str(PROJECT_ROOT),
            "created_at": _now(),
            "tasks": [{
                "task_id": t.task_id,
                "task_file": str(t.task_file),
                "debug_instances": t.debug_instances,
                "validation_instances": t.validation_instances,
                "heldout_instances": t.heldout_instances,
            } for t in self.tasks],
        }
        self.manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    def _stage_dir(self, task: TaskSpec, stage: str, attempt: str = "") -> Path:
        suffix = f"_{attempt}" if attempt else ""
        path = self.root / f"{_safe(task.task_id)}{suffix}" / stage
        path.mkdir(parents=True, exist_ok=True)
        return path

    @staticmethod
    def _instance_count(values: list[Any], default: int = 1) -> int:
        return max(1, len(values)) if values else default

    def _invoke_trial(self, task: TaskSpec, stage: str, *, instances: list[Any],
                      skill_path: Path | None, replay_code: Path | None = None,
                      attempt: str = "", gpu: int | None = None,
                      prompt_context: Path | None = None) -> tuple[int, Path]:
        out = self._stage_dir(task, stage, attempt)
        cmd = [sys.executable, "-m", "policies.aspire_family.evaluate",
               "--task-file", str(task.task_file), "--model", self.model,
               "--total-trials", str(self._instance_count(instances)),
               "--output-dir", str(out), "--evaluation-mode", str(self.spec.get("evaluation_mode", "fast")),
               "--headless"]
        server_url = str(self.spec.get("server_url") or os.environ.get(
            "GPT_SERVER_URL", "http://127.0.0.1:8110/chat/completions"))
        cmd += ["--server-url", server_url]
        api_key = self.spec.get("api_key") or os.environ.get("GPT_SERVER_API_KEY")
        if api_key:
            cmd += ["--api-key", str(api_key)]
        service_config = self.spec.get("service_config") or os.environ.get("SERVICE_CONFIG")
        if service_config:
            cmd += ["--service-config", str(service_config)]
        if skill_path is not None and skill_path.is_file():
            cmd += ["--skill-library-path", str(skill_path)]
        if replay_code is not None:
            cmd += ["--replay-code", str(replay_code)]
        if prompt_context is not None and prompt_context.is_file():
            cmd += ["--prompt-context-file", str(prompt_context)]
        env = os.environ.copy()
        env.pop("ASPIRE_CAMPAIGN_FILE", None)
        env["ASPIRE_INSTANCE_IDS"] = json.dumps(instances)
        env["ASPIRE_CAMPAIGN"] = self.name
        env["ASPIRE_STAGE"] = stage
        if gpu is not None:
            env["CUDA_VISIBLE_DEVICES"] = str(gpu)
            env["ASPIRE_ASSIGNED_GPU"] = str(gpu)
        print(f"[ASPIRE coordinator] {task.task_id} {stage}: {' '.join(cmd)}", flush=True)
        started = time.time()
        proc = subprocess.run(cmd, cwd=PROJECT_ROOT, env=env)
        meta = out / "coordinator_job.json"
        meta.write_text(json.dumps({"task_id": task.task_id, "stage": stage,
                                    "instances": instances, "returncode": proc.returncode,
                                    "elapsed_s": time.time() - started,
                                    "skill_snapshot": str(skill_path) if skill_path else None,
                                    "replay_code": str(replay_code) if replay_code else None},
                                   indent=2) + "\n", encoding="utf-8")
        return proc.returncode, out

    @staticmethod
    def _find_code(root: Path, *, success_only: bool = False) -> Path | None:
        candidates = []
        for p in root.rglob("code.py"):
            # Trial directory names are authoritative; avoid intermediate
            # config/code_init files.  A failed development trial still has a
            # valid program that must be replayed on the next instance.
            if success_only and "taskcompleted_1" not in str(p.parent):
                continue
            if p.parent.name.startswith("trial_"):
                candidates.append(p)
        return sorted(candidates, key=lambda p: p.stat().st_mtime, reverse=True)[0] if candidates else None

    @classmethod
    def _find_success_code(cls, root: Path) -> Path | None:
        return cls._find_code(root, success_only=True)

    @classmethod
    def _has_success(cls, root: Path) -> bool:
        return cls._find_success_code(root) is not None

    def _extract_success_skills(self, output_root: Path, task_id: str) -> list[str]:
        """Use the original SkillLibrary extractor on successful trial code."""
        names: list[str] = []
        try:
            sys.path.insert(0, str(PROJECT_ROOT / "policies" / "ASPIRE"))
            from aspire.sim.cap.skills import SkillLibrary
            lib = SkillLibrary(path=self.skill_path)
            for code_path in output_root.rglob("code.py"):
                if "taskcompleted_1" not in str(code_path.parent):
                    continue
                names.extend(lib.extract_from_code(code_path.read_text(encoding="utf-8"), task_name=task_id))
            lib.save()
        except Exception as exc:
            print(f"[ASPIRE coordinator] skill extraction warning: {exc}", flush=True)
        return sorted(set(names))

    def _snapshot(self, label: str) -> Path:
        target = self.snapshot_dir / f"snapshot-{label}.json"
        if self.skill_path.is_file():
            shutil.copy2(self.skill_path, target)
        else:
            target.write_text(json.dumps({"skills": {}}, indent=2) + "\n", encoding="utf-8")
            self.skill_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, self.skill_path)
        self.state["skill_snapshot"] = str(target)
        self._save_state()
        return target

    def _run_skill_build(self) -> None:
        source_ids = {str(x) for x in self.spec.get("source_tasks", [])}
        target_ids = {str(x) for x in self.spec.get("target_tasks", [])}
        # If omitted, protocol uses all listed tasks as build tasks.  The
        # caller can explicitly mark the frozen transfer subset.
        build = [t for t in self.tasks if not source_ids or t.task_id in source_ids]
        targets = [t for t in self.tasks if t.task_id in target_ids]
        chunk_size = int(self.spec.get("chunk_size", 0) or 0)
        if chunk_size <= 0:
            chunk_size = len(build)  # sequential barrier by default
        parallelism = max(1, int(self.spec.get("parallelism", 1) or 1))
        gpu_ids = [int(x) for x in (self.spec.get("gpu_ids", []) or [])]
        for start in range(0, len(build), chunk_size):
            chunk = build[start:start + chunk_size]
            previous_snapshot = self.state.get("skill_snapshot")
            pending = [t for t in chunk if self.state["tasks"][t.task_id].get("status") not in {"build_done", "done"}]

            def run_one(item: tuple[int, TaskSpec]) -> tuple[TaskSpec, int, Path]:
                index, task = item
                entry = self.state["tasks"][task.task_id]
                entry["status"] = "stage1_running"
                gpu = gpu_ids[index % len(gpu_ids)] if gpu_ids else None
                rc, out = self._invoke_trial(
                    task, "stage1_generate", instances=task.debug_instances[:1] or [1],
                    skill_path=Path(previous_snapshot) if previous_snapshot else None,
                    gpu=gpu,
                )
                return task, rc, out

            if parallelism > 1 and len(pending) > 1:
                with concurrent.futures.ThreadPoolExecutor(max_workers=min(parallelism, len(pending))) as pool:
                    results = list(pool.map(run_one, enumerate(pending)))
            else:
                results = [run_one((i, t)) for i, t in enumerate(pending)]
            # Chunk barrier: only now mutate the shared library.  This prevents
            # tasks in the same parallel chunk from seeing each other's skills.
            for task, rc, out in results:
                entry = self.state["tasks"][task.task_id]
                # A build task owns one generated program.  If it has multiple
                # debug instances, replay that program rather than issuing a
                # fresh model request for every instance.
                code = self._find_code(out)
                replay_out = out
                if code is not None and len(task.debug_instances) > 1:
                    _, replay_out = self._invoke_trial(
                        task, "stage1_replay", instances=task.debug_instances[1:],
                        skill_path=Path(previous_snapshot) if previous_snapshot else None,
                        replay_code=code,
                    )
                entry.update({"status": "stage1_done" if (self._has_success(out) or self._has_success(replay_out)) else "failed",
                              "stage1_returncode": rc, "stage1_output": str(out),
                              "stage1_code": str(code) if code else None,
                              "skills_extracted": sorted(set(
                                  self._extract_success_skills(out, task.task_id)
                                  + self._extract_success_skills(replay_out, task.task_id)))})
                self._save_state()
            # Chunk barrier: no task in the chunk sees another task's newly
            # extracted skills; the next chunk sees this frozen snapshot.
            snap = self._snapshot(f"N{start + len(chunk)}")
            for task in chunk:
                self.state["tasks"][task.task_id]["skill_snapshot_out"] = str(snap)
            self._save_state()
        if targets:
            frozen = Path(self.state.get("skill_snapshot") or self._snapshot(f"N{len(build)}"))
            self._run_frozen_targets(targets, frozen)

    def _run_frozen_targets(self, targets: list[TaskSpec], snapshot: Path) -> None:
        for task in targets:
            entry = self.state["tasks"][task.task_id]
            if entry.get("status") == "done":
                continue
            entry["status"] = "transfer_running"
            self._save_state()
            instances = task.heldout_instances or task.validation_instances or task.debug_instances
            rc, out = self._invoke_trial(task, "frozen_transfer", instances=instances, skill_path=snapshot)
            entry.update({"status": "done" if self._has_success(out) else "failed",
                          "transfer_returncode": rc, "transfer_output": str(out),
                          "skill_snapshot_in": str(snapshot)})
            self._save_state()

    def _run_fix_loop(self) -> None:
        for task in self.tasks:
            entry = self.state["tasks"][task.task_id]
            if entry.get("status") == "done":
                continue
            entry["status"] = "stage1_running"
            self._save_state()
            snapshot = Path(self.state["skill_snapshot"]) if self.state.get("skill_snapshot") else None
            # Generate one program, then replay that frozen program across the
            # remaining development instances.  This mirrors the original
            # actor's code-generation → debug-replay separation instead of
            # silently generating unrelated code for every seed.
            first = task.debug_instances[:1] or [1]
            rc, out = self._invoke_trial(task, "stage1_generate", instances=first, skill_path=snapshot)
            code = self._find_code(out)
            replay_out = out
            if code is not None and len(task.debug_instances) > 1:
                _, replay_out = self._invoke_trial(
                    task, "stage1_replay", instances=task.debug_instances[1:],
                    skill_path=snapshot, replay_code=code)
            entry.update({"stage1_returncode": rc, "stage1_output": str(replay_out),
                          "stage1_code": str(code) if code else None,
                          "skills_extracted": sorted(set(
                              self._extract_success_skills(out, task.task_id)
                              + self._extract_success_skills(replay_out, task.task_id)))})
            # Promotion happens at the task barrier, before the next task is
            # started, matching the original Fix Loop's visibility rule.
            snap = self._snapshot(f"N{list(self.state['tasks']).index(task.task_id) + 1}")
            entry["skill_snapshot_out"] = str(snap)
            if task.heldout_instances and code:
                entry["status"] = "stage2_running"
                self._save_state()
                rc2, out2 = self._invoke_trial(task, "stage2_heldout", instances=task.heldout_instances,
                                               skill_path=snap, replay_code=code)
                entry.update({"stage2_returncode": rc2, "stage2_output": str(out2),
                              "status": "done" if self._has_success(out2) else "failed"})
            else:
                entry["status"] = "stage1_done" if self._has_success(replay_out) or self._has_success(out) else "failed"
            self._save_state()

    def _run_evosearch(self) -> None:
        k = int(self.spec.get("population_size", 8))
        generations = int(self.spec.get("max_generations", 5))
        for task in self.tasks:
            entry = self.state["tasks"][task.task_id]
            if entry.get("status") == "done":
                continue
            task_root = self.root / _safe(task.task_id) / "evosearch"
            best: Path | None = None
            leaderboard: list[dict[str, Any]] = []
            parallelism = max(1, int(self.spec.get("parallelism", 1) or 1))
            gpu_ids = [int(x) for x in (self.spec.get("gpu_ids", []) or [])]
            for generation in range(generations):
                gen_rows: list[dict[str, Any]] = []
                def run_candidate(candidate: int) -> tuple[int, Path, Path | None]:
                    gpu = gpu_ids[candidate % len(gpu_ids)] if gpu_ids else None
                    context = None
                    if best is not None:
                        context = task_root / "current_best_context.txt"
                        context.parent.mkdir(parents=True, exist_ok=True)
                        context.write_text(
                            "Use the following previous candidate as a baseline. Propose a materially different or more robust program.\n\n"
                            + best.read_text(encoding="utf-8"), encoding="utf-8")
                    rc, out = self._invoke_trial(task, f"iter_{generation:02d}_candidate_{candidate:02d}",
                                                 instances=task.debug_instances[:1] or [1],
                                                 skill_path=Path(self.state["skill_snapshot"]) if self.state.get("skill_snapshot") else None,
                                                 attempt=f"g{generation:02d}_c{candidate:02d}", gpu=gpu,
                                                 prompt_context=context)
                    code = self._find_code(out)
                    replay_out = out
                    if code is not None and len(task.debug_instances) > 1:
                        _, replay_out = self._invoke_trial(
                            task, f"iter_{generation:02d}_candidate_{candidate:02d}_replay",
                            instances=task.debug_instances[1:],
                            skill_path=Path(self.state["skill_snapshot"]) if self.state.get("skill_snapshot") else None,
                            replay_code=code,
                            attempt=f"g{generation:02d}_c{candidate:02d}_replay", gpu=gpu)
                    return rc, replay_out, code

                if parallelism > 1 and k > 1:
                    with concurrent.futures.ThreadPoolExecutor(max_workers=min(parallelism, k)) as pool:
                        candidate_results = list(pool.map(run_candidate, range(k)))
                else:
                    candidate_results = [run_candidate(c) for c in range(k)]
                for candidate, (rc, out, code) in enumerate(candidate_results):
                    completed = len(list(out.rglob("*taskcompleted_1*")))
                    row = {"generation": generation, "candidate": candidate,
                           "returncode": rc, "completed_trials": completed,
                           "output": str(out), "code": str(code) if code else None}
                    gen_rows.append(row)
                # Select only after the complete generation has been
                # evaluated; this is the evolutionary generation barrier.
                winners = [r for r in gen_rows if r.get("code")]
                if winners:
                    winner = max(winners, key=lambda r: (int(r.get("completed_trials", 0)), -int(r["candidate"])))
                    best = Path(str(winner["code"]))
                leaderboard.extend(gen_rows)
                (task_root / f"iter_{generation:02d}").mkdir(parents=True, exist_ok=True)
                (task_root / f"iter_{generation:02d}" / "leaderboard.json").write_text(
                    json.dumps(gen_rows, indent=2) + "\n", encoding="utf-8")
            if best:
                shutil.copy2(best, task_root / "evosearch_best_code.py")
            entry.update({"status": "stage1_done" if best else "failed",
                          "leaderboard": leaderboard,
                          "best_code": str(task_root / "evosearch_best_code.py") if best else None})
            self._save_state()

    def run(self) -> int:
        protocol = str(self.spec.get("protocol", "skill_build")).lower()
        if protocol in {"skill_build", "transfer", "zeroshot_transfer"}:
            self._run_skill_build()
        elif protocol in {"fix_loop", "fix"}:
            self._run_fix_loop()
        elif protocol in {"evosearch", "evolutionary_search"}:
            self._run_evosearch()
        elif protocol in {"baseline", "smoke"}:
            self._run_frozen_targets(self.tasks, Path(self.state["skill_snapshot"]) if self.state.get("skill_snapshot") else self.skill_path)
        else:
            raise ValueError(f"Unknown ASPIRE protocol: {protocol}")
        self._save_state()
        failed = [k for k, v in self.state["tasks"].items() if v.get("status") == "failed"]
        print(f"[ASPIRE coordinator] campaign={self.name} protocol={protocol} root={self.root}", flush=True)
        print(f"[ASPIRE coordinator] tasks={len(self.tasks)} failed={len(failed)}", flush=True)
        return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run a durable ASPIRE RoboLab campaign")
    parser.add_argument("--campaign-file", type=Path, required=True)
    parser.add_argument("--model", default=os.environ.get("GPT_MODEL", "gpt-5.4"))
    parser.add_argument("--no-resume", action="store_true")
    args = parser.parse_args(argv)
    return CampaignCoordinator(args.campaign_file, model=args.model, resume=not args.no_resume).run()


if __name__ == "__main__":
    raise SystemExit(main())
