"""Project-owned Contact-GraspNet service for Lift2 grasp tools."""

from __future__ import annotations

import argparse
import asyncio
import base64
import contextlib
import functools
import io
import os
from pathlib import Path
import random
import sys
import time
import logging
from typing import Any

import numpy as np
from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel
from scipy.spatial.transform import Rotation

from .common import health_payload


class PlanRequest(BaseModel):
    depth_base64: str
    cam_K_base64: str
    segmap_base64: str
    segmap_id: int
    local_regions: bool = True
    filter_grasps: bool = True
    skip_border_objects: bool = False
    z_range: list[float] | None = None
    forward_passes: int = 2
    max_retries: int = 10
    rng_seed: int = 0


def _encode_array(array: np.ndarray) -> str:
    buffer = io.BytesIO()
    np.save(buffer, np.asarray(array))
    return base64.b64encode(buffer.getvalue()).decode("ascii")


def _decode_array(value: str) -> np.ndarray:
    try:
        return np.load(
            io.BytesIO(base64.b64decode(value)), allow_pickle=False
        )
    except Exception as error:
        raise HTTPException(status_code=400, detail=f"Invalid numpy data: {error}")


def _sample_viewpoint(target: np.ndarray, extent: float = 0.25):
    position = np.random.uniform(-extent, extent, 3)
    z_axis = np.asarray(target, dtype=np.float64) - position
    z_axis /= np.linalg.norm(z_axis)
    down = np.array([0.0, 1.0, 0.0])
    y_axis = down - np.dot(down, z_axis) * z_axis
    if np.linalg.norm(y_axis) < 1.0e-6:
        y_axis = np.array([1.0, 0.0, 0.0])
        y_axis -= np.dot(y_axis, z_axis) * z_axis
    y_axis /= np.linalg.norm(y_axis)
    x_axis = np.cross(y_axis, z_axis)
    rotation = np.column_stack((x_axis, y_axis, z_axis))
    quaternion_xyzw = Rotation.from_matrix(rotation).as_quat()
    quaternion_wxyz = np.roll(quaternion_xyzw, 1)
    return position, quaternion_wxyz


def _pose_matrix(position: np.ndarray, quaternion_wxyz: np.ndarray) -> np.ndarray:
    result = np.eye(4, dtype=np.float64)
    result[:3, :3] = Rotation.from_quat(np.roll(quaternion_wxyz, -1)).as_matrix()
    result[:3, 3] = position
    return result


@contextlib.contextmanager
def _request_rng(seed: int):
    """Make one serialized inference reproducible without leaking RNG state."""

    import torch

    numpy_state = np.random.get_state()
    python_state = random.getstate()
    cuda_devices = [torch.cuda.current_device()] if torch.cuda.is_available() else []
    try:
        np.random.seed(int(seed))
        random.seed(int(seed))
        with torch.random.fork_rng(devices=cuda_devices):
            torch.manual_seed(int(seed))
            if cuda_devices:
                torch.cuda.manual_seed(int(seed))
            yield
    finally:
        np.random.set_state(numpy_state)
        random.setstate(python_state)


def _predict(estimator: Any, request: PlanRequest) -> tuple[np.ndarray, ...]:
    with _request_rng(request.rng_seed):
        return _predict_deterministic(estimator, request)


def _predict_deterministic(
    estimator: Any, request: PlanRequest
) -> tuple[np.ndarray, ...]:
    depth = _decode_array(request.depth_base64)
    intrinsics = _decode_array(request.cam_K_base64)
    segmap = _decode_array(request.segmap_base64)
    segment_id = request.segmap_id
    full, segments, _ = estimator.extract_point_clouds(
        depth,
        intrinsics,
        segmap=segmap,
        segmap_id=segment_id,
        skip_border_objects=request.skip_border_objects,
        z_range=request.z_range or [0.2, 2.0],
    )

    def infer(full_points, segment_points):
        return estimator.predict_scene_grasps(
            full_points,
            pc_segments={segment_id: segment_points},
            local_regions=request.local_regions,
            filter_grasps=request.filter_grasps,
            forward_passes=request.forward_passes,
        )

    segment = segments.get(segment_id, np.empty((0, 3)))
    grasps, scores, contacts, _ = infer(full, segment)
    selected_grasps = np.asarray(grasps.get(segment_id, []))
    selected_scores = np.asarray(scores.get(segment_id, []))
    selected_contacts = np.asarray(contacts.get(segment_id, []))
    if len(selected_grasps) or not request.max_retries or not len(full):
        return selected_grasps, selected_scores, selected_contacts
    centroid = np.mean(segment if len(segment) else full, axis=0)
    full_h = np.column_stack((full, np.ones(len(full))))
    segment_h = np.column_stack((segment, np.ones(len(segment))))
    for _ in range(request.max_retries):
        if len(selected_grasps):
            break
        position, quaternion = _sample_viewpoint(centroid)
        camera_from_world = np.linalg.inv(_pose_matrix(position, quaternion))
        full_camera = (camera_from_world @ full_h.T).T[:, :3]
        segment_camera = (camera_from_world @ segment_h.T).T[:, :3]
        candidate_grasps, candidate_scores, candidate_contacts, _ = infer(
            full_camera, segment_camera
        )
        camera_grasps = np.asarray(candidate_grasps.get(segment_id, []))
        if not len(camera_grasps):
            continue
        world_from_camera = np.linalg.inv(camera_from_world)
        selected_grasps = world_from_camera @ camera_grasps
        selected_scores = np.asarray(candidate_scores[segment_id])
        points_h = np.column_stack(
            (np.asarray(candidate_contacts[segment_id]), np.ones(len(camera_grasps)))
        )
        selected_contacts = (world_from_camera @ points_h.T).T[:, :3]
    return selected_grasps, selected_scores, selected_contacts


def create_app(estimator: Any, *, model_revision: str) -> FastAPI:
    app = FastAPI()
    semaphore = asyncio.Semaphore(1)

    @app.get("/health")
    async def health():
        return health_payload(model_revision)

    @app.post("/plan")
    async def plan(request: PlanRequest, connection: Request):
        queued = time.perf_counter()
        try:
            async with semaphore:
                if await connection.is_disconnected():
                    raise HTTPException(status_code=499, detail="Client disconnected while queued")
                started = time.perf_counter()
                loop = asyncio.get_running_loop()
                grasps, scores, contacts = await loop.run_in_executor(
                    None, functools.partial(_predict, estimator, request)
                )
        except HTTPException:
            raise
        except Exception as error:
            raise HTTPException(status_code=500, detail=f"Grasp planning failed: {error}")
        finished = time.perf_counter()
        logging.getLogger("uvicorn.error").info(
            "GraspNet queue=%.3fs inference=%.3fs grasps=%d",
            started - queued, finished - started, len(grasps))
        return {
            "queue_s": started - queued,
            "prediction_s": finished - started,
            "grasps_base64": _encode_array(grasps),
            "scores_base64": _encode_array(scores),
            "contact_pts_base64": _encode_array(contacts),
        }

    return app


def _load_config(checkpoint_root: Path) -> dict[str, Any]:
    import yaml

    config_path = checkpoint_root / "config.yaml"
    if not config_path.is_file():
        raise FileNotFoundError(f"Contact-GraspNet config not found: {config_path}")
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    config["DATA"]["classes"] = None
    return config


def _load_estimator(vendor_root: Path, device: str):
    import torch

    if not vendor_root.is_dir():
        raise FileNotFoundError(
            "CONTACT_GRASPNET_ROOT must point to a Contact-GraspNet checkout: "
            f"{vendor_root}"
        )
    pointnet = vendor_root / "Pointnet_Pointnet2_pytorch"
    for path in (pointnet, vendor_root):
        if str(path) not in sys.path:
            sys.path.insert(0, str(path))
    from contact_graspnet_pytorch.checkpoints import CheckpointIO
    from contact_graspnet_pytorch.contact_grasp_estimator import GraspEstimator

    if "cuda" in device:
        torch.cuda.set_device(int(device.split(":")[-1]) if ":" in device else 0)
    checkpoint_root = vendor_root / "checkpoints" / "contact_graspnet"
    weights = checkpoint_root / "checkpoints" / "model.pt"
    if not weights.is_file():
        raise FileNotFoundError(f"Contact-GraspNet weights not found: {weights}")
    estimator = GraspEstimator(_load_config(checkpoint_root))
    CheckpointIO(checkpoint_dir=str(weights.parent), model=estimator.model).load(
        weights.name
    )
    return estimator


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8115)
    parser.add_argument("--device", default="cuda")
    parser.add_argument("--model-revision", default="contact-graspnet-pytorch")
    parser.add_argument(
        "--vendor-root", default=os.environ.get("CONTACT_GRASPNET_ROOT")
    )
    args = parser.parse_args()
    if not args.vendor_root:
        parser.error("--vendor-root or CONTACT_GRASPNET_ROOT is required")
    import uvicorn

    estimator = _load_estimator(Path(args.vendor_root).expanduser().resolve(), args.device)
    uvicorn.run(
        create_app(estimator, model_revision=args.model_revision),
        host=args.host,
        port=args.port,
    )


if __name__ == "__main__":
    main()
