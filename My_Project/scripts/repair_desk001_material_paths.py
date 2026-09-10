#!/usr/bin/env python3
"""Repair non-portable MDL paths embedded in the shared desk001 USD."""

from pathlib import Path

from pxr import Sdf, Usd


PROJECT_ROOT = Path(__file__).resolve().parents[1]
ASSET_PATH = PROJECT_ROOT / "assets/extwin/desk001/model_table_2.usd"
REWRITES = {
    "./Isaac Sim 4.5/isaac-sim-assets/Materials/2023_2_1/Automotive/Pristine/Fabric/Pristine_Fabric_Polyester_Seatbelt.mdl": (
        "../../materials/omniverse_2023_1/vMaterials_2/Fabric/Polyester_Charmeuse.mdl",
        "Polyester_Charmeuse",
    ),
    "./Isaac Sim 4.5/isaac-sim-assets/Materials/2023_2_1/Automotive/Pristine/Metal/Pristine_Metal_Black_Paint.mdl": (
        "../../materials/omniverse_2023_1/Base/Miscellaneous/Paint_Matte.mdl",
        "Paint_Matte",
    ),
}


def main() -> int:
    stage = Usd.Stage.Open(str(ASSET_PATH), Usd.Stage.LoadAll)
    if stage is None:
        raise RuntimeError(f"could not open {ASSET_PATH}")

    changed = 0
    for prim in stage.TraverseAll():
        source_attr = prim.GetAttribute("info:mdl:sourceAsset")
        if not source_attr:
            continue
        source = source_attr.Get()
        if not isinstance(source, Sdf.AssetPath) or source.path not in REWRITES:
            continue
        replacement, sub_identifier = REWRITES[source.path]
        if not (ASSET_PATH.parent / replacement).resolve().is_file():
            raise FileNotFoundError(f"replacement MDL does not exist: {replacement}")
        source_attr.Set(Sdf.AssetPath(replacement))
        sub_attr = prim.GetAttribute("info:mdl:sourceAsset:subIdentifier")
        if sub_attr:
            sub_attr.Set(sub_identifier)
        changed += 1

    if changed != 3:
        raise RuntimeError(f"expected to repair 3 MDL attributes, repaired {changed}")
    stage.GetRootLayer().Save()
    print(f"repaired {changed} MDL attributes in {ASSET_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
