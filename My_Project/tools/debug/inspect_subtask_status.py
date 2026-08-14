# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Inspect subtask progress stored in an evaluation HDF5 file."""

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from robolab.core.logging.results import load_timestep_from_config, print_all_episodes, print_episode_subtask_status


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Inspect subtask progress stored in an evaluation HDF5 file."
    )
    parser.add_argument(
        "file",
        type=Path,
        help="Path to the HDF5 file.",
    )
    parser.add_argument(
        "-e", "--episode",
        type=int,
        default=None,
        help="Episode number to display (for example, 0 for demo_0). Default: show all episodes.",
    )

    args = parser.parse_args()
    hdf5_path = args.file.expanduser().resolve()
    if not hdf5_path.is_file():
        parser.error(f"HDF5 file does not exist: {args.file}")
    config_path = hdf5_path.parent / "env_cfg.json"
    step_dt = load_timestep_from_config(str(config_path))

    print(f"File: {hdf5_path}")
    if step_dt is not None:
        print(f"Loaded timestep: {step_dt:.4f}s ({1/step_dt:.2f} Hz)\n")
    else:
        print("No timestep information available. Only step indices will be shown.\n")

    if args.episode is not None:
        print_episode_subtask_status(args.episode, str(hdf5_path), step_dt, indent="")
    else:
        print_all_episodes(str(hdf5_path), step_dt)


if __name__ == "__main__":
    main()
