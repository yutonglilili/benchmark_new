#!/usr/bin/env python3
"""Exercise ASPIRE-style multimodal traffic against several vLLM endpoints."""

from __future__ import annotations

import argparse
import base64
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import mimetypes
from pathlib import Path
import statistics
import time

import requests


DEFAULT_ENDPOINTS = (
    "http://127.0.0.1:8000/v1",
    "http://127.0.0.1:8001/v1",
    "http://127.0.0.1:8002/v1",
    "http://127.0.0.1:8003/v1",
)
DEFAULT_MODELS = (
    "Qwen3.8-27B-FP8-gpu3",
    "Qwen3.8-27B-FP8-gpu6-mm",
    "Qwen3.8-27B-FP8-gpu7",
    "Qwen3.8-27B-FP8-gpu5",
)


def _data_url(path: Path) -> str:
    mime = mimetypes.guess_type(path.name)[0] or "image/png"
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{encoded}"


def _output_text(payload: dict) -> str:
    parts: list[str] = []
    for item in payload.get("output", []):
        if not isinstance(item, dict):
            continue
        for content in item.get("content", []):
            if isinstance(content, dict) and content.get("type") == "output_text":
                parts.append(str(content.get("text", "")))
    return "".join(parts).strip()


def _worker(
    endpoint_index: int,
    worker_index: int,
    endpoint: str,
    model: str,
    image_urls: tuple[str, str],
    calls: int,
    timeout: float,
) -> dict:
    records = []
    for call_index in range(calls):
        marker = f"E{endpoint_index}-W{worker_index}-C{call_index}"
        request = {
            "model": model,
            "input": [{
                "role": "user",
                "content": [
                    {
                        "type": "input_text",
                        "text": (
                            "Inspect both evidence images. Reply with exactly this "
                            f"marker and nothing else: {marker}"
                        ),
                    },
                    {"type": "input_image", "image_url": image_urls[0], "detail": "high"},
                    {"type": "input_image", "image_url": image_urls[1], "detail": "high"},
                ],
            }],
            "reasoning": {"effort": "low"},
            "max_output_tokens": 512,
            "chat_template_kwargs": {"enable_thinking": False},
        }
        started = time.monotonic()
        try:
            response = requests.post(
                endpoint.rstrip("/") + "/responses", json=request, timeout=timeout
            )
            elapsed = time.monotonic() - started
            response.raise_for_status()
            payload = response.json()
            text = _output_text(payload)
            records.append({
                "call": call_index,
                "marker": marker,
                "status": payload.get("status"),
                "text": text,
                "latency_seconds": round(elapsed, 3),
                "passed": payload.get("status") == "completed" and text == marker,
                "error": None,
            })
        except Exception as exc:
            records.append({
                "call": call_index,
                "marker": marker,
                "status": "error",
                "text": "",
                "latency_seconds": round(time.monotonic() - started, 3),
                "passed": False,
                "error": f"{type(exc).__name__}: {exc}",
            })
    return {
        "endpoint_index": endpoint_index,
        "worker_index": worker_index,
        "endpoint": endpoint,
        "model": model,
        "records": records,
        "passed": all(record["passed"] for record in records),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("image_a", type=Path)
    parser.add_argument("image_b", type=Path)
    parser.add_argument("--workers-per-endpoint", type=int, default=8)
    parser.add_argument("--calls-per-worker", type=int, default=3)
    parser.add_argument("--timeout", type=float, default=180.0)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    if args.workers_per_endpoint < 1 or args.calls_per_worker < 1:
        parser.error("worker and call counts must be positive")
    image_urls = (_data_url(args.image_a), _data_url(args.image_b))
    jobs = [
        (endpoint_index, worker_index, endpoint, model)
        for endpoint_index, (endpoint, model) in enumerate(
            zip(DEFAULT_ENDPOINTS, DEFAULT_MODELS, strict=True)
        )
        for worker_index in range(args.workers_per_endpoint)
    ]
    started = time.monotonic()
    results = []
    with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
        futures = [
            pool.submit(
                _worker,
                endpoint_index,
                worker_index,
                endpoint,
                model,
                image_urls,
                args.calls_per_worker,
                args.timeout,
            )
            for endpoint_index, worker_index, endpoint, model in jobs
        ]
        for future in as_completed(futures):
            results.append(future.result())
    results.sort(key=lambda item: (item["endpoint_index"], item["worker_index"]))
    records = [record for result in results for record in result["records"]]
    latencies = [record["latency_seconds"] for record in records]
    summary = {
        "endpoints": len(DEFAULT_ENDPOINTS),
        "workers_per_endpoint": args.workers_per_endpoint,
        "workers": len(results),
        "calls_per_worker": args.calls_per_worker,
        "calls": len(records),
        "completed_calls": sum(record["status"] == "completed" for record in records),
        "passed_calls": sum(record["passed"] for record in records),
        "error_calls": sum(record["error"] is not None for record in records),
        "passed_workers": sum(result["passed"] for result in results),
        "wall_seconds": round(time.monotonic() - started, 3),
        "latency_p50_seconds": round(statistics.median(latencies), 3),
        "latency_max_seconds": round(max(latencies), 3),
        "results": results,
    }
    rendered = json.dumps(summary, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    return 0 if summary["passed_calls"] == summary["calls"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
