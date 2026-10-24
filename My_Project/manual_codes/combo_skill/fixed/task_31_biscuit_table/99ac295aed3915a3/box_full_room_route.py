"""Use the existing full-robot navigation scope for held-box room routes."""
import numpy as np


def refine(policy,route):
    if not route.get('success'):return route
    if not policy.payload_contact('biscuit'):
        return dict(success=False,failure_code='MANUAL_BOX_CONTACT_LOST_BEFORE_ROUTE')
    goal=np.asarray(route['goal_pose_world_xyyaw'],dtype=float)
    if not policy.backend.navigation_pose_is_reachable(goal,footprint_scope='full',yaw_bins=8):
        policy.event('box_full_room_route_unavailable',destination=route.get('destination'),goal=goal,
            original_body_route_success=True,full_robot_scope=True)
        return dict(success=False,destination=route.get('destination'),goal_pose_world_xyyaw=goal.tolist(),
            failure_code='NO_ORIGINAL_FULL_ROBOT_ROOM_ROUTE')
    prepared=policy.backend._prepared_navigation_plan
    assert prepared['footprint_scope']=='full'
    origin=policy.backend._agent_navigation_origin()
    waypoints=[[float(x+origin[0]),float(y+origin[1]),float(yaw)]for x,y,yaw in prepared['planned'].waypoints_xyyaw]
    refined=dict(route);refined['footprint_scope']='full'
    refined['footprint_joint_positions']=prepared['joint_positions'].tolist()
    refined['waypoints_world_xyyaw']=waypoints
    if 'route_image'in refined:refined['original_body_route_image']=refined.pop('route_image')
    refined['manual_scope_refinement']='original full robot scope, same original SE2 planner/map'
    policy.event('box_full_room_route_preflight',destination=route.get('destination'),goal=goal,
        full_robot_path_length_m=float(prepared['planned'].length),full_robot_waypoints=len(waypoints),
        original_body_path_length_m=route.get('path_length_m'),
        original_full_robot_sweep_collision_free=bool(prepared['planned'].sweep.collision_free),
        carried_box_shape_not_in_original_full_footprint=True,
        original_physical_collisions_and_predicates_unchanged=True)
    return refined
