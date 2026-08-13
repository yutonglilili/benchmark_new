# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""OpenPI ALOHA-server adapter for the ARX Lift2 dual-arm simulator."""

import logging
import sys
from pathlib import Path

import numpy as np

try:
    from openpi_client import image_tools, websocket_client_policy
except ModuleNotFoundError:
    from robolab.core.utils import image_utils as image_tools

    openpi_client_src = (
        Path(__file__).resolve().parents[2].parent / "openpi" / "packages" / "openpi-client" / "src"
    )
    if openpi_client_src.is_dir():
        sys.path.insert(0, str(openpi_client_src))
        from openpi_client import websocket_client_policy
    else:
        raise

from robolab.eval.base_client import InferenceClient

logger = logging.getLogger(__name__)


class Pi0AlohaLift2Client(InferenceClient):
    """Bridge a ``pi0_aloha_tupperware`` server to Lift2 joint control.

    The server uses the standard ALOHA wire format:

    - ``state``: ``[left_arm(6), left_gripper, right_arm(6), right_gripper]``
    - ``images``: channel-first ``cam_high`` and two wrist cameras
    - ``actions``: 50 Hz absolute joint-position chunks in the same 14D layout

    Lift2 uses a 15D action with a leading lift joint.  The lift joint is held
    at its observed value, the dual-arm chunk is converted to Lift2's joint and
    gripper conventions, and the 50 Hz trajectory is resampled to the 15 Hz
    Lift2 control rate.

    This is a compatibility mapping, not a kinematic retargeter.  ALOHA and
    Lift2 have different link lengths and joint zero definitions, so a
    Lift2-specific fine-tune remains necessary for reliable task execution.
    """

    ALOHA_ACTION_DIM = 14
    LIFT2_ACTION_DIM = 15
    ARM_DOF = 6
    ALOHA_CONTROL_HZ = 50
    LIFT2_CONTROL_HZ = 15
    DEFAULT_OPEN_LOOP_HORIZON = 15

    # ALOHA's shoulder-pitch (joint 2) is negative in its normal workspace;
    # the corresponding Lift2 joint has a [0, +] range.  The remaining axes
    # have compatible signs for this direct joint-space compatibility bridge.
    ALOHA_TO_LIFT2_JOINT_SIGNS = np.asarray([1, -1, 1, 1, 1, 1], dtype=np.float32)

    # Lift2 joint limits from assets/robots/ARX-lift2/.../Physics/physics.usda,
    # converted from degrees to radians.
    LIFT2_JOINT_LOWER = np.deg2rad(
        np.asarray([-119.97736, 0.0, 0.0, -95.74125, -95.74125, -89.95438], dtype=np.float32)
    )
    LIFT2_JOINT_UPPER = np.deg2rad(
        np.asarray([180.00043, 209.98903, 185.63832, 95.74125, 95.74125, 89.95438], dtype=np.float32)
    )

    def __init__(
        self,
        remote_host: str = "localhost",
        remote_port: int = 8000,
        open_loop_horizon: int | None = None,
        remote_uri: str | None = None,
    ) -> None:
        super().__init__()
        self.open_loop_horizon = int(
            self.DEFAULT_OPEN_LOOP_HORIZON if open_loop_horizon is None else open_loop_horizon
        )
        if not 1 <= self.open_loop_horizon <= self.DEFAULT_OPEN_LOOP_HORIZON:
            raise ValueError(
                "For pi0_aloha_tupperware, --open-loop-horizon must be between "
                f"1 and {self.DEFAULT_OPEN_LOOP_HORIZON}; got {self.open_loop_horizon}."
            )

        self._remote_uri = remote_uri
        self._remote_host = remote_host
        self._remote_port = remote_port
        self._display = remote_uri if remote_uri is not None else f"{remote_host}:{remote_port}"

        print(f"[{self.__class__.__name__}] Awaiting server on {self._display}...")
        self.client = self._connect()
        print(f"[{self.__class__.__name__}] Connected to {self._display}.")

    def _connect(self):
        if self._remote_uri is not None:
            return websocket_client_policy.WebsocketClientPolicy(self._remote_uri)
        return websocket_client_policy.WebsocketClientPolicy(self._remote_host, self._remote_port)

    def _infer_with_retry(self, request: dict, max_retries: int = 3) -> dict:
        import websockets.exceptions

        for attempt in range(max_retries):
            try:
                return self.client.infer(request)
            except (
                websockets.exceptions.ConnectionClosedError,
                websockets.exceptions.ConnectionClosedOK,
                OSError,
            ) as error:
                if attempt + 1 >= max_retries:
                    raise
                logger.warning(
                    "[%s] Connection lost (%s), reconnecting (attempt %d/%d)...",
                    self.__class__.__name__,
                    error,
                    attempt + 1,
                    max_retries,
                )
                self.client = self._connect()
                self._chunks.clear()
                self._counters.clear()

        raise RuntimeError("Inference retry loop exited unexpectedly")

    @staticmethod
    def _as_numpy(value) -> np.ndarray:
        if hasattr(value, "detach"):
            value = value.detach()
        if hasattr(value, "cpu"):
            value = value.cpu()
        if hasattr(value, "numpy"):
            value = value.numpy()
        return np.asarray(value)

    def _extract_observation(self, raw_obs: dict, *, env_id: int = 0) -> dict:
        proprio = raw_obs["proprio_obs"]
        image_obs = raw_obs["image_obs"]

        return {
            "exterior_image": self._as_numpy(
                raw_obs["viewport_cam"]["over_shoulder_left_camera"][env_id]
            ),
            "left_wrist_image": self._as_numpy(image_obs["left_wrist_camera"][env_id]),
            "right_wrist_image": self._as_numpy(image_obs["right_wrist_camera"][env_id]),
            "lift_joint_pos": self._as_numpy(proprio["lift_joint_pos"][env_id]),
            "left_arm_joint_pos": self._as_numpy(proprio["left_arm_joint_pos"][env_id]),
            "left_gripper_pos": self._as_numpy(proprio["left_gripper_pos"][env_id]),
            "right_arm_joint_pos": self._as_numpy(proprio["right_arm_joint_pos"][env_id]),
            "right_gripper_pos": self._as_numpy(proprio["right_gripper_pos"][env_id]),
        }

    @classmethod
    def _single_gripper_open_ratio(cls, value: np.ndarray, *, name: str) -> np.float32:
        position = np.asarray(value, dtype=np.float32).reshape(-1)
        if position.size == 0:
            raise ValueError(f"Expected at least one value for {name}")
        return np.float32(np.clip(position.mean(), 0.0, 1.0))

    @classmethod
    def _lift2_state_to_aloha(cls, extracted_obs: dict) -> np.ndarray:
        left_arm = np.asarray(extracted_obs["left_arm_joint_pos"], dtype=np.float32).reshape(-1)
        right_arm = np.asarray(extracted_obs["right_arm_joint_pos"], dtype=np.float32).reshape(-1)
        if left_arm.size != cls.ARM_DOF or right_arm.size != cls.ARM_DOF:
            raise ValueError(
                f"Expected two {cls.ARM_DOF}-DoF Lift2 arms, got {left_arm.size} and {right_arm.size}"
            )

        state = np.empty(cls.ALOHA_ACTION_DIM, dtype=np.float32)
        state[0:6] = left_arm * cls.ALOHA_TO_LIFT2_JOINT_SIGNS
        state[6] = cls._single_gripper_open_ratio(
            extracted_obs["left_gripper_pos"], name="left_gripper_pos"
        )
        state[7:13] = right_arm * cls.ALOHA_TO_LIFT2_JOINT_SIGNS
        state[13] = cls._single_gripper_open_ratio(
            extracted_obs["right_gripper_pos"], name="right_gripper_pos"
        )
        return state

    @staticmethod
    def _image_to_chw_uint8(image: np.ndarray) -> np.ndarray:
        image = image_tools.resize_with_pad(np.asarray(image), 224, 224)
        if image.ndim != 3 or image.shape[-1] not in (3, 4):
            raise ValueError(f"Expected an HWC RGB/RGBA image, got {image.shape}")
        if image.shape[-1] == 4:
            image = image[..., :3]
        if np.issubdtype(image.dtype, np.floating):
            scale = 255.0 if image.size == 0 or float(np.nanmax(image)) <= 1.0 else 1.0
            image = np.clip(image * scale, 0.0, 255.0).astype(np.uint8)
        else:
            image = np.clip(image, 0, 255).astype(np.uint8, copy=False)
        return np.ascontiguousarray(np.transpose(image, (2, 0, 1)))

    def _pack_request(self, extracted_obs: dict, instruction: str) -> dict:
        return {
            "state": self._lift2_state_to_aloha(extracted_obs),
            "images": {
                "cam_high": self._image_to_chw_uint8(extracted_obs["exterior_image"]),
                "cam_left_wrist": self._image_to_chw_uint8(extracted_obs["left_wrist_image"]),
                "cam_right_wrist": self._image_to_chw_uint8(extracted_obs["right_wrist_image"]),
            },
            "prompt": instruction,
        }

    def _query_server(self, request: dict) -> dict:
        return self._infer_with_retry(request)

    def _unpack_response(self, response: dict) -> np.ndarray:
        return np.asarray(response["actions"], dtype=np.float32)

    @classmethod
    def _aloha_actions_to_lift2_dual_arm(cls, chunk: np.ndarray) -> np.ndarray:
        chunk = np.asarray(chunk, dtype=np.float32)
        if chunk.ndim != 2 or chunk.shape[1] < cls.ALOHA_ACTION_DIM:
            raise ValueError(
                f"Expected ALOHA action chunk with shape (H, >=14), got {chunk.shape}"
            )

        aloha = chunk[:, : cls.ALOHA_ACTION_DIM]
        lift2 = np.empty_like(aloha)
        lift2[:, 0:6] = aloha[:, 0:6] * cls.ALOHA_TO_LIFT2_JOINT_SIGNS
        lift2[:, 0:6] = np.clip(
            lift2[:, 0:6], cls.LIFT2_JOINT_LOWER, cls.LIFT2_JOINT_UPPER
        )
        # Standard ALOHA gripper values are 0=closed and 1=open.  Lift2's
        # BinaryJointPositionZeroToOneAction uses 0=open and 1=closed.
        lift2[:, 6] = (aloha[:, 6] < 0.5).astype(np.float32)
        lift2[:, 7:13] = aloha[:, 7:13] * cls.ALOHA_TO_LIFT2_JOINT_SIGNS
        lift2[:, 7:13] = np.clip(
            lift2[:, 7:13], cls.LIFT2_JOINT_LOWER, cls.LIFT2_JOINT_UPPER
        )
        lift2[:, 13] = (aloha[:, 13] < 0.5).astype(np.float32)
        return lift2

    @classmethod
    def _resample_to_lift2_rate(cls, chunk: np.ndarray) -> np.ndarray:
        """Resample a 50 Hz absolute trajectory to Lift2's 15 Hz control rate."""
        chunk = np.asarray(chunk, dtype=np.float32)
        source_horizon = chunk.shape[0]
        if source_horizon < 1:
            raise ValueError("ALOHA server returned an empty action chunk")

        target_horizon = max(
            1,
            int(round(source_horizon * cls.LIFT2_CONTROL_HZ / cls.ALOHA_CONTROL_HZ)),
        )
        source_times = np.arange(source_horizon, dtype=np.float32) / cls.ALOHA_CONTROL_HZ
        target_times = np.arange(target_horizon, dtype=np.float32) / cls.LIFT2_CONTROL_HZ
        target_times = np.minimum(target_times, source_times[-1])

        resampled = np.empty((target_horizon, chunk.shape[1]), dtype=np.float32)
        for index in range(chunk.shape[1]):
            resampled[:, index] = np.interp(target_times, source_times, chunk[:, index])

        # Interpolation is useful for joints, but grippers are binary commands.
        resampled[:, 6] = (resampled[:, 6] > 0.5).astype(np.float32)
        resampled[:, 13] = (resampled[:, 13] > 0.5).astype(np.float32)
        return resampled

    def _postprocess_chunk(self, chunk: np.ndarray) -> np.ndarray:
        lift2_dual_arm = self._aloha_actions_to_lift2_dual_arm(chunk)
        return self._resample_to_lift2_rate(lift2_dual_arm)

    def infer(self, obs, instruction: str, *, env_id: int = 0) -> dict:
        extracted = self._extract_observation(obs, env_id=env_id)

        if self._needs_refresh(env_id):
            request = self._pack_request(extracted, instruction)
            response = self._query_server(request)
            dual_arm_chunk = self._postprocess_chunk(self._unpack_response(response))
            if self.open_loop_horizon > dual_arm_chunk.shape[0]:
                raise ValueError(
                    f"Resampled ALOHA chunk has only {dual_arm_chunk.shape[0]} actions, "
                    f"but open_loop_horizon is {self.open_loop_horizon}"
                )
            self._set_chunk(env_id, self._add_lift_axis(dual_arm_chunk, extracted))

        return {
            "action": self._next_action(env_id),
            "viz": self._build_visualization(extracted),
        }

    @classmethod
    def _add_lift_axis(cls, dual_arm_chunk: np.ndarray, extracted_obs: dict) -> np.ndarray:
        lift_position = np.asarray(extracted_obs["lift_joint_pos"], dtype=np.float32).reshape(-1)
        if lift_position.size != 1:
            raise ValueError(f"Expected one Lift2 lift joint, got {lift_position.size}")

        expanded = np.empty((dual_arm_chunk.shape[0], cls.LIFT2_ACTION_DIM), dtype=np.float32)
        expanded[:, 0] = lift_position[0]
        expanded[:, 1:] = dual_arm_chunk
        return expanded

    def _build_visualization(self, extracted_obs: dict) -> np.ndarray:
        images = [
            image_tools.resize_with_pad(extracted_obs[name], 224, 224)[..., :3]
            for name in ("exterior_image", "left_wrist_image", "right_wrist_image")
        ]
        return np.concatenate(images, axis=1)
