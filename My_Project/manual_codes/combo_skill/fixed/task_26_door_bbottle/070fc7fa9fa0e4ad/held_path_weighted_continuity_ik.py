"""Search strict local IK feasibility with different pose-error weights."""
import math
import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation
from held_path_continuity_ik import ContinuityBoundedKinematics

class WeightedContinuityKinematics(ContinuityBoundedKinematics):
    def solve(self,arm,target_transform_base,initial_q_arm,q4,**options):
        try:return super().solve(arm,target_transform_base,initial_q_arm,q4,**options)
        except RuntimeError as error:original_error=str(error)
        q0=np.asarray(initial_q_arm,dtype=float);target=np.asarray(target_transform_base,dtype=float)
        hardware_lower,hardware_upper=self._limits[arm]
        if np.any(q0<hardware_lower-1e-6)or np.any(q0>hardware_upper+1e-6):raise RuntimeError('Current original joints outside hardware limits; no local planning clamp repair')
        lower=np.maximum(hardware_lower,q0-.199);upper=np.minimum(hardware_upper,q0+.199)
        p_limit=float(options.get('position_tolerance',.003));r_limit=math.radians(float(options.get('orientation_tolerance_degrees',3.)));desired=Rotation.from_matrix(target[:3,:3])
        for weight in(2.,4.,8.,16.):
            def residual(values):
                actual=self.forward(arm,values,q4)
                return np.r_[(actual[:3,3]-target[:3,3])/p_limit,weight*(desired.inv()*Rotation.from_matrix(actual[:3,:3])).as_rotvec()/r_limit,.001*(values-q0)]
            solution=least_squares(residual,np.clip(q0,lower+1e-10,upper-1e-10),bounds=(lower,upper),max_nfev=150,ftol=1e-10,xtol=1e-10,gtol=1e-10).x
            actual=self.forward(arm,solution,q4);position=float(np.linalg.norm(actual[:3,3]-target[:3,3]));angle=math.degrees((desired.inv()*Rotation.from_matrix(actual[:3,:3])).magnitude());jump=float(np.max(abs(solution-q0)))
            valid=position<=p_limit and angle<=math.degrees(r_limit)and jump<=.20
            self.local_branch_attempts.append(dict(arm=arm,orientation_loss_weight=weight,position_error_m=position,orientation_error_deg=angle,joint_step_rad=jump,accepted=valid))
            if valid:
                self._verify_original(arm,target,solution,q4,options);return solution
        raise RuntimeError('No original3mm3degree locally bounded solution under all five pose weights: '+original_error)
