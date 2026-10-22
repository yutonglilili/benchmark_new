"""Ours pose format v1: world coordinates, metres, XYZW, radians.

Pure numerical boundary adapters. No files, simulator, teacher API or state.
Source conventions are declared by adapters, never inferred from four numbers.
"""
import math
import numpy as np


class Pose:
    FORMAT = 'ours.pose/v1'

    @staticmethod
    def vector(value, size):
        array = np.asarray(value, dtype=float)
        if array.shape != (size,) or not np.isfinite(array).all():
            raise ValueError(f'expected a finite ({size},) vector')
        array = array.copy()
        array.flags.writeable = False
        return array

    @classmethod
    def quaternion(cls, value):
        """Validate a canonical XYZW quaternion without changing its values."""
        q = cls.vector(value, 4)
        if not math.isclose(float(np.linalg.norm(q)), 1., rel_tol=0., abs_tol=1e-3):
            raise ValueError('source quaternion is not unit length; no silent repair')
        return q

    @classmethod
    def _source_quaternion(cls, value, *, order):
        if order not in ('xyzw', 'wxyz'):
            raise ValueError('source quaternion order must be explicit')
        q = cls.quaternion(value)
        if order == 'wxyz':
            q = q[[1, 2, 3, 0]]
            q.flags.writeable = False
        return q

    @classmethod
    def world(cls, position, quaternion_xyzw, *, reference_point, yaw_radians=None):
        if not isinstance(reference_point, str) or not reference_point:
            raise ValueError('pose reference point must be explicit')
        result = {'pose_format': cls.FORMAT, 'frame': 'world', 'position_unit': 'm',
                  'angle_unit': 'rad', 'reference_point': reference_point,
                  'position': cls.vector(position, 3),
                  'quaternion_xyzw': cls.quaternion(quaternion_xyzw)}
        if yaw_radians is not None:
            yaw = np.asarray(yaw_radians, dtype=float)
            if yaw.shape != () or not np.isfinite(yaw):
                raise ValueError('yaw must be a finite scalar in radians')
            result['yaw_radians'] = float(yaw)
            measured = cls.heading(result, use_returned_yaw=False)
            difference = math.atan2(math.sin(float(yaw)-measured), math.cos(float(yaw)-measured))
            if abs(difference) > 1e-3:
                raise ValueError('returned yaw disagrees with the declared quaternion convention')
        return result

    @classmethod
    def _check_tags(cls, data):
        if (not isinstance(data, dict) or data.get('pose_format') != cls.FORMAT or data.get('frame') != 'world'
                or data.get('position_unit') != 'm' or data.get('angle_unit') != 'rad'
                or 'quaternion_wxyz' in data):
            raise ValueError('expected Ours pose v1, world/metres/XYZW/radians')

    @classmethod
    def validate(cls, data):
        cls._check_tags(data)
        return cls.world(data['position'], data['quaternion_xyzw'],
                         reference_point=data['reference_point'], yaw_radians=data.get('yaw_radians'))

    @classmethod
    def from_privileged(cls, data):
        """Explicit adapter for current data and tagged historical WXYZ records."""
        orders = [key for key in ('quaternion_xyzw', 'quaternion_wxyz') if key in data]
        if len(orders) != 1:
            raise ValueError('pose has missing or conflicting quaternion fields')
        key = orders[0]
        if 'pose_format' in data:
            cls.validate(data)
        result = cls.world(data['position'], cls._source_quaternion(data[key], order=key.removeprefix('quaternion_')),
                           reference_point=data['reference_point'])
        if 'prim_path' in data:
            result['prim_path'] = data['prim_path']
        return result

    @classmethod
    def robot(cls, value):
        """Lift2 public get_robot_position: XYZ, XYZW, yaw radians."""
        if len(value) != 3:
            raise ValueError('get_robot_position must return XYZ, XYZW and yaw')
        return cls.world(value[0], value[1],
                         reference_point='robot_base_origin', yaw_radians=value[2])

    @classmethod
    def object(cls, value):
        """Lift2 public get_object_pose: OBB centre, WXYZ, extent, cloud, OBB."""
        if len(value) != 5:
            raise ValueError('get_object_pose must return its five documented fields')
        if all(item is None for item in value):
            return {'pose': None, 'extent': None, 'points': None, 'obb': None}
        return {'pose': cls.world(value[0], cls._source_quaternion(value[1], order='wxyz'),
                                 reference_point='observed_obb_center'),
                'extent': value[2], 'points': value[3], 'obb': value[4]}

    @classmethod
    def grasps(cls, value):
        """Lift2 public sample_grasp_pose: two lists of XYZ/XYZW poses."""
        if len(value) != 2:
            raise ValueError('sample_grasp_pose must return pregrasp and grasp lists')
        def poses(items):
            if items is None:
                return None
            return [cls.world(p, q, reference_point='public_api_tool_frame')
                    for p, q in items]
        return {'pregrasp_poses': poses(value[0]), 'grasp_poses': poses(value[1])}

    @classmethod
    def eef(cls, value):
        """Lift2 public get_current_eef_pose: world XYZ and XYZW."""
        if len(value) != 2:
            raise ValueError('get_current_eef_pose must return XYZ and XYZW')
        return cls.world(value[0], value[1], reference_point='public_api_tool_frame')

    @classmethod
    def rotation(cls, data):
        cls._check_tags(data)
        q = cls.quaternion(data['quaternion_xyzw'])
        x, y, z, w = q
        # Divide by norm² without rewriting the measured quaternion itself.
        scale = 2. / float(q @ q)
        return np.array([[1-scale*(y*y+z*z), scale*(x*y-z*w), scale*(x*z+y*w)],
                         [scale*(x*y+z*w), 1-scale*(x*x+z*z), scale*(y*z-x*w)],
                         [scale*(x*z-y*w), scale*(y*z+x*w), 1-scale*(x*x+y*y)]])

    @classmethod
    def heading(cls, data, *, use_returned_yaw=True):
        cls._check_tags(data)
        if use_returned_yaw and 'yaw_radians' in data:
            return cls.validate(data)['yaw_radians']
        forward = cls.rotation(data)[:, 0]
        if np.linalg.norm(forward[:2]) < 1e-8:
            raise ValueError('heading is undefined for a vertical forward axis')
        return math.atan2(float(forward[1]), float(forward[0]))

    @classmethod
    def move_hand_argument(cls, data):
        pose = cls.validate(data)
        return pose['position'], pose['quaternion_xyzw']


class PublicPoseAPI:
    """Ours facade over supplied public callbacks; no dispatcher is patched.

    Bind with PublicPoseAPI(get_robot_position=..., get_object_pose=...,
    sample_grasp_pose=...). All pose-bearing observations have named XYZW fields.
    """
    def __init__(self, **callbacks):
        allowed = {'get_robot_position', 'get_object_pose', 'sample_grasp_pose', 'get_current_eef_pose'}
        if set(callbacks)-allowed or any(not callable(c) for c in callbacks.values()):
            raise ValueError('provide documented public pose callbacks')
        self._callbacks = dict(callbacks)

    def get_robot_pose(self):
        return Pose.robot(self._callbacks['get_robot_position']())

    def get_object_geometry(self, *args, **kwargs):
        return Pose.object(self._callbacks['get_object_pose'](*args, **kwargs))

    def get_grasp_poses(self, *args, **kwargs):
        return Pose.grasps(self._callbacks['sample_grasp_pose'](*args, **kwargs))

    def get_eef_pose(self, *args, **kwargs):
        return Pose.eef(self._callbacks['get_current_eef_pose'](*args, **kwargs))
