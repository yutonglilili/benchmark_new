"""Rigid geometry filters for navigation maps."""
from __future__ import annotations


def _under_prim(path, roots):
    path = str(path).lower().rstrip('/')
    return any(path.endswith('/' + str(root).lower().strip('/')) or
        ('/' + str(root).lower().strip('/') + '/') in path
        for root in roots if str(root).strip('/'))


def record_matches_object(record, names=(), prim_paths=()) -> bool:
    if record.name in names:
        return True
    return _under_prim(record.prim_path, prim_paths)


def jointed_rigid_names(prims_by_name) -> frozenset[str]:
    """Exclude joint-constrained links even when registered as RigidObject.

    Benchmark doors/drawers use that registration too. Registry type alone
    cannot distinguish them from a free can or fruit. Joint relationships
    can be authored outside the body's own subtree.
    """
    from pxr import Usd, UsdPhysics
    stages = {prim.GetStage() for prim in prims_by_name.values()}
    targets = []
    for stage in stages:
        for prim in Usd.PrimRange(stage.GetPseudoRoot(), Usd.TraverseInstanceProxies()):
            if prim.IsA(UsdPhysics.Joint):
                joint = UsdPhysics.Joint(prim)
                targets.extend(joint.GetBody0Rel().GetTargets())
                targets.extend(joint.GetBody1Rel().GetTargets())
    return frozenset(name for name, prim in prims_by_name.items()
        if any(path == prim.GetPath() or path.HasPrefix(prim.GetPath()) for path in targets))
