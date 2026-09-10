"""SAM3 text/point segmentation service owned by My_Project."""

from __future__ import annotations

import argparse
import asyncio
import base64
import functools
import io
from typing import Any

import numpy as np
from fastapi import FastAPI, HTTPException
from PIL import Image
from pydantic import BaseModel
from starlette.middleware.gzip import GZipMiddleware

from .common import health_payload


TEXT_SCORE_THRESHOLD = 0.05
TEXT_TOP_K = 10
GZIP_MINIMUM_SIZE = 1024
GZIP_COMPRESS_LEVEL = 6


class SegmentRequest(BaseModel):
    image_base64: str
    text_prompt: str


class PointPromptRequest(BaseModel):
    image_base64: str
    point_coords: list[float]


def _decode_image(value: str) -> Image.Image:
    try:
        return Image.open(io.BytesIO(base64.b64decode(value))).convert("RGB")
    except Exception as error:
        raise HTTPException(status_code=400, detail=f"Invalid image data: {error}")


def _numpy(value: Any) -> np.ndarray:
    if hasattr(value, "detach"):
        value = value.detach()
    if hasattr(value, "float") and str(getattr(value, "dtype", "")) == "torch.bfloat16":
        value = value.float()
    if hasattr(value, "cpu"):
        value = value.cpu()
    return np.asarray(value)


def _select_text_candidates(
    masks: np.ndarray,
    boxes: np.ndarray,
    scores: np.ndarray,
) -> list[tuple[np.ndarray, np.ndarray, float]]:
    candidates = [
        (mask, box, float(score))
        for mask, box, score in zip(masks, boxes, scores, strict=True)
    ]
    candidates.sort(
        key=lambda item: item[2] if np.isfinite(item[2]) else -np.inf,
        reverse=True,
    )
    selected = [item for item in candidates if item[2] > TEXT_SCORE_THRESHOLD]
    if not selected and candidates:
        selected = candidates[:1]
    return selected[:TEXT_TOP_K]


def create_app(
    model: Any,
    processor: Any,
    *,
    device: str,
    model_revision: str,
) -> FastAPI:
    app = FastAPI()
    app.add_middleware(
        GZipMiddleware,
        minimum_size=GZIP_MINIMUM_SIZE,
        compresslevel=GZIP_COMPRESS_LEVEL,
    )
    semaphore = asyncio.Semaphore(1)

    async def gpu_call(function, *args):
        async with semaphore:
            loop = asyncio.get_running_loop()
            return await loop.run_in_executor(None, functools.partial(function, *args))

    @app.get("/health")
    async def health():
        return health_payload(model_revision)

    def segment_text(image: Image.Image, prompt: str):
        import torch

        device_type = "cuda" if "cuda" in device else "cpu"
        with torch.autocast(device_type, dtype=torch.bfloat16, enabled=device_type == "cuda"):
            state = processor.set_image(image)
            output = processor.set_text_prompt(state=state, prompt=prompt)
        masks = _numpy(output.get("masks"))
        boxes = _numpy(output.get("boxes"))
        scores = _numpy(output.get("scores"))
        if masks.size == 0 or boxes.size == 0:
            return {"results": []}
        if masks.ndim == 4 and masks.shape[1] == 1:
            masks = masks[:, 0]
        results = []
        for mask, box, score in _select_text_candidates(masks, boxes, scores):
            binary = np.asarray(mask) > 0
            results.append(
                {
                    "mask_base64": base64.b64encode(
                        binary.astype(np.uint8).tobytes()
                    ).decode("ascii"),
                    "shape": list(binary.shape),
                    "box": np.asarray(box).astype(float).tolist(),
                    "score": score,
                    "label": prompt,
                }
            )
        return {"results": results}

    @app.post("/segment")
    async def segment(request: SegmentRequest):
        try:
            return await gpu_call(
                segment_text, _decode_image(request.image_base64), request.text_prompt
            )
        except HTTPException:
            raise
        except Exception as error:
            raise HTTPException(status_code=500, detail=f"Inference failed: {error}")

    def segment_point(image: Image.Image, coordinates: list[float]):
        import torch

        if len(coordinates) != 2:
            raise ValueError("point_coords must contain exactly [x, y]")
        device_type = "cuda" if "cuda" in device else "cpu"
        with torch.autocast(device_type, dtype=torch.bfloat16, enabled=device_type == "cuda"):
            state = processor.set_image(image)
            masks, scores, _ = model.predict_inst(
                state,
                point_coords=np.asarray([coordinates], dtype=np.float32),
                point_labels=np.asarray([1], dtype=np.int64),
                multimask_output=True,
            )
        masks = _numpy(masks)
        scores = _numpy(scores)
        order = np.argsort(scores)[::-1]
        masks = np.ascontiguousarray(masks[order])
        scores = scores[order]
        return {
            "scores": scores.astype(float).tolist(),
            "masks_base64": base64.b64encode(masks.tobytes()).decode("ascii"),
            "masks_shape": list(masks.shape),
            "masks_dtype": str(masks.dtype),
        }

    @app.post("/segment_point")
    async def point(request: PointPromptRequest):
        if getattr(model, "inst_interactive_predictor", None) is None:
            raise HTTPException(status_code=503, detail="Point prompting is unavailable")
        try:
            return await gpu_call(
                segment_point,
                _decode_image(request.image_base64),
                request.point_coords,
            )
        except HTTPException:
            raise
        except Exception as error:
            raise HTTPException(status_code=500, detail=f"Inference failed: {error}")

    return app


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8114)
    parser.add_argument("--device", default="cuda")
    parser.add_argument("--model-revision", default="sam3-default")
    args = parser.parse_args()

    import torch
    import uvicorn
    from sam3.model.sam3_image_processor import Sam3Processor
    from sam3.model_builder import build_sam3_image_model

    if "cuda" in args.device:
        device_index = int(args.device.split(":")[-1]) if ":" in args.device else 0
        torch.cuda.set_device(device_index)
        torch.backends.cuda.matmul.allow_tf32 = True
        torch.backends.cudnn.allow_tf32 = True
    model = build_sam3_image_model(enable_inst_interactivity=True).to(args.device)
    processor = Sam3Processor(model, device=args.device, confidence_threshold=0.0)
    uvicorn.run(
        create_app(
            model,
            processor,
            device=args.device,
            model_revision=args.model_revision,
        ),
        host=args.host,
        port=args.port,
    )


if __name__ == "__main__":
    main()
