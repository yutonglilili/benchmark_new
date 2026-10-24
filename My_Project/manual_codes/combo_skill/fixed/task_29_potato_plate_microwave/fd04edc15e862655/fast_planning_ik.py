"""Read-only IK acceleration using the exact original URDF serial chains.

The native robot model, solver bounds, objectives and physics are unchanged.
Every accepted solution is checked again with the original URDF FK.
"""
import math
import numpy as np
from scipy.spatial.transform import Rotation
from robolab.core.motion.lift2_model import (
    Lift2Kinematics, ARM_JOINT_NAMES, TCP_LINK_NAMES,
)


class FastPlanningKinematics(Lift2Kinematics):
    def __init__(self):
        super().__init__()
        parents={joint.child:joint for joint in self._urdf.joint_map.values()}
        self._serial={}
        for arm in (0,1):
            link=TCP_LINK_NAMES[arm];chain=[]
            while link!=self._urdf.base_link:
                joint=parents[link];chain.append(joint);link=joint.parent
            dynamic=[];pending=np.eye(4)
            slots={name:i for i,name in enumerate(ARM_JOINT_NAMES[arm])};slots['joint4']=6
            for joint in reversed(chain):
                pending=pending@(np.eye(4)if joint.origin is None else joint.origin)
                if joint.name not in slots:continue
                axis=np.asarray(joint.axis,dtype=float);x,y,z=axis
                skew=np.array([[0.,-z,y],[z,0.,-x],[-y,x,0.]])
                dynamic.append((pending.copy(),joint.type,axis,skew,skew@skew,slots[joint.name]))
                pending=np.eye(4)
            self._serial[arm]=(dynamic,pending)

    def forward(self,arm,q_arm,q4):
        values=np.r_[np.asarray(q_arm,dtype=float).reshape(6),float(q4)]
        frame=np.eye(4)
        dynamic,tail=self._serial[arm]
        for origin,kind,axis,skew,skew2,index in dynamic:
            frame=frame@origin;value=float(values[index])
            if kind=='prismatic':frame[:3,3]+=frame[:3,:3]@axis*value
            elif kind=='revolute':
                rotation=np.eye(3)+math.sin(value)*skew+(1.-math.cos(value))*skew2
                frame[:3,:3]=frame[:3,:3]@rotation
            else:raise RuntimeError('Unexpected original URDF active joint type: '+kind)
        return frame@tail

    def _verify_original(self,arm,target,solution,q4,options):
        actual=Lift2Kinematics.forward(self,arm,solution,q4)
        position=float(np.linalg.norm(np.asarray(target)[:3,3]-actual[:3,3]))
        angle=math.degrees((Rotation.from_matrix(np.asarray(target)[:3,:3])
                            *Rotation.from_matrix(actual[:3,:3]).inv()).magnitude())
        if position>options.get('position_tolerance',.03)+1e-9 or angle>options.get('orientation_tolerance_degrees',12.)+1e-7:
            raise RuntimeError('Planning IK failed independent original URDF FK verification')

    def solve(self,arm,target_transform_base,initial_q_arm,q4,**options):
        solution=super().solve(arm,target_transform_base,initial_q_arm,q4,**options)
        self._verify_original(arm,target_transform_base,solution,q4,options)
        return solution

    def solve_arm_and_lift(self,arm,target_transform_base,initial_q_arm,initial_q4,**options):
        solution,height=super().solve_arm_and_lift(arm,target_transform_base,initial_q_arm,initial_q4,**options)
        self._verify_original(arm,target_transform_base,solution,height,options)
        return solution,height
