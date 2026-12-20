from __future__ import annotations

import base64
import io
import time

import numpy as np
import requests

from ..contracts import ServiceHandle


def _encode_array(array: np.ndarray) -> str:
    buffer = io.BytesIO()
    np.save(buffer, array)
    return base64.b64encode(buffer.getvalue()).decode("ascii")


def _decode_array(value: str) -> np.ndarray:
    return np.load(io.BytesIO(base64.b64decode(value)), allow_pickle=False)


class ContactGraspNetClient:
    def __init__(self, handle: ServiceHandle, session: requests.Session | None = None):
        self.handle = handle
        self.session = session or requests.Session()

    def plan(
        self,
        depth: np.ndarray,
        cam_K: np.ndarray,
        segmap: np.ndarray,
        segmap_id: int,
        local_regions: bool = True,
        filter_grasps: bool = True,
        skip_border_objects: bool = False,
        z_range: list[float] | None = None,
        forward_passes: int = 2,
        max_retries: int = 10,
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        self.last_timing = {}
        payload = {
            "depth_base64": _encode_array(depth),
            "cam_K_base64": _encode_array(cam_K),
            "segmap_base64": _encode_array(segmap),
            "segmap_id": segmap_id,
            "local_regions": local_regions,
            "filter_grasps": filter_grasps,
            "skip_border_objects": skip_border_objects,
            "z_range": [0.2, 2.0] if z_range is None else z_range,
            "forward_passes": forward_passes,
            "max_retries": max_retries,
            # The service is serialized and snapshots/restores global RNG
            # state, so repeated calls on the same observation return the same
            # ordered candidates without perturbing other model code.
            "rng_seed": 0,
        }
        try:
            started = time.perf_counter()
            response = self.session.post(
                f"{self.handle.base_url}/plan",
                json=payload,
                timeout=self.handle.request_timeout_s,
            )
            response.raise_for_status()
            self.last_timing["http_s"] = time.perf_counter() - started
            data = response.json()
            for field in ("queue_s", "prediction_s"):
                if field in data:
                    self.last_timing[field] = float(data[field])
        except requests.RequestException as error:
            raise RuntimeError(
                f"Failed to communicate with GraspNet service at "
                f"{self.handle.base_url}: {error}"
            ) from error
        return (
            _decode_array(data["grasps_base64"]),
            _decode_array(data["scores_base64"]),
            _decode_array(data["contact_pts_base64"]),
        )
