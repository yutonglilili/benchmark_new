"""Per-task parameter table and dispatcher for the single-skill manual programs.

Every ``task_XX_*.py`` file in this directory is a thin entry point that calls
``runner.run("<Task_Dir>", globals())``.  All task-specific knowledge lives in
``TASKS`` below so the numbers stay in one place; the motion logic lives in
``tools_common``.

Thresholds are read back from the task files themselves (``OPEN_DISPLACEMENT``,
``REFERENCE``) so the manual programs and the success predicates can never
drift apart.
"""

import importlib.util
import sys
from pathlib import Path

import numpy as np

import tools_common as tc

PROJECT_ROOT = Path(__file__).resolve().parents[2]
TASK_DIR = PROJECT_ROOT / "robolab" / "tasks" / "single_skill_tasks"

# family: place_into | take_out | pull | push | swing_open | swing_close | navigate
# Fields: (family, object phrase, second phrase, arm, top_down)
TASKS = {
    "task_01_banana_plate": ("place_into", "banana", "plate", 0, True),
    "task_02_apple_plate": ("place_into", "apple", "plate", 0, True),
    "task_03_bowlA_shelf": ("place_into", "wooden bowl", "shelf", 0, True),
    "task_04_milk_shelf": ("place_into", "milk carton", "shelf", 0, True),
    "task_05_coke_opened_basket": ("place_into", "soda can", "storage box", 0, True),
    "task_06_biscuit_opeded_basket": ("place_into", "snack box", "storage box", 0, True),
    "task_07_cup_opened_cabinet": ("place_into", "cup", "cabinet", 0, False),
    "task_08_fender_opened_cabinet": ("place_into", "soda can", "cabinet", 0, False),
    "task_09_redbull_opened_drawer": ("place_into", "energy drink can", "drawer", 0, True),
    "task_10_bowl_B_opened_drawer": ("place_into", "pink bowl", "drawer", 0, True),
    "task_11_apple_plate": ("take_out", "apple", "plate", 0, True),
    "task_12_banana_plate": ("take_out", "banana", "plate", 0, True),
    "task_13_coke_shelf": ("take_out", "soda can", "shelf", 0, True),
    "task_14_biscuit_shelf": ("take_out", "snack box", "shelf", 0, True),
    "task_15_fender_opened_basket": ("take_out", "soda can", "storage box", 0, True),
    "task_16_bowl_basket": ("take_out", "wooden bowl", "storage box", 0, True),
    "task_17_milk_opened_cabinet": ("take_out", "milk carton", "cabinet", 0, False),
    "task_18_redbull_opened_cabinet": ("take_out", "energy drink can", "cabinet", 0, False),
    "task_19_cup_opened_drawer": ("take_out", "cup", "drawer", 0, True),
    "task_20_bowl_opened_drawer": ("take_out", "pink bowl", "drawer", 0, True),
    "task_21_open_drawerA1": ("pull", "drawer", None, 0, None),
    "task_22_open_drawerA2": ("pull", "drawer", None, 0, None),
    "task_23_open_drawerB1": ("pull", "drawer", None, 0, None),
    "task_24_open_drawerB2": ("pull", "drawer", None, 0, None),
    "task_25_open_airfryerA": ("pull", "air fryer basket", None, 0, None),
    "task_26_close_drawerA1": ("push", "drawer", None, 0, None),
    "task_27_close_drawerA2": ("push", "drawer", None, 0, None),
    "task_28_close_drawerB1": ("push", "drawer", None, 0, None),
    "task_29_close_drawerB2": ("push", "drawer", None, 0, None),
    "task_30_close_airfryerA": ("push", "air fryer basket", None, 0, None),
    "task_31_open_doorA1": ("swing_open", "door handle", None, 0, None),
    "task_32_open_doorA2": ("swing_open", "door handle", None, 0, None),
    "task_33_open_doorB1": ("swing_open", "door handle", None, 0, None),
    "task_34_open_doorB2": ("swing_open", "door handle", None, 0, None),
    "task_35_open_microwaveA": ("swing_open", "microwave door", None, 0, None),
    "task_36_close_doorA1": ("swing_close", "door handle", None, 0, None),
    "task_37_close_doorA2": ("swing_close", "door handle", None, 0, None),
    "task_38_close_doorB1": ("swing_close", "door handle", None, 0, None),
    "task_39_close_doorB2": ("swing_close", "door handle", None, 0, None),
    "task_40_close_microwaveA": ("swing_close", "microwave door", None, 0, None),
    "task_41_nav2_microwave": ("navigate", "microwave", "kitchen counter", 0, None),
    "task_42_nav2_apple": ("navigate", "apple", "coffee table", 0, None),
    "task_43_nav2_dining_table_with_drawer": ("navigate", "drawer", "dining table", 0, None),
    "task_44_nav2_apple_in_drawer": ("navigate", "drawer", "coffee table", 0, None),
    "task_45_nav2_opened_drawer": ("navigate", "bedside table", None, 0, None),
    "task_46_nav2_opened_door": ("navigate", "bedside table", None, 0, None),
    "task_47_nav2_apple_dining_table": ("navigate", "apple", "dining table", 0, None),
    "task_48_nav2_pink_bowl_livingroom": ("navigate", "pink bowl", "coffee table", 0, None),
    "task_49_nav2_task_bedroom_": ("navigate", "table", None, 0, None),
    "task_50_nav2_bed_bedroom": ("navigate", "bed", None, 0, None),
}

# Surfaces used by families whose parameter table has no second phrase.
TAKE_OUT_SURFACE = {
    "plate": "table",
    "storage box": "dining table",
    "shelf": "kitchen counter",
    "cabinet": "kitchen counter",
    "drawer": "dining table",
}


def _task_module(stem):
    """Import a task file by path (registered so its dataclasses resolve)."""

    path = TASK_DIR / f"{stem}.py"
    name = f"manual_task_{stem}"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _distance(spec, stem):
    """Travel needed for a drawer/basket: task threshold or joint reference."""

    module = _task_module(stem)
    if spec[0] == "pull":
        return float(getattr(module, "OPEN_DISPLACEMENT"))
    reference = getattr(module, "REFERENCE", None)
    if reference is not None:
        return abs(float(reference.delta))
    raise RuntimeError(f"{stem}: no distance source")


def _degrees(spec, stem):
    """Swing angle needed for a door: 80 deg open, or the stored opening to close."""

    module = _task_module(stem)
    if spec[0] == "swing_open":
        from robolab.tasks.single_skill_tasks import common

        return float(common.REVOLUTE_OPEN_DEG) + 8.0
    reference = getattr(module, "REFERENCE", None)
    if reference is None:
        raise RuntimeError(f"{stem}: no swing reference")
    return abs(float(reference.delta)) + 5.0


def run(stem, namespace):
    """Entry point used by every ``task_XX_*.py`` file."""

    if stem not in TASKS:
        raise KeyError(f"{stem!r} is not in the runner task table")
    spec = TASKS[stem]
    family, object_name, second, arm, top_down = spec
    tc.bind(namespace)
    print(f"[manual] {stem}: family={family} object={object_name!r} second={second!r} arm={arm}", flush=True)

    tc.home(arm)
    tc.observe(f"{stem}_start")

    ok = False
    if family == "place_into":
        ok = tc.grasp_and_place_into(object_name, second, arm=arm, top_down=bool(top_down))
    elif family == "take_out":
        surface = TAKE_OUT_SURFACE.get(str(second), "table")
        ok = tc.grasp_out_and_place_on(object_name, second, surface, arm=arm, top_down=bool(top_down))
    elif family == "pull":
        tc.navigate_to(object_name, surface_name=None)
        ok = tc.pull_open(object_name, _distance(spec, stem), arm=arm)
    elif family == "push":
        tc.navigate_to(object_name, surface_name=None)
        ok = tc.push_closed(object_name, _distance(spec, stem), arm=arm)
    elif family in ("swing_open", "swing_close"):
        tc.navigate_to(object_name, surface_name=None)
        direction = 1.0 if family == "swing_open" else -1.0
        ok = tc.swing_door(object_name, _degrees(spec, stem), arm=arm, direction=direction)
    elif family == "navigate":
        ok = tc.navigate_to(object_name, surface_name=second)
    else:
        raise ValueError(f"unknown family {family!r}")

    tc.home(arm)
    tc.observe(f"{stem}_done")
    print(f"MANUAL_TASK_RESULT={{'task': '{stem}', 'family': '{family}', 'ok': {ok}}}", flush=True)
    return ok
