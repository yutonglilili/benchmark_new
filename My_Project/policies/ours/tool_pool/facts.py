"""Bind reference profiles to a single recorded invocation and checkpoint."""

from pathlib import Path
from .storage import identity as fingerprint
from .monitor import public_value
from .native import sha_file
from .storage import read_json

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
}


def resolve(spec, context, source, ref, phase):
    result = {
        "available": False,
        "value": None,
        "semantic": spec["semantic"],
        "frame": spec["frame"],
        "unit": spec["unit"],
        "capture_id": ref,
    }
    profile = PROFILES.get(spec["profile"])
    if not profile or profile[2] != spec["semantic"] or profile[3] != spec["frame"]:
        return result
    bindings = spec["entity_binding"].split(".")
    if len(bindings) != 2 or bindings[0] != "context":
        return result
    entity = context.get(bindings[1])
    result["entity"] = entity
    index = source.get("private_fact_index")
    if not index or not isinstance(entity, str) or not entity:
        return result
    path = Path(index)
    if source["files"].get(index) != sha_file(path):
        raise RuntimeError("fact index changed")
    index_data = read_json(path)
    sample = index_data["calls"].get(fingerprint(ref), {}).get(phase, {})
    if not sample:
        return result
    entity = index_data.get("entity_aliases", {}).get(entity, entity)
    result["entity"] = entity
    if profile[0] == "joint_openings":
        measured = sample.get("joint_openings", {}).get(entity)
        if measured and measured.get(profile[1]) is not None and measured["unit"] == spec["unit"] == profile[4]:
            return dict(result, available=True, value=measured[profile[1]], joint=measured["joint"],
                        closed_side=measured["closed_side"])
        return result
    if profile[0] == "historical_ik":
        state = sample.get("historical_ik")
        if state and spec["unit"] == "snapshot" and entity in sample["catalog"]["robots"]:
            return dict(
                result,
                available=True,
                value=state,
                asset_files={k: str(v) for k, v in ik_files(state, path, source).items()},
            )
        return result
    if profile[0] == "visible_geometry":
        measured = sample.get("visible_geometry", {}).get(entity)
        cam = context.get(spec["camera_binding"].removeprefix("context."))
        frame = context.get(spec["time_binding"].removeprefix("context."))
        if (
            measured
            and cam
            and frame is not None
            and (cam, frame, spec["unit"]) == (measured["camera"], measured["frame"], "m")
        ):
            return dict(result, available=True, value=measured["center"], camera_id=cam, camera_frame=frame)
        return result
    if profile[0] == "native_held_object":
        arm = context.get(spec.get("arm_binding", "context.arm").removeprefix("context."))
        held = sample.get("native_held_object", {})
        if str(arm) in held and spec["unit"] == "bool" and entity in sample["catalog"]["entities"]:
            return dict(result, available=True, value=held[str(arm)] == entity)
        return result
    camera = context.get(spec["camera_binding"].removeprefix("context.")) if profile[0] == "get_visible_mask" else None
    value = sample_reading(path, source, sample, profile[0], entity, camera=camera)
    if value is None or spec["unit"] != (profile[4] or value.get("unit")):
        return result
    if spec["profile"] == "rotation_since_reset":
        import math
        import numpy as np

        # The anchor is emitted by the trusted monitor before any policy call.
        start = index_data["calls"].get(fingerprint("capture_1"), {}).get("after", {})
        stamp = start.get("stamp", {})
        if stamp.get("episode_step") != 0 or stamp.get("env_id") != sample["stamp"]["env_id"]:
            return result
        anchor = sample_reading(path, source, start, "get_pose", entity)
        if not anchor or anchor["prim_path"] != value["prim_path"] or anchor["frame"] != value["frame"] or value["frame"] != "world":
            return result
        dot = float(np.dot(anchor["quaternion_xyzw"], value["quaternion_xyzw"]))
        if not math.isfinite(dot):
            return result
        return dict(result, available=True, value=math.degrees(2 * math.acos(min(1.0, abs(dot)))))
    if profile[0] == "get_visible_mask":
        cam = context.get(spec["camera_binding"].removeprefix("context."))
        frame = context.get(spec["time_binding"].removeprefix("context."))
        if value["camera_id"] != cam or value["camera_frame"] != frame:
            return result
        result.update(camera_id=cam, camera_frame=frame)
    return dict(result, available=True, value=public_value(value[profile[1]]))


def sample_reading(index_path, source, sample, method, entity, *, camera=None):
    from policies.ours.privileged.output import load

    for query in sample.get("queries", []):
        if query["method"] != method or query["status"] != "ok" or query["args"][0] != entity:
            continue
        if camera is not None and query["args"][1:] != [camera]:
            continue
        file = index_path.parent / query["manifest"]
        if not file.resolve().is_relative_to(index_path.parent.resolve()) or source["files"].get(str(file)) != sha_file(file):
            raise RuntimeError("unsealed reference")
        for name, sha in query["files_sha256"].items():
            payload = file.parent / name
            if source["files"].get(str(payload)) != sha or sha_file(payload) != sha:
                raise RuntimeError("reference payload changed")
        reading = load(file)
        if vars(reading.stamp) == sample["stamp"]:
            return reading.data
    return None


def seal_ik_model(backend, directory):
    """Seal the exact read-only model once for all checkpoints of this trial."""
    from importlib.metadata import version
    from robolab.core.motion import lift2_model
    from .storage import publish_bytes

    files = {
        "ik_model.py": Path(lift2_model.__file__),
        "lift2.urdf": backend._kinematics.urdf_path,
        "historical_ik.py": Path(__file__).with_name("historical_ik.py"),
    }
    return dict(
        sha256={
            name: sha_file(publish_bytes(directory / "ik" / name, path.read_bytes())) for name, path in files.items()
        },
        dependencies={name: version(name) for name in ("numpy", "scipy", "yourdfpy", "trimesh")},
        joint_names=list(lift2_model.FULL_JOINT_NAMES),
        tcp_links=[lift2_model.TCP_LINK_NAMES[i] for i in (0, 1)],
    )


def capture_ik(backend, model):
    position, quaternion, _ = backend.get_base_pose_world()
    return dict(
        model,
        base_position_world=position.tolist(),
        base_quaternion_wxyz_world=quaternion.tolist(),
        joint_positions=backend.get_joint_positions().tolist(),
    )


def ik_files(state, index, source):
    files = {}
    for name in ("historical_ik.py", "ik_model.py", "lift2.urdf"):
        path = index.parent / "ik" / name
        if state["sha256"][name] != source["files"].get(str(path)) or sha_file(path) != state["sha256"][name]:
            raise RuntimeError("unsealed historical IK asset")
        files[name] = path
    return files
