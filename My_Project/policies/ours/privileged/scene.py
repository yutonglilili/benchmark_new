"""Read-only privileged queries over one live Isaac environment."""
from .types import PrivilegedDataError, Reading, freeze, validate_numbers


class PrivilegedScene:
    """Explicit controller/developer capability, separate from policy tools.

    Construct after Isaac starts and the environment resets. ``entities`` and
    ``joints`` expose the ID catalog; they contain no task solution annotations.
    """

    def __init__(self, env, entity_paths=None, *, env_id=0, contact_details=False):
        from .backend import IsaacBackend
        self._backend = IsaacBackend(env, entity_paths, env_id=env_id, contact_details=contact_details)
        self.entities = dict(self._backend.entities)
        self.joints = dict(self._backend.joints)

    @staticmethod
    def configure(env_cfg, *, cameras=(), contact_pairs=()):
        """Copy and opt in one Ours environment; never alter shared defaults.

        contact_pairs: (entity ID, entity ID) entries; IDs resolve through
        env_cfg.object_prim_paths or contact_gripper. Cameras already exist.
        """
        from .backend import configure
        return configure(env_cfg, cameras=cameras, contact_pairs=contact_pairs)

    def _read(self, name, *args):
        before = self._backend.stamp()
        if hasattr(self._backend, "begin_read"):
            self._backend.begin_read()
        data, source = getattr(self._backend, name)(*args)
        after = self._backend.stamp()
        if before != after:
            raise PrivilegedDataError("state_changed", "simulation advanced during a query")
        validate_numbers(data, allow_infinity=name == "joint_limits")
        return Reading(freeze(data), before, source)

    def get_pose(self, entity_id):
        """Ours pose v1: entity origin, world metres and named XYZW quaternion."""
        return self._read("pose", entity_id)

    def get_surface_geometry(self, entity_id):
        """Authored visual vertices/polygon topology; no guessed tessellation."""
        return self._read("surface", entity_id)

    def get_visible_mask(self, entity_id, camera_id):
        """Rendered visible instance pixels, with matching camera frame metadata."""
        return self._read("mask", entity_id, camera_id)

    def scene_catalog(self):
        """Captured identity catalog; this does not expose a task solution."""
        return {'entities': dict(self.entities), 'joints': dict(self.joints),
                'cameras': list(getattr(self._backend, '_camera_ids', ())),
                'robots': list(getattr(self._backend, '_robot_ids', ())),
                'query_groups': {
                    'identity': ['scene_catalog', 'get_part_structure'],
                    'spatial_visual': ['get_pose', 'get_surface_geometry', 'get_visible_mask', 'get_camera_state'],
                    'articulation_robot': ['get_joint_axis', 'get_joint_limits', 'get_joint_position', 'get_robot_state'],
                    'contact_collision': ['get_collision_geometry', 'get_contact'],
                }}

    def _catalog_read(self, name, *args):
        before = self._backend.stamp()
        if hasattr(self._backend, 'begin_read'):
            self._backend.begin_read()
        data, source = getattr(self._backend, name)(*args)
        after = self._backend.stamp()
        if before != after:
            raise PrivilegedDataError('state_changed', 'simulation advanced during a query')
        validate_numbers(data)
        return Reading(freeze(data), before, source)

    def get_camera_state(self, camera_id):
        return self._catalog_read('camera_state', camera_id)

    def get_part_structure(self, entity_id):
        return self._catalog_read('part_structure', entity_id)

    def get_robot_state(self, robot_id='robot'):
        return self._catalog_read('robot_state', robot_id)

    def get_joint_axis(self, joint_id):
        """Axis, connected bodies, authored local frames and live world frames."""
        return self._read("joint_axis", joint_id)

    def get_joint_limits(self, joint_id):
        """Authored lower/upper limits, normalized to metres/radians."""
        return self._read("joint_limits", joint_id)

    def get_joint_position(self, joint_id):
        """Native articulation coordinate only; unavailable is an explicit error."""
        return self._read("joint_position", joint_id)

    def get_collision_geometry(self, bounds_world=None, *, detail="mesh"):
        """Enabled scene colliders overlapping an optional (2,3) world AABB.

        ``detail="bounds"`` returns conservative AABBs without world vertex
        arrays or triangulation. Mesh detail remains the numerical default.
        USD mesh approximation is explicit: a source mesh is not represented
        as an exact cooked PhysX convex hull/decomposition.
        """
        return self._read("collisions", bounds_world, detail)

    def get_contact(self, body_a, body_b, *, detail="forces"):
        """Normal forces; optional native points/normals/separations.

        A force threshold is a detector, not proof of contact absence or grasp.
        ``detail="points"`` requires a reader constructed with contact_details.
        """
        return self._read("contact", body_a, body_b, detail)
