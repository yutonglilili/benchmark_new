"""Identity and durable outcome for one continuous Frozen episode."""

from pathlib import Path
import time
import uuid
from . import skill_evidence as ev


def identity(cfg, tid, seed):
    a = cfg["frozen_assets"][tid]
    scene = a["records"][str(seed)]
    pair = ev.key([tid, seed, scene, a["base"], a["instruction"], cfg["series"]["protocol"]])
    return dict(
        ev.meta(cfg, tid),
        seed=seed,
        pair_id=pair,
        phase="frozen",
        trial_timeout_seconds=cfg["capx"]["trial_timeout_seconds"],
        parallel_samples=cfg["capx"]["parallel_samples"],
        synthesis=cfg["capx"]["synthesis"],
        visual_feedback=cfg["capx"]["visual_feedback"],
        feedback_cameras=cfg["capx"]["feedback_cameras"],
        image_differencing=cfg["capx"]["image_differencing"],
        submission="capx",
        trial_id=ev.key([cfg["series"]["run_id"], pair]),
        condition=cfg["series"]["condition"],
        bundle_sha256=cfg["series"]["bundle_sha256"],
        scene_sha256=scene["scene"],
        model=cfg["model"]["name"],
    )


def begin(cfg, root, tid, seed, entry):
    info = identity(cfg, tid, seed)
    info.update(
        attempt_id=uuid.uuid4().hex,
        started_at=entry["started_at"],
        bundle=cfg.get("frozen_bundle"),
        display_chars=cfg["series"]["display_chars"],
    )
    receipt = ev.begin_trial(root / "private_evidence", info)
    task = next(t for t in cfg["selected_tasks"] if t["task_id"] == tid)
    from .unified import ROOT
    from .seed_manifest import load_seed_result

    scene = load_seed_result(ROOT / task["seed_file"], seed)["scene_usd"]
    ev.put(
        Path(entry["output"]) / "series-job.json",
        dict(info, task_name=Path(task["task_file"]).stem, scene=str(ROOT / scene)),
        once=True,
    )
    entry.update(receipt=str(receipt.relative_to(root)), attempt_id=info["attempt_id"])
    return str(receipt)


def timeout_proof(out, limit):
    status = out / "stage-status.json"
    if not status.exists():
        return False
    s = ev.read(status)
    if s.get("status") not in ("running", "timed_out") or s.get("phase") != "trial":
        return False
    if abs(s["deadline"] - s["initialized_at"] - limit) > 0.1:
        return False
    if s["status"] == "timed_out":
        return s["finished_at"] >= s["deadline"] - 0.1
    f = out / "infrastructure-failure.json"
    if not f.exists():
        return False
    record = ev.read(f)
    return (
        record.get("reason") == "trial watchdog expired before native process unwound"
        and record["stage"] == s
        and record["observed_at"] >= s["deadline"]
    )


def reconcile(cfg, root, entry, tid, seed, valid, detail):
    out = root / "capx" / tid / f"seed_{seed}"
    info = identity(cfg, tid, seed)
    receipt = root / "private_evidence/trials" / info["trial_id"] / entry["attempt_id"] / "identity.json"
    if receipt != root / entry["receipt"] or not ev.read(receipt).items() >= info.items():
        raise ValueError("Wrong Frozen receipt")
    path = receipt.parent
    terminal = path / "trial.json"
    native = out.parent / info["model"].replace("/", "_") / out.name / "benchmark_results.json"
    limit = info["trial_timeout_seconds"]
    stage = out / "stage-status.json"
    clock = ev.read(stage) if stage.exists() else {}
    if clock and clock.get("status") != "initializing":
        if clock.get("phase") != "trial" or abs(clock["deadline"] - clock["initialized_at"] - limit) > 0.1:
            raise ValueError("Frozen worker used a different trial budget")
    expired = timeout_proof(out, limit)
    if clock.get("status") == "timed_out" and not expired:
        raise ValueError("Frozen timeout before the trial deadline")
    if terminal.exists():
        row = ev.read(terminal)
        ev.verify_trial(root / "private_evidence", row)
        if not row.items() >= info.items() or (row["result"]["status"] == "trial_timeout" and not expired):
            raise ValueError("Incompatible Frozen outcome")
        if row["result"].get("native_sha256") and (
            not valid or ev.digest(native) != row["result"]["native_sha256"]
        ):
            raise ValueError("Frozen native result changed")
        return row["result"]["status"]
    if not valid and not expired:
        if (
            native.exists()
            or (clock and clock["status"] not in ("running", "initializing"))
            or entry.get("returncode") == 124
        ):
            raise ValueError("Ambiguous Frozen terminal, inspect evidence: " + str(detail))
        return None
    if not ev.read(out / "series-job.json").items() >= info.items():
        raise ValueError("Frozen job metadata mismatch")
    loaded = ev.read(path / "loaded.json")
    reset = ev.read(path / "reset.json")
    if (
        not loaded.items() >= info.items()
        or reset["scene"] != info["scene_sha256"]
        or reset["seed"] != seed
        or loaded["instruction_sha256"] != ev.key(cfg["frozen_assets"][tid]["instruction"])
    ):
        raise ValueError("Wrong scene, instruction or skill bundle")
    if valid and not expired and clock.get("status") != "finished":
        raise ValueError("Unsettled Frozen terminal")
    if valid:
        (task,) = ev.read(native)["tasks"].values()
        (trial,) = task["trials"]
        result = dict(trial, native_sha256=ev.digest(native), native=str(native.relative_to(root)))
    else:
        progress = out / "trial-progress.json"
        result = dict(
            task_completed=False,
            execution_success=None,
            terminal_reason="trial_timeout",
            progress=ev.read(progress) if progress.exists() else None,
        )
    rounds = native.parent / "bounded_rounds.json"
    if not expired and not rounds.exists():
        raise ValueError("Missing continuous round record")
    if rounds.exists():
        clock = ev.read(rounds)
        if (
            clock["attempts"] != 1
            or clock["max_rounds"] != cfg["capx"]["max_rounds"]
            or len(clock["rounds"]) > cfg["capx"]["max_rounds"]
            or clock.get("trial_timeout_seconds") != cfg["capx"]["trial_timeout_seconds"]
        ):
            raise ValueError("Unexpected Frozen trial budget")
        if sum(r.get("status") == "executed" for r in clock["rounds"]) > len(
            ev.read(path / "execution-hits.json")["blocks"]
        ):
            raise ValueError("Frozen executed code without evidence")
        result.update(sim_steps=clock.get("sim_steps"), rounds=len(clock["rounds"]))
    if not expired and not any(out.glob("model-requests/*/request.json")):
        raise ValueError("No model request evidence")
    shown = {ev.read(p).get("request") for p in (path / "events").glob("*.json")}
    samples = {}
    for p in out.glob("model-requests/*/request.json"):
        req = ev.read(p)
        if (
            req["trial_id"] != info["trial_id"]
            or req["role"] != "code"
            or req.get("image_count") != len(info["feedback_cameras"])
            or req.get("feedback_cameras") != info["feedback_cameras"]
        ):
            raise ValueError("Unexpected Frozen model request")
        # A retry after silence keeps its original sample ID.
        if samples.setdefault(req["round"], req["sample_id"]) != req["sample_id"]:
            raise ValueError("Multiple Frozen code samples in one round")
        if not expired and req["request_id"] not in shown:
            raise ValueError("Request or experience delivery receipt missing")
    outcome = "trial_timeout" if expired and not result.get("task_completed") else "complete"
    result.update(status=outcome, finished_at=time.time())
    ev.trial_record(path, result, True)
    return outcome
