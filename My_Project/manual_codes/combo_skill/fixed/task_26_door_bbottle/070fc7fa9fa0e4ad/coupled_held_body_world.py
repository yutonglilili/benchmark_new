"""Full original sphere guards plus rigidly carried payload during body moves."""
import numpy as np
from robolab.core.motion.lift2_model import FULL_JOINT_NAMES
from dual_held_body_clearance import DualHeldWorld
from bounded_triangle_distance_query import capped_closest_point

class CoupledHeldWorld(DualHeldWorld):
    def __init__(self,kin,carrier,holder,surfaces,full,base,rotation,payload_corners,carrier_margin_m=.015):
        super().__init__(kin,carrier,holder,{k:v for k,v in surfaces.items()if k!='payload'},carrier_margin_m=carrier_margin_m)
        self.payload_surface=surfaces['payload'];self.reference=self.hand(full,base,rotation)
        from oriented_payload_enclosure import balls
        self.payload_balls,self.payload_ball_radius=balls(payload_corners,maximum_cell_m=.015)
        self.cap=max(self.cap,self.payload_ball_radius+.006)

    def hand(self,full,base,rotation):
        t=np.eye(4);fk=self.kin.forward(self.carrier,np.asarray(full)[4+6*self.carrier:10+6*self.carrier],float(full[3]));t[:3,:3]=rotation.as_matrix()@fk[:3,:3];t[:3,3]=np.asarray(base)+rotation.apply(fk[:3,3]);return t
    def evaluate(self,full,base,rotation):
        result=super().evaluate(full,base,rotation)
        if not result['clear']:return result
        minimum=dict(result['minimum']);delta=self.hand(full,base,rotation)@np.linalg.inv(self.reference);cfg=dict(zip(FULL_JOINT_NAMES,full,strict=True));points=[];radii=[];names=[];exclude=self.contact(self.carrier)
        for link,items in self.spheres.items():
            if link in exclude:continue
            mat=self.kin.link_transform(link,cfg)
            for x in items:points.append(np.asarray(base)+rotation.apply(mat[:3,:3]@np.asarray(x['center'])+mat[:3,3]));radii.append(x['radius']+self.buffer);names.append(link)
        original=(np.asarray(points)-delta[:3,3])@delta[:3,:3];_,distance,_=capped_closest_point(self.payload_surface,original,cap=self.cap);gaps=distance-np.asarray(radii);i=int(gaps.argmin());minimum['noncontact_robot_to_carried_payload_m']=float(gaps[i])
        if gaps[i]<.005:return dict(clear=False,reason='rigid_carried_payload_robot5mm',link=names[i],minimum=minimum)
        balls=self.payload_balls@delta[:3,:3].T+delta[:3,3]
        for alias,surface in self.surfaces.items():
            _,distance,_=capped_closest_point(surface,balls,cap=self.cap);gap=float(distance.min()-self.payload_ball_radius);minimum['carried_payload_enclosure_to_'+alias+'_m']=gap
            if gap<.005:return dict(clear=False,reason='carried_payload_world5mm',surface=alias,minimum=minimum)
        return dict(clear=True,minimum=minimum)
