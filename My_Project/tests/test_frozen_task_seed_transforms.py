"""Run with the project's USD Python environment; no GUI or asset writes."""
import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from pxr import Gf, Usd, UsdGeom
from build_frozen_task_seeds import transform_group, follow_delta, copy_stage_timing
from build_single_skill_seeds import _stable_rng_seed, _partition_schedule


class FrozenSeedTransforms(unittest.TestCase):
    def test_seed_has_usable_timeline(self):
        source = Usd.Stage.CreateInMemory()
        source.SetStartTimeCode(10)
        source.SetEndTimeCode(10000)
        source.SetTimeCodesPerSecond(60)
        source.SetFramesPerSecond(30)
        seed = Usd.Stage.CreateInMemory()
        seed.GetRootLayer().subLayerPaths = [source.GetRootLayer().identifier]
        copy_stage_timing(seed, source)
        self.assertEqual(seed.GetStartTimeCode(), 10)
        self.assertEqual(seed.GetEndTimeCode(), 10000)
        self.assertEqual(seed.GetTimeCodesPerSecond(), 60)
        self.assertEqual(seed.GetFramesPerSecond(), 30)

    def test_reset_child_and_nonuniform_scale(self):
        stage = Usd.Stage.CreateInMemory()
        root = UsdGeom.Xform.Define(stage, "/root")
        root.AddTranslateOp().Set((2, 3, 4))
        root.AddScaleOp().Set((2, 3, 4))
        child = UsdGeom.Xform.Define(stage, "/root/link")
        child.AddTranslateOp().Set((7, 8, 9))
        child.SetResetXformStack(True)
        grandchild = UsdGeom.Xform.Define(stage, "/root/link/visual")
        grandchild.AddTranslateOp().Set((.1, .2, .3))
        paths = ["/root", "/root/link", "/root/link/visual"]
        cache = UsdGeom.XformCache()
        before = {p: cache.GetLocalToWorldTransform(stage.GetPrimAtPath(p)) for p in paths}
        delta = transform_group(stage, "/root", .03, -.02, 95)
        cache.Clear()
        for p in paths:
            actual = cache.GetLocalToWorldTransform(stage.GetPrimAtPath(p))
            expected = before[p] * delta
            self.assertLess(max(abs(actual[i][j]-expected[i][j]) for i in range(4) for j in range(4)), 1e-10)

    def test_follow_preserves_relative_transform(self):
        stage = Usd.Stage.CreateInMemory()
        for name, xyz in (("host", (2, 3, 4)), ("item", (2.1, 3.2, 4.3))):
            x = UsdGeom.Xform.Define(stage, "/" + name)
            x.AddTranslateOp().Set(xyz)
        cache = UsdGeom.XformCache()
        old = cache.GetLocalToWorldTransform(stage.GetPrimAtPath("/item")) * cache.GetLocalToWorldTransform(stage.GetPrimAtPath("/host")).GetInverse()
        delta = transform_group(stage, "/host", .05, -.05, 10)
        follow_delta(stage, "/item", delta)
        cache.Clear()
        new = cache.GetLocalToWorldTransform(stage.GetPrimAtPath("/item")) * cache.GetLocalToWorldTransform(stage.GetPrimAtPath("/host")).GetInverse()
        self.assertLess(max(abs(old[i][j]-new[i][j]) for i in range(4) for j in range(4)), 1e-10)

    def test_partition_and_seed_reproducibility(self):
        schedule = _partition_schedule({"development": 4, "validation": 4, "evaluation": 8})
        self.assertEqual([s[0] for s in schedule], list(range(1, 17)))
        self.assertEqual(schedule[4], (5, "validation", 1))
        self.assertEqual(schedule[8], (9, "evaluation", 1))
        self.assertEqual(_stable_rng_seed("frozen_task_seed_v1", "Task_35", 1), _stable_rng_seed("frozen_task_seed_v1", "Task_35", 1))
        self.assertNotEqual(_stable_rng_seed("frozen_task_seed_v1", "Task_35", 1), _stable_rng_seed("frozen_task_seed_v1", "Task_36", 1))


if __name__ == "__main__":
    unittest.main()
