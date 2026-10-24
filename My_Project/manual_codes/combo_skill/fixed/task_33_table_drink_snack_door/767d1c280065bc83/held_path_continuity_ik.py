"""Manual-only local branch search, with original FK and unchanged limits."""
import math
import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation
from fast_planning_ik import FastPlanningKinematics

class ContinuityBoundedKinematics(FastPlanningKinematics):
    def __init__(self):
        super().__init__();self.local_branch_attempts=[]

    def solve(self,arm,target_transform_base,initial_q_arm,q4,**options):
        q0=np.asarray(initial_q_arm,dtype=float);target=np.asarray(target_transform_base,dtype=float)
        original_error=None
        try:
            original=super().solve(arm,target,q0,q4,**options)
            if np.max(abs(original-q0))<=.20:return original
            original_error='Original selected solution exceeds0.20rad branch gate'
        except RuntimeError as error:original_error=str(error)
        hardware_lower,hardware_upper=self._limits[arm]
        if np.any(q0<hardware_lower-1e-6)or np.any(q0>hardware_upper+1e-6):raise RuntimeError('Current original joints outside hardware limits; no local planning clamp repair')
        lower=np.maximum(hardware_lower,q0-.199);upper=np.minimum(hardware_upper,q0+.199)
        position_limit=float(options.get('position_tolerance',.003));rotation_limit=math.radians(float(options.get('orientation_tolerance_degrees',3.)))
        desired=Rotation.from_matrix(target[:3,:3])
        def residual(values):
            actual=self.forward(arm,values,q4)
            position=(actual[:3,3]-target[:3,3])/position_limit
            angle=(desired.inv()*Rotation.from_matrix(actual[:3,:3])).as_rotvec()/rotation_limit
            return np.r_[position,angle,.001*(values-q0)]
        solution=least_squares(residual,np.clip(q0,lower+1e-10,upper-1e-10),bounds=(lower,upper),max_nfev=150,ftol=1e-10,xtol=1e-10,gtol=1e-10).x
        actual=self.forward(arm,solution,q4);position=float(np.linalg.norm(actual[:3,3]-target[:3,3]));angle=math.degrees((desired.inv()*Rotation.from_matrix(actual[:3,:3])).magnitude());jump=float(np.max(abs(solution-q0)))
        valid=position<=position_limit and angle<=math.degrees(rotation_limit)and jump<=.20
        self.local_branch_attempts.append(dict(arm=arm,original_error=original_error,position_error_m=position,orientation_error_deg=angle,joint_step_rad=jump,accepted=valid))
        if not valid:raise RuntimeError(f'Continuity-bounded original-FK IK rejected: position{position:.6g}m,rotation{angle:.6g}deg,jump{jump:.6g}rad')
        self._verify_original(arm,target,solution,q4,options)
        return solution
