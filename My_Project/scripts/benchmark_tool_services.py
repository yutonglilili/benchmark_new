#!/usr/bin/env python3
"""Measure the model-service portion of the Lift2 Tool API pipeline.

The probe reuses RGB/depth artifacts from a completed Isaac trial.  It does
not start Isaac Sim or call an LLM.  Requests match the project SAM3,
Contact-GraspNet, and Molmo client protocols, while retaining timing details
that the normal clients intentionally hide.
"""

from __future__ import annotations

import argparse
import base64
from datetime import datetime, timezone
import io
import json
import os
from pathlib import Path
import socket
import statistics
import sys
import time
from typing import Any
from urllib.parse import urlparse

import numpy as np
from PIL import Image
import requests


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SERVICE_CONFIG = PROJECT_ROOT / "configs/agent_tools/services_remote_models.yaml"
DEFAULT_ARTIFACT_ROOT = (
    PROJECT_ROOT
    / "outputs/aspire_two_task_evo_smoke_gpt-5.5_20260907-163907"
    / "tasks/apple_plate/development/seed_01/attempts/attempt_001/oracle/run"
)
NETWORK_ENV_KEYS = (
    "REMOTE_HOST",
    "SAM3_PORT",
    "MOLMO_PORT",
    "CONTACT_GRASPNET_PORT",
    "SAM3_BASE_URL",
    "MOLMO_BASE_URL",
    "CONTACT_GRASPNET_BASE_URL",
    "MOLMO_MODEL",
)


def _read_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        name = name.strip()
        if name.startswith("export "):
            name = name[7:].strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[name] = value
    return values


def _apply_network_env(path: Path) -> None:
    values = _read_env_file(path)
    for name in NETWORK_ENV_KEYS:
        if name not in os.environ and values.get(name):
            os.environ[name] = values[name]


def _default_artifacts() -> tuple[Path, Path, Path]:
    rgb = DEFAULT_ARTIFACT_ROOT / "object_pose_debug/object_pose_000_apple_rgb.png"
    depth = next(
        iter(sorted(DEFAULT_ARTIFACT_ROOT.glob("trial_*/keyframes/step_000_depth_env.npy"))),
        Path(),
    )
    env_cfg = DEFAULT_ARTIFACT_ROOT / "env_cfg.json"
    if rgb.is_file() and depth.is_file() and env_cfg.is_file():
        return rgb, depth, env_cfg

    candidates = sorted(
        (PROJECT_ROOT / "outputs").glob(
            "**/development/seed_01/attempts/attempt_*/oracle/run/"
            "object_pose_debug/object_pose_000_apple_rgb.png"
        ),
        key=lambda item: item.stat().st_mtime,
        reverse=True,
    )
    if not candidates:
        return rgb, depth, env_cfg
    rgb = candidates[0]
    run_dir = rgb.parents[1]
    depth = next(iter(sorted(run_dir.glob("trial_*/keyframes/step_000_depth_env.npy"))), Path())
    return rgb, depth, run_dir / "env_cfg.json"


def _percentile_summary(values: list[float]) -> dict[str, float] | None:
    if not values:
        return None
    ordered = sorted(values)
    p95_index = min(len(ordered) - 1, int(0.95 * len(ordered)))
    return {
        "min_s": min(values),
        "median_s": statistics.median(values),
        "p95_s": ordered[p95_index],
        "max_s": max(values),
    }


def _socket_probe(url: str, repeats: int, timeout_s: float) -> dict[str, Any]:
    parsed = urlparse(url)
    host = parsed.hostname
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    result: dict[str, Any] = {"host": host, "port": port, "attempts": []}
    if host is None:
        result["error"] = f"URL has no host: {url}"
        return result

    started = time.perf_counter()
    try:
        addresses = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as error:
        result["dns_s"] = time.perf_counter() - started
        result["error"] = f"{type(error).__name__}: {error}"
        return result
    result["dns_s"] = time.perf_counter() - started
    result["resolved_addresses"] = sorted({entry[4][0] for entry in addresses})

    for index in range(repeats):
        attempt_started = time.perf_counter()
        try:
            with socket.create_connection((host, port), timeout=timeout_s):
                result["attempts"].append(
                    {
                        "index": index + 1,
                        "ok": True,
                        "connect_s": time.perf_counter() - attempt_started,
                    }
                )
        except OSError as error:
            result["attempts"].append(
                {
                    "index": index + 1,
                    "ok": False,
                    "total_s": time.perf_counter() - attempt_started,
                    "error": f"{type(error).__name__}: {error}",
                }
            )
    result["connect_summary"] = _percentile_summary(
        [item["connect_s"] for item in result["attempts"] if item["ok"]]
    )
    return result


def _timed_request(
    session: requests.Session,
    method: str,
    url: str,
    *,
    timeout_s: float,
    payload: dict[str, Any] | None = None,
    expected_status: int | None = 200,
) -> tuple[dict[str, Any], requests.Response | None]:
    prepared_started = time.perf_counter()
    body = None
    headers = None
    if payload is not None:
        body = json.dumps(payload, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
        headers = {"Content-Type": "application/json"}
    request = requests.Request(method, url, data=body, headers=headers)
    prepared = session.prepare_request(request)
    prepare_s = time.perf_counter() - prepared_started
    result: dict[str, Any] = {
        "url": url,
        "request_bytes": len(prepared.body or b""),
        "prepare_s": prepare_s,
    }
    started = time.perf_counter()
    try:
        response = session.send(prepared, timeout=timeout_s)
        result.update(
            {
                "ok": expected_status is None or response.status_code == expected_status,
                "status_code": response.status_code,
                "ttfb_s": response.elapsed.total_seconds(),
                "send_and_download_s": time.perf_counter() - started,
                "response_bytes": len(response.content),
            }
        )
        if expected_status is not None and response.status_code != expected_status:
            result["error"] = (
                f"expected HTTP {expected_status}, got HTTP {response.status_code}: "
                f"{response.text[:300]}"
            )
        return result, response
    except requests.RequestException as error:
        result.update(
            {
                "ok": False,
                "total_s": time.perf_counter() - started,
                "error": f"{type(error).__name__}: {error}",
            }
        )
        return result, None


def _session(*, trust_environment: bool) -> requests.Session:
    session = requests.Session()
    session.trust_env = trust_environment
    return session


def _health_probe(
    base_url: str,
    health_path: str,
    repeats: int,
    timeout_s: float,
    *,
    trust_environment: bool,
) -> dict[str, Any]:
    health_url = f"{base_url.rstrip('/')}/{health_path.lstrip('/')}"
    session = _session(trust_environment=trust_environment)
    attempts = []
    try:
        for _ in range(repeats):
            item, _ = _timed_request(
                session, "GET", health_url, timeout_s=timeout_s, expected_status=200
            )
            attempts.append(item)
    finally:
        session.close()
    return {
        "transport": "environment" if trust_environment else "direct",
        "url": health_url,
        "attempts": attempts,
        "ttfb_summary": _percentile_summary(
            [item["ttfb_s"] for item in attempts if item["ok"]]
        ),
        "total_summary": _percentile_summary(
            [item["send_and_download_s"] for item in attempts if item["ok"]]
        ),
    }


def _encode_png(image: Image.Image) -> tuple[str, dict[str, Any]]:
    started = time.perf_counter()
    buffer = io.BytesIO()
    image.convert("RGB").save(buffer, format="PNG")
    png = buffer.getvalue()
    png_s = time.perf_counter() - started
    started = time.perf_counter()
    encoded = base64.b64encode(png).decode("ascii")
    return encoded, {
        "png_bytes": len(png),
        "base64_bytes": len(encoded),
        "png_encode_s": png_s,
        "base64_encode_s": time.perf_counter() - started,
    }


def _decode_sam3(response: requests.Response) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    started = time.perf_counter()
    payload = response.json()
    json_s = time.perf_counter() - started
    started = time.perf_counter()
    decoded = []
    for item in payload.get("results", []):
        mask = np.frombuffer(base64.b64decode(item["mask_base64"]), dtype=np.uint8)
        mask = mask.reshape(tuple(item["shape"])).astype(bool)
        decoded.append(
            {
                "mask": mask,
                "score": float(item.get("score", 0.0)),
                "box": item.get("box"),
                "label": item.get("label"),
            }
        )
    return decoded, {
        "json_decode_s": json_s,
        "mask_decode_s": time.perf_counter() - started,
        "detection_count": len(decoded),
        "scores": [item["score"] for item in decoded],
        "mask_pixel_counts": [int(item["mask"].sum()) for item in decoded],
    }


def _sam3_probe(
    base_url: str,
    image: Image.Image,
    prompt: str,
    repeats: int,
    timeout_s: float,
) -> tuple[dict[str, Any], np.ndarray | None]:
    image_base64, encoding = _encode_png(image)
    session = _session(trust_environment=False)
    upload_controls = []
    attempts = []
    best_mask = None
    try:
        # Omitting text_prompt produces HTTP 422 after FastAPI receives and
        # parses the full image payload, isolating transport from GPU work.
        for _ in range(repeats):
            item, _ = _timed_request(
                session,
                "POST",
                f"{base_url.rstrip('/')}/segment",
                timeout_s=timeout_s,
                payload={"image_base64": image_base64},
                expected_status=422,
            )
            upload_controls.append(item)

        for index in range(repeats):
            item, response = _timed_request(
                session,
                "POST",
                f"{base_url.rstrip('/')}/segment",
                timeout_s=timeout_s,
                payload={"image_base64": image_base64, "text_prompt": prompt},
            )
            item["index"] = index + 1
            if response is not None and item["ok"]:
                try:
                    detections, decode = _decode_sam3(response)
                    item["decode"] = decode
                    if detections:
                        candidate = max(detections, key=lambda value: value["score"])
                        if best_mask is None or candidate["score"] > best_mask[0]:
                            best_mask = (candidate["score"], candidate["mask"])
                except (KeyError, TypeError, ValueError, json.JSONDecodeError) as error:
                    item["ok"] = False
                    item["error"] = f"response decode failed: {type(error).__name__}: {error}"
            attempts.append(item)
    finally:
        session.close()
    return (
        {
            "encoding": encoding,
            "upload_control_attempts": upload_controls,
            "upload_control_summary": _percentile_summary(
                [item["ttfb_s"] for item in upload_controls if item["ok"]]
            ),
            "attempts": attempts,
            "inference_ttfb_summary": _percentile_summary(
                [item["ttfb_s"] for item in attempts if item["ok"]]
            ),
            "inference_total_summary": _percentile_summary(
                [item["send_and_download_s"] for item in attempts if item["ok"]]
            ),
        },
        None if best_mask is None else best_mask[1],
    )


def _encode_array(value: np.ndarray) -> tuple[str, float, int]:
    started = time.perf_counter()
    buffer = io.BytesIO()
    np.save(buffer, value)
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    return encoded, time.perf_counter() - started, len(encoded)


def _camera_intrinsics(env_cfg_path: Path, width: int, height: int) -> tuple[np.ndarray, dict[str, Any]]:
    source: dict[str, Any] = {
        "env_cfg": str(env_cfg_path),
        "method": "isaac_pinhole_config",
    }
    camera = None
    if env_cfg_path.is_file():
        payload = json.loads(env_cfg_path.read_text(encoding="utf-8"))
        camera = payload.get("scene", {}).get("head_camera")
    if isinstance(camera, dict):
        spawn = camera.get("spawn", {})
        focal_length = float(spawn["focal_length"])
        horizontal_aperture = float(spawn["horizontal_aperture"])
        vertical_aperture = float(spawn["vertical_aperture"])
        configured_width = int(camera.get("width", width))
        configured_height = int(camera.get("height", height))
        if (configured_width, configured_height) != (width, height):
            raise ValueError(
                "RGB dimensions do not match env_cfg head camera dimensions: "
                f"{(width, height)} != {(configured_width, configured_height)}"
            )
        fx = focal_length * width / horizontal_aperture
        fy = focal_length * height / vertical_aperture
        source.update(
            {
                "focal_length": focal_length,
                "horizontal_aperture": horizontal_aperture,
                "vertical_aperture": vertical_aperture,
            }
        )
    else:
        # Only used if an old artifact omitted env_cfg.  It is sufficient for
        # service latency probing but is explicitly identified in the report.
        fx = fy = float(max(width, height))
        source["method"] = "fallback"
    matrix = np.array(
        [[fx, 0.0, width / 2.0], [0.0, fy, height / 2.0], [0.0, 0.0, 1.0]],
        dtype=np.float64,
    )
    source["matrix"] = matrix.tolist()
    return matrix, source


def _contact_probe(
    base_url: str,
    depth: np.ndarray,
    intrinsics: np.ndarray,
    mask: np.ndarray,
    repeats: int,
    timeout_s: float,
    max_retries: int,
) -> dict[str, Any]:
    started = time.perf_counter()
    depth_encoded, depth_s, depth_bytes = _encode_array(depth)
    intrinsics_encoded, intrinsics_s, intrinsics_bytes = _encode_array(intrinsics)
    segmap_encoded, segmap_s, segmap_bytes = _encode_array(mask.astype(np.uint8))
    encoding = {
        "total_s": time.perf_counter() - started,
        "depth_s": depth_s,
        "intrinsics_s": intrinsics_s,
        "segmap_s": segmap_s,
        "depth_base64_bytes": depth_bytes,
        "intrinsics_base64_bytes": intrinsics_bytes,
        "segmap_base64_bytes": segmap_bytes,
    }
    payload = {
        "depth_base64": depth_encoded,
        "cam_K_base64": intrinsics_encoded,
        "segmap_base64": segmap_encoded,
        "segmap_id": 1,
        "local_regions": True,
        "filter_grasps": True,
        "skip_border_objects": False,
        "z_range": [0.2, 2.0],
        "forward_passes": 2,
        "max_retries": max_retries,
    }
    session = _session(trust_environment=False)
    attempts = []
    try:
        for index in range(repeats):
            item, response = _timed_request(
                session,
                "POST",
                f"{base_url.rstrip('/')}/plan",
                timeout_s=timeout_s,
                payload=payload,
            )
            item["index"] = index + 1
            if response is not None and item["ok"]:
                try:
                    started = time.perf_counter()
                    data = response.json()
                    arrays = {}
                    for name in ("grasps", "scores", "contact_pts"):
                        raw = base64.b64decode(data[f"{name}_base64"])
                        arrays[name] = np.load(io.BytesIO(raw), allow_pickle=False)
                    item["decode_s"] = time.perf_counter() - started
                    item["result_shapes"] = {
                        name: list(value.shape) for name, value in arrays.items()
                    }
                    item["candidate_count"] = int(len(arrays["scores"]))
                except (KeyError, TypeError, ValueError, json.JSONDecodeError) as error:
                    item["ok"] = False
                    item["error"] = f"response decode failed: {type(error).__name__}: {error}"
            attempts.append(item)
    finally:
        session.close()
    return {
        "encoding": encoding,
        "max_retries": max_retries,
        "attempts": attempts,
        "inference_ttfb_summary": _percentile_summary(
            [item["ttfb_s"] for item in attempts if item["ok"]]
        ),
        "inference_total_summary": _percentile_summary(
            [item["send_and_download_s"] for item in attempts if item["ok"]]
        ),
    }


def _molmo_probe(
    base_url: str,
    image: Image.Image,
    prompt: str,
    model: str,
    repeats: int,
    timeout_s: float,
) -> dict[str, Any]:
    encoded, encoding = _encode_png(image)
    image_url = f"data:image/png;base64,{encoded}"
    payload = {
        "model": model,
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": f"Point at {prompt}"},
                    {"type": "image_url", "image_url": {"url": image_url}},
                ],
            }
        ],
        "max_tokens": 1024,
        "temperature": 0.0,
        "stop": ["<|endoftext|>"],
    }
    session = _session(trust_environment=False)
    attempts = []
    try:
        for index in range(repeats):
            item, response = _timed_request(
                session,
                "POST",
                f"{base_url.rstrip('/')}/chat/completions",
                timeout_s=timeout_s,
                payload=payload,
            )
            item["index"] = index + 1
            if response is not None and item["ok"]:
                try:
                    started = time.perf_counter()
                    data = response.json()
                    content = data.get("choices", [{}])[0].get("message", {}).get("content", "")
                    item["json_decode_s"] = time.perf_counter() - started
                    item["generated_characters"] = len(content)
                    item["generated_preview"] = content[:300]
                except (KeyError, TypeError, ValueError, json.JSONDecodeError) as error:
                    item["ok"] = False
                    item["error"] = f"response decode failed: {type(error).__name__}: {error}"
            attempts.append(item)
    finally:
        session.close()
    return {
        "model": model,
        "encoding": encoding,
        "attempts": attempts,
        "inference_ttfb_summary": _percentile_summary(
            [item["ttfb_s"] for item in attempts if item["ok"]]
        ),
        "inference_total_summary": _percentile_summary(
            [item["send_and_download_s"] for item in attempts if item["ok"]]
        ),
    }


def _median(report: dict[str, Any], *path: str) -> float | None:
    value: Any = report
    for part in path:
        if not isinstance(value, dict):
            return None
        value = value.get(part)
    return float(value) if isinstance(value, (int, float)) else None


def _diagnose(report: dict[str, Any]) -> dict[str, Any]:
    sam3_health = _median(report, "services", "sam3", "health", "direct", "ttfb_summary", "median_s")
    sam3_upload = _median(report, "services", "sam3", "inference", "upload_control_summary", "median_s")
    sam3_inference = _median(report, "services", "sam3", "inference", "inference_ttfb_summary", "median_s")
    sam3_total = _median(report, "services", "sam3", "inference", "inference_total_summary", "median_s")
    sam3_attempts = (
        report.get("services", {}).get("sam3", {}).get("inference", {}).get("attempts", [])
    )
    successful = [item for item in sam3_attempts if item.get("ok")]
    body_times = [
        float(item["send_and_download_s"]) - float(item["ttfb_s"])
        for item in successful
    ]
    response_sizes = [int(item["response_bytes"]) for item in successful]
    body_time = statistics.median(body_times) if body_times else None
    response_size = statistics.median(response_sizes) if response_sizes else None
    throughput = (
        response_size / body_time / (1024 * 1024)
        if response_size is not None and body_time is not None and body_time > 0
        else None
    )
    diagnosis: dict[str, Any] = {
        "sam3_health_median_s": sam3_health,
        "sam3_upload_control_median_s": sam3_upload,
        "sam3_inference_ttfb_median_s": sam3_inference,
        "sam3_inference_total_median_s": sam3_total,
        "sam3_response_body_median_s": body_time,
        "sam3_response_median_bytes": response_size,
        "sam3_effective_response_mib_per_s": throughput,
    }
    if (
        sam3_health is None
        or sam3_upload is None
        or sam3_inference is None
        or sam3_total is None
    ):
        diagnosis["conclusion"] = "insufficient_successful_sam3_measurements"
    elif (
        response_size is not None
        and body_time is not None
        and response_size > 10 * 1024 * 1024
        and body_time > max(2.0, sam3_inference * 5)
    ):
        diagnosis["conclusion"] = "sam3_response_payload_transfer_is_the_primary_bottleneck"
        diagnosis["reason"] = (
            "Connection, upload, and inference TTFB are fast, but SAM3 returns a very large "
            "response body. Most wall time is spent transferring the returned masks."
        )
    elif sam3_health < 0.25 and sam3_upload < 0.5 and sam3_inference > max(2.0, sam3_upload * 5):
        diagnosis["conclusion"] = "sam3_server_compute_or_queue_is_the_primary_bottleneck"
        diagnosis["reason"] = (
            "Health and a full-size upload control are fast, while inference TTFB is much slower. "
            "The delay occurs after the request reaches the SAM3 application."
        )
    elif sam3_upload > 1.0 and sam3_upload > (sam3_health * 5):
        diagnosis["conclusion"] = "request_transport_or_server_body_parsing_is_slow"
    elif sam3_health > 0.5:
        diagnosis["conclusion"] = "network_or_service_frontend_latency_is_high"
    else:
        diagnosis["conclusion"] = "no_clear_single_bottleneck"
    return diagnosis


def _parse_args() -> argparse.Namespace:
    default_rgb, default_depth, default_env_cfg = _default_artifacts()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path, default=PROJECT_ROOT / ".env")
    parser.add_argument("--service-config", type=Path, default=DEFAULT_SERVICE_CONFIG)
    parser.add_argument("--rgb", type=Path, default=default_rgb)
    parser.add_argument("--depth", type=Path, default=default_depth)
    parser.add_argument("--env-cfg", type=Path, default=default_env_cfg)
    parser.add_argument("--prompt", default="apple")
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--timeout", type=float, default=180.0)
    parser.add_argument("--max-grasp-retries", type=int, default=10)
    parser.add_argument(
        "--services",
        nargs="+",
        choices=("sam3", "contact_graspnet", "molmo"),
        default=("sam3", "contact_graspnet", "molmo"),
    )
    parser.add_argument("--output", type=Path)
    return parser.parse_args()


def main() -> int:
    args = _parse_args()
    if args.repeats < 1:
        raise SystemExit("--repeats must be at least 1")
    if args.timeout <= 0:
        raise SystemExit("--timeout must be positive")
    _apply_network_env(args.env_file.expanduser().resolve())

    # Import after applying .env so URL defaults are identical to campaigns.
    from robolab.services import load_service_specs

    specs = {
        spec.service_id: spec
        for spec in load_service_specs(args.service_config.expanduser().resolve())
    }
    missing = sorted(set(args.services) - specs.keys())
    if missing:
        raise SystemExit(f"Service config is missing: {missing}")
    rgb_path = args.rgb.expanduser().resolve()
    if not rgb_path.is_file():
        raise SystemExit(f"RGB artifact not found: {rgb_path}")
    load_started = time.perf_counter()
    image = Image.open(rgb_path).convert("RGB")
    image.load()
    image_load_s = time.perf_counter() - load_started

    timestamp = datetime.now(timezone.utc)
    output_path = (
        args.output.expanduser().resolve()
        if args.output
        else PROJECT_ROOT
        / "outputs"
        / f"service_latency_probe_{timestamp.strftime('%Y%m%d-%H%M%S')}.json"
    )
    report: dict[str, Any] = {
        "schema_version": 1,
        "created_at": timestamp.isoformat(),
        "command": {
            "repeats": args.repeats,
            "timeout_s": args.timeout,
            "services": list(args.services),
            "prompt": args.prompt,
            "max_grasp_retries": args.max_grasp_retries,
        },
        "inputs": {
            "rgb": str(rgb_path),
            "rgb_size": list(image.size),
            "rgb_load_s": image_load_s,
            "depth": str(args.depth.expanduser().resolve()),
            "env_cfg": str(args.env_cfg.expanduser().resolve()),
        },
        "proxy_environment": {
            name: bool(os.environ.get(name))
            for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY")
        },
        "services": {},
    }

    for service_id in args.services:
        spec = specs[service_id]
        print(f"[{service_id}] network and health probes: {spec.base_url}", flush=True)
        report["services"][service_id] = {
            "base_url": spec.base_url,
            "socket": _socket_probe(spec.base_url, args.repeats, min(args.timeout, 5.0)),
            "health": {
                "direct": _health_probe(
                    spec.base_url,
                    spec.health_path,
                    args.repeats,
                    min(args.timeout, 5.0),
                    trust_environment=False,
                ),
                "environment": _health_probe(
                    spec.base_url,
                    spec.health_path,
                    args.repeats,
                    min(args.timeout, 5.0),
                    trust_environment=True,
                ),
            },
        }

    sam3_mask = None
    if "sam3" in args.services:
        print(f"[sam3] {args.repeats} upload controls and {args.repeats} inferences", flush=True)
        inference, sam3_mask = _sam3_probe(
            specs["sam3"].base_url,
            image,
            args.prompt,
            args.repeats,
            args.timeout,
        )
        report["services"]["sam3"]["inference"] = inference

    if "contact_graspnet" in args.services:
        if sam3_mask is None:
            report["services"]["contact_graspnet"]["inference"] = {
                "skipped": True,
                "reason": "No successful SAM3 mask was available",
            }
        else:
            depth_path = args.depth.expanduser().resolve()
            if not depth_path.is_file():
                report["services"]["contact_graspnet"]["inference"] = {
                    "skipped": True,
                    "reason": f"Depth artifact not found: {depth_path}",
                }
            else:
                load_started = time.perf_counter()
                depth = np.load(depth_path, allow_pickle=False)
                depth_load_s = time.perf_counter() - load_started
                if depth.shape != sam3_mask.shape:
                    raise SystemExit(
                        f"Depth shape {depth.shape} does not match SAM3 mask {sam3_mask.shape}"
                    )
                intrinsics, intrinsics_source = _camera_intrinsics(
                    args.env_cfg.expanduser().resolve(), image.width, image.height
                )
                report["inputs"]["depth_shape"] = list(depth.shape)
                report["inputs"]["depth_dtype"] = str(depth.dtype)
                report["inputs"]["depth_load_s"] = depth_load_s
                report["inputs"]["intrinsics"] = intrinsics_source
                print(f"[contact_graspnet] {args.repeats} inferences", flush=True)
                report["services"]["contact_graspnet"]["inference"] = _contact_probe(
                    specs["contact_graspnet"].base_url,
                    depth,
                    intrinsics,
                    sam3_mask,
                    args.repeats,
                    args.timeout,
                    args.max_grasp_retries,
                )

    if "molmo" in args.services:
        model = os.environ.get("MOLMO_MODEL", "allenai/Molmo2-8B")
        print(f"[molmo] {args.repeats} inferences", flush=True)
        report["services"]["molmo"]["inference"] = _molmo_probe(
            specs["molmo"].base_url,
            image,
            args.prompt,
            model,
            args.repeats,
            args.timeout,
        )

    report["diagnosis"] = _diagnose(report)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(report["diagnosis"], indent=2, sort_keys=True), flush=True)
    print(f"Report: {output_path}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
