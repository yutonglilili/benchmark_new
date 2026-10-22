"""Numerical geometry inference; no simulator state or task solution constants."""
from dataclasses import dataclass

import numpy as np
from scipy.spatial.transform import Rotation
from ..inner.measurements import joint_coordinate


def unit(vector):
    vector = np.asarray(vector, dtype=float)
    length = np.linalg.norm(vector)
    if length < 1e-10:
        raise ValueError("undefined direction")
    return vector / length


def surface_faces(mesh):
    """World centroids, outward winding normals, and area of nondegenerate faces."""
    triangles = mesh["triangles"]
    if triangles is None:
        triangles = triangulate_polygons(mesh["face_vertex_counts"], mesh["face_vertex_indices"])
    faces = mesh["vertices_world"][triangles]
    cross = np.cross(faces[:, 1] - faces[:, 0], faces[:, 2] - faces[:, 0])
    if mesh.get("orientation") == "leftHanded":
        cross = -cross
    lengths = np.linalg.norm(cross, axis=1)
    valid = lengths > 1e-12
    return faces[valid].mean(1), cross[valid] / lengths[valid, None], lengths[valid] / 2


def triangulate_polygons(counts, indices):
    """Development approximation for polygon meshes, never privileged truth.

    Fan triangulation is suitable for convex planar faces. General concave,
    nonplanar and subdivision surfaces require a separate geometry algorithm.
    """
    triangles, offset = [], 0
    for count in counts:
        face = indices[offset:offset + count]
        if count < 3 or len(face) != count:
            raise ValueError("invalid polygon topology")
        triangles.extend((face[0], face[i], face[i + 1]) for i in range(1, count - 1))
        offset += count
    if offset != len(indices):
        raise ValueError("invalid polygon topology")
    return np.asarray(triangles, dtype=np.int64).reshape(-1, 3)


def mesh_points(meshes):
    return np.concatenate([m["vertices_world"] for m in meshes])


def box_center(points):
    return (points.min(0) + points.max(0)) / 2


def principal_axes(points):
    points = np.unique(np.asarray(points), axis=0)
    center = points.mean(0)
    _, _, axes = np.linalg.svd(points - center, full_matrices=False)
    return axes.T


def tcp_orientation(approach, jaw):
    """Lift2 physical local +X approach and local +Y jaw closure; XYZW."""
    x = unit(approach)
    y = unit(np.asarray(jaw) - x * np.dot(x, jaw))
    z = unit(np.cross(x, y))
    return Rotation.from_matrix(np.column_stack((x, y, z))).as_quat()


@dataclass
class Grasp:
    center: np.ndarray
    outward: np.ndarray
    jaw: np.ndarray
    quaternion_xyzw: np.ndarray
    span_m: float
    meshes: tuple
    evidence: dict

    def poses(self, standoff=.12, depth=0.):
        grasp = self.center - self.outward * depth
        return ((grasp + self.outward * standoff, self.quaternion_xyzw),
                (grasp, self.quaternion_xyzw))


def derive_grasp(meshes, base_position, *, articulated=False):
    points = mesh_points(meshes)
    areas = [float(surface_faces(m)[2].sum()) for m in meshes]
    main = meshes[int(np.argmax(areas))]
    main_points = main["vertices_world"]
    main_center = box_center(main_points)
    toward_base = np.asarray(base_position) - box_center(points)
    toward_base[2] = 0
    if articulated:
        # Asset part names identify authored parts, not annotated grasp answers.
        handles = [m for m in meshes if "handle" in m["prim_path"].lower()]
        part_selection = "authored_part_name"
        if not handles:
            part_selection = "small_protruding_component"
            body_center = box_center(points)
            small = [m for m, area in zip(meshes, areas) if area < .25 * max(areas)]
            if not small:
                raise ValueError("no small protruding part found")
            def protrusion(mesh):
                delta = box_center(mesh["vertices_world"]) - body_center
                delta[2] = 0
                return np.linalg.norm(delta)
            handles = [max(small, key=protrusion)]
        handle_points = mesh_points(handles)
        center = box_center(handle_points)
        hint = center - box_center(points)
        hint[2] = 0
        hint = unit(hint)
        # A drawer floor can have more area than its front: select a vertical
        # panel whose thin axis faces the protruding part, not the largest mesh.
        handle_paths = {m["prim_path"] for m in handles}
        panels = [m for m in meshes if m["prim_path"] not in handle_paths and
                  abs(np.dot(principal_axes(m["vertices_world"])[:, -1], hint)) > .8]
        if panels:
            main = max(panels, key=lambda m: float(surface_faces(m)[2].sum()))
            main_points = main["vertices_world"]
            main_center = box_center(main_points)
        panel_axes = principal_axes(main_points)
        outward = panel_axes[:, -1]
        if np.dot(outward, center - main_center) < 0:
            outward = -outward
        if abs(np.dot(outward, center - main_center)) < .001 and np.dot(outward, toward_base) < 0:
            outward = -outward
        long_axis = principal_axes(handle_points)[:, 0]
        jaw = unit(np.cross(long_axis, outward))
        sizes = np.ptp(handle_points,axis=0)
        if sizes.max()/max(sizes.min(),1e-6) < 2:
            # A near-round knob has no meaningful long axis. Vertical jaws
            # avoid opening sideways across the adjacent panel/frame edge.
            jaw = unit(np.array([0,0,1])-outward*outward[2])
        selected = tuple(handles)
        mechanism = "panel_normal_and_handle_principal_axis"
    else:
        center = box_center(points)
        outward = unit(toward_base)
        # Either jaw sign fits a cylinder, but choose the one keeping TCP +Z
        # upright so the wrist does not need a gratuitous 180-degree roll.
        jaw = unit(np.cross([0, 0, 1], -outward))
        selected = tuple(meshes)
        mechanism = "full_object_bounds_side_grasp"
        part_selection = "whole_object"
    projection = mesh_points(selected) @ jaw
    span = float(projection.max() - projection.min())
    if span > .088:
        raise ValueError(f"jaw span {span:.4f}m exceeds Lift2 opening")
    quaternion = tcp_orientation(-outward, jaw)
    centers, normals, face_areas = surface_faces(main)
    normal_support = float(face_areas[np.abs(normals @ outward) > .95].sum())
    return Grasp(center, unit(outward), jaw, quaternion, span, selected,
                 {"mechanism": mechanism, "part_selection": part_selection,
                  "selected_parts": [m["prim_path"] for m in selected],
                  "surface_area_m2": sum(areas), "panel_normal_support_area_m2": normal_support,
                  "center_world": center.tolist(), "outward_world": outward.tolist(),
                  "jaw_axis_world": jaw.tolist(), "span_m": span})


def articulation_target(position, quaternion_xyzw, axis, initial_q, target_q):
    delta = target_q - initial_q
    if axis["kind"] == "prismatic":
        return position + np.asarray(axis["direction_world"]) * delta, quaternion_xyzw.copy()
    turn = Rotation.from_rotvec(np.asarray(axis["direction_world"]) * delta)
    origin = np.asarray(axis["point_world"])
    return origin + turn.apply(position - origin), (turn * Rotation.from_quat(quaternion_xyzw)).as_quat()


def derive_container(meshes, object_points, orientation_xyzw):
    """Infer a shell's empty front and horizontal interior support from faces."""
    rotation = Rotation.from_quat(np.asarray(orientation_xyzw))
    points = mesh_points(meshes)
    reference = box_center(points)
    local = rotation.inv().apply(points - reference)
    lo, hi = local.min(0), local.max(0)
    face_data = [surface_faces(m) for m in meshes]
    centers = rotation.inv().apply(np.concatenate([f[0] for f in face_data]) - reference)
    normals = rotation.inv().apply(np.concatenate([f[1] for f in face_data]))
    areas = np.concatenate([f[2] for f in face_data])
    candidates = []
    for dimension in (0, 1):
        for sign in (-1, 1):
            boundary = lo[dimension] if sign < 0 else hi[dimension]
            side = (np.abs(centers[:, dimension] - boundary) < .025)
            vertical = (np.abs(normals[:, dimension]) > .9)
            mid = (centers[:, 2] > lo[2] + .04) & (centers[:, 2] < hi[2] - .04)
            candidates.append((float(areas[side & vertical & mid].sum()), dimension, sign))
    blocked_area, dimension, sign = min(candidates)
    outward_local = np.eye(3)[dimension] * sign
    object_height = float(np.ptp(object_points[:, 2]))
    object_radius = float(np.max(np.ptp(object_points[:, :2], axis=0)) / 2)
    horizontal = np.abs(normals[:, 2]) > .9
    upward = normals[:, 2] > .9
    levels = sorted(set(np.round(centers[horizontal, 2], 3)))
    supports = []
    for level in levels:
        floor_faces = upward & (np.abs(centers[:, 2] - level) < .002)
        floor_area = float(areas[floor_faces].sum())
        if floor_area < 2 * np.pi * object_radius ** 2 or level >= hi[2] - object_height:
            continue
        floor_z = float(np.average(centers[floor_faces, 2], weights=areas[floor_faces]))
        ceilings = centers[horizontal & (centers[:, 2] > floor_z + .008), 2]
        ceiling_z = float(ceilings.min()) if len(ceilings) else hi[2]
        if ceiling_z - floor_z > object_height + .015:
            supports.append((floor_z, floor_area, ceiling_z))
    if not supports:
        raise ValueError("no interior support has enough clearance for the actual object height")
    floor_z, floor_area, ceiling_z = min(supports)
    target_local = (lo + hi) / 2
    target_local[2] = floor_z + object_height / 2 + .008
    # Prefer the open half of the shell; inspect adjacent sliding-door colliders later.
    cross_dimension = 1 - dimension
    target_local[cross_dimension] = lo[cross_dimension] + .30 * (hi[cross_dimension] - lo[cross_dimension])
    target = reference + rotation.apply(target_local)
    return {"center_world": target, "outward_world": rotation.apply(outward_local),
            "floor_world_z": float((reference + rotation.apply([0, 0, floor_z]))[2]),
            "height_m": object_height, "radius_m": object_radius,
            "support_area_m2": floor_area, "vertical_clearance_m": ceiling_z - floor_z,
            "opening_wall_area_m2": blocked_area, "local_bounds": np.array([lo, hi]),
            "reference_world": reference, "quaternion_xyzw": rotation.as_quat()}
