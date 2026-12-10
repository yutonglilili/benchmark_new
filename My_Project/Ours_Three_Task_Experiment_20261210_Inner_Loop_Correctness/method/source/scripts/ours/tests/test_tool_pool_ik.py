import unittest
from types import SimpleNamespace

import numpy as np
from scipy.spatial.transform import Rotation

from policies.ours.tool_pool.facts import capture_ik, resolve, seal_ik_model
from policies.ours.tool_pool.native import sha_file
from policies.ours.tool_pool.sandbox import IsolatedCalls
from policies.ours.tool_pool.storage import identity, publish
from robolab.core.motion.lift2_model import Lift2Kinematics
from test_tool_pool import work, PYTHON


class TestHistoricalIK(unittest.TestCase):
    def test_frozen_native_model_through_private_checker(self):
        root = work()
        model = Lift2Kinematics()
        q = np.zeros(20)
        q[3] = 0.4
        base_rot = Rotation.from_euler("z", 0.27)
        base = np.array([0.3, 0.2, 0.1])
        backend = SimpleNamespace(
            _kinematics=model,
            get_joint_positions=lambda: q,
            get_base_pose_world=lambda: (base, base_rot.as_quat()[[3, 0, 1, 2]], 0.27),
        )
        state = capture_ik(backend, seal_ik_model(backend, root))
        end = model.forward(0, q[4:10], q[3])
        rot = base_rot * Rotation.from_matrix(end[:3, :3])
        offset = np.array([0.018, 0.013, 0])
        pose = dict(
            position_world=(base + base_rot.apply(end[:3, 3]) + rot.apply(offset)).tolist(),
            quaternion_wxyz_world=rot.as_quat()[[3, 0, 1, 2]].tolist(),
            offset_translation=offset.tolist(),
        )
        index = root / "index.json"
        publish(
            index, {"calls": {identity("call"): {"after": dict(historical_ik=state, catalog={"robots": ["robot"]})}}}
        )
        source = dict(
            private_fact_index=str(index), files={str(p): sha_file(p) for p in [index, *(root / "ik").iterdir()]}
        )
        ref = resolve(
            dict(
                profile="historical_ik",
                semantic="historical_ik_state",
                frame="robot",
                unit="snapshot",
                entity_binding="context.robot",
            ),
            {"robot": "robot"},
            source,
            "call",
            "after",
        )
        self.assertTrue(ref["available"])
        service = IsolatedCalls(root / "worker", python=PYTHON)
        code = "def evaluate(pose, case, api):\n    return api.evaluate_ik('state', pose, 0, case.lift)"

        def solve(lift):
            return service.execute(
                "critic", code, dict(inputs=dict(lift=lift), output=pose, references={"state": ref}, parameters={})
            )["assessment"]

        for lift in [False, True]:
            result = solve(lift)
            self.assertEqual(result["status"], "FOUND", result)
            self.assertLess(result["position_error_m"], 0.001)
            self.assertLess(result["orientation_error_rad"], 0.001)
            self.assertTrue(result["arm_and_lift_within_limits"])
            self.assertFalse(result["collision_checked"])
        ref["value"] = dict(state, dependencies=dict(state["dependencies"], scipy="changed"))
        self.assertEqual(solve(False)["status"], "UNAVAILABLE")
        self.assertEqual(q[3], 0.4)
