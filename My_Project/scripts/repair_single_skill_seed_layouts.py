#!/usr/bin/env python3
"""Repair wall-facing furniture translations in selected seed manifests.

The bedside tables in Tasks 24/31/32/36 sit against the room's -X wall.  A
negative X sample moves them into that wall, so only that component is reset;
Y, yaw, articulated joint states, and lighting remain unchanged.
"""
from __future__ import annotations
import argparse, hashlib, json, re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TASKS = {
    24: "Task_24_open_drawerB2",
    31: "Task_31_open_doorA1",
    32: "Task_32_open_doorA2",
    36: "Task_36_close_doorA1",
}

def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()

def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tasks", nargs="+", type=int, default=sorted(TASKS))
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    for n in args.tasks:
        task = TASKS[n]
        mpath = ROOT / "assets/optimized_single_skill_tasks" / task / "seeds/manifest.json"
        manifest = json.loads(mpath.read_text())
        changed = 0
        for entry in manifest["seeds"]:
            state = next(iter(entry["root_states"].values()))
            delta = state.get("position_delta_m")
            if not delta or delta[0] >= 0:
                continue
            old = float(delta[0]); delta[0] = 0.0
            state["position_world_m"][0] = float(state["position_world_m"][0]) - old
            if args.dry_run:
                changed += 1; continue
            rel = entry["scene_usd"]
            p = ROOT / rel
            txt = p.read_text()
            # Replace only the furniture root's translate in this override.
            root_name = next(iter(entry["root_states"])).split("/")[-1]
            pat = re.compile(r"(over \"" + re.escape(root_name) + r"\"\s*\{.*?double3 xformOp:translate = \()[^)]*(\))", re.S)
            pos = state["position_world_m"]
            txt2, count = pat.subn(lambda m: m.group(1) + ", ".join(f"{float(x):.15g}" for x in pos) + m.group(2), txt, count=1)
            if count != 1:
                raise RuntimeError(f"could not locate root translation in {p}")
            p.write_text(txt2)
            entry["scene_sha256"] = sha(p)
            changed += 1
        if not args.dry_run:
            mpath.write_text(json.dumps(manifest, indent=2, ensure_ascii=True) + "\n")
        print(f"{task}: repaired {changed} negative-X seeds" + (" (dry run)" if args.dry_run else ""))

if __name__ == "__main__":
    main()
