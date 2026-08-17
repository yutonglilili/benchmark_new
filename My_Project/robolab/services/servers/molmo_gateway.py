"""Managed semantic-health gateway for an OpenAI-compatible Molmo runtime."""

from __future__ import annotations

import argparse
from typing import Any

import requests
from fastapi import FastAPI, HTTPException, Request, Response

from .common import health_payload


def create_app(
    upstream_url: str,
    model_revision: str,
    *,
    request_timeout_s: float = 120.0,
    session: requests.Session | None = None,
) -> FastAPI:
    app = FastAPI()
    http = session or requests.Session()
    upstream = upstream_url.rstrip("/")

    @app.get("/health")
    @app.get("/v1/health")
    async def health():
        try:
            response = http.get(f"{upstream}/models", timeout=min(request_timeout_s, 5.0))
            response.raise_for_status()
        except requests.RequestException as error:
            raise HTTPException(status_code=503, detail=f"Molmo upstream unavailable: {error}")
        return health_payload(model_revision)

    async def forward(request: Request) -> Response:
        try:
            response = http.post(
                f"{upstream}/chat/completions",
                data=await request.body(),
                headers={
                    key: value
                    for key, value in request.headers.items()
                    if key.lower() in {"authorization", "content-type"}
                },
                timeout=request_timeout_s,
            )
        except requests.RequestException as error:
            raise HTTPException(status_code=502, detail=f"Molmo upstream failed: {error}")
        return Response(
            content=response.content,
            status_code=response.status_code,
            media_type=response.headers.get("content-type", "application/json"),
        )

    app.add_api_route("/chat/completions", forward, methods=["POST"])
    app.add_api_route("/v1/chat/completions", forward, methods=["POST"])
    return app


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8122)
    parser.add_argument("--upstream-url", required=True)
    parser.add_argument("--model-revision", required=True)
    parser.add_argument("--request-timeout-s", type=float, default=120.0)
    args = parser.parse_args()
    import uvicorn

    uvicorn.run(
        create_app(
            args.upstream_url,
            args.model_revision,
            request_timeout_s=args.request_timeout_s,
        ),
        host=args.host,
        port=args.port,
    )


if __name__ == "__main__":
    main()
