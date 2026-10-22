#!/usr/bin/env python3
"""Summarize recorded official outcomes; never infer success from tool flags."""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path


def summarize_run(path):
    report = json.loads(path.read_text())
    events = []
    trace = path.parent / "validation_trace.jsonl"
    if trace.exists():
        events = [json.loads(line) for line in trace.read_text().splitlines()]
    queries = [e["data"] for e in events if e["kind"] == "privileged_query"]
    errors = [e["data"] for e in events if e["kind"] == "privileged_error"]
    tcp = [e["data"] for e in events if e["kind"] == "tcp_target_validation"]
    progress = [e["data"] for e in events if e["kind"] == "joint_progress"]
    constraints = [e["data"] for e in events if e["kind"] == "candidate_trajectory_validation"]
    trajectories = [e["data"] for e in events if e["kind"] == "derived_joint_trajectory"]
    selection = [e["data"] for e in events if e["kind"] == "derived_grasp"]
    final = [e["data"] for e in events if e["kind"] in ("articulation_final", "placement_final")]
    source_mismatch = []
    for name, expected in report["source_sha256"].items():
        source = path.parent / "source" / name
        if not source.is_file() or hashlib.sha256(source.read_bytes()).hexdigest() != expected:
            source_mismatch.append(name)
    setup = report["status"] == "setup_error" or ("Scene file not found" in report.get("error", {}).get("message", ""))
    directional_progress = []
    if trajectories and progress:
        initial = trajectories[0]["initial_q"]
        sign = 1 if trajectories[0]["target_q"] > initial else -1
        previous = initial
        for sample in progress:
            current = sample["actual"]["position"]
            directional_progress.append(sign * (current - previous))
            previous = current
    return {
        "report": str(path.resolve()), "task": report["task"], "seed": report["seed"],
        "variant": report["variant"], "gpu": report["gpu"], "status": report["status"],
        "setup_error": setup, "official_success": report["task_completed"],
        "official_env_results": report.get("official_env_results"),
        "error": report.get("error", {}).get("message"),
        "privileged_calls": report.get("privileged_calls", 0),
        "privileged_errors": report.get("privileged_errors", 0),
        "query_error_details": errors,
        "interface_counts": dict(Counter(q["interface"] for q in queries)),
        "max_summary_chars": report.get("max_summary_chars", 0),
        "observed_sim_steps": sorted({q["stamp"]["sim_step"] for q in queries}),
        "initial_stability": [{k: x[k] for k in ("entity", "camera", "visible_pixels", "repeat_pose_consistent") if k in x}
                              for x in report.get("initial_stability", [])],
        "tcp_physics_agreement_max_m": max((x["public_vs_physics_tcp_error_m"] for x in tcp
                                            if "public_vs_physics_tcp_error_m" in x), default=None),
        "joint_progress_samples": len(progress),
        "maximum_measured_joint_travel": max((abs(x["actual"]["position"]-trajectories[0]["initial_q"])
                                               for x in progress), default=None) if trajectories else None,
        "joint_motion_away_from_goal_samples": sum(x < -.0003 for x in directional_progress),
        "last_joint_progress": progress[-1] if progress else None,
        "contact_flag_false_samples": sum(not x["target_contact"] for x in progress),
        "trajectory_checks": constraints, "grasp_derivation": selection[:1],
        "final_measurement": final[-1] if final else None,
        "source_snapshot_mismatches": source_mismatch,
        "shared_source_changes": report.get("shared_source_changes", []),
        "wall_seconds": report.get("wall_seconds"),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs-root", type=Path, required=True)
    parser.add_argument("--cohort", type=Path, required=True,
                        help="JSON array of report paths relative to runs-root, selected before interpreting outcomes")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--require-complete", action="store_true")
    args = parser.parse_args()
    selected = set(json.loads(args.cohort.read_text()))
    runs = [summarize_run(p) for p in sorted(args.runs_root.glob("v*/*/report.json"))]
    cohort = [r for r in runs if str(Path(r["report"]).relative_to(args.runs_root.resolve())) in selected]
    if args.require_complete:
        if len(cohort) != len(selected) or any(r["status"] in ("starting", "running") for r in cohort):
            parser.error("selected cohort still has missing or unfinished reports")
    groups = defaultdict(list)
    for run in cohort:
        groups[(run["task"], run["variant"])].append(run)
    rates = [{"task": task, "variant": variant,
              "episodes": sum(r["status"] not in ("starting", "running") for r in items),
              "pending": sum(r["status"] in ("starting", "running") for r in items),
              "successes": sum(r["official_success"] for r in items),
              "seeds": [r["seed"] for r in items]}
             for (task, variant), items in sorted(groups.items())]
    live = [r for r in runs if not r["setup_error"] and r["status"] not in ("starting", "running")]
    interfaces = Counter()
    for run in live:
        interfaces.update(run["interface_counts"])
    output = {"scope": "handwritten privileged developer tools; not agent performance or nonprivileged-policy performance",
              "selected_cohort": cohort, "cohort_rates": rates,
              "all_development_and_validation_runs": runs,
              "live_interface_counts": dict(interfaces),
              "total_live_calls": sum(r["privileged_calls"] for r in live),
              "total_live_query_errors": sum(r["privileged_errors"] for r in live),
              "maximum_summary_chars": max((r["max_summary_chars"] for r in live), default=0),
              "missing_cohort_reports": sorted(selected - {str(Path(r["report"]).relative_to(args.runs_root.resolve())) for r in cohort}),
              "limits": ["small sample, no broad success-rate claim", "component ablations retain other privileged inputs",
                         "contact is not stable grasp ground truth", "visual/collision-source geometry is not the PhysX cooked hull",
                         "no agent candidate tool was generated or granted privileged access"]}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({k: output[k] for k in ("cohort_rates", "live_interface_counts", "total_live_calls", "total_live_query_errors", "maximum_summary_chars", "missing_cohort_reports")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
