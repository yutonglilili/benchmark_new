"""Keep the original15mm arm guard for both door and cabinet along insertion."""
import numpy as np
from carrier_door_clearance import CarrierDoorClearance
from bounded_triangle_distance_query import capped_closest_point
from robolab.core.motion.lift2_model import FULL_JOINT_NAMES

class CappedCarrierSurface(CarrierDoorClearance):
    def clearance(self,joints):
        full=self.full.copy();full[4+6*self.arm:10+6*self.arm]=joints
        cfg=dict(zip(FULL_JOINT_NAMES,full,strict=True));points=[];radii=[];names=[]
        for link,items in self.spheres.items():
            matrix=self.kin.link_transform(link,cfg)
            for item in items:
                points.append(self.base+self.rotation.apply(matrix[:3,:3]@np.asarray(item['center'])+matrix[:3,3]));radii.append(item['radius']);names.append(link)
        _,distance,_=capped_closest_point(self.surface,np.asarray(points),cap=max(radii)+self.margin+.001)
        gaps=distance-np.asarray(radii);index=int(np.argmin(gaps));assert np.isfinite(gaps).all()
        return float(gaps[index]),names[index]

class CarrierSurfacesClearance:
    def __init__(self,kin,full,arm,base,rotation,surfaces,margin=.015):
        self.guards={};self.original_guards={};self.attempts=[]
        for name,surface in surfaces.items():
            triangles=np.asarray(surface.vertices)[surface.faces]
            self.guards[name]=CappedCarrierSurface(kin,full,arm,base,rotation,triangles,margin=margin)
            self.original_guards[name]=CarrierDoorClearance(kin,full,arm,base,rotation,triangles,margin=margin)
    def check(self,rows,guards):
        results={};clear=True
        for name,guard in guards.items():
            results[name]=guard(rows);clear&=bool(results[name]['clear'])
            if not clear:break
        result=dict(clear=clear,by_original_surface=results,minimum_sampled_proxy_clearance_m=min(v['minimum_sampled_proxy_clearance_m']for v in results.values()),samples=sum(v['samples']for v in results.values()),required_planning_reserve_m=.015)
        self.attempts.append(result);return result
    def __call__(self,rows):return self.check(rows,self.guards)
    def verify_full(self,rows):return self.check(rows,self.original_guards)
