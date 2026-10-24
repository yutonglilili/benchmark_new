#!/usr/bin/env python3
"""Read-only audit of manually positioned doors/drawers in a composed USD stage.

Run with the Isaac Sim Python environment. No layer is saved or modified.
"""
import argparse
import json
import math
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('scene', type=Path)
    parser.add_argument('--asset', required=True, help='Exact asset prim path')
    args = parser.parse_args()
    from isaacsim import SimulationApp
    app = SimulationApp({'headless': True})
    try:
        from pxr import Gf, Usd, UsdGeom, UsdPhysics
        from optimize_single_skill_tasks import _joint_position
        stage = Usd.Stage.Open(str(args.scene.resolve()))
        if not stage:
            raise ValueError('Cannot open scene')
        root = stage.GetPrimAtPath(args.asset)
        if not root or not root.IsActive():
            raise ValueError('Asset prim missing or inactive: ' + args.asset)
        cache = UsdGeom.XformCache()
        report = {'scene': str(args.scene.resolve()), 'asset': args.asset,
                  'meters_per_unit': UsdGeom.GetStageMetersPerUnit(stage),
                  'joints': [], 'active_scriptnodes': [], 'articulation_roots': []}
        for prim in Usd.PrimRange(root):
            if prim.HasAPI(UsdPhysics.ArticulationRootAPI):
                report['articulation_roots'].append(str(prim.GetPath()))
            node_type = prim.GetAttribute('node:type')
            if node_type and 'ScriptNode' in str(node_type.Get()):
                report['active_scriptnodes'].append(str(prim.GetPath()))
            if not (prim.IsA(UsdPhysics.RevoluteJoint) or prim.IsA(UsdPhysics.PrismaticJoint)):
                continue
            joint = UsdPhysics.Joint(prim)
            bodies = [joint.GetBody0Rel().GetTargets(), joint.GetBody1Rel().GetTargets()]
            record = {'path': str(prim.GetPath()), 'enabled': joint.GetJointEnabledAttr().Get()}
            if any(len(paths) != 1 or not stage.GetPrimAtPath(paths[0]) for paths in bodies):
                record['error'] = 'Requires exactly one valid body0 and body1; world joints need separate review'
                report['joints'].append(record)
                continue
            state, position = _joint_position(stage, prim, str(bodies[0][0]), str(bodies[1][0]), Gf, UsdGeom, UsdPhysics)
            matrices = [cache.GetLocalToWorldTransform(stage.GetPrimAtPath(paths[0])) for paths in bodies]
            anchors = [matrices[0].Transform(Gf.Vec3d(joint.GetLocalPos0Attr().Get())),
                       matrices[1].Transform(Gf.Vec3d(joint.GetLocalPos1Attr().Get()))]
            low = prim.GetAttribute('physics:lowerLimit').Get()
            high = prim.GetAttribute('physics:upperLimit').Get()
            def value(name):
                attr = prim.GetAttribute(name)
                return attr.Get() if attr else None
            record.update({'coordinate_type': state, 'position_from_pose': position,
                           'limits': [low, high], 'within_limits': low - 1e-4 <= position <= high + 1e-4,
                           'anchor_distance_stage_units': (anchors[1] - anchors[0]).GetLength(),
                           'drive': {key: value(f'drive:{state}:physics:{key}') for key in
                                     ['stiffness', 'damping', 'targetPosition', 'targetVelocity', 'maxForce']},
                           'initial_state': {key: value(f'state:{state}:physics:{key}') for key in ['position', 'velocity']},
                           'bodies': []})
            for paths in bodies:
                body = stage.GetPrimAtPath(paths[0])
                record['bodies'].append({'path': str(body.GetPath()), 'schemas': body.GetAppliedSchemas(),
                    'attributes': {name: str(body.GetAttribute(name).Get()) for name in
                        ['physics:kinematicEnabled', 'physxRigidBody:disableGravity', 'xformOpOrder']}})
            report['joints'].append(record)
        def json_safe(value):
            if isinstance(value, float) and not math.isfinite(value):
                return str(value)
            if isinstance(value, dict):
                return {key: json_safe(item) for key, item in value.items()}
            if isinstance(value, (list, tuple)):
                return [json_safe(item) for item in value]
            return value
        print('PASSIVE_JOINT_AUDIT ' + json.dumps(json_safe(report), ensure_ascii=False, allow_nan=False), flush=True)
    finally:
        app.close()


if __name__ == '__main__':
    main()
