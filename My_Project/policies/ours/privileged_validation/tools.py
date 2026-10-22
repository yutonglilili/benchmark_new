"""Handwritten privileged validation tools; all actions use the public pool."""
import json
import time

import numpy as np
from scipy.spatial.transform import Rotation

from .geometry import (articulation_target, box_center, derive_container,
                       derive_grasp, joint_coordinate, mesh_points, tcp_orientation, unit)
from .verification import grasp_checks, trajectory_checks


class ValidationFailure(RuntimeError):
    pass


def plain(value):
    if isinstance(value, np.ndarray):
        return value.tolist() if value.size <= 64 else {"shape": list(value.shape), "dtype": str(value.dtype)}
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, dict):
        return {k: plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [plain(v) for v in value]
    return value


class Facts:
    """Track real privileged calls and output limits without changing queries."""
    def __init__(self, scene, emit):
        self.scene, self.emit = scene, emit
        self.calls, self.errors, self.max_summary_chars = 0, 0, 0

    def __getattr__(self, name):
        if not name.startswith("get_"):
            return getattr(self.scene, name)
        function = getattr(self.scene, name)
        def query(*args, **kwargs):
            started = time.monotonic()
            try:
                result = function(*args, **kwargs)
                size = len(result.to_json())
                assert size <= 8192
                self.calls += 1
                self.max_summary_chars = max(size, self.max_summary_chars)
                self.emit("privileged_query", {"interface": name, "arguments": args, "kwargs": kwargs,
                                              "stamp": result.to_dict()["stamp"], "source": result.source,
                                              "summary_chars": size, "seconds": time.monotonic() - started})
                return result
            except Exception as error:
                self.errors += 1
                self.emit("privileged_error", {"interface": name, "error": str(error)})
                raise
        return query


class PrivilegedTaskTools:
    def __init__(self, truth, public_tools, emit, done, variant="full"):
        self.truth = Facts(truth, emit)
        self.api, self.emit, self.done, self.variant = public_tools, emit, done, variant
        self.arm = 0
        self.last_contact = None

    def call(self, name, *args, **kwargs):
        result = self.api[name](*args, **kwargs)
        self.emit("public_action", {"tool": name, "arguments": args, "kwargs": kwargs, "result": result})
        return result

    def points(self, entity):
        return mesh_points(self.truth.get_surface_geometry(entity).data["meshes"])

    def joint_measurement(self, joint):
        frames = self.truth.get_joint_axis(joint)
        limits = self.truth.get_joint_limits(joint)
        if frames.stamp != limits.stamp:
            raise ValidationFailure("joint analysis requires same-state readings")
        result = joint_coordinate(frames.data, limits.data)
        self.emit("derived_joint_coordinate", {"joint": joint, "stamp": frames.to_dict()["stamp"], **result})
        return result

    def grasp(self, entity, *, articulated=False):
        base = self.call("get_robot_position")[0]
        meshes = self.truth.get_surface_geometry(entity).data["meshes"]
        grasp = derive_grasp(meshes, base, articulated=articulated)
        self.emit("derived_grasp", grasp.evidence)
        self.emit("candidate_geometry_validation", {
            "selected": grasp_checks(grasp, grasp.center, grasp.quaternion_xyzw),
            "shifted_15cm": grasp_checks(grasp, grasp.center + grasp.outward * .15, grasp.quaternion_xyzw),
            "sideways_approach": grasp_checks(grasp, grasp.center,
                (Rotation.from_quat(grasp.quaternion_xyzw) * Rotation.from_rotvec([0, 0, np.pi / 2])).as_quat())})
        return grasp

    def dock(self, support, target_points, *, manipulation_goal=None, support_points=None):
        support_points = self.points(support) if support_points is None else support_points
        try:
            goal = self.call("get_navigation_pose", support_points, target_points)
        except ValueError as error:
            self.emit("public_docking_rejected", {"error": str(error), "support_entity": support})
            if manipulation_goal is not None:
                goal = manipulation_goal
            else:
                # Point-cloud docking centers the base on the object; a real
                # dual-arm robot needs an offset for the selected shoulder lane.
                base, quaternion, yaw = self.call("get_robot_position")
                tcp = self.truth.get_pose("robot/left_gripper_center").data["position"]
                rotation = Rotation.from_quat(quaternion)
                lateral = float(rotation.inv().apply(tcp-base)[1])
                forward = unit(rotation.apply([1,0,0])[:2])
                left = np.array([-forward[1],forward[0]])
                target = box_center(target_points)
                for distance in (.65,.75,.85):
                    xy = target[:2] - forward * distance - left * lateral
                    candidate = (float(xy[0]),float(xy[1]),float(yaw))
                    result = self.call("navigate_to_pose",candidate)
                    self.emit("arm_lane_docking_candidate", {"goal":candidate,"result":result,"distance_m":distance})
                    if result is True or (isinstance(result,dict) and result.get("success") is True):
                        return candidate
                raise ValidationFailure("no arm-lane docking candidate reached through public navigation")
        if manipulation_goal is not None:
            self.emit("docking_workspace_adjustment", {"public_support_goal": goal,
                                                       "trajectory_workspace_goal": manipulation_goal})
            goal = manipulation_goal
        self.emit("derived_docking_pose", {"goal": goal, "support_entity": support})
        result = self.call("navigate_to_pose", goal)
        if result is False or (isinstance(result, dict) and result.get("success") is False):
            raise ValidationFailure("public navigation failed")
        return goal

    def supporting_surface(self, entity, points):
        """Find horizontal collision-source triangles actually beneath the object."""
        center = box_center(points)
        bottom = float(points[:, 2].min())
        bounds = np.array([center - [.8,.8,.25], center + [.8,.8,.05]])
        shapes = self.truth.get_collision_geometry(bounds).data["shapes"]
        target_path = self.truth.entities[entity]
        candidates = []
        for shape in shapes:
            if shape["kind"] != "mesh" or shape["prim_path"].startswith(target_path + "/"):
                continue
            triangles = shape["vertices_world"][shape["triangles"]]
            cross = np.cross(triangles[:,1] - triangles[:,0], triangles[:,2] - triangles[:,0])
            horizontal = np.abs(cross[:,2]) > .95 * np.linalg.norm(cross,axis=1)
            level = triangles.mean(1)[:,2]
            eligible = horizontal & (level <= bottom + .015) & (level > bottom - .12)
            faces = triangles[eligible]
            if not len(faces):
                continue
            a, b, c = faces[:,0,:2], faces[:,1,:2], faces[:,2,:2]
            ab, ac, ap = b-a, c-a, center[:2]-a
            denominator = ab[:,0]*ac[:,1] - ab[:,1]*ac[:,0]
            valid = np.abs(denominator)>1e-12
            u = np.divide(ap[:,0]*ac[:,1]-ap[:,1]*ac[:,0],denominator,out=np.full(len(faces),-1.),where=valid)
            v = np.divide(ab[:,0]*ap[:,1]-ab[:,1]*ap[:,0],denominator,out=np.full(len(faces),-1.),where=valid)
            inside = valid & (u >= -1e-6) & (v >= -1e-6) & (u+v <= 1+1e-6)
            if inside.any():
                candidates.append((float(faces[inside,:,2].mean(1).max()),shape))
        if not candidates:
            raise ValidationFailure("no actual support triangles beneath the object")
        height, shape = max(candidates,key=lambda pair:pair[0])
        self.emit("derived_support", {"prim_path":shape["prim_path"],"height_m":height,
                                      "object_bottom_m":bottom,"approximation":shape.get("approximation")})
        return shape

    def articulation_pregrasp(self, grasp):
        """Filter geometry candidates with public IK before physical execution."""
        self.call("open_gripper", arm=self.arm)
        rejected = []
        points = mesh_points(grasp.meshes)
        sizes = np.ptp(points,axis=0)
        compact = sizes.max() / max(sizes.min(),1e-6) < 2
        bases = [(grasp.quaternion_xyzw,grasp.center)]
        if compact:
            bases = [(grasp.quaternion_xyzw,grasp.center+grasp.outward*.008)] + [
                     (tcp_orientation(-grasp.outward*np.cos(tilt)-np.array([0,0,1])*np.sin(tilt),grasp.jaw),
                      grasp.center+grasp.outward*.008) for tilt in (np.pi/6,np.pi/3)]
        for mode, (base_orientation,center) in enumerate(bases):
          for roll in (0., np.pi / 2, -np.pi / 2, np.pi):
            orientation = (Rotation.from_quat(base_orientation) * Rotation.from_rotvec([roll, 0, 0])).as_quat()
            jaw = Rotation.from_quat(orientation).apply([0, 1, 0])
            span = float(np.ptp(mesh_points(grasp.meshes) @ jaw))
            if span > .088:
                rejected.append({"roll": roll, "reason": "jaw_span", "span_m": span})
                continue
            for standoff in (.12, .06):
                approach = Rotation.from_quat(orientation).apply([1,0,0])
                pre = (center - approach * standoff, orientation)
                try:
                    self.call("solve_ik", center, orientation[[3, 0, 1, 2]], arm=self.arm)
                    self.call("solve_ik", pre[0], orientation[[3, 0, 1, 2]], arm=self.arm)
                except Exception as error:
                    rejected.append({"roll": roll, "standoff_m": standoff, "reason": "ik", "error": str(error)})
                    continue
                # Keep joint4 in the public collision-aware planner; validate
                # the actual terminal pose independently after execution.
                if self.call("move_hand", pre, arm=self.arm):
                    self.emit("grasp_candidate_selection", {"roll": roll, "span_m": span,
                                                            "approach_world":approach,"mode":mode,
                                                            "center_world":center,"standoff_m": standoff, "rejected": rejected})
                    return pre, (center, orientation)
                rejected.append({"roll": roll, "standoff_m": standoff, "reason": "collision_aware_planning"})
        self.emit("grasp_candidate_selection", {"rejected": rejected})
        raise ValidationFailure("no geometry candidate passed IK and collision-aware pregrasp planning")

    def ik_move(self, pose, *, include_lift=False, max_steps=45, strict=True):
        p, xyzw = pose
        q = self.call("solve_ik", p, np.asarray(xyzw)[[3, 0, 1, 2]], arm=self.arm, include_lift=include_lift)
        ok = self.call("move_to_joint_positions", q, max_steps=max_steps, settle_steps=5)
        measured = self.call("get_current_eef_pose", arm=self.arm)
        physical = self.truth.get_pose("robot/left_gripper_center" if self.arm == 0 else "robot/right_gripper_center").data["position"]
        error = float(np.linalg.norm(np.asarray(measured[0]) - p))
        self.emit("tcp_target_validation", {"target": p, "actual": measured[0], "physical_tcp": physical,
                                           "public_vs_physics_tcp_error_m": float(np.linalg.norm(measured[0]-physical)),
                                           "error_m": error, "tool_ok": ok})
        if strict and error > .045 and not self.done():
            raise ValidationFailure(f"TCP target error {error:.3f}m")
        return measured

    def contact(self, entity):
        reading = self.truth.get_contact("left_gripper" if self.arm == 0 else "right_gripper", entity)
        self.last_contact = reading.data
        self.emit("target_contact", reading.to_dict())
        return reading.data["force_threshold_exceeded"]

    def acquire_articulated_grasp(self, entity, grasp):
        pre, target = self.articulation_pregrasp(grasp)
        for fraction in (.66,.33,0.):
            self.ik_move((target[0]+(pre[0]-target[0])*fraction,target[1]),include_lift=False,max_steps=35)
        self.call("close_gripper",arm=self.arm)
        contact = self.contact(entity)
        bilateral = np.count_nonzero(np.linalg.norm(self.last_contact["normal_forces_world"],axis=-1)>.1)>=2
        compact = np.ptp(mesh_points(grasp.meshes),axis=0).max()/max(np.ptp(mesh_points(grasp.meshes),axis=0).min(),1e-6)<2
        self.emit("grasp_established", {"contact":contact,"bilateral_contact":bool(bilateral),
                                        "public_in_hand":self.call("check_object_in_hand",arm=self.arm)})
        if not contact or (compact and not bilateral):
            raise ValidationFailure("target contact is insufficient for the selected handle grasp")
        return self.call("get_current_eef_pose",arm=self.arm)

    def open_articulation(self, entity):
        joint = next(j for j in self.truth.joints if j.startswith(entity + "/"))
        support = self.truth.entities.get(joint + "/body0")
        if support is None:
            raise ValidationFailure("joint has no connected support body")
        initial = self.grasp(entity, articulated=True)
        axis_before = self.truth.get_joint_axis(joint).data
        limits_before = self.truth.get_joint_limits(joint).data
        q_before = self.joint_measurement(joint)["position"]
        far = max((limits_before["lower"], limits_before["upper"]), key=lambda v: abs(v - q_before))
        fraction = .995 if axis_before["kind"] == "revolute" else .97
        finish = articulation_target(initial.center, initial.quaternion_xyzw, axis_before, q_before,
                                     q_before + fraction * (far - q_before))[0]
        midpoint = (initial.center + finish) / 2
        base_position, base_orientation, _ = self.call("get_robot_position")
        # Welded shoulder links need not be separate PhysX catalog entities.
        # In the reset home pose, the real TCP exposes the arm's lateral lane.
        home_tcp = self.truth.get_pose("robot/left_gripper_center").data["position"]
        lateral = float(Rotation.from_quat(base_orientation).inv().apply(home_tcp - base_position)[1])
        forward = unit(-initial.outward[:2])
        left = np.array([-forward[1], forward[0]])
        workspace_xy = midpoint[:2] - forward * .55 - left * lateral
        workspace_goal = (*workspace_xy, float(np.arctan2(forward[1], forward[0])))
        self.dock(support, mesh_points(initial.meshes), manipulation_goal=workspace_goal)
        grasp = self.grasp(entity, articulated=True)
        axis = self.truth.get_joint_axis(joint).data
        limits = self.truth.get_joint_limits(joint).data
        q0 = self.joint_measurement(joint)["position"]
        endpoint = max((limits["lower"], limits["upper"]), key=lambda v: abs(v - q0))
        q_goal = q0 + fraction * (endpoint - q0)
        self.emit("derived_joint_trajectory", {"joint": joint, "axis": axis, "limits": limits,
                                               "initial_q": q0, "target_q": q_goal, "variant": self.variant})
        tcp0 = self.acquire_articulated_grasp(entity,grasp)
        q_start = self.joint_measurement(joint)["position"]
        compact = np.ptp(mesh_points(grasp.meshes),axis=0).max()/max(np.ptp(mesh_points(grasp.meshes),axis=0).min(),1e-6)<2
        count = 18 if axis["kind"] == "revolute" else 12
        correct_curve = [articulation_target(np.asarray(tcp0[0]), np.asarray(tcp0[1]), axis, q_start, q)[0]
                         for q in np.linspace(q_start, q_goal, count + 1)]
        straight_curve = np.asarray(tcp0[0]) + np.linspace(0, .3 if axis["kind"] == "revolute" else abs(q_goal-q_start), count+1)[:,None] * grasp.outward
        self.emit("candidate_trajectory_validation", {"joint_model": trajectory_checks(correct_curve, axis, tcp0[0]),
                                                      "straight_pull": trajectory_checks(straight_curve, axis, tcp0[0])})
        handle_paths = {m["prim_path"] for m in grasp.meshes}
        def handle_center():
            meshes = self.truth.get_surface_geometry(entity).data["meshes"]
            return box_center(mesh_points([m for m in meshes if m["prim_path"] in handle_paths]))
        center_start = handle_center()
        offset_start = np.asarray(tcp0[0])-center_start
        attempts = stalled = straight_step = 0
        redocked = False
        sign = np.sign(q_goal-q_start)
        maximum_steps = 80 if axis["kind"] == "revolute" else 25
        for step in range(1, maximum_steps + 1):
            if self.done():
                break
            q_current = self.joint_measurement(joint)["position"]
            if sign*(q_goal-q_current)<.002:
                break
            if axis["kind"] == "revolute" and not redocked and abs(q_current-q0) >= .65:
                # A mobile arm need not cover the whole hinge arc from one
                # stance. Release and re-dock through the same public APIs.
                self.call("open_gripper", arm=self.arm)
                released_grasp = self.grasp(entity, articulated=True)
                released_tcp = self.call("get_current_eef_pose", arm=self.arm)
                retreat = (released_tcp[0] + released_grasp.outward*.12, released_tcp[1])
                if not self.call("move_hand", retreat, arm=self.arm):
                    raise ValidationFailure("released gripper could not retreat before articulation re-docking")
                self.call("goto_home_joint_position", arm=self.arm)
                current_grasp = self.grasp(entity, articulated=True)
                q_current = self.joint_measurement(joint)["position"]
                remaining = articulation_target(current_grasp.center, current_grasp.quaternion_xyzw,
                                                axis, q_current, q_goal)[0]
                middle = (current_grasp.center + remaining) / 2
                forward = unit(-current_grasp.outward[:2])
                left = np.array([-forward[1], forward[0]])
                xy = middle[:2] - forward*.55 - left*lateral
                goal = (*xy, float(np.arctan2(forward[1], forward[0])))
                self.emit("articulation_redocking", {"joint_position": q_current, "goal": goal})
                self.dock(support, mesh_points(current_grasp.meshes), manipulation_goal=goal)
                grasp = self.grasp(entity, articulated=True)
                tcp0 = self.acquire_articulated_grasp(entity, grasp)
                q_start = self.joint_measurement(joint)["position"]
                offset_start = np.asarray(tcp0[0])-handle_center()
                q_current = q_start
                straight_step = 0
                redocked = True
            if not self.contact(entity):
                if attempts>=3:
                    raise ValidationFailure("lost handle contact during the candidate trajectory")
                attempts+=1
                self.emit("contact_recovery", {"attempt":attempts,"actual_joint_position":q_current})
                grasp = self.grasp(entity,articulated=True)
                tcp0 = self.acquire_articulated_grasp(entity,grasp)
                q_start = self.joint_measurement(joint)["position"]
                offset_start = np.asarray(tcp0[0])-handle_center()
                q_current = q_start
                straight_step = 0
            increment = .04 if axis["kind"]=="revolute" else .012
            desired_q = q_current + sign*min(increment,abs(q_goal-q_current))
            if self.variant == "no_axis":
                straight_step += 1
                distance = .30 if axis["kind"] == "revolute" else abs(q_goal - q_start)
                pose = (tcp0[0] + grasp.outward * distance * min(straight_step/count,1), tcp0[1])
            else:
                turn = Rotation.from_rotvec(np.asarray(axis["direction_world"])*(q_current-q_start)) if axis["kind"]=="revolute" else Rotation.identity()
                expected_tcp = handle_center()+turn.apply(offset_start)
                position = articulation_target(expected_tcp,np.asarray(tcp0[1]),axis,q_current,desired_q)[0]
                orientation = articulation_target(np.asarray(tcp0[0]),np.asarray(tcp0[1]),axis,q_start,desired_q)[1]
                pose = (position,orientation)
            scales = (1.,.8,.6,.4,0.) if compact and axis["kind"]=="revolute" else (1.,)
            for scale in scales:
                orientation = pose[1]
                if scale != 1.:
                    orientation = (Rotation.from_rotvec(np.asarray(axis["direction_world"])*(desired_q-q_start)*scale)*Rotation.from_quat(tcp0[1])).as_quat()
                try:
                    self.ik_move((pose[0],orientation),include_lift=True,strict=False,max_steps=20)
                    break
                except RuntimeError as error:
                    if "IK failed" not in str(error) or scale == scales[-1]:
                        raise
                    self.emit("knob_orientation_recovery", {"error":str(error),"orientation_scale":scale,"position":pose[0]})
            current = self.joint_measurement(joint)
            # A contacting mechanism can prevent convergence to a redundant
            # IK joint solution. Judge its real joint progress and contact.
            tcp_now = self.call("get_current_eef_pose",arm=self.arm)[0]
            if np.linalg.norm(tcp_now-pose[0])>.10 and not self.done():
                raise ValidationFailure("contact trajectory has >10cm TCP tracking error")
            self.emit("joint_progress", {"desired_q": desired_q, "actual": current,
                                         "target_contact": self.contact(entity), "step": step})
            stalled = stalled+1 if sign*(current["position"]-q_current)<.0003 else 0
            if stalled>=4 and not self.done():
                raise ValidationFailure("four successive contact motions produced no meaningful joint progress")
        final = self.joint_measurement(joint)
        self.emit("articulation_final", {"initial_q": q0, "goal_q": q_goal, "actual": final})

    def pick_place(self, entity, container):
        object_points = self.points(entity)
        container_reading = self.truth.get_surface_geometry(container)
        container_pose = self.truth.get_pose(container).data
        geometry = derive_container(container_reading.data["meshes"], object_points, container_pose["quaternion_xyzw"])
        self.emit("derived_container", geometry)
        support = self.supporting_surface(entity, object_points)
        self.dock(support["prim_path"], object_points, support_points=support["vertices_world"])
        grasp = self.grasp(entity)
        pre, target = grasp.poses()
        result = self.call("grasp_object", pre, target, entity, arm=self.arm)
        if not result.get("success"):
            raise ValidationFailure(f"public grasp failed: {result.get('failure_phase')}/{result.get('failure_code')}")
        self.contact(entity)
        # Retract outside the adjacent cabinet before moving the mobile base.
        # The public home tool preserves the closed gripper and verified hold.
        home_result = self.call("goto_home_joint_position",arm=self.arm)
        carry_center = box_center(self.points(entity))
        front_clearance = float(np.dot(carry_center-geometry["center_world"],geometry["outward_world"]))
        retained = self.call("check_object_in_hand",arm=self.arm)
        self.emit("carry_pose_validation", {"tool_result":home_result,"object_center":carry_center,
                                            "opening_front_clearance_m":front_clearance,"public_in_hand":retained})
        if not retained or front_clearance < geometry["radius_m"]+.05:
            raise ValidationFailure("payload did not retract to a retained pose outside the cabinet front")
        base, base_orientation, _ = self.call("get_robot_position")
        carry_tcp = self.truth.get_pose("robot/left_gripper_center").data["position"]
        lateral = float(Rotation.from_quat(base_orientation).inv().apply(carry_tcp-base)[1])
        forward = unit(-geometry["outward_world"][:2])
        left = np.array([-forward[1],forward[0]])
        docking_xy = geometry["center_world"][:2] - forward*.70 - left*lateral
        placement_dock = (float(docking_xy[0]),float(docking_xy[1]),float(np.arctan2(forward[1],forward[0])))
        self.emit("derived_placement_docking", {"goal":placement_dock,"carry_object_center":carry_center,
                                               "opening_outward_world":geometry["outward_world"]})
        docked = self.call("navigate_to_pose",placement_dock)
        if docked is False or (isinstance(docked,dict) and docked.get("success") is False):
            raise ValidationFailure("failed to reach a placement docking pose with the verified payload")
        object_center = box_center(self.points(entity))
        tcp, orientation = self.call("get_current_eef_pose", arm=self.arm)
        offset = object_center - np.asarray(tcp)
        outward = geometry["outward_world"]
        placement = geometry["center_world"]
        if self.variant == "no_container_geometry":
            placement = box_center(mesh_points(container_reading.data["meshes"]))
        # Waypoints keep the payload in front of the inferred opening until its
        # bottom clears the actual cabinet floor, then insert at interior height.
        entry = placement + outward * (.18 + geometry["radius_m"])
        desired_orientation = tcp_orientation(-outward, np.cross([0,0,1],-outward))
        offset = Rotation.from_quat(desired_orientation).apply(Rotation.from_quat(orientation).inv().apply(offset))
        orientation = desired_orientation
        waypoints = [np.array([entry[0], entry[1], max(object_center[2], placement[2])]), entry, placement]
        if self.variant == "no_container_geometry":
            waypoints = [placement]
        local_bounds = np.array([np.minimum(object_center, placement) - .3,
                                 np.maximum(object_center, placement) + .3])
        obstacles = self.truth.get_collision_geometry(local_bounds, detail="bounds")
        self.emit("placement_obstacle_context", obstacles.to_dict())
        for point in waypoints:
            if not self.call("move_hand", (point - offset, orientation), arm=self.arm):
                raise ValidationFailure("public collision-aware payload transport failed")
            self.emit("payload_progress", {"desired_object_center": point, "actual_object_center": box_center(self.points(entity)),
                                          "target_contact": self.contact(entity)})
        self.call("open_gripper", arm=self.arm)
        if not self.done():
            self.call("move_hand", (entry - offset, orientation), arm=self.arm)
        self.emit("placement_final", {"actual_object_center": box_center(self.points(entity)),
                                      "target_object_center": placement})
