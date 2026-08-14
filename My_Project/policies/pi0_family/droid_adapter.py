# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

import logging

import numpy as np

from robolab.core.utils import image_utils as image_tools
from robolab.eval.inference_client import InferenceClient
from robolab.inference.websocket_policy import WebsocketPolicyClient

logger = logging.getLogger(__name__)


class Pi0DroidLift2Agent(InferenceClient):
    """Lift2 adapter for OpenPI pi0-family DROID joint-position servers.

    The remote server contract stays unchanged:
    - exterior image
    - wrist image
    - 7D arm joint positions
    - 1D gripper position

    We map those requests onto Lift2 observations, then adapt the returned
    DROID-style 8D action chunk to Lift2's 15D joint-position action space:
    [lift, left_arm(6), left_gripper, right_arm(6), right_gripper].

    DROID has a 7-DoF arm while Lift2 has a 6-DoF arm.  The compatibility
    adapter maps the first six DROID arm joints to Lift2 and drops the seventh.
    """

    DEFAULT_HORIZONS: dict[str, int] = {
        "pi0": 10,
        "pi0_fast": 10,
        "paligemma": 10,
        "paligemma_fast": 10,
        "pi05": 15,
    }
    DROID_ARM_DOF: int = 7
    DROID_ACTION_DIM: int = 8
    LIFT2_ARM_DOF: int = 6
    LIFT2_ACTION_DIM: int = 15

    def __init__(
        self,
        remote_host: str = "localhost",
        remote_port: int = 8000,
        open_loop_horizon: int | None = None,
        remote_uri: str | None = None,
        policy_variant: str = "pi05",
    ) -> None:
        super().__init__()
        if open_loop_horizon is None:
            try:
                open_loop_horizon = self.DEFAULT_HORIZONS[policy_variant]
            except KeyError as error:
                supported = ", ".join(sorted(self.DEFAULT_HORIZONS))
                raise ValueError(
                    f"Unsupported pi0-family variant {policy_variant!r}; expected one of: {supported}"
                ) from error
        if open_loop_horizon <= 0:
            raise ValueError(f"open_loop_horizon must be positive, got {open_loop_horizon}")
        self.open_loop_horizon = int(open_loop_horizon)
        self.policy_variant = policy_variant
        self._remote_uri = remote_uri
        self._remote_host = remote_host
        self._remote_port = remote_port
        self._display = remote_uri if remote_uri is not None else f"{remote_host}:{remote_port}"

        print(f"[{self.__class__.__name__}] Awaiting for server on {self._display} to be ready...")
        self.client = self._connect()
        print(f"[{self.__class__.__name__}] Connected to {self._display}.")

    def _connect(self):
        if self._remote_uri is not None:
            return WebsocketPolicyClient(self._remote_uri, port=None)
        return WebsocketPolicyClient(self._remote_host, self._remote_port)

    def close(self) -> None:
        self.client.close()

    def _infer_with_retry(self, request: dict, max_retries: int = 3) -> dict:
        import websockets.exceptions

        for attempt in range(max_retries):
            try:
                return self.client.infer(request)
            except (
                websockets.exceptions.ConnectionClosedError,
                websockets.exceptions.ConnectionClosedOK,
                OSError,
            ) as e:
                if attempt + 1 >= max_retries:
                    raise
                logger.warning(
                    "[%s] Connection lost (%s), reconnecting (attempt %d/%d)...",
                    self.__class__.__name__, e, attempt + 1, max_retries,
                )
                self.client = self._connect()
                self._chunks.clear()
                self._counters.clear()

    def _extract_observation(self, raw_obs: dict, *, env_id: int = 0) -> dict:
        exterior_image = raw_obs["viewport_cam"]["over_shoulder_left_camera"][env_id].clone().detach().cpu().numpy()
        wrist_image = raw_obs["image_obs"]["left_wrist_camera"][env_id].clone().detach().cpu().numpy()

        robot_state = raw_obs["proprio_obs"]
        lift_joint_pos = robot_state["lift_joint_pos"][env_id].clone().detach().cpu().numpy()
        left_arm_joint_pos = robot_state["left_arm_joint_pos"][env_id].clone().detach().cpu().numpy()
        left_gripper_pos = robot_state["left_gripper_pos"][env_id].clone().detach().cpu().numpy()
        right_arm_joint_pos = robot_state["right_arm_joint_pos"][env_id].clone().detach().cpu().numpy()
        right_gripper_pos = robot_state["right_gripper_pos"][env_id].clone().detach().cpu().numpy()

        return {
            "exterior_image": exterior_image,
            "wrist_image": wrist_image,
            "lift_joint_pos": lift_joint_pos,
            "left_arm_joint_pos": left_arm_joint_pos,
            "left_gripper_pos": left_gripper_pos,
            "right_arm_joint_pos": right_arm_joint_pos,
            "right_gripper_pos": right_gripper_pos,
        }

    def _pack_request(self, extracted_obs: dict, instruction: str) -> dict:
        return {
            "observation/exterior_image_1_left": image_tools.resize_with_pad(
                extracted_obs["exterior_image"], 224, 224
            ),
            "observation/wrist_image_left": image_tools.resize_with_pad(
                extracted_obs["wrist_image"], 224, 224
            ),
            "observation/joint_position": self._lift2_arm_to_droid(
                extracted_obs["left_arm_joint_pos"]
            ),
            "observation/gripper_position": self._single_gripper_position(
                extracted_obs["left_gripper_pos"], name="left_gripper_pos"
            ),
            "prompt": instruction,
        }

    @classmethod
    def _lift2_arm_to_droid(cls, value: np.ndarray) -> np.ndarray:
        """Map Lift2's 6-DoF arm state into the server's 7-DoF DROID state."""

        lift2 = np.asarray(value, dtype=np.float32).reshape(-1)
        if lift2.size != cls.LIFT2_ARM_DOF:
            raise ValueError(
                f"Expected {cls.LIFT2_ARM_DOF} Lift2 arm joints, got {lift2.size}"
            )
        droid = np.zeros(cls.DROID_ARM_DOF, dtype=np.float32)
        droid[: cls.LIFT2_ARM_DOF] = lift2
        return droid

    @staticmethod
    def _single_gripper_position(value: np.ndarray, *, name: str) -> np.ndarray:
        """Collapse Lift2's two coupled finger joints to one gripper value."""
        position = np.asarray(value, dtype=np.float32).reshape(-1)
        if position.size == 0:
            raise ValueError(f"Expected at least one value for {name}")
        return np.asarray([position.mean()], dtype=np.float32)

    def _query_server(self, request: dict) -> dict:
        return self._infer_with_retry(request)

    def _unpack_response(self, response: dict) -> np.ndarray:
        return np.asarray(response["actions"], dtype=np.float32)

    def _postprocess_chunk(self, chunk: np.ndarray) -> np.ndarray:
        chunk = np.asarray(chunk, dtype=np.float32)
        if chunk.ndim != 2 or chunk.shape[1] != self.DROID_ACTION_DIM:
            raise ValueError(
                f"Expected pi0-family action chunk with shape (H, {self.DROID_ACTION_DIM}), got {chunk.shape}"
            )
        return chunk

    def infer(self, obs, instruction: str, *, env_id: int = 0) -> dict:
        extracted = self._extract_observation(obs, env_id=env_id)

        if self._needs_refresh(env_id):
            request = self._pack_request(extracted, instruction)
            response = self._query_server(request)
            chunk = self._unpack_response(response)
            chunk = self._postprocess_chunk(chunk)
            if self.open_loop_horizon > chunk.shape[0]:
                raise ValueError(
                    f"Model returned {chunk.shape[0]} actions, but open_loop_horizon is "
                    f"{self.open_loop_horizon}"
                )
            expanded_chunk = self._expand_chunk_for_lift2(chunk, extracted)
            self._set_chunk(env_id, expanded_chunk)

        action = self._next_action(env_id)
        viz = self._build_visualization(extracted)
        return {"action": action, "viz": viz}

    def _expand_chunk_for_lift2(self, chunk: np.ndarray, extracted_obs: dict) -> np.ndarray:
        horizon = chunk.shape[0]
        expanded = np.zeros((horizon, self.LIFT2_ACTION_DIM), dtype=np.float32)

        lift_position = np.asarray(extracted_obs["lift_joint_pos"], dtype=np.float32).reshape(-1)
        right_arm_position = np.asarray(extracted_obs["right_arm_joint_pos"], dtype=np.float32).reshape(-1)
        if lift_position.size != 1:
            raise ValueError(f"Expected one Lift2 lift joint, got {lift_position.size}")
        if right_arm_position.size != self.LIFT2_ARM_DOF:
            raise ValueError(
                f"Expected {self.LIFT2_ARM_DOF} Lift2 right-arm joints, got {right_arm_position.size}"
            )
        right_gripper_position = self._single_gripper_position(
            extracted_obs["right_gripper_pos"], name="right_gripper_pos"
        )

        expanded[:, 0:1] = lift_position.reshape(1, 1)
        expanded[:, 1:7] = chunk[:, : self.LIFT2_ARM_DOF]
        expanded[:, 7:8] = (chunk[:, 7:8] > 0.5).astype(np.float32)
        expanded[:, 8:14] = right_arm_position.reshape(1, self.LIFT2_ARM_DOF)
        expanded[:, 14:15] = right_gripper_position.reshape(1, 1)

        return expanded

    def _build_visualization(self, extracted_obs: dict) -> np.ndarray:
        img1 = image_tools.resize_with_pad(extracted_obs["exterior_image"], 224, 224)
        img2 = image_tools.resize_with_pad(extracted_obs["wrist_image"], 224, 224)
        return np.concatenate([img1, img2], axis=1)
