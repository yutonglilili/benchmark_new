"""Manual fixed-lift Cartesian cleanup after an original collision-planned exit."""
import math
import numpy as np
import trimesh,yaml
from scipy.spatial.transform import Rotation
from robolab.core.motion.lift2_model import FULL_JOINT_NAMES,resolve_lift2_urdf

class EmptyArmClearance:
    def __init__(self,kin,arm,origin,rotation,surfaces):
        self.kin=kin;self.arm=arm;self.origin=np.asarray(origin);self.rotation=rotation;self.surfaces=surfaces
        data=yaml.safe_load((resolve_lift2_urdf().parents[1]/'curobo/robot.yaml').read_text())
        prefix='left_'if arm==0 else'right_'
        self.spheres={link:items for link,items in data['robot_cfg']['kinematics']['collision_spheres'].items()if link.startswith(prefix)}
    def gaps(self,full):
        cfg=dict(zip(FULL_JOINT_NAMES,full,strict=True));points=[];radii=[];links=[]
        for link,items in self.spheres.items():
            matrix=self.kin.link_transform(link,cfg)
            for item in items:
                points.append(self.origin+self.rotation.apply(matrix[:3,:3]@np.asarray(item['center'])+matrix[:3,3]));radii.append(item['radius']);links.append(link)
        points=np.asarray(points);radii=np.asarray(radii);result={}
        for name,surface in self.surfaces.items():
            _,distance,_=trimesh.proximity.closest_point(surface,points);values=distance-radii
            if not np.isfinite(values).all():raise RuntimeError('Nonfinite empty-carrier geometry query')
            index=int(values.argmin());result[name]=dict(gap_m=float(values[index]),link=links[index])
        return result

def plan(kin,full,arm,origin,rotation,point,orientation,surfaces):
    """Keep current q4, original bounds,2mm/3deg and all sampled world guards."""
    full=np.asarray(full,dtype=float);origin=np.asarray(origin);point=np.asarray(point)
    sl=slice(4+6*arm,10+6*arm);start=origin+rotation.apply(kin.forward(arm,full[sl],float(full[3]))[:3,3])
    distance=float(np.linalg.norm(point-start))
    if distance>.20:raise RuntimeError('Empty-home remainder exceeds0.20m manual refinement scope')
    count=max(1,math.ceil(distance/.005));previous=full.copy();rows=[];world=EmptyArmClearance(kin,arm,origin,rotation,surfaces)
    desired=(rotation.inv()*orientation).as_matrix()
    for fraction in np.linspace(1/count,1.,count):
        waypoint=start+(point-start)*fraction;target=np.eye(4);target[:3,3]=rotation.inv().apply(waypoint-origin);target[:3,:3]=desired
        solution=kin.solve(arm,target,previous[sl],float(full[3]),position_tolerance=.002,orientation_tolerance_degrees=3.)
        jump=float(abs(solution-previous[sl]).max())
        if jump>.20:raise RuntimeError('Empty-home fixed-lift branch step exceeds0.20rad')
        command=full.copy();command[sl]=solution;minimum={}
        samples=max(1,math.ceil(jump/.025))
        for f in np.linspace(0,1,samples+1):
            gaps=world.gaps(previous+(command-previous)*f)
            for name,value in gaps.items():minimum[name]=min(minimum.get(name,float('inf')),value['gap_m'])
            if any(value['gap_m']<.015 for value in gaps.values()):raise RuntimeError('Empty-home sampled15mm world reserve rejected: '+str(gaps))
        rows.append(dict(command=command,point=waypoint,minimum_proxy_gaps_m=minimum,joint_step_rad=jump));previous=command
    return rows

def live_surfaces(policy):
    from live_geometry import live_triangles
    result={}
    for name in ('drink','door','cabinet'):
        path=(policy.task.MOVABLE|policy.task.TARGETS)[name];_,triangles=live_triangles(path,policy.geometry(name));triangles=np.asarray(triangles).reshape(-1,3,3)
        if not len(triangles):raise RuntimeError('Missing original live cleanup triangles: '+name)
        result[name]=trimesh.Trimesh(vertices=triangles.reshape(-1,3),faces=np.arange(triangles.size//3).reshape(-1,3),process=False)
    return result
