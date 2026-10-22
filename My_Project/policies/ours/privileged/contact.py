"""Opt-in native PhysX contact buffers; no geometric contact inference."""
import numpy as np

from .types import PrivilegedDataError


class ContactDetails:
    """One sensor body and one configured filter per view, bounded buffers.

    Create before stepping. Shape identities and friction are not fabricated
    when the installed backend does not supply them through this view.
    """

    def __init__(self, backend, capacity=512):
        from isaaclab.sensors import ContactSensor
        self.backend, self.capacity = backend, capacity
        self.created_step = backend.stamp().sim_step
        self.views = {}
        self.errors = {}
        for sensor in backend.env.scene.sensors.values():
            if not isinstance(sensor, ContactSensor):
                continue
            paths = [p for p in sensor.contact_physx_view.sensor_paths if p.startswith(backend.prefix + "/")]
            filters = [backend._runtime_path(p) for p in sensor.cfg.filter_prim_paths_expr]
            for path in paths:
                for target in filters:
                    key = (path, target)
                    if key not in self.views:
                        try:
                            view = backend.env.sim.physics_sim_view.create_rigid_contact_view(
                                path, filter_patterns=[target.replace(".*", "*")],
                                max_contact_data_count=capacity)
                            if view.sensor_count != 1 or view.filter_count != 1:
                                raise ValueError(f"pair view is not unique: {key}")
                            self.views[key] = view
                        except Exception as error:
                            self.errors[key] = str(error)

    def forces(self, paths, target):
        from .backend import host
        if self.backend.stamp().sim_step <= self.created_step:
            raise PrivilegedDataError("contact_unavailable", "native pair views need a physics step after construction")
        rows = []
        for path in paths:
            view = self.views.get((path, target))
            if view is None:
                raise PrivilegedDataError("contact_unavailable", getattr(self, "errors", {}).get((path, target), "unconfigured exact pair"))
            try:
                rows.append(host(view.get_contact_force_matrix(self.backend.env.sim.get_physics_dt()))[0, 0])
            except Exception as error:
                raise PrivilegedDataError("contact_unavailable", str(error)) from error
        return np.asarray(rows, dtype=float).reshape(-1, 3)

    def read(self, paths, target):
        from .backend import host
        if self.capacity == 0:
            raise PrivilegedDataError("contact_details_unavailable", "construct reader with contact_details=True before stepping")
        if self.backend.stamp().sim_step <= self.created_step:
            raise PrivilegedDataError("contact_details_unavailable", "native view must receive a physics step after construction")
        rows = []
        for path in paths:
            view = self.views.get((path, target))
            if view is None:
                raise PrivilegedDataError("contact_details_unavailable", f"unconfigured native pair: {path}, {target}")
            try:
                buffers = [host(x) for x in view.get_contact_data(self.backend.env.sim.get_physics_dt())]
            except Exception as error:
                raise PrivilegedDataError("contact_details_unavailable", str(error)) from error
            forces, points, normals, separations, counts, starts = buffers
            count, start = int(counts[0, 0]), int(starts[0, 0])
            if count < 0 or start < 0 or start + count >= self.capacity:
                # Equality is conservatively rejected: the backend might have
                # saturated the buffer. Never present truncated data as complete.
                raise PrivilegedDataError("contact_buffer_exhausted", f"start={start}, count={count}, capacity={self.capacity}")
            values = [x[start:start + count].copy() for x in (forces, points, normals, separations)]
            if any(not np.isfinite(x).all() for x in values):
                raise PrivilegedDataError("invalid_contact_data", "nonfinite native contact values")
            rows.append({"sensor_body": path, "filtered_body": target, "count": count,
                         "points_world": values[1], "normals_world": values[2],
                         "normal_force_n": values[0].reshape(-1), "separation_m": values[3].reshape(-1),
                         "normal_convention": "native_PhysX_sensor_filter_order",
                         "shape_identity_available": False, "friction_available": False,
                         "representation": "native_PhysX_contact_data"})
        return rows
