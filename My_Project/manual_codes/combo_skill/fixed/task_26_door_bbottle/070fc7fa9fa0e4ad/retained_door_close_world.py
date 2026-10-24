"""Finite original-sphere/world checks for a normal retained-handle close."""
import numpy as np,yaml
from scipy.spatial.transform import Rotation
from robolab.core.motion.lift2_model import FULL_JOINT_NAMES,resolve_lift2_urdf
from bounded_triangle_distance_query import capped_closest_point

class CloseWorld:
    def __init__(self,kin,arm,anchor,axis,surfaces):
        self.kin=kin;self.arm=arm;self.anchor=np.asarray(anchor);self.axis=np.asarray(axis);self.surfaces=surfaces
        cfg=yaml.safe_load((resolve_lift2_urdf().parents[1]/'curobo/robot.yaml').read_text())['robot_cfg']['kinematics'];self.spheres=cfg['collision_spheres'];self.ignore=cfg['self_collision_ignore'];self.buffer=float(cfg['collision_sphere_buffer'])
        self.cap=max(s['radius']+self.buffer for items in self.spheres.values()for s in items)+.016
        self.allowed_door_contacts={('left_link16','left_link17','left_link18')[i]for i in range(3)}if arm==0 else{'right_link26','right_link27','right_link28'}
    def evaluate(self,full,base,rotation,door_delta):
        cfg=dict(zip(FULL_JOINT_NAMES,full,strict=True));points=[];radii=[];names=[]
        for link,items in self.spheres.items():
            matrix=self.kin.link_transform(link,cfg)
            for item in items:points.append(np.asarray(base)+rotation.apply(matrix[:3,:3]@np.asarray(item['center'])+matrix[:3,3]));radii.append(item['radius']+self.buffer);names.append(link)
        points=np.asarray(points);radii=np.asarray(radii);minimum={};self_gap=float('inf');closest_pair=None
        for i in range(len(points)):
            for j in range(i):
                if names[i]==names[j]or names[j]in self.ignore.get(names[i],[])or names[i]in self.ignore.get(names[j],[]):continue
                gap=float(np.linalg.norm(points[i]-points[j])-radii[i]-radii[j])
                if gap<self_gap:self_gap=gap;closest_pair=(names[i],names[j])
        minimum['original_nonignored_robot_self_m']=self_gap
        if self_gap<0:return dict(clear=False,reason='Original robot self spheres',closest_pair=closest_pair,minimum=minimum)
        for alias in ('cabinet','drink'):
            _,distance,_=capped_closest_point(self.surfaces[alias],points,cap=self.cap);gaps=distance-radii;index=int(gaps.argmin());gap=float(gaps[index]);minimum['robot_to_'+alias+'_m']=gap
            if gap<.005:return dict(clear=False,reason='Robot to '+alias+'5mm',link=names[index],minimum=minimum)
        turn=Rotation.from_rotvec(self.axis*door_delta);original=self.anchor+turn.inv().apply(points-self.anchor);mask=np.array([name not in self.allowed_door_contacts for name in names]);_,distance,_=capped_closest_point(self.surfaces['door'],original[mask],cap=self.cap);gaps=distance-radii[mask];index=int(gaps.argmin());gap=float(gaps[index]);minimum['noncontact_robot_to_door_m']=gap
        if gap<.005:return dict(clear=False,reason='Noncontact robot to door5mm',link=np.asarray(names)[mask][index],minimum=minimum)
        return dict(clear=True,minimum=minimum)
