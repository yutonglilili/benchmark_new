from __future__ import annotations

import ast
import base64
import io
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from robolab.services.servers.common import health_payload
from robolab.services.servers.sam3_server import (
    _select_text_candidates,
    create_app,
)
from robolab.services.servers.contact_graspnet_server import _request_rng


def test_health_contract_records_protocol_and_model_revision():
    assert health_payload("revision") == {
        "status": "ok",
        "protocol_version": "1",
        "model_revision": "revision",
    }


def test_contact_graspnet_request_rng_is_repeatable_and_restores_state():
    torch = pytest.importorskip("torch")
    np.random.seed(2718)
    random_before = np.random.get_state()
    with _request_rng(42):
        first_numpy = np.random.random(4)
        first_torch = torch.rand(4)
    random_after = np.random.get_state()

    assert random_before[0] == random_after[0]
    np.testing.assert_array_equal(random_before[1], random_after[1])
    assert random_before[2:] == random_after[2:]
    with _request_rng(42):
        np.testing.assert_array_equal(np.random.random(4), first_numpy)
        torch.testing.assert_close(torch.rand(4), first_torch)


def test_project_servers_have_no_capx_imports():
    root = Path("robolab/services/servers")
    for path in root.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                assert all(not alias.name.startswith("capx") for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                assert not (node.module or "").startswith("capx")


def test_sam3_text_candidates_apply_threshold_top_k_and_fallback():
    masks = np.arange(15 * 4, dtype=np.uint8).reshape(15, 2, 2)
    boxes = np.arange(15 * 4, dtype=np.float32).reshape(15, 4)
    scores = np.array(
        [0.01, 0.9, 0.08, 0.7, 0.06, 0.5, 0.4, 0.3, 0.2, 0.1, 0.09, 0.07, 0.051, 0.05, 0.0]
    )

    selected = _select_text_candidates(masks, boxes, scores)

    assert len(selected) == 10
    assert [item[2] for item in selected] == sorted(
        [score for score in scores if score > 0.05], reverse=True
    )[:10]

    fallback = _select_text_candidates(masks[:3], boxes[:3], scores[[0, 13, 14]])
    assert len(fallback) == 1
    assert fallback[0][2] == 0.05


class _Sam3Processor:
    def set_image(self, image):
        return image

    def set_text_prompt(self, *, state, prompt):
        del state, prompt
        masks = np.zeros((12, 1, 64, 64), dtype=np.float32)
        for index in range(len(masks)):
            masks[index, 0, index : index + 20, index : index + 20] = 1.0
        return {
            "masks": masks,
            "boxes": np.tile([0, 0, 20, 20], (12, 1)),
            "scores": np.linspace(0.9, 0.06, 12),
        }


def test_sam3_text_response_is_filtered_and_gzipped():
    buffer = io.BytesIO()
    Image.new("RGB", (64, 64)).save(buffer, format="PNG")
    app = create_app(
        object(),
        _Sam3Processor(),
        device="cpu",
        model_revision="test",
    )

    with TestClient(app) as client:
        response = client.post(
            "/segment",
            headers={"Accept-Encoding": "gzip"},
            json={
                "image_base64": base64.b64encode(buffer.getvalue()).decode("ascii"),
                "text_prompt": "apple",
            },
        )

    assert response.status_code == 200
    assert response.headers["content-encoding"] == "gzip"
    results = response.json()["results"]
    assert len(results) == 10
    assert [item["score"] for item in results] == sorted(
        [item["score"] for item in results], reverse=True
    )
