"""Reference definitions and computations shared by sealed and published readers."""
if __package__:
    from .monitor import public_value
else:
    from public_codec import encode

    def public_value(value):
        if isinstance(value, dict):
            return {str(k): public_value(v) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [public_value(v) for v in value]
        return encode(value)


def bind_scene_name(spec, context, sample, aliases, names):
    """Use only the recorded catalog and the task's verified name/prim pairs."""
    import re
    field = spec["entity_binding"].removeprefix("context.")
    label = context.get(field)
    entry = names.get(label) if isinstance(label, str) else None
    entities = sample.get("catalog", {}).get("entities", {})
    if entry:
        entity, prim = entry
        path = entities.get(entity, "")
        if (label not in entities and label not in aliases
                and re.fullmatch(r"/World/envs/env_[0-9]+/scene/" + re.escape(prim), path)):
            return dict(context, **{field: entity})
    return context


def binding_context(spec, context, anchor_sample, aliases=None, *, anchor_context=None):
    """Restore only the reserved frame selector from the verified anchor capture.

    The caller supplies that capture's after sample, never a later checkpoint.
    Existing claims and custom time selectors retain their original validation.
    """
    if spec.get("time_binding") != "context.input_frame":
        return context
    if spec["profile"] == "camera_state":
        camera = context.get(spec.get("entity_binding", "").removeprefix("context."))
        camera = spec.get("entity_id", camera)
    elif spec["profile"] in ("visible_geometry", "visible_mask"):
        camera = context.get(spec["camera_binding"].removeprefix("context."))
    else:
        return context
    if spec["profile"] == "camera_state":
        camera = (aliases or {}).get(camera, camera)
    frame = anchor_sample.get("camera_frames", {}).get(camera)
    if frame is None:
        return context
    if "input_frame" in context:
        return context
    result = dict(context, input_frame=frame)
    if "capture_stamp" not in result and "stamp" in anchor_sample:
        result["capture_stamp"] = anchor_sample["stamp"]
    return result

# (reader, result field, semantic, frame, unit). The scene backend owns these conventions.
PROFILES = {
    "opening_angle_from_closed": ("joint_openings", "value", "opening_angle_from_closed", "joint", "deg"),
    "opening_distance_from_closed": ("joint_openings", "value", "opening_distance_from_closed", "joint", "m"),
    "closed_angle_residual": ("joint_openings", "residual", "closed_angle_residual", "joint", "deg"),
    "closed_distance_residual": ("joint_openings", "residual", "closed_distance_residual", "joint", "m"),
    "joint_transverse_distance": ("joint_openings", "transverse", "joint_transverse_distance", "joint", "m"),
    "historical_ik": ("historical_ik", None, "historical_ik_state", "robot", "snapshot"),
    "visible_geometry": ("visible_geometry", "center", "visible_obb_center", "world", "m"),
    "held_target": ("native_held_object", None, "native_target_held", "robot", "bool"),
    "rotation_since_reset": ("get_pose", "quaternion_xyzw", "rotation_since_reset", "world", "deg"),
    "entity_origin": ("get_pose", "position", "entity_origin", "world", "m"),
    "joint_axis": ("get_joint_axis", "direction_world", "joint_axis", "world", "unit_vector"),
    "joint_anchor": ("get_joint_axis", "point_world", "joint_anchor", "world", "m"),
    "joint_position": ("get_joint_position", "position", "joint_position", "joint", None),
    "visible_mask": ("get_visible_mask", "mask", "visible_mask", "image", "bool"),
    "entity_orientation": ("get_pose", "quaternion_xyzw", "entity_orientation_xyzw", "world", "unit_quaternion"),
    "body_linear_velocity": ("get_body_velocity", "linear_world_m_s", "body_com_linear_velocity", "world", "m/s"),
    "body_angular_velocity": ("get_body_velocity", "angular_world_rad_s", "body_angular_velocity", "world", "rad/s"),
    "surface_bounds": ("get_surface_geometry", "meshes", "visual_vertex_aabb_min_max", "world", "m"),
    "collider_bounds": ("get_collision_geometry", "shapes", "conservative_collider_aabb_min_max", "world", "m"),
    "part_structure": ("get_part_structure", "parts", "authored_part_records", "asset", "record"),
    "camera_state": ("get_camera_state", None, "camera_pose_calibration_and_frame", "world", "record"),
    "robot_state": ("get_robot_state", None, "articulation_links_and_joints", "robot", "record"),
    "joint_geometric_position": ("get_joint_axis", None, "geometric_joint_coordinate", "joint", None),
    "joint_limits": ("get_joint_limits", None, "authored_lower_upper", "joint", None),
    "contact_forces": ("get_contact", "normal_forces_world", "sensor_normal_force_vectors", "world", "N"),
    "contact_points": ("get_contact", "contacts", "sensor_contact_point_records", "world", "record"),
}


JOINT_READS = {"get_joint_axis", "get_joint_position", "get_joint_limits"}


def reference_catalog():
    records = {
        "camera_state": "record: pose_world, intrinsic_matrix, image_size_px, camera_frame, timestamp_s, availability",
        "robot_state": "record: root_pose, links, joints, end_effectors, gripper_joints, availability",
        "part_structure": "list of authored prim records with prim_path, parent path, type, rigid/collision flags",
        "contact_points": "per sensor body: count, points_world (m), normals_world, normal_force_n, separation_m",
        "contact_forces": "array of world XYZ normal-force vectors for sensor bodies in the recorded pair",
        "surface_bounds": "two world XYZ corners: min and max of visual vertices",
        "collider_bounds": "two world XYZ corners: enclosing enabled collider bounds under the entity prim",
        "joint_limits": "finite pair [lower, upper]; prismatic m or revolute rad",
        "joint_geometric_position": "scalar from joint frames and limits; residuals also reported; m or rad",
    }
    catalog = {}
    for name, (reader, _, semantic, frame, unit) in PROFILES.items():
        kind = "entity"
        selectors = {}
        if reader in JOINT_READS:
            kind = "joint"
            selectors["joint_id"] = "optional exact catalog joint ID attached to the bound entity"
        elif reader == "get_contact":
            selectors["sensor_id"] = "required exact first body ID of a captured sensor/target pair"
        elif reader in ("get_robot_state", "historical_ik"):
            kind = "robot"
            selectors["robot_id"] = "exact catalog robot ID, alternative to entity_binding"
        elif reader == "get_camera_state":
            kind = "camera"
            selectors["time_binding"] = "Host anchor camera frame binding selector (not public tool input)"
        elif reader in ("visible_geometry", "get_visible_mask"):
            selectors.update(camera_binding="public camera ID field", time_binding="Host anchor camera frame binding selector (not public tool input)")
        elif reader == "native_held_object":
            selectors["arm_binding"] = "public arm field (default context.arm)"
        catalog[name] = dict(semantic=semantic, frame=frame, unit=unit, subject_kind=kind, selectors=selectors)
        if name in records:
            catalog[name]["value_format"] = records[name]
    return catalog


def resolve_reference(spec, context, ref, phase, evidence):
    result = {
        "available": False,
        "value": None,
        "semantic": spec["semantic"],
        "frame": spec["frame"],
        "unit": spec["unit"],
        "capture_id": ref,
        "reason_code": "reference_unavailable",
    }
    profile = PROFILES.get(spec["profile"])
    if not profile or profile[2] != spec["semantic"] or profile[3] != spec["frame"]:
        return dict(result, reason="reference semantic/frame mismatch", reason_code="binding_error")
    phase = spec.get("sample_phase", phase)
    result["phase"] = phase
    if "robot_id" in spec and profile[0] in ("historical_ik", "get_robot_state"):
        entity = spec["robot_id"]
    else:
        bindings = spec["entity_binding"].split(".")
        if len(bindings) != 2 or bindings[0] != "context":
            return result
        entity = context.get(bindings[1])
    result["entity"] = entity
    if not evidence.available or not isinstance(entity, str) or not entity:
        return result
    index_data = evidence.index
    sample = evidence.sample(ref, phase)
    if not sample:
        return dict(result, reason="checkpoint phase not recorded")
    entity = index_data.get("entity_aliases", {}).get(entity, entity)
    result["entity"] = entity
    reader, field = profile[:2]
    if spec["profile"] in ("camera_state", "visible_geometry", "visible_mask"):
        observation = context.get("observation")
        if isinstance(observation, dict) and "input_frame" in observation and "input_frame" in context:
            claim = observation["input_frame"]
            if type(claim) is not int or claim != context["input_frame"]:
                return dict(result, reason="public observation frame conflicts with anchor binding", reason_code="binding_error")
    if "robot_id" in spec and spec["robot_id"] not in sample.get("catalog", {}).get("robots", []):
        return dict(result, reason="declared robot absent from catalog")
    if reader in JOINT_READS and "joint_id" in spec:
        joint = spec["joint_id"]
        catalog = sample.get("catalog", {})
        prim = catalog.get("entities", {}).get(entity)
        if not prim or joint not in catalog.get("joints", {}):
            return dict(result, reason="entity or declared joint absent from catalog")
        axis = evidence.read(sample, "get_joint_axis", [joint])
        if not axis:
            return dict(result, reason="joint attachment reference not recorded")
        if (axis.get("prim_path") != catalog["joints"][joint]
                or prim not in (*axis["body0"], *axis["body1"])):
            return dict(result, reason="declared joint has no verified connection to this body", reason_code="binding_error")
        result["joint"] = joint
        entity = joint
    if profile[0] == "joint_openings":
        measured = sample.get("joint_openings", {}).get(entity)
        if measured and measured.get(profile[1]) is not None and measured["unit"] == spec["unit"] == profile[4]:
            return dict(result, available=True, reason_code="reference_available", value=measured[profile[1]], joint=measured["joint"],
                        closed_side=measured["closed_side"])
        return result
    if profile[0] == "historical_ik":
        state = sample.get("historical_ik")
        if state and spec["unit"] == "snapshot" and entity in sample["catalog"]["robots"]:
            return dict(
                result,
                available=True,
                reason_code="reference_available",
                value=state,
                asset_files={k: v if isinstance(v,bytes) else str(v) for k, v in evidence.ik_files(state).items()},
            )
        return result
    if profile[0] == "visible_geometry":
        measured = sample.get("visible_geometry", {}).get(entity)
        cam = context.get(spec["camera_binding"].removeprefix("context."))
        frame = context.get(spec["time_binding"].removeprefix("context."))
        if (
            measured
            and cam
            and type(frame) is int
            and (cam, frame, spec["unit"]) == (measured["camera"], measured["frame"], "m")
        ):
            return dict(result, available=True, reason_code="reference_available", value=measured["center"], camera_id=cam, camera_frame=frame)
        if measured and cam and type(frame) is int:
            return dict(result, reason="camera, frame or unit mismatch", reason_code="binding_error")
        return result
    if profile[0] == "native_held_object":
        arm = context.get(spec.get("arm_binding", "context.arm").removeprefix("context."))
        held = sample.get("native_held_object", {})
        if str(arm) in held and spec["unit"] == "bool" and entity in sample["catalog"]["entities"]:
            return dict(result, available=True, reason_code="reference_available", value=held[str(arm)] == entity)
        return result
    args, kwargs = [entity], {}
    if reader == "get_visible_mask":
        args.append(context.get(spec["camera_binding"].removeprefix("context.")))
    elif reader == "get_contact":
        args = [spec["sensor_id"], entity]
        kwargs = {"detail": "points" if field == "contacts" else "forces"}
    elif reader == "get_collision_geometry":
        args, kwargs = [None], {"detail": "bounds"}
    if reader == "get_joint_axis" and "joint_id" in spec:
        value = axis
    else:
        value = evidence.read(sample, reader, args, kwargs)
    if value is None:
        matched = next((q for q in sample.get("queries", []) if q["method"] == reader and
                        q["args"] == args and q.get("kwargs", {}) == kwargs), {})
        return dict(result, reason=matched.get("code", "exact query not recorded"))
    if spec["profile"] == "joint_geometric_position":
        if __package__:
            from ..inner.measurements import joint_coordinate
        else:
            from privileged_measurements import joint_coordinate

        limits = evidence.read(sample, "get_joint_limits", [entity])
        if limits is None or limits["unit"] != spec["unit"]:
            return dict(result, reason="compatible same-phase joint limits unavailable")
        try:
            computed = joint_coordinate(value, limits)
        except ValueError as exc:
            return dict(result, reason=str(exc))
        return dict(result, available=True, reason_code="reference_available", value=computed["position"],
                    translation_residual_m=computed["translation_residual_m"],
                    rotation_residual_rad=computed["rotation_residual_rad"],
                    outside_authored_limits=computed["outside_authored_limits"])
    if spec["unit"] != (profile[4] or value.get("unit")):
        return dict(result, reason="unit mismatch", reason_code="binding_error")
    if spec["profile"] == "rotation_since_reset":
        import math
        import numpy as np

        # The anchor is emitted by the trusted monitor before any policy call.
        start = evidence.reset_sample()
        stamp = start.get("stamp", {})
        if stamp.get("episode_step") != 0 or stamp.get("env_id") != sample["stamp"]["env_id"]:
            return result
        anchor = evidence.read(start, "get_pose", [entity])
        if not anchor or anchor["prim_path"] != value["prim_path"] or anchor["frame"] != value["frame"] or value["frame"] != "world":
            return result
        dot = float(np.dot(anchor["quaternion_xyzw"], value["quaternion_xyzw"]))
        if not math.isfinite(dot):
            return result
        return dict(result, available=True, reason_code="reference_available", value=math.degrees(2 * math.acos(min(1.0, abs(dot)))))
    if reader in ("get_visible_mask", "get_camera_state"):
        cam = args[-1]
        frame = context.get(spec["time_binding"].removeprefix("context."))
        if type(frame) is not int or value["camera_id"] != cam or value["camera_frame"] != frame:
            return dict(result, reason="camera or frame mismatch", reason_code="binding_error")
        result.update(camera_id=cam, camera_frame=frame)
    measured = value if field is None else value[field]
    if reader in ("get_surface_geometry", "get_collision_geometry"):
        import numpy as np

        if reader == "get_surface_geometry":
            arrays = [mesh["bounds_world"] for mesh in measured if len(mesh["vertices_world"])]
        else:
            prim = sample["catalog"]["entities"].get(entity)
            arrays = [shape["bounds_world"] for shape in measured if prim and
                      (shape["prim_path"] == prim or shape["prim_path"].startswith(prim + "/"))]
        if not arrays:
            return dict(result, reason="no recorded geometry for this entity")
        measured = np.stack([np.min([a.min(axis=0) for a in arrays], axis=0),
                             np.max([a.max(axis=0) for a in arrays], axis=0)])
    elif reader == "get_joint_limits":
        import math

        measured = [value["lower"], value["upper"]]
        if not all(math.isfinite(v) for v in measured):
            return dict(result, reason="finite limit pair unavailable")
    return dict(result, available=True, reason_code="reference_available", value=public_value(measured))

