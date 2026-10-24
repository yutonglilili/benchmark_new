"""Original full-robot sphere checks while both held world TCPs stay fixed."""
import numpy as np,yaml
from robolab.core.motion.lift2_model import FULL_JOINT_NAMES,resolve_lift2_urdf
from bounded_triangle_distance_query import capped_closest_point

class DualHeldWorld:
    def __init__(self,kin,carrier,holder,surfaces,carrier_margin_m=.015):
        self.carrier_margin_m=float(carrier_margin_m);self.kin=kin;self.carrier=carrier;self.holder=holder;self.surfaces=surfaces
        cfg=yaml.safe_load((resolve_lift2_urdf().parents[1]/'curobo/robot.yaml').read_text())['robot_cfg']['kinematics'];self.spheres=cfg['collision_spheres'];self.ignore=cfg['self_collision_ignore'];self.buffer=float(cfg['collision_sphere_buffer']);self.cap=max(x['radius']+self.buffer for items in self.spheres.values()for x in items)+.016
        self.contact=lambda arm:set(('left_link16','left_link17','left_link18')if arm==0 else('right_link26','right_link27','right_link28'))
    def evaluate(self,full,base,rotation):
        cfg=dict(zip(FULL_JOINT_NAMES,full,strict=True));points=[];radii=[];names=[]
        for link,items in self.spheres.items():
            mat=self.kin.link_transform(link,cfg)
            for x in items:points.append(np.asarray(base)+rotation.apply(mat[:3,:3]@np.asarray(x['center'])+mat[:3,3]));radii.append(x['radius']+self.buffer);names.append(link)
        points=np.asarray(points);radii=np.asarray(radii);minimum={};selfgap=float('inf')
        for i in range(len(points)):
            for j in range(i):
                if names[i]==names[j]or names[j]in self.ignore.get(names[i],[])or names[i]in self.ignore.get(names[j],[]):continue
                selfgap=min(selfgap,float(np.linalg.norm(points[i]-points[j])-radii[i]-radii[j]))
        minimum['original_nonignored_self_m']=selfgap
        if selfgap<0:return dict(clear=False,reason='self',minimum=minimum)
        carrier_prefix='left_'if self.carrier==0 else'right_'
        for alias,surface in self.surfaces.items():
            exclude=self.contact(self.holder)if alias=='door'else self.contact(self.carrier)if alias=='payload'else set();mask=np.array([name not in exclude for name in names]);indices=np.flatnonzero(mask);_,distance,_=capped_closest_point(surface,points[mask],cap=self.cap);gaps=distance-radii[mask];required=np.array([self.carrier_margin_m if names[i].startswith(carrier_prefix)and alias in('door','cabinet')else .005 for i in indices]);minimum['robot_to_'+alias+'_m']=float(gaps.min());fail=gaps<required
            if fail.any():
                i=int(np.flatnonzero(fail)[np.argmin(gaps[fail]-required[fail])]);return dict(clear=False,reason=alias,link=names[indices[i]],gap_m=float(gaps[i]),required_m=float(required[i]),minimum=minimum)
        return dict(clear=True,minimum=minimum)
