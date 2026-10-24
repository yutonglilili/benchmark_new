"""Planning-only original carrier-arm spheres against the live authored door mesh."""
import math
import numpy as np
import yaml
import trimesh
from robolab.core.motion.lift2_model import FULL_JOINT_NAMES,resolve_lift2_urdf


class CarrierDoorClearance:
    def __init__(self,kin,full,arm,base,rotation,triangles,margin=.015):
        self.kin=kin;self.full=np.asarray(full,dtype=float).copy();self.arm=arm
        self.base=np.asarray(base);self.rotation=rotation;self.margin=float(margin)
        config=resolve_lift2_urdf().parents[1]/'curobo/robot.yaml'
        spheres=yaml.safe_load(config.read_text())['robot_cfg']['kinematics']['collision_spheres']
        prefix='left_'if arm==0 else'right_'
        self.spheres={name:items for name,items in spheres.items()if name.startswith(prefix)}
        triangles=np.asarray(triangles,dtype=float).reshape(-1,3,3)
        if not len(triangles):raise RuntimeError('No original door triangles for carrier clearance')
        self.surface=trimesh.Trimesh(vertices=triangles.reshape(-1,3),
            faces=np.arange(triangles.size//3).reshape(-1,3),process=False)
        self.attempts=[]

    def clearance(self,joints):
        full=self.full.copy();full[4+6*self.arm:10+6*self.arm]=joints
        cfg=dict(zip(FULL_JOINT_NAMES,full,strict=True));points=[];radii=[];names=[]
        for link,items in self.spheres.items():
            transform=self.kin.link_transform(link,cfg)
            for item in items:
                point=transform[:3,:3]@np.asarray(item['center'])+transform[:3,3]
                points.append(self.base+self.rotation.apply(point));radii.append(item['radius']);names.append(link)
        _,distance,_=trimesh.proximity.closest_point(self.surface,np.asarray(points))
        clearance=distance-np.asarray(radii);index=int(np.argmin(clearance))
        return float(clearance[index]),names[index]

    def __call__(self,rows):
        previous=self.full[4+6*self.arm:10+6*self.arm];minimum=float('inf');samples=0;closest=None
        for index,row in enumerate([dict(joints=previous),*rows]):
            goal=np.asarray(row['joints']);count=max(1,math.ceil(float(np.max(abs(goal-previous)))/.04))
            for fraction in np.linspace(1/count,1.,count):
                value,link=self.clearance(previous+fraction*(goal-previous));samples+=1
                if value<minimum:minimum=value;closest=link
                if value<self.margin:
                    result=dict(clear=False,minimum_sampled_proxy_clearance_m=minimum,closest_link=closest,
                        rejected_row=index-1,samples=samples,required_planning_reserve_m=self.margin)
                    self.attempts.append(result);return result
            previous=goal
        result=dict(clear=True,minimum_sampled_proxy_clearance_m=minimum,closest_link=closest,
            samples=samples,required_planning_reserve_m=self.margin)
        self.attempts.append(result);return result
