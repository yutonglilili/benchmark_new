"""Isaac/USD/sensor adaptation, imported only when constructing the capability."""
import copy
import math
import re

import numpy as np
from scipy.spatial.transform import Rotation

from .types import PrivilegedDataError, Stamp


def host(value):
    if hasattr(value, "detach"):
        value = value.detach().cpu().numpy()
    return np.asarray(value)


def matrix_pose(position, wxyz):
    from ..pose_api import Pose
    try:
        data = Pose.world(position, Pose._source_quaternion(wxyz, order='wxyz'), reference_point='native_body_origin')
        result = np.eye(4)
        result[:3, :3] = Pose.rotation(data)
        result[:3, 3] = data['position']
        return result
    except ValueError as exc:
        raise PrivilegedDataError("invalid_transform", str(exc)) from exc


def rotation_without_guessing(matrix):
    """Extract rotation only from an orthogonal, non-mirrored scaled basis.

    Shear/reflection has no unambiguous physical orientation here. Do not
    silently project it onto a rotation using a best-fit decomposition.
    """
    basis = np.asarray(matrix, dtype=float)[:3, :3]
    scales = np.linalg.norm(basis, axis=0)
    if not np.isfinite(basis).all() or np.any(scales < 1e-12):
        raise PrivilegedDataError("invalid_transform", "nonfinite or singular basis")
    rotation = basis / scales
    if not np.allclose(rotation.T @ rotation, np.eye(3), atol=1e-6, rtol=0) or np.linalg.det(rotation) <= 0:
        raise PrivilegedDataError("ambiguous_orientation", "sheared or reflected transform; no guessed pose")
    return rotation


def configure(env_cfg, *, cameras, contact_pairs):
    from isaaclab.sensors import CameraCfg, ContactSensorCfg
    cfg = copy.deepcopy(env_cfg)
    for name in cameras:
        camera = getattr(cfg.scene, name, None)
        if not isinstance(camera, CameraCfg):
            raise PrivilegedDataError("unknown_camera", name)
        camera.data_types = list(dict.fromkeys([*camera.data_types, "instance_id_segmentation_fast"]))
        camera.colorize_instance_id_segmentation = False
    paths = dict(getattr(cfg, "object_prim_paths", {}) or {})
    paths.update(getattr(cfg, "contact_gripper", {}) or {})
    for a, b in contact_pairs:
        if a not in paths or b not in paths:
            raise PrivilegedDataError("unknown_entity", f"contact pair {a}, {b}")
        def runtime_path(path):
            if path.startswith("/root/"):
                return "{ENV_REGEX_NS}/scene" + path[len("/root"):]
            return path
        setattr(cfg.scene, f"ours_contact_{a}__{b}", ContactSensorCfg(
            prim_path=runtime_path(paths[a]),
            filter_prim_paths_expr=[runtime_path(paths[b])],
            update_period=0.0, history_length=0,
        ))
    return cfg


class IsaacBackend:
    def __init__(self, env, entity_paths=None, *, env_id=0, contact_details=False):
        from pxr import Usd, UsdGeom, UsdPhysics
        import omni.usd
        if not 0 <= env_id < env.num_envs:
            raise PrivilegedDataError("invalid_env", str(env_id))
        self.env, self.env_id = env, env_id
        self.Usd, self.Geom, self.Physics = Usd, UsdGeom, UsdPhysics
        self.stage = omni.usd.get_context().get_stage()
        if not np.isclose(UsdGeom.GetStageMetersPerUnit(self.stage), 1., atol=1e-12, rtol=0):
            raise PrivilegedDataError("unsupported_stage_units", "reader's SI contract requires a metre-based simulation stage")
        self.prefix = f"/World/envs/env_{env_id}"
        self._xforms = UsdGeom.XformCache(Usd.TimeCode.Default())
        self._rigid_views = {}
        self._mesh_cache = {}
        self._camera_ids = sorted(name for name, sensor in getattr(env.scene, 'sensors', {}).items()
                                  if name in ('head_camera', 'left_wrist_camera', 'right_wrist_camera') or any(
                                      token in str(item).lower() for item in (getattr(getattr(sensor, 'cfg', None), 'data_types', ()) or ())
                                      for token in ('rgb', 'depth', 'image', 'segmentation')))
        self._robot_ids = sorted(getattr(env.scene, 'articulations', {}).keys())
        self.entities = {}
        self._groups = {}
        paths = dict(entity_paths if entity_paths is not None else getattr(env.cfg, "object_prim_paths", {}))
        selected = {name: self._runtime_path(path) for name, path in paths.items()}
        paths.update(getattr(env.cfg, "contact_gripper", {}) or {})
        for name, path in paths.items():
            self.entities[name] = self._runtime_path(path)
            # Config sensor expressions may identify both fingers, not a prim.
            is_expression = any(c in self.entities[name] for c in "()*[]|")
            if is_expression or not self.stage.GetPrimAtPath(self.entities[name]).IsValid():
                matches = [str(p.GetPath()) for p in self.stage.Traverse()
                           if re.fullmatch(self.entities[name], str(p.GetPath()))]
                if matches:
                    self._groups[name] = matches
        self._robot_paths = {}
        for name, asset in env.scene.articulations.items():
            root = self._runtime_path(asset.cfg.prim_path)
            self.entities.setdefault(name, root)
            for index, body in enumerate(asset.body_names):
                matches = [p for p in Usd.PrimRange(self.stage.GetPrimAtPath(root)) if p.GetName() == body]
                if len(matches) == 1:
                    path = str(matches[0].GetPath())
                    self._robot_paths[path] = (asset, index)
                    self.entities[f"{name}/{body}"] = path
        # Catalog only the selected environment; paths remain accepted IDs.
        joint_paths = {}
        for name, path in list(self.entities.items()):
            if name in self._groups:
                continue
            prim = self.stage.GetPrimAtPath(path)
            if not prim.IsValid():
                raise PrivilegedDataError("unknown_entity", f"{name}: {path}")
            if name.startswith("robot/"):
                continue
            for part in Usd.PrimRange(prim):
                if part.IsA(UsdPhysics.Joint) and part.IsActive():
                    jid = f"{name}/{part.GetName()}"
                    joint_paths.setdefault(jid, set()).add(str(part.GetPath()))
                elif part.IsA(UsdGeom.Mesh):
                    relative = str(part.GetPath())[len(path):].lstrip("/")
                    self.entities.setdefault(f"{name}/{relative}", str(part.GetPath()))
        # A cabinet's joint can live below its sibling door, rather than its
        # registered fixed body. Discover connections by relationships too.
        for joint in Usd.PrimRange(self.stage.GetPrimAtPath(self.prefix + "/scene")):
            if not joint.IsActive() or not joint.IsA(UsdPhysics.Joint):
                continue
            if joint.GetAttribute("physics:jointEnabled").Get() is False:
                continue
            bodies = {i: joint.GetRelationship(f"physics:body{i}").GetTargets() for i in (0, 1)}
            for name, path in selected.items():
                if any(str(body) == path or str(body).startswith(path + "/") for targets in bodies.values() for body in targets):
                    jid = f"{name}/{joint.GetName()}"
                    joint_paths.setdefault(jid, set()).add(str(joint.GetPath()))
        self.joints = {}
        for label, paths in joint_paths.items():
            for path in sorted(paths):
                # Identically named joints in different subtrees need distinct selectors.
                joint_id = label if len(paths) == 1 else label + "@" + path.removeprefix(self.prefix + "/")
                self.joints[joint_id] = path
                if not joint_id.startswith("robot/"):
                    joint = self.stage.GetPrimAtPath(path)
                    for i in (0, 1):
                        targets = joint.GetRelationship(f"physics:body{i}").GetTargets()
                        if len(targets) == 1:
                            self.entities[f"{joint_id}/body{i}"] = str(targets[0])
        from .contact import ContactDetails
        self._contact_details = ContactDetails(self, capacity=512 if contact_details else 0)

    def begin_read(self):
        self._xforms.Clear()

    def _runtime_path(self, path):
        return str(path).replace("{ENV_REGEX_NS}", self.prefix).replace("{ENV_NS}", self.prefix).replace("/World/envs/env_.*", self.prefix).replace("/root/", self.prefix + "/scene/")

    def stamp(self):
        if getattr(self.env, "_is_closed", False):
            raise PrivilegedDataError("environment_closed", "this reader's environment is closed")
        return Stamp(self.env_id, int(self.env.sim.current_time_step_index),
                     int(self.env.episode_length_buf[self.env_id].item()),
                     float(self.env.sim.current_time))

    def resolve(self, entity_id):
        if entity_id in self._groups:
            raise PrivilegedDataError("ambiguous_entity", f"{entity_id} has multiple bodies; use a robot/link ID")
        path = self.entities.get(entity_id, entity_id)
        if not isinstance(path, str) or not path.startswith(self.prefix + "/"):
            raise PrivilegedDataError("unknown_entity", str(entity_id))
        prim = self.stage.GetPrimAtPath(path)
        if not prim.IsValid() or not prim.IsActive():
            raise PrivilegedDataError("unknown_entity", str(entity_id))
        return prim

    def _usd_matrix(self, prim):
        return np.asarray(self._xforms.GetLocalToWorldTransform(prim)).T.copy()

    def _usd_rigid(self, prim):
        # Remove scale/shear with USD itself; never normalize matrix columns.
        m = self._xforms.GetLocalToWorldTransform(prim).RemoveScaleShear()
        q = m.ExtractRotationQuat()
        return matrix_pose(np.asarray(m.ExtractTranslation()), [q.GetReal(), *q.GetImaginary()])

    def _live_body(self, prim):
        path = str(prim.GetPath())
        if path in self._robot_paths:
            asset, index = self._robot_paths[path]
            transform = host(asset.root_physx_view.get_link_transforms())[self.env_id, index]
            return matrix_pose(transform[:3], transform[[6, 3, 4, 5]]), "physics_articulation"
        transform = host(self._rigid_view(path).get_transforms())[0]
        return matrix_pose(transform[:3], transform[[6, 3, 4, 5]]), "physics_rigid_body"

    def _rigid_view(self, path):
        view = self._rigid_views.get(path)
        if view is None:
            view = self.env.sim.physics_sim_view.create_rigid_body_view(path)
            if view.count != 1:
                raise PrivilegedDataError("state_unavailable", f"no unique physics body for {path}")
            self._rigid_views[path] = view
        return view

    def body_velocity(self, entity_id):
        prim = self.resolve(entity_id)
        path = str(prim.GetPath())
        if path in self._robot_paths:
            asset, index = self._robot_paths[path]
            velocity = host(asset.root_physx_view.get_link_velocities())[self.env_id, index]
        elif prim.HasAPI(self.Physics.RigidBodyAPI) and self.Physics.RigidBodyAPI(prim).GetRigidBodyEnabledAttr().Get() is not False:
            velocity = host(self._rigid_view(path).get_velocities())[0]
        else:
            raise PrivilegedDataError("body_velocity_unavailable", f"no active rigid body at {path}")
        if velocity.shape != (6,):
            raise PrivilegedDataError("body_velocity_unavailable", "expected six native velocity components")
        return {"linear_world_m_s": velocity[:3], "angular_world_rad_s": velocity[3:],
                "reference_point": "body_center_of_mass", "prim_path": path}, "physics_body_velocity"

    def _matrix(self, prim):
        cursor = prim
        while cursor.IsValid() and str(cursor.GetPath()).startswith(self.prefix + "/"):
            if str(cursor.GetPath()) in self._robot_paths or cursor.HasAPI(self.Physics.RigidBodyAPI):
                enabled = self.Physics.RigidBodyAPI(cursor).GetRigidBodyEnabledAttr().Get()
                if enabled is not False:
                    live, source = self._live_body(cursor)
                    return live @ np.linalg.inv(self._usd_rigid(cursor)) @ self._usd_matrix(prim), source
            cursor = cursor.GetParent()
        return self._usd_matrix(prim), "usd_static_transform"

    def pose(self, entity_id):
        prim = self.resolve(entity_id)
        m, source = self._matrix(prim)
        r = rotation_without_guessing(m)
        xyzw = Rotation.from_matrix(r).as_quat()
        from ..pose_api import Pose
        data = Pose.world(m[:3, 3], xyzw, reference_point='entity_origin')
        data['prim_path'] = str(prim.GetPath())
        return data, source

    def _mesh_local(self, prim):
        path = str(prim.GetPath())
        if path not in self._mesh_cache:
            mesh = self.Geom.Mesh(prim)
            points = mesh.GetPointsAttr().Get()
            if points is None:
                raise PrivilegedDataError("invalid_geometry", path)
            points = np.asarray(points, dtype=np.float64).reshape(-1, 3).copy()
            if not len(points) or not np.isfinite(points).all():
                raise PrivilegedDataError("invalid_geometry", path)
            points.flags.writeable = False
            self._mesh_cache[path] = {"points": points, "topology": None, "triangles": None,
                                      "bounds": np.array([points.min(0), points.max(0)])}
        return self._mesh_cache[path]

    @staticmethod
    def _box_points(bounds, matrix):
        lo, hi = bounds
        corners = np.array([[x, y, z] for x in (lo[0], hi[0])
                            for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
        return corners @ matrix[:3, :3].T + matrix[:3, 3]

    def _mesh(self, prim, matrix=None, *, snapshot=False):
        local = self._mesh_local(prim)
        if local["topology"] is None:
            mesh = self.Geom.Mesh(prim)
            counts = np.asarray(mesh.GetFaceVertexCountsAttr().Get() or [], dtype=np.int64)
            indices = np.asarray(mesh.GetFaceVertexIndicesAttr().Get() or [], dtype=np.int64)
            if (not len(counts) or np.any(counts < 3) or int(counts.sum()) != len(indices)
                    or np.any(indices < 0) or np.any(indices >= len(local["points"]))):
                raise PrivilegedDataError("invalid_geometry", str(prim.GetPath()))
            counts.flags.writeable = indices.flags.writeable = False
            local["topology"] = counts, indices
            if np.all(counts == 3):
                local["triangles"] = indices.reshape(-1, 3)
        points, triangles = local["points"], local["triangles"]
        m = self._matrix(prim)[0] if matrix is None else matrix
        counts, indices = local["topology"]
        mesh = self.Geom.Mesh(prim)
        normals = mesh.GetNormalsAttr().Get()
        captured = {"prim_path": str(prim.GetPath()), "triangles": triangles,
                "transform_world": m.copy(),
                "normals_interpolation": str(mesh.GetNormalsInterpolation()),
                "purpose": str(self.Geom.Imageable(prim).ComputePurpose()),
                "visibility": str(self.Geom.Imageable(prim).ComputeVisibility()),
                "face_vertex_counts": counts, "face_vertex_indices": indices,
                "orientation": str(mesh.GetOrientationAttr().Get()),
                "subdivision_scheme": str(mesh.GetSubdivisionSchemeAttr().Get()),
                "representation": "usd_authored_control_mesh", "triangles_are_authored": triangles is not None,
                "vertex_count": len(points), "face_count": len(counts),
                "triangle_count": len(triangles) if triangles is not None else None,
                "_snapshot_points": points,
                "_snapshot_normals": normals,
                "_snapshot_holes": mesh.GetHoleIndicesAttr().Get()}
        # Get() owns sampled COW values, never live attribute handles. Convert
        # these on the owner thread once needed, outside policy execution.
        if snapshot:
            return captured
        return self.materialize_surface(self.detach_surface({'meshes': [captured]}))['meshes'][0]

    @staticmethod
    def detach_surface(snapshot, *, array_cache=None):
        """Detach frozen USD values on the owner before background encoding.

        Reuse only exactly equal sampled COW values (or identical owned,
        immutable NumPy arrays). Keep one last value per mesh/field in the
        recorder's existing cache, including a source owner for identity safety.
        """
        cache = array_cache.setdefault('surface_arrays', {}) if array_cache is not None else {}

        def detach(value, dtype, key):
            if value is None:
                return None
            numerical = isinstance(value, np.ndarray)
            cacheable = (not isinstance(value, (list, tuple)) and
                (not numerical or value.flags.owndata and not value.flags.writeable))
            previous = cache.get(key)
            if cacheable and previous is not None and type(previous[0]) is type(value):
                same = previous[0] is value if numerical else previous[0] == value
                if same:
                    return previous[1]
            array = np.array(value, dtype=dtype, copy=True)
            array.flags.writeable = False
            if cacheable:
                cache[key] = value, array
            return array

        meshes = []
        for captured in snapshot['meshes']:
            key = captured.get('prim_path', id(captured['_snapshot_points']))
            holes = captured['_snapshot_holes']
            meshes.append(dict(captured,
                _snapshot_normals=detach(captured['_snapshot_normals'], float, (key, 'normals')),
                _snapshot_holes=detach(holes if holes is not None else [], np.int64, (key, 'holes'))))
        return {'meshes': meshes}

    @staticmethod
    def materialize_surface(snapshot, *, array_cache=None):
        """Reconstruct exact sampled geometry without touching a live stage."""
        def world_geometry(points, matrix):
            def compute():
                vertices = points @ matrix[:3, :3].T + matrix[:3, 3]
                bounds = np.array([vertices.min(0), vertices.max(0)])
                vertices.flags.writeable = bounds.flags.writeable = False
                return vertices, bounds

            # One last transform per owned immutable mesh, scoped to this
            # recorder's existing array cache. Every boundary keeps its own
            # stamp and metadata; mutable arrays must always be recomputed.
            if array_cache is None or not (points.flags.owndata and not points.flags.writeable):
                return compute()
            import threading
            transforms = array_cache.setdefault('surface_transforms', {})
            entry = transforms.setdefault(id(points), dict(owner=points, lock=threading.Lock(), value=None))
            signature = matrix.dtype.str, matrix.shape, matrix.tobytes()
            with entry['lock']:
                if entry['value'] is None or entry['value'][0] != signature:
                    entry['value'] = signature, compute()
                return entry['value'][1]

        meshes = []
        for captured in snapshot['meshes']:
            result = {k: v for k, v in captured.items() if not k.startswith('_snapshot_')}
            m = captured['transform_world']
            vertices, bounds = world_geometry(captured['_snapshot_points'], m)
            result.update(vertices_world=vertices,
                bounds_world=bounds,
                normals_local=captured['_snapshot_normals'],
                hole_indices=captured['_snapshot_holes'])
            meshes.append(result)
        return {'meshes': meshes}

    def surface(self, entity_id, *, snapshot=False):
        root = self.resolve(entity_id)
        meshes = []
        for prim in self.Usd.PrimRange(root):
            if prim.IsActive() and prim.IsA(self.Geom.Mesh):
                purpose = self.Geom.Imageable(prim).ComputePurpose()
                if purpose in ("default", "render"):
                    meshes.append(self._mesh(prim, snapshot=snapshot))
        if not meshes:
            raise PrivilegedDataError("geometry_unavailable", str(entity_id))
        return {"meshes": meshes}, "usd_visual_mesh_with_live_pose"

    def _joint(self, joint_id):
        prim = self.resolve(self.joints.get(joint_id, joint_id))
        if not prim.IsA(self.Physics.PrismaticJoint) and not prim.IsA(self.Physics.RevoluteJoint):
            raise PrivilegedDataError("unsupported_joint", str(joint_id))
        return prim

    @staticmethod
    def _joint_local_frame(joint, index):
        # These are the USD Joint schema defaults, not inferred body poses.
        p = joint.GetAttribute(f"physics:localPos{index}").Get()
        q = joint.GetAttribute(f"physics:localRot{index}").Get()
        position = np.asarray(p if p is not None else [0, 0, 0])
        orientation = [q.GetReal(), *q.GetImaginary()] if q is not None else [1, 0, 0, 0]
        return matrix_pose(position, orientation)

    def _joint_frame(self, joint, index):
        targets = joint.GetRelationship(f"physics:body{index}").GetTargets()
        if len(targets) > 1:
            raise PrivilegedDataError("ambiguous_joint_body", str(joint.GetPath()))
        m = self._matrix(self.stage.GetPrimAtPath(targets[0]))[0] if targets else np.eye(4)
        frame = self._joint_local_frame(joint, index)
        position = frame[:3, 3].copy()
        # Joint direction is rotational only; anchor position respects scale.
        frame[:3, :3] = rotation_without_guessing(m) @ frame[:3, :3]
        frame[:3, 3] = m[:3, :3] @ position + m[:3, 3]
        return frame

    def _joint_kind_axis(self, joint):
        kind = "revolute" if joint.IsA(self.Physics.RevoluteJoint) else "prismatic"
        token = str(joint.GetAttribute("physics:axis").Get() or "X")
        if token not in ("X", "Y", "Z"):
            raise PrivilegedDataError("invalid_joint_axis", token)
        return kind, np.eye(3)[("X", "Y", "Z").index(token)]

    def joint_axis(self, joint_id):
        joint = self._joint(joint_id)
        kind, axis = self._joint_kind_axis(joint)
        f0 = self._joint_frame(joint, 0)
        f1 = self._joint_frame(joint, 1)
        bodies = {f"body{i}": tuple(str(p) for p in joint.GetRelationship(f"physics:body{i}").GetTargets()) for i in (0, 1)}
        local = {f"frame{i}_local": self._joint_local_frame(joint, i) for i in (0, 1)}
        return {"kind": kind, "point_world": f0[:3, 3],
                "direction_world": f0[:3, :3] @ axis,
                "axis_local": axis, "frame0_world": f0, "frame1_world": f1,
                **bodies, **local,
                "prim_path": str(joint.GetPath())}, "usd_joint_frame_with_live_pose"

    def joint_limits(self, joint_id):
        joint = self._joint(joint_id)
        kind, _ = self._joint_kind_axis(joint)
        values = [joint.GetAttribute(f"physics:{name}Limit").Get() for name in ("lower", "upper")]
        if any(v is None for v in values):
            raise PrivilegedDataError("limits_unavailable", str(joint_id))
        if np.isnan(values).any() or values[0] > values[1]:
            raise PrivilegedDataError("invalid_joint_limits", str(joint_id))
        scale = math.pi / 180 if kind == "revolute" else 1.
        return {"lower": float(values[0]) * scale, "upper": float(values[1]) * scale,
                "unit": "rad" if kind == "revolute" else "m"}, "usd_joint_limits"

    def joint_position(self, joint_id):
        joint = self._joint(joint_id)
        kind, axis = self._joint_kind_axis(joint)
        for asset in self.env.scene.articulations.values():
            if joint.GetName() in asset.joint_names and str(joint.GetPath()).startswith(self._runtime_path(asset.cfg.prim_path) + "/"):
                index = asset.joint_names.index(joint.GetName())
                value = float(host(asset.root_physx_view.get_dof_positions())[self.env_id, index])
                if not np.isfinite(value):
                    raise PrivilegedDataError("invalid_joint_state", str(joint_id))
                return {"position": value,
                        "unit": "rad" if kind == "revolute" else "m", "measurement": "native_joint_state"}, "physics_articulation_joint"
        raise PrivilegedDataError("joint_state_unavailable", "standalone rigid-body joint has no native coordinate exposed here; use get_joint_axis world frames for explicitly separate analysis")

    def collisions(self, bounds_world, detail="mesh"):
        if detail not in ("mesh", "bounds"):
            raise PrivilegedDataError("invalid_detail", "expected mesh or bounds")
        bounds = None if bounds_world is None else np.asarray(bounds_world, dtype=float)
        if bounds is not None and (bounds.shape != (2, 3) or not np.isfinite(bounds).all() or np.any(bounds[0] > bounds[1])):
            raise PrivilegedDataError("invalid_bounds", "expected ordered finite (2,3) AABB")
        shapes = []
        box_cache = self.Geom.BBoxCache(self.Usd.TimeCode.Default(), ["default", "proxy", "render"])
        def overlaps(points):
            return bounds is None or (np.all(points.max(0) >= bounds[0]) and np.all(points.min(0) <= bounds[1]))
        for prim in self.stage.Traverse():
            path = str(prim.GetPath())
            if path.startswith("/World/envs/") and not path.startswith(self.prefix + "/"):
                continue
            if not prim.IsActive() or not prim.HasAPI(self.Physics.CollisionAPI):
                continue
            if self.Physics.CollisionAPI(prim).GetCollisionEnabledAttr().Get() is False:
                continue
            # Robot self geometry is obtained from its model, not world obstacles.
            if str(prim.GetPath()).startswith(self.prefix + "/robot/"):
                continue
            m, _ = self._matrix(prim)
            if prim.IsA(self.Geom.Mesh):
                local = self._mesh_local(prim)
                coarse_points = self._box_points(local["bounds"], m)
                if not overlaps(coarse_points):
                    continue
                approximation = self.Physics.MeshCollisionAPI(prim).GetApproximationAttr().Get() if prim.HasAPI(self.Physics.MeshCollisionAPI) else "none"
                if detail == "bounds":
                    shapes.append({"prim_path": path, "kind": "mesh", "approximation": str(approximation or "none"),
                                   "representation": "usd_collision_source_bounds", "conservative": True,
                                   "bounds_world": np.array([coarse_points.min(0), coarse_points.max(0)])})
                    continue
                shape = self._mesh(prim, m)
                shape.update(kind="mesh", approximation=str(approximation or "none"), representation="usd_collision_source")
                points = shape["vertices_world"]
            else:
                # Authored primitive remains a primitive; no invented mesh.
                params = {name: prim.GetAttribute(name).Get() for name in ("size", "radius", "height", "axis") if prim.HasAttribute(name)}
                shape = {"prim_path": str(prim.GetPath()), "kind": prim.GetTypeName(),
                         "parameters": params, "transform_world": m, "representation": "usd_collision_primitive"}
                box = box_cache.ComputeLocalBound(prim)
                lo, hi = box.GetRange().GetMin(), box.GetRange().GetMax()
                points = self._box_points((lo, hi), m)
                shape["bounds_world"] = np.array([points.min(0), points.max(0)])
                if detail == "bounds":
                    shape = {"prim_path": path, "kind": prim.GetTypeName(), "bounds_world": shape["bounds_world"],
                             "representation": "usd_collision_primitive_bounds", "conservative": True}
            if len(points) and overlaps(points):
                shapes.append(shape)
        source = "usd_enabled_collider_bounds_with_live_pose" if detail == "bounds" else "usd_enabled_colliders_with_live_pose"
        return {"shapes": shapes, "representation_scope": "authored_enabled_collision_geometry",
                "effective_physics_shapes_available": False}, source

    def mask(self, entity_id, camera_id):
        prim = self.resolve(entity_id)
        sensor = self.env.scene.sensors.get(camera_id)
        key = "instance_id_segmentation_fast"
        if sensor is None:
            raise PrivilegedDataError("unknown_camera", camera_id)
        if key not in getattr(sensor.cfg, "data_types", ()):
            raise PrivilegedDataError("mask_unavailable", f"configure {camera_id} before environment creation")
        data = sensor.data
        pixels = host(data.output[key][self.env_id]).squeeze(-1)
        info = data.info[key]
        if isinstance(info, list):
            info = info[self.env_id]
        labels = info.get("idToLabels")
        if labels is None:
            raise PrivilegedDataError("mask_unavailable", "renderer did not provide instance path mapping")
        target = str(prim.GetPath())
        ids = []
        for index, label in labels.items():
            path = label if isinstance(label, str) else label.get("primPath", label.get("path", ""))
            if path == target or path.startswith(target + "/"):
                ids.append(int(index))
        mask = np.isin(pixels, ids)
        frame = int(host(sensor.frame)[self.env_id])
        return {"mask": mask, "visible_pixels": int(mask.sum()), "camera_id": camera_id, "camera_frame": frame,
                "instance_ids": ids, "prim_path": target, "sample_clock": "camera_frame",
                "query_stamp_is_not_image_capture_time": True}, "renderer_instance_id_segmentation"

    @staticmethod
    def _optional_attr(obj, name, default=None):
        """Read an authored/runtime attribute without inventing a value."""
        value = getattr(obj, name, default)
        if callable(value):
            try:
                value = value()
            except Exception:
                return default
        return value

    @staticmethod
    def _pose_record(matrix, *, reference_point, prim_path=None):
        rotation = rotation_without_guessing(matrix)
        from ..pose_api import Pose
        result = Pose.world(matrix[:3, 3], Rotation.from_matrix(rotation).as_quat(),
                            reference_point=reference_point)
        if prim_path is not None:
            result['prim_path'] = prim_path
        return result

    def _camera_intrinsics(self, sensor):
        data = getattr(sensor, 'data', None)
        matrix = getattr(data, 'intrinsic_matrices', None) if data is not None else None
        if matrix is not None:
            try:
                value = host(matrix)
                if value.ndim >= 3:
                    value = value[self.env_id]
                value = np.asarray(value, dtype=float)
                if value.shape == (3, 3) and np.isfinite(value).all():
                    return value, 'sensor_intrinsic_matrix'
            except (TypeError, ValueError, IndexError):
                pass
        cfg = getattr(sensor, 'cfg', None)
        optics = self._optional_attr(cfg, 'spawn', cfg)
        focal = self._optional_attr(optics, 'focal_length')
        horizontal = self._optional_attr(optics, 'horizontal_aperture')
        vertical = self._optional_attr(optics, 'vertical_aperture')
        width = self._optional_attr(cfg, 'width')
        height = self._optional_attr(cfg, 'height')
        if all(v is not None for v in (focal, horizontal, vertical, width, height)):
            try:
                fx = float(focal) / float(horizontal) * float(width)
                fy = float(focal) / float(vertical) * float(height)
                k = np.array([[fx, 0., float(width) / 2.],
                              [0., fy, float(height) / 2.], [0., 0., 1.]])
                if np.isfinite(k).all():
                    return k, 'authored_camera_optics'
            except (TypeError, ValueError, ZeroDivisionError):
                pass
        return None, 'unavailable'

    def camera_state(self, camera_id):
        """Return camera pose/optics/frame metadata, with unavailable fields explicit."""
        if not isinstance(camera_id, str):
            raise PrivilegedDataError('invalid_camera', str(camera_id))
        sensor = self.env.scene.sensors.get(camera_id)
        if sensor is None:
            raise PrivilegedDataError('unknown_camera', camera_id)
        cfg = getattr(sensor, 'cfg', None)
        configured_path = self._optional_attr(cfg, 'prim_path')
        if configured_path is None:
            raise PrivilegedDataError('camera_state_unavailable', f'{camera_id} has no authored prim path')
        path = self._runtime_path(configured_path)
        prim = self.stage.GetPrimAtPath(path)
        if not prim.IsValid() or not prim.IsActive():
            raise PrivilegedDataError('camera_state_unavailable', f'camera prim is unavailable: {path}')
        matrix, pose_source = self._matrix(prim)
        camera_rotation = rotation_without_guessing(matrix)
        intrinsics, intrinsic_source = self._camera_intrinsics(sensor)
        data = getattr(sensor, 'data', None)
        frame_value = self._optional_attr(sensor, 'frame')
        if frame_value is None and data is not None:
            frame_value = self._optional_attr(data, 'frame')
        if frame_value is not None:
            try:
                raw_frame = np.asarray(host(frame_value))
                frame_value = int(raw_frame.reshape(-1)[self.env_id]) if raw_frame.ndim else int(raw_frame)
            except (TypeError, ValueError, IndexError):
                frame_value = None
        timestamp_value = self._optional_attr(sensor, 'timestamp')
        if timestamp_value is None and data is not None:
            timestamp_value = self._optional_attr(data, 'timestamp')
        if timestamp_value is not None:
            try:
                raw_timestamp = host(timestamp_value)
                raw_timestamp = np.asarray(raw_timestamp)
                timestamp_value = float(raw_timestamp.reshape(-1)[self.env_id]) if raw_timestamp.ndim else float(raw_timestamp)
                if not np.isfinite(timestamp_value):
                    timestamp_value = None
            except (TypeError, ValueError, IndexError):
                timestamp_value = None
        image_size = None
        for owner in (data, cfg):
            width = self._optional_attr(owner, 'width') if owner is not None else None
            height = self._optional_attr(owner, 'height') if owner is not None else None
            if width is not None and height is not None:
                try:
                    image_size = [int(width), int(height)]
                    break
                except (TypeError, ValueError):
                    pass
        pose = self._pose_record(matrix, reference_point='camera_prim_origin', prim_path=path)
        return {'camera_id': camera_id, 'prim_path': path, 'pose_world': pose,
                'intrinsic_matrix': intrinsics,
                'image_size_px': image_size, 'frame_index': frame_value, 'camera_frame': frame_value,
                'timestamp_s': timestamp_value, 'sensor_timestamp_s': timestamp_value,
                'availability': {'pose': 'available', 'intrinsics': 'available' if intrinsics is not None else 'unavailable',
                                 'image_size': 'available' if image_size is not None else 'unavailable',
                                 'frame_index': 'available' if frame_value is not None else 'unavailable',
                                 'timestamp': 'available' if timestamp_value is not None else 'unavailable'},
                'measurement': 'camera_sensor_state',
                'pose_source': pose_source, 'intrinsics_source': intrinsic_source,
                'query_stamp_is_not_capture_timestamp': True}, 'camera_sensor_state'

    def part_structure(self, entity_id):
        """Return authored prim/joint hierarchy; no semantic grasp labels are inferred."""
        root = self.resolve(entity_id)
        root_path = str(root.GetPath())
        parts, joints = [], []
        for prim in self.Usd.PrimRange(root):
            if not prim.IsActive():
                continue
            path = str(prim.GetPath())
            record = {'prim_path': path, 'parent_path': str(prim.GetParent().GetPath()),
                      'name': prim.GetName(), 'type_name': prim.GetTypeName(),
                      'active': True, 'is_mesh': bool(prim.IsA(self.Geom.Mesh)),
                      'is_rigid_body': bool(prim.HasAPI(self.Physics.RigidBodyAPI)),
                      'is_collision': bool(prim.HasAPI(self.Physics.CollisionAPI))}
            if prim.IsA(self.Physics.Joint):
                bodies = {}
                for index in (0, 1):
                    bodies[f'body{index}'] = [str(p) for p in prim.GetRelationship(f'physics:body{index}').GetTargets()]
                record['joint_bodies'] = bodies
                record['joint_type'] = 'revolute' if prim.IsA(self.Physics.RevoluteJoint) else ('prismatic' if prim.IsA(self.Physics.PrismaticJoint) else 'other')
                joints.append(record.copy())
            parts.append(record)
        if not parts:
            raise PrivilegedDataError('part_structure_unavailable', root_path)
        return {'entity_id': entity_id, 'root_prim_path': root_path, 'parts': parts,
                'joints': joints, 'semantic_labels': 'not_provided',
                'grasp_or_place_recommendations': 'not_provided',
                'representation': 'authored_usd_prim_hierarchy'}, 'usd_authored_part_hierarchy'

    def _robot_asset(self, robot_id):
        if robot_id is not None and not isinstance(robot_id, str):
            raise PrivilegedDataError('invalid_robot', str(robot_id))
        assets = self.env.scene.articulations
        if robot_id in assets:
            return robot_id, assets[robot_id]
        if robot_id in ('robot', None) and len(assets) == 1:
            name, asset = next(iter(assets.items()))
            return name, asset
        path = self.entities.get(robot_id)
        for name, asset in assets.items():
            root = self._runtime_path(asset.cfg.prim_path)
            if path == root or (isinstance(path, str) and path.startswith(root + '/')):
                return name, asset
        raise PrivilegedDataError('robot_state_unavailable', f'unknown articulation: {robot_id}')

    def robot_state(self, robot_id='robot'):
        """Return available articulation/link/gripper state; missing values stay unavailable."""
        name, asset = self._robot_asset(robot_id)
        root_path = self._runtime_path(asset.cfg.prim_path)
        links = []
        transforms = None
        try:
            raw_transforms = host(asset.root_physx_view.get_link_transforms())
            transforms = raw_transforms if raw_transforms.ndim == 2 else raw_transforms[self.env_id]
        except Exception:
            pass
        body_names = list(getattr(asset, 'body_names', ()) or ())
        if transforms is not None and transforms.ndim == 2 and len(transforms) >= len(body_names):
            for index, body_name in enumerate(body_names):
                transform = transforms[index]
                if np.asarray(transform).shape[-1] < 7:
                    continue
                pose = matrix_pose(transform[:3], transform[[6, 3, 4, 5]])
                links.append({'name': body_name, 'index': index, 'prim_path': f'{root_path}/{body_name}',
                              'pose_world': self._pose_record(pose, reference_point='robot_link_origin',
                                                              prim_path=f'{root_path}/{body_name}'), 'state': 'available'})
        try:
            raw_positions = host(asset.root_physx_view.get_dof_positions())
            positions = raw_positions if raw_positions.ndim == 1 else raw_positions[self.env_id]
            positions = np.asarray(positions, dtype=float).reshape(-1)
        except Exception:
            positions = None
        try:
            raw_velocities = host(asset.root_physx_view.get_dof_velocities())
            velocities = raw_velocities if raw_velocities.ndim == 1 else raw_velocities[self.env_id]
            velocities = np.asarray(velocities, dtype=float).reshape(-1)
        except Exception:
            velocities = None
        root_pose = None
        try:
            raw_root = host(asset.root_physx_view.get_root_transforms())
            root_transform = raw_root if raw_root.ndim == 1 else raw_root[self.env_id]
            if np.asarray(root_transform).shape[-1] >= 7:
                matrix = matrix_pose(root_transform[:3], root_transform[[6, 3, 4, 5]])
                root_pose = self._pose_record(matrix, reference_point='robot_root_origin', prim_path=root_path)
        except Exception:
            pass
        joint_names = list(getattr(asset, 'joint_names', ()) or ())
        joint_state = []
        for index, joint_name in enumerate(joint_names):
            row = {'name': joint_name, 'index': index, 'unit': 'native_articulation_coordinate'}
            if positions is not None and index < len(positions) and np.isfinite(positions[index]):
                row['position'] = float(positions[index])
            else:
                row['position'] = None
            if velocities is not None and index < len(velocities) and np.isfinite(velocities[index]):
                row['velocity'] = float(velocities[index])
            else:
                row['velocity'] = None
            row['availability'] = {'position': 'available' if row['position'] is not None else 'unavailable',
                                   'velocity': 'available' if row['velocity'] is not None else 'unavailable'}
            joint_state.append(row)
        gripper_links = [row for row in links if any(token in row['name'].lower() for token in ('gripper', 'finger', 'hand', 'ee', 'end_effector'))]
        gripper_joints = [row for row in joint_state if any(token in row['name'].lower() for token in ('gripper', 'finger', 'hand'))]
        return {'robot_id': robot_id, 'articulation_name': name, 'root_prim_path': root_path,
                'links': links, 'joints': joint_state,
                'end_effectors': gripper_links, 'gripper_joints': gripper_joints,
                'root_pose': root_pose,
                'availability': {'links': 'available' if links else 'unavailable',
                                 'root_pose': 'available' if root_pose is not None else 'unavailable',
                                 'joint_positions': 'available' if any(j['position'] is not None for j in joint_state) else 'unavailable',
                                 'joint_velocities': 'available' if any(j['velocity'] is not None for j in joint_state) else 'unavailable'},
                'measurement': 'physics_articulation_state'}, 'physics_articulation_state'

    def contact(self, body_a, body_b, detail="forces"):
        from isaaclab.sensors import ContactSensor
        from omni.physics.tensors import ObjectType
        if detail not in ("forces", "points"):
            raise PrivilegedDataError("invalid_detail", "expected forces or points")
        def contact_path(entity):
            return self.entities[entity] if entity in self._groups else str(self.resolve(entity).GetPath())
        a, b = contact_path(body_a), contact_path(body_b)
        for name, sensor in self.env.scene.sensors.items():
            if not isinstance(sensor, ContactSensor):
                continue
            source = self._runtime_path(sensor.cfg.prim_path)
            filters = [self._runtime_path(p) for p in sensor.cfg.filter_prim_paths_expr]
            reverse = False
            if (source == a or re.fullmatch(source, a)) and b in filters:
                index = filters.index(b)
                monitored = a
            elif (source == b or re.fullmatch(source, b)) and a in filters:
                index, reverse = filters.index(a), True
                monitored = b
            else:
                continue
            # Bind both source and target to exact env paths. The original
            # sensor's wildcard filter can otherwise include other clones.
            paths = [p for p in sensor.contact_physx_view.sensor_paths if p.startswith(self.prefix + "/")]
            if monitored != source:
                rows = [i for i, path in enumerate(paths) if path == monitored]
                if not rows:
                    continue
                paths = [paths[i] for i in rows]
            if not paths:
                raise PrivilegedDataError('contact_unavailable', 'no native sensor bodies in the requested environment')
            try:
                simulation_view = self.env.sim.physics_sim_view
                filter_type = simulation_view.get_object_type(filters[index])
                if simulation_view.device_ordinal >= 0 and filter_type == ObjectType.Invalid:
                    raise PrivilegedDataError('contact_filter_unavailable',
                        'GPU pair filter is not a registered native tensor physics object: ' + filters[index])
            except PrivilegedDataError:
                raise
            except Exception as error:
                raise PrivilegedDataError('contact_filter_unavailable', str(error)) from error
            if getattr(self.env, 'num_envs', None) == 1:
                # This configured sensor's native view was initialized with the
                # environment, before the first tool call. A single environment
                # gives its filters an exact binding; no clone can contribute.
                # Reading that existing tensor avoids creating a late pair view
                # whose first sample is necessarily unavailable.
                if not sensor.is_initialized or self.stamp().episode_step <= 0:
                    raise PrivilegedDataError('contact_unavailable', 'configured native sensor needs a physics step')
                try:
                    all_paths = list(sensor.contact_physx_view.sensor_paths)
                    native = host(sensor.contact_physx_view.get_contact_force_matrix(self.env.sim.get_physics_dt()))
                    if native.shape != (len(all_paths), len(filters), 3):
                        raise PrivilegedDataError('contact_unavailable', 'configured native force tensor dimensions do not match sensor/filter bindings')
                    forces = native[[all_paths.index(path) for path in paths], index]
                except PrivilegedDataError:
                    raise
                except Exception as error:
                    raise PrivilegedDataError('contact_unavailable', str(error)) from error
                force_view = 'single_environment_configured_sensor'
            else:
                forces = self._contact_details.forces(paths, filters[index])
                force_view = 'exact_environment_pair_view'
            if reverse:
                forces = -forces
            if not np.isfinite(forces).all():
                raise PrivilegedDataError("invalid_contact_data", "nonfinite normal forces")
            threshold = 0.1
            result = {"force_threshold_exceeded": bool(np.any(np.linalg.norm(forces, axis=-1) > threshold)),
                      "normal_forces_world": forces, "force_components": "normal_only", "threshold_n": threshold,
                      "force_view": force_view,
                      "friction_available": False, "shape_identity_available": False,
                      "stable_grasp_status": "not_provided", "semantic_identity_status": "not_provided",
                      "filter_object_type": str(filter_type),
                      "sensor": name, "sensor_body_paths": paths, "body_a": a, "body_b": b}
            if detail == "points":
                result["contacts"] = self._contact_details.read(paths, filters[index])
            return result, "physics_contact_sensor"
        raise PrivilegedDataError("contact_unavailable", f"no configured pair sensor: {body_a}, {body_b}")
