"""Manual fixed-carriage outside-arm search with original model geometry."""
import math
import numpy as np,trimesh,yaml
from scipy.spatial.transform import Rotation
from robolab.core.motion.lift2_model import FULL_JOINT_NAMES,resolve_lift2_urdf
from bounded_triangle_distance_query import capped_closest_point

class OutsideGuard:
    def __init__(self,kin,full,arm,origin,rotation,tcp,hand_rotation,payload_corners,receiver_corners,inward,surfaces):
        self.kin=kin;self.full=np.asarray(full).copy();self.arm=arm;self.sl=slice(4+6*arm,10+6*arm)
        self.origin=np.asarray(origin);self.rotation=rotation;self.inward=np.asarray(inward);self.surfaces=surfaces
        self.local_corners=hand_rotation.inv().apply(np.asarray(payload_corners)-tcp)
        self.front=float((np.asarray(receiver_corners)@inward).min())
        config=yaml.safe_load((resolve_lift2_urdf().parents[1]/'curobo/robot.yaml').read_text())['robot_cfg']['kinematics']
        self.spheres=config['collision_spheres'];self.ignore=config['self_collision_ignore'];self.buffer=float(config['collision_sphere_buffer'])
        prefix='left_'if arm==0 else'right_'
        self.carrier_links=[name for name in self.spheres if name.startswith(prefix)]
        self.other_links=[name for name in self.spheres if not name.startswith(prefix)]
        self.other=self.points(self.full,self.other_links)
        # Cover the entire current native worldAABB by a union of circumscribed
        # voxel balls; rigidly bind this conservative enclosure to the wrist.
        lo=np.asarray(payload_corners).min(0);hi=np.asarray(payload_corners).max(0);counts=np.maximum(1,np.ceil((hi-lo)/.030).astype(int));cell=(hi-lo)/counts
        centres=np.asarray([[x,y,z]for x in lo[0]+(np.arange(counts[0])+.5)*cell[0]for y in lo[1]+(np.arange(counts[1])+.5)*cell[1]for z in lo[2]+(np.arange(counts[2])+.5)*cell[2]])
        self.local_payload_balls=hand_rotation.inv().apply(centres-tcp);self.payload_ball_radius=float(np.linalg.norm(cell*.5));self.cache={};self.evaluations=0
        self.distance_cap=max(max(item['radius']+self.buffer for name in self.carrier_links for item in self.spheres[name])+.016,self.payload_ball_radius+.006)
    def points(self,full,links):
        cfg=dict(zip(FULL_JOINT_NAMES,full,strict=True));points=[];radii=[];names=[]
        for link in links:
            matrix=self.kin.link_transform(link,cfg)
            for item in self.spheres[link]:
                points.append(self.origin+self.rotation.apply(matrix[:3,:3]@np.asarray(item['center'])+matrix[:3,3]));radii.append(item['radius']+self.buffer);names.append(link)
        return np.asarray(points),np.asarray(radii),names
    def allowed_pair(self,left,right):
        return left!=right and right not in self.ignore.get(left,[])and left not in self.ignore.get(right,[])
    def evaluate(self,joints):
        joints=np.asarray(joints,dtype=float);key=joints.tobytes()
        if key in self.cache:return self.cache[key]
        self.evaluations+=1;lower,upper=self.kin._limits[self.arm]
        if np.any(joints<lower)or np.any(joints>upper):result=dict(clear=False,reason='original hardware limits');self.cache[key]=result;return result
        full=self.full.copy();full[self.sl]=joints;fk=self.kin.forward(self.arm,joints,float(full[3]));hand=self.rotation*Rotation.from_matrix(fk[:3,:3]);tcp=self.origin+self.rotation.apply(fk[:3,3]);corners=hand.apply(self.local_corners)+tcp
        front=self.front-float((corners@self.inward).max());minimum=dict(payload_front_m=front)
        if front<.005:result=dict(clear=False,reason='payload-front5mm',minimum=minimum);self.cache[key]=result;return result
        points,radii,names=self.points(full,self.carrier_links)
        for name,surface in self.surfaces.items():
            _,dist,_=capped_closest_point(surface,points,cap=self.distance_cap);gap=float((dist-radii).min());minimum['carrier_to_'+name+'_m']=gap
            if not np.isfinite(gap)or gap<.015:result=dict(clear=False,reason='carrier-world15mm',minimum=minimum);self.cache[key]=result;return result
        other,other_radii,other_names=self.other;self_gap=float('inf')
        for i in range(len(points)):
            for j in range(i):
                if self.allowed_pair(names[i],names[j]):self_gap=min(self_gap,float(np.linalg.norm(points[i]-points[j])-radii[i]-radii[j]))
            for j in range(len(other)):
                if self.allowed_pair(names[i],other_names[j]):self_gap=min(self_gap,float(np.linalg.norm(points[i]-other[j])-radii[i]-other_radii[j]))
        minimum['original_self_sphere_m']=self_gap
        if self_gap<0.:result=dict(clear=False,reason='original nonignored self spheres',minimum=minimum);self.cache[key]=result;return result
        balls=hand.apply(self.local_payload_balls)+tcp
        for name,surface in self.surfaces.items():
            _,dist,_=capped_closest_point(surface,balls,cap=self.distance_cap);gap=float(dist.min()-self.payload_ball_radius);minimum['payload_enclosure_to_'+name+'_m']=gap
            if not np.isfinite(gap)or gap<.005:result=dict(clear=False,reason='payload-world5mm conservative enclosure',minimum=minimum);self.cache[key]=result;return result
        result=dict(clear=True,minimum=minimum);self.cache[key]=result;return result
    def edge(self,start,end):
        count=max(1,math.ceil(float(abs(np.asarray(end)-start).max())/.04))
        return all(self.evaluate(np.asarray(start)+(np.asarray(end)-start)*f)['clear']for f in np.linspace(0,1,count+1))

def connect(guard,start,goal,max_iterations=1200):
    """Deterministic bidirectional RRT, original bounds and <=.04rad checks."""
    start=np.asarray(start);goal=np.asarray(goal)
    if not guard.evaluate(start)['clear']or not guard.evaluate(goal)['clear']:raise RuntimeError('Original start/goal fails complete outside guard')
    if guard.edge(start,goal):return [start,goal],dict(iterations=0,evaluations=guard.evaluations)
    lower,upper=guard.kin._limits[guard.arm];lo=np.maximum(lower,np.minimum(start,goal)-.60);hi=np.minimum(upper,np.maximum(start,goal)+.60)
    rng=np.random.default_rng(207);trees=[[[start,-1]],[[goal,-1]]]
    def extend(tree,target):
        index=int(np.argmin([np.linalg.norm(row[0]-target)for row in tree]));parent=tree[index][0];delta=target-parent
        step=delta*min(1.,.16/max(float(abs(delta).max()),1e-12));candidate=parent+step
        if not guard.edge(parent,candidate):return None,False
        tree.append([candidate,index]);return len(tree)-1,bool(np.linalg.norm(candidate-target)<1e-8)
    def chain(tree,index):
        rows=[]
        while index>=0:rows.append(tree[index][0]);index=tree[index][1]
        return rows[::-1]
    for iteration in range(max_iterations):
        first=iteration%2;second=1-first;target=trees[second][0][0]if iteration%5==0 else rng.uniform(lo,hi)
        index,_=extend(trees[first],target)
        if index is None:continue
        target=trees[first][index][0]
        for _ in range(80):
            other,met=extend(trees[second],target)
            if other is None:break
            if met:
                a=chain(trees[first],index);b=chain(trees[second],other)
                path=a+b[-2::-1]if first==0 else b+a[-2::-1]
                assert np.allclose(path[0],start)and np.allclose(path[-1],goal)
                return path,dict(iterations=iteration+1,evaluations=guard.evaluations,tree_sizes=list(map(len,trees)))
    raise RuntimeError('Bounded outside RRT exhausted original safe model search')

def build(kin,full,arm,base,rotation,tcp,hand_q,live,receiver,desired,canonical,inward,gripper_path_clear,surfaces,supported_targets=None):
    """Find an independent insertion first, then a guarded outside connector."""
    from carrier_door_clearance import CarrierDoorClearance
    import itertools
    full=np.asarray(full);base=np.asarray(base);tcp=np.asarray(tcp);desired=np.asarray(desired);inward=np.asarray(inward)
    sl=slice(4+6*arm,10+6*arm);hand=Rotation.from_quat(hand_q);orientation=rotation*Rotation.from_quat(canonical)
    local_centre=hand.inv().apply(live['position']-tcp);tangent=np.cross([0.,0.,1.],inward);failures=[]
    def ik(point,initial):
        target=np.eye(4);target[:3,3]=rotation.inv().apply(point-base);target[:3,:3]=Rotation.from_quat(canonical).as_matrix()
        return kin.solve(arm,target,initial,float(full[3]),position_tolerance=.002,orientation_tolerance_degrees=3.)
    world=OutsideGuard(kin,full,arm,base,rotation,tcp,hand,live['corners'],receiver['corners'],inward,surfaces)
    if not world.evaluate(full[sl])['clear']:raise RuntimeError('Actual outside start guard rejected: '+str(world.evaluate(full[sl])))
    candidates=[]
    for candidate in [desired,*(supported_targets or [])]:
        candidate=np.asarray(candidate,dtype=float)
        if not any(np.linalg.norm(candidate-previous)<1e-6 for previous in candidates):candidates.append(candidate)
    for desired in candidates:
        for side,distance in itertools.product((0.,.08,-.08,.16,-.16),(.25,.30,.35,.40,.45,.50,.55,.60)):
            entry=desired-distance*inward+side*tangent;point=entry-orientation.apply(local_centre)
            try:
                initial=ik(point,full[sl]);entry_full=full.copy();entry_full[sl]=initial
                if not world.evaluate(initial)['clear']:continue
                # Bind the independent insertion guard to its actual proposed
                # entry, avoiding a fictitious straight chord from today's hand.
                from carrier_surface_clearance import CarrierSurfacesClearance
                entry_guard=CarrierSurfacesClearance(kin,entry_full,arm,base,rotation,surfaces)
                targetpoint=desired-orientation.apply(local_centre);count=max(1,math.ceil(float(np.linalg.norm(targetpoint-point))/.015));previous=initial.copy();insertion=[]
                for fraction in np.linspace(1/count,1.,count):
                    waypoint=point+(targetpoint-point)*fraction;solution=ik(waypoint,previous);jump=float(abs(solution-previous).max())
                    if jump>.35:raise RuntimeError('Original insertion branch jump>.35rad')
                    insertion.append(dict(joints=solution,point=waypoint,quaternion=orientation.as_quat(),phase='cartesian_insertion',maximum_joint_step_rad=jump));previous=solution
                if not entry_guard(insertion)['clear']:continue
                connection,audit=connect(world,full[sl],initial)
                # Deterministic shortcutting retains the same sampled guard.
                shortened=[connection[0]];index=0
                while index<len(connection)-1:
                    following=next(j for j in range(len(connection)-1,index,-1)if world.edge(connection[index],connection[j]))
                    shortened.append(connection[following]);index=following
                rows=[];minimum={}
                for left,right in zip(shortened,shortened[1:]):
                    count=max(1,math.ceil(float(abs(right-left).max())/.08))
                    for fraction in np.linspace(1/count,1.,count):
                        joints=left+fraction*(right-left);fk=kin.forward(arm,joints,float(full[3]));wrist=rotation*Rotation.from_matrix(fk[:3,:3]);waypoint=base+rotation.apply(fk[:3,3])
                        rows.append(dict(joints=joints,point=waypoint,quaternion=wrist.as_quat(),phase='guarded_outside_joint_detour',maximum_joint_step_rad=float(abs(right-left).max())/count))
                    check_count=max(1,math.ceil(float(abs(right-left).max())/.04))
                    for fraction in np.linspace(0,1,check_count+1):
                        value=world.evaluate(left+fraction*(right-left));assert value['clear']
                        for name,gap in value['minimum'].items():minimum[name]=min(minimum.get(name,float('inf')),gap)
                rows.extend(insertion);complete=gripper_path_clear(rows)
                if not complete['clear']:raise RuntimeError('Combined original carrier-door guard rejected connector plus insertion')
                audit.update(shortcut_nodes=len(shortened),outside_waypoints=len(rows)-len(insertion),independent_insertion_waypoints=len(insertion),selected_path_minimum=minimum,original_self_spheres_and_ignore_pairs=True,payload_enclosure_balls=len(world.local_payload_balls),payload_enclosure_ball_radius_m=world.payload_ball_radius,point_distance_cap_m=world.distance_cap,distance_semantics='Exact below cap; farther returned distances are conservative lower bounds. Original15mm carrier and5mm payload guards cannot false-clear due to cap.')
                return dict(rows=rows,entry=entry,entry_distance_m=distance,lateral_entry_shift_m=side,retreat_distance_m=0.,minimum_outside_payload_clearance_m=minimum['payload_front_m'],fixed_lift_m=float(full[3]),door_clearance=complete,outside_rrt=audit,desired_native_centre=desired.copy(),original_supported_targets_considered=len(candidates))
            except RuntimeError as exc:failures.append(str(exc))
    raise RuntimeError('No independently feasible insertion with guarded outside joint connector: '+str(failures[-3:]))
