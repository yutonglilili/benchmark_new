#!/usr/bin/env python3
"""Disable selected USD joints in an existing optimization layer."""
from __future__ import annotations

import argparse
from pathlib import Path

from isaacsim import SimulationApp


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True, type=Path)
    ap.add_argument("--joint", action="append", required=True)
    args = ap.parse_args()
    app = SimulationApp({"headless": True})
    from pxr import Usd, UsdPhysics

    stage = Usd.Stage.Open(str(args.input), Usd.Stage.LoadAll)
    if stage is None:
        raise RuntimeError(f"could not open {args.input}")
    missing = []
    for path in args.joint:
        prim = stage.GetPrimAtPath(path)
        if not prim.IsValid() or not prim.IsA(UsdPhysics.Joint):
            missing.append(path)
            continue
        UsdPhysics.Joint(prim).CreateJointEnabledAttr().Set(False)
    if missing:
        raise RuntimeError(f"joint paths not found: {missing}")
    stage.GetRootLayer().Save()
    print(f"disabled {len(args.joint)} joints in {args.input}")
    app.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
