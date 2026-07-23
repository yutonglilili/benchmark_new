# SPDX-License-Identifier: Apache-2.0
"""Convert the bundled ARX Lift2 URDF assets to an Isaac Sim USD.

Run with Isaac Sim's Python, for example:

    /home/sim/isaacsim/_build/linux-x86_64/release/python.sh \
        scripts/convert_arx_lift2_urdf_to_usd.py
"""

from __future__ import annotations

import argparse
from pathlib import Path
import xml.etree.ElementTree as ET

from isaacsim import SimulationApp


def parse_args() -> argparse.Namespace:
    repo_root = Path(__file__).resolve().parents[1]
    default_robot_dir = repo_root / "assets" / "robots" / "ARX-lift2"

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--robot-dir",
        type=Path,
        default=default_robot_dir,
        help="ARX Lift2 asset directory containing package.xml, urdf/, and meshes/.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=default_robot_dir / "usd",
        help="Directory where the converted USD should be written.",
    )
    parser.add_argument(
        "--merge-mesh",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="Merge visual meshes during import. Keep false for link-level debugging.",
    )
    parser.add_argument(
        "--collision-from-visuals",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="Regenerate collisions from visuals instead of using URDF collision meshes.",
    )
    parser.add_argument(
        "--collision-type",
        default="Convex Hull",
        help="Isaac URDF importer collision type.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    robot_dir = args.robot_dir.resolve()
    urdf_path = robot_dir / "urdf" / "lift2.urdf"
    output_dir = args.output_dir.resolve()

    if not urdf_path.exists():
        raise FileNotFoundError(f"URDF not found: {urdf_path}")

    package_xml = robot_dir / "package.xml"
    package_name = ET.parse(package_xml).getroot().findtext("name") if package_xml.exists() else "lift2"
    if not package_name:
        raise RuntimeError(f"Package name not found in: {package_xml}")

    output_dir.mkdir(parents=True, exist_ok=True)

    simulation_app = SimulationApp({"headless": True})
    try:
        import omni.kit.app
        from isaacsim.asset.importer.urdf.impl import URDFImporter, URDFImporterConfig

        ext_manager = omni.kit.app.get_app().get_extension_manager()
        ext_manager.set_extension_enabled_immediate("omni.scene.optimizer.core", True)

        import_config = URDFImporterConfig()
        import_config.urdf_path = str(urdf_path)
        import_config.usd_path = str(output_dir)
        import_config.merge_mesh = args.merge_mesh
        import_config.collision_from_visuals = args.collision_from_visuals
        import_config.collision_type = args.collision_type
        import_config.allow_self_collision = False
        import_config.ros_package_paths = [{"name": package_name, "path": str(robot_dir)}]

        output_usd = URDFImporter(import_config).import_urdf()
        if not output_usd:
            raise RuntimeError("URDF import failed without returning an output USD path.")

        print(f"ARX Lift2 USD written to: {output_usd}")
        return 0
    finally:
        simulation_app.close()


if __name__ == "__main__":
    raise SystemExit(main())
