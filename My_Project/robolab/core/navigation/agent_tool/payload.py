"""Internal carried geometry for the shared Lift2 navigator.

Ownership requires live bilateral finger contact and a closed command. No
attachment is created, and none of these state queries is an agent API.
"""
from __future__ import annotations

import math
import numpy as np
from scipy.spatial import ConvexHull


def _under_prim(path, roots):
    path = str(path).lower().rstrip('/')
    return any(path.endswith('/' + str(root).lower().strip('/')) or
        ('/' + str(root).lower().strip('/') + '/') in path
        for root in roots if str(root).strip('/'))


def carried_rigid_names(runtime) -> tuple[str, ...]:
    scene = getattr(getattr(runtime, 'env', None), 'scene', None)
    registry = getattr(scene, 'rigid_objects', {})
    sensors = getattr(scene, 'sensors', {})
    candidates = [name for name in
        (getattr(getattr(runtime, 'env_cfg', None), 'contact_object_list', None) or [])
        if name != 'table']
    eligible = set(getattr(runtime, 'dynamic_object_names', ()))
    held = set()
    for arm in (0, 1):
        if not getattr(runtime, '_gripper_closed_command', {}).get(arm, False):
            continue
        sensor = sensors.get(f'{runtime._arm_name(arm)}_gripper__all_objs')
        if sensor is None:
            continue
        forces = sensor.data.force_matrix_w[0]
        if hasattr(forces, 'detach'):
            forces = forces.detach().cpu().numpy()
        forces = np.asarray(forces)
        if (forces.ndim != 3 or forces.shape[0] < 2 or forces.shape[-1] != 3
                or not np.isfinite(forces).all()):
            continue
        contacts = (np.linalg.norm(forces, axis=-1) > .1).sum(axis=0) >= 2
        for index in np.flatnonzero(contacts):
            if index < len(candidates):
                name = candidates[index]
                if name in registry:
                    prim_path = getattr(getattr(registry[name], 'cfg', None), 'prim_path', '')
                    if name in eligible or _under_prim(prim_path,
                            getattr(runtime, 'dynamic_object_prim_paths', ())):
                        held.add(name)
    return tuple(sorted(held))


def record_is_carried(record, names=(), prim_paths=()) -> bool:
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


def payload_polygons(corners_by_name, base_env_xy, yaw):
    """Project complete live OBBs into the same base frame as robot meshes."""
    cosine, sine = math.cos(yaw), math.sin(yaw)
    rotation = np.array([[cosine, -sine], [sine, cosine]])
    polygons = []
    for name in sorted(corners_by_name):
        corners = np.asarray(corners_by_name[name], dtype=float)
        if corners.shape != (8, 3) or not np.isfinite(corners).all():
            raise ValueError('Carried rigid geometry must contain eight finite corners')
        local = (corners[:, :2] - np.asarray(base_env_xy)) @ rotation
        polygons.append(local[ConvexHull(local).vertices])
    return tuple(polygons)
