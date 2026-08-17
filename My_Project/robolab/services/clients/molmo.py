from __future__ import annotations

import base64
import io
import re

from PIL import Image
import requests

from ..contracts import ServiceHandle


def _parse_points(text: str) -> tuple[list[tuple[float, float]], float]:
    match = re.search(r'<points\s+coords\s*=\s*["\']([^"\']+)["\']', text, re.I)
    if match:
        values = [float(item) for item in match.group(1).split()]
        return [
            (values[index + 1], values[index + 2])
            for index in range(1, len(values) - 2, 3)
        ], 1000.0
    tags = re.findall(r"<point\b[^>]*>", text, re.I)
    points = []
    for tag in tags:
        x = re.search(r"\bx\s*=\s*['\"]([0-9]*\.?[0-9]+)['\"]", tag, re.I)
        y = re.search(r"\by\s*=\s*['\"]([0-9]*\.?[0-9]+)['\"]", tag, re.I)
        if x and y:
            points.append((float(x.group(1)), float(y.group(1))))
    if points:
        return points, 100.0
    pairs = re.findall(r"([0-9]*\.?[0-9]+)\s*,\s*([0-9]*\.?[0-9]+)", text)
    return [(float(x), float(y)) for x, y in pairs], 100.0


class MolmoClient:
    def __init__(
        self,
        handle: ServiceHandle,
        model_name: str = "allenai/Molmo2-8B",
        api_key: str | None = None,
        session: requests.Session | None = None,
    ) -> None:
        self.handle = handle
        self.model_name = model_name
        self.session = session or requests.Session()
        self.headers = {"Content-Type": "application/json"}
        if api_key:
            self.headers["Authorization"] = f"Bearer {api_key}"

    def point(
        self, image: Image.Image, objects: list[str] | None = None
    ) -> dict[str, tuple[int | None, int | None]]:
        if not objects:
            return {}
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        image_url = "data:image/png;base64," + base64.b64encode(
            buffer.getvalue()
        ).decode("ascii")
        results: dict[str, tuple[int | None, int | None]] = {}
        for object_name in objects:
            payload = {
                "model": self.model_name,
                "messages": [
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": f"Point at {object_name}"},
                            {"type": "image_url", "image_url": {"url": image_url}},
                        ],
                    }
                ],
                "max_tokens": 1024,
                "temperature": 0.0,
                "stop": ["<|endoftext|>"],
            }
            generated = ""
            try:
                response = self.session.post(
                    f"{self.handle.base_url}/chat/completions",
                    json=payload,
                    headers=self.headers,
                    timeout=self.handle.request_timeout_s,
                )
                response.raise_for_status()
                generated = response.json().get("choices", [{}])[0].get(
                    "message", {}
                ).get("content", "")
            except requests.RequestException as error:
                raise RuntimeError(
                    f"Failed to communicate with Molmo service at "
                    f"{self.handle.base_url}: {error}"
                ) from error
            points, scale = _parse_points(generated)
            if points:
                x, y = points[0]
                results[object_name] = (
                    int(x / scale * image.width),
                    int(y / scale * image.height),
                )
            else:
                results[object_name] = (None, None)
        return results
