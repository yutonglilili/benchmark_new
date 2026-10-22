from __future__ import annotations

import base64
import io
from collections.abc import Sequence
from typing import Any

import numpy as np
import requests
from PIL import Image

from ..contracts import ServiceHandle


def _encode_image(image: np.ndarray | Image.Image) -> str:
    if isinstance(image, np.ndarray):
        array = (
            np.clip(image, 0, 255).astype(np.uint8)
            if image.dtype != np.uint8
            else image
        )
        image = Image.fromarray(array).convert("RGB")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return base64.b64encode(buffer.getvalue()).decode("ascii")


class Sam3Client:
    def __init__(self, handle: ServiceHandle, session: requests.Session | None = None):
        self.handle = handle
        self.session = session or requests.Session()

    def segment_text(
        self,
        image: np.ndarray | Image.Image,
        text_prompt: str,
        box_prompt: Sequence[float] | None = None,
    ) -> list[dict[str, Any]]:
        del box_prompt
        try:
            response = self.session.post(
                f"{self.handle.base_url}/segment",
                # Robot actions leave the connection idle across the server's
                # keep-alive deadline. Do not reuse that closing connection.
                headers={"Connection": "close"},
                json={
                    "image_base64": _encode_image(image),
                    "text_prompt": text_prompt,
                },
                timeout=self.handle.request_timeout_s,
            )
            response.raise_for_status()
            data = response.json()["results"]
        except requests.RequestException as error:
            raise RuntimeError(
                f"Failed to communicate with SAM3 service at "
                f"{self.handle.base_url}: {error}"
            ) from error
        except (KeyError, TypeError, ValueError) as error:
            raise RuntimeError(
                f"SAM3 service returned an invalid text-segmentation response: {error}"
            ) from error
        return [
            {
                "mask": np.frombuffer(
                    base64.b64decode(item["mask_base64"]), dtype=np.uint8
                )
                .reshape(tuple(item["shape"]))
                .astype(bool),
                "box": item["box"],
                "score": item["score"],
                "label": item["label"],
            }
            for item in data
        ]

    def segment_point(
        self, image: np.ndarray | Image.Image, point_coords: tuple[float, float]
    ) -> list[dict[str, Any]]:
        try:
            response = self.session.post(
                f"{self.handle.base_url}/segment_point",
                headers={"Connection": "close"},
                json={
                    "image_base64": _encode_image(image),
                    "point_coords": point_coords,
                },
                timeout=self.handle.request_timeout_s,
            )
            response.raise_for_status()
            data = response.json()
        except Exception as error:
            raise RuntimeError(
                f"Failed to communicate with SAM3 service at "
                f"{self.handle.base_url}: {error}"
            ) from error
        shape = tuple(data.get("masks_shape", (0, 0, 0)))
        raw = base64.b64decode(data.get("masks_base64", ""))
        masks = np.frombuffer(raw, dtype=np.dtype(data.get("masks_dtype", "float32")))
        masks = masks.reshape(shape).astype(bool)
        return [
            {"mask": mask, "score": score}
            for mask, score in zip(masks, data.get("scores", []), strict=True)
        ]
