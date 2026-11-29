"""Shared test paths. Experiment evidence stays on the data filesystem."""
from pathlib import Path
import os
from uuid import uuid4
PYTHON = "/home/lyt/miniconda3/envs/lyt_isaac50/bin/python"
def work():
    root = Path(os.environ.get("OURS_TEST_OUTPUT", "/data-training/lyt/outputs/ours_v3_checks")) / uuid4().hex
    root.mkdir(parents=True)
    return root
