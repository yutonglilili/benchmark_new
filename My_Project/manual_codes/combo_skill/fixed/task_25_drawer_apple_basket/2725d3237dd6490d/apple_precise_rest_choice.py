"""Prefer broader original apple supporting facets with precise arm+lift IK."""
import itertools
import numpy as np
from scipy.spatial.transform import Rotation
from scipy.spatial import ConvexHull
from coupled_held_body_world import CoupledHeldWorld
from apple_regrasp import REST_NORMALS_BODY
from precision_facet_roll import plan
import tools_common as tc


def support_margin(vertices_body, com, normal):
    hull=ConvexHull(vertices_body)
    selected=np.flatnonzero(hull.equations[:,:3]@normal>1.-1e-7)
    if not len(selected):return None
    points=vertices_body[np.unique(hull.simplices[selected].ravel())]
    axis=points[1]-points[0];axis/=np.linalg.norm(axis);other=np.cross(normal,axis)
    boundary=ConvexHull(np.column_stack(((points-points[0])@axis,(points-points[0])@other)))
    projected=np.array([(com-points[0])@axis,(com-points[0])@other])
    return float(np.min(-(boundary.equations[:,:2]@projected+boundary.equations[:,2])))


def choose(kin,full,arm,base,rotation,tcp,hand,live,surfaces,com,event):
    body=Rotation.from_quat(tc.to_xyzw(live['quaternion_wxyz']));root=np.asarray(live['root'])
    vertices=np.asarray(surfaces['payload'].vertices);local=body.inv().apply(vertices-root)
    world=CoupledHeldWorld(kin,arm,1-arm,surfaces,full,base,rotation,np.vstack((live['corners'],vertices)))
    direction=np.asarray(base)[:2]-root[:2];direction/=max(float(np.linalg.norm(direction)),1e-8)
    shifts=[np.zeros(3),*[np.r_[direction*d,0.]for d in(.03,.06,.09)]]
    failures=[]
    approach=hand.apply([1.,0.,0.])
    facets=sorted((0,1,2),key=lambda i:-float(body.apply(np.asarray(REST_NORMALS_BODY[i]))@approach))
    for facet,spin,shift in itertools.product(facets,(0.,15.,-15.,30.,-30.),shifts):
        normal=np.asarray(REST_NORMALS_BODY[facet])
        margin=support_margin(local,np.asarray(com[:3]),normal)
        if margin is None or margin<.002:continue
        try:
            result=plan(kin,full,arm,base,rotation,tcp,hand,root,body,normal,shift,world,spin_degrees=spin,endpoint_guidance=True)
        except RuntimeError as error:
            failures.append(dict(facet=facet,spin_deg=spin,shift=shift,error=str(error)));continue
        result['facet_normal_body']=normal
        event('apple_precise_rest_complete_preflight',facet=facet,original_local_com=com,
              original_convex_hull_COM_support_margin_m=margin,spin_deg=spin,shift=shift,
              grasp_approach_to_selected_support_normal_cos=float(body.apply(normal)@approach),
              preferred_grasp_aligned_facet_order=facets,
              waypoints=len(result['rows']),minimum_proxy_gaps_m=result['minimum_proxy_gaps_m'],
              initial_lift=result['initial_lift'],final_lift=result['final_lift'],prior_rejections=failures,
              scope='Original collision-enabled apple proxy hull facet and actual original localCOM. '
                    'Manual2mm0.3deg arm+lift with original limits/.20rad/15mm and fullself/fixture/payload5mm. '
                    'Authored convex hull and COM margin do not prove cooked decomposition or physical stable rest.')
        return result
    event('apple_precise_rest_preflight_rejected',failures=failures,physical_motion_performed=False)
    return None
