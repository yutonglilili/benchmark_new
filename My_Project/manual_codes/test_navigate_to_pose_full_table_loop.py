"""Longer full-mode navigation loop around the apple-plate work area."""

import json
import time
import numpy as np


def main():
    # Work-area perimeter points (roughly 0.7--1.3 m legs) taken from the
    # free corridor visible in prior apple_plate navigation plans.  The run is
    # intentionally sequential so failures and resulting poses are visible.
    goals = [
        (2.55, 4.08, 0.0),
        (3.05, 4.08, 0.0),
        (3.05, 4.78, 1.5708),
        (2.25, 4.78, 3.1416),
        (1.75, 4.08, -1.5708),
    ]
    records = []
    for index, goal in enumerate(goals, start=1):
        before = get_robot_position()
        started = time.perf_counter()
        result = navigate_to_pose(np.asarray(goal, dtype=np.float64))
        elapsed = time.perf_counter() - started
        after = get_robot_position()
        record = {
            "test_index": index,
            "requested_goal": list(goal),
            "before": [np.asarray(x).tolist() for x in before],
            "after": [np.asarray(x).tolist() for x in after],
            "wall_time_s": elapsed,
            "result": result,
        }
        records.append(record)
        print("NAV_TABLE_LOOP=" + json.dumps(record, ensure_ascii=False, default=str))
    print("NAV_TABLE_LOOP_SUMMARY=" + json.dumps(records, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
