#!/usr/bin/env python3
"""Read-only reconstruction of initial revolute coordinates and nominal travel."""
import argparse
import csv
import json
import math
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from scripts.reporting.export_manual_review import export

ROOT = Path(__file__).resolve().parents[2]


def audit(summary_path):
    from pxr import Usd, UsdGeom, UsdPhysics

    summary_path = Path(summary_path)
    summary = json.loads(summary_path.read_text())
    review = export(summary_path)
    witnesses = summary['witnesses']
    records = []

    def quat_rotation(q):
        return Rotation.from_quat([*q.GetImaginary(), q.GetReal()])

    def rigid_rotation(matrix):
        basis = np.asarray(matrix).T[:3, :3].copy()
        scales = np.linalg.norm(basis, axis=0)
        basis /= scales
        return Rotation.from_matrix(basis), scales.tolist(), float(np.linalg.norm(basis.T@basis-np.eye(3)))

    def twist(rotation, index):
        q = rotation.as_quat()
        angle = math.degrees(2*math.atan2(float(q[index]), float(q[3])))
        return (angle+180)%360-180

    for task in review['tasks']:
        if int(task['task'].split('_')[1]) not in (31, 33, 35) or '_open_' not in task['task']:
            continue
        for seed in range(1, 17):
            report_path = Path(task['run'])/f"{task['task']}_seed{seed:02d}"/'report.json'
            report = json.loads(report_path.read_text())
            scene = Path(report['scene'])
            if not scene.is_absolute():
                scene = ROOT/scene
            stage = Usd.Stage.Open(str(scene))
            paths = next(event['value']['task_objects'] for event in report['oracle_events']
                         if event['label'] == 'oracle_mode')
            matches = [(name, p) for name, path in paths.items()
                       for p in Usd.PrimRange(stage.GetPrimAtPath(path))
                       if name in report['initial_objects'] and p.IsA(UsdPhysics.RevoluteJoint)]
            if not matches:
                continue
            name, joint = matches[0]
            body0 = stage.GetPrimAtPath(str(joint.GetRelationship('physics:body0').GetTargets()[0]))
            body1 = stage.GetPrimAtPath(str(joint.GetRelationship('physics:body1').GetTargets()[0]))
            cache = UsdGeom.XformCache()
            m0 = cache.GetLocalToWorldTransform(body0)
            m1 = cache.GetLocalToWorldTransform(body1)
            r0, scale0, ortho0 = rigid_rotation(m0)
            authored_r1, scale1, ortho1 = rigid_rotation(m1)
            q0 = quat_rotation(joint.GetAttribute('physics:localRot0').Get())
            q1 = quat_rotation(joint.GetAttribute('physics:localRot1').Get())
            actual_wxyz = np.asarray(report['initial_objects'][name]['quaternion_wxyz'])
            actual_r1 = Rotation.from_quat(actual_wxyz[[1, 2, 3, 0]])
            relative = (r0*q0).inv()*(actual_r1*q1)
            axis = joint.GetAttribute('physics:axis').Get()
            index = 'XYZ'.index(axis)
            angle = twist(relative, index)
            axis_vector = np.eye(3)[index]
            swing_error = math.degrees((relative*Rotation.from_rotvec(axis_vector*math.radians(-angle))).magnitude())
            extraction_relative = (quat_rotation(m0.ExtractRotationQuat())*q0).inv()*(quat_rotation(m1.ExtractRotationQuat())*q1)
            upper = float(joint.GetAttribute('physics:upperLimit').Get())
            lower = float(joint.GetAttribute('physics:lowerLimit').Get())
            bound = max(abs(upper-angle), abs(lower-angle))
            pose_error = math.degrees((authored_r1.inv()*actual_r1).magnitude())
            kinematic = body0.GetAttribute('physics:kinematicEnabled').Get()
            records.append(dict(task=task['task'], seed=seed, joint=str(joint.GetPath()), axis=axis,
                body0=str(body0.GetPath()), body1=str(body1.GetPath()),
                body0_kinematic=kinematic, body0_pose_source='authored kinematic USD pose',
                body0_world_scales=scale0, body1_world_scales=scale1,
                body0_basis_orthogonality_error=ortho0, body1_basis_orthogonality_error=ortho1,
                authored_state_position_deg=joint.GetAttribute('state:angular:physics:position').Get(),
                initial_joint_angle_from_physics_body_pose_deg=angle,
                joint_angle_using_scaled_matrix_extract_deg=twist(extraction_relative,index),
                joint_swing_error_deg=swing_error, initial_physics_vs_authored_body1_deg=pose_error,
                lower_deg=lower, upper_deg=upper, maximum_positive_travel_deg=upper-angle,
                maximum_negative_travel_deg=angle-lower, maximum_nominal_absolute_travel_deg=bound,
                opened_predicate_required_rotation_deg=80.,
                nominal_travel_below_required=bool(bound<80),
                geometric_frame_reconstruction_reliable=bool(kinematic and swing_error<.5 and pose_error<.05
                    and ortho0<1e-6 and ortho1<1e-6 and str(body1.GetPath())==paths[name]),
                selected_fixed_program_success=report['task_success'],
                actual_success_witness_exists=f"{task['task']}/seed{seed:02d}" in witnesses,
                report=str(report_path), scene=str(scene)))
    conflicts = [row for row in records if row['geometric_frame_reconstruction_reliable']
                 and row['nominal_travel_below_required']]
    result = dict(records=records, reliable_nominal_travel_conflicts=conflicts,
        interpretation=[
            'No assets, seeds, generators, predicates or physics settings were modified.',
            'The reconstruction uses measured initial moving-body orientation and authored kinematic body0 frames.',
            'Scaled-matrix extraction reproduces the existing seed builder/optimizer calculation; removing scale '
            'and using the measured body pose reconstructs the rigid joint coordinate.',
            'Nominal joint-limit travel is not a proof of absolute impossibility: finite PhysX constraint error '
            'can permit overshoot. Actual successful executions remain constructive witnesses.',
            'Reliability filters are analysis checks, not changes to task tolerances or simulation physics.'
        ])
    out = summary_path.parent
    (out/'initial_revolute_frame_audit.json').write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n')
    with (out/'initial_revolute_frame_audit.csv').open('w',newline='') as stream:
        writer = csv.DictWriter(stream,fieldnames=list(records[0]) if records else ['task'])
        writer.writeheader()
        writer.writerows(records)
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('summary',type=Path)
    result = audit(parser.parse_args().summary)
    print(json.dumps(dict(audited=len(result['records']),
                          reliable_nominal_conflicts=[(r['task'],r['seed'])
                          for r in result['reliable_nominal_travel_conflicts']]),ensure_ascii=False))
