"""Full-mode navigation timing smoke for the Lift2 apple-plate scene."""

import json
import time
import numpy as np


def main():
    # These are free-space poses observed in the apple_plate navigation traces.
    # They deliberately cover a short translation, a longer translation, a
    # return segment, and a pure-yaw goal without using privileged USD data.
    goals = [
        (1.8850, 4.0789, 0.0),
        (2.2350, 4.0789, 0.0),
        (2.6850, 4.0789, 1.5708),
        (2.2350, 4.2289, 0.0),
        (1.8850, 4.0789, 0.0),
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
        print("NAV_FULL_SMOKE=" + json.dumps(record, ensure_ascii=False, default=str))
    print("NAV_FULL_SMOKE_SUMMARY=" + json.dumps(records, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
