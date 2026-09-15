from __future__ import annotations

import base64
import io

import numpy as np
import pytest
import requests
from PIL import Image

from robolab.services.clients import ContactGraspNetClient, MolmoClient, Sam3Client
from robolab.services.contracts import ServiceHandle


class _Response:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload


class _Session:
    def __init__(self, payload):
        self.payload = payload
        self.calls = []

    def post(self, url, **kwargs):
        self.calls.append((url, kwargs))
        return _Response(self.payload)


class _FailingSession:
    def post(self, url, **kwargs):
        raise requests.ConnectionError("SAM3 unavailable")


def _handle(service_id="test", base_url="http://service"):
    return ServiceHandle(service_id, base_url, 7.5, "1", "revision")


def _encoded(array):
    buffer = io.BytesIO()
    np.save(buffer, array)
    return base64.b64encode(buffer.getvalue()).decode("ascii")


def test_sam3_text_and_point_protocol_round_trip():
    mask = np.array([[0, 1], [1, 0]], dtype=np.uint8)
    text_session = _Session(
        {
            "results": [
                {
                    "mask_base64": base64.b64encode(mask.tobytes()).decode("ascii"),
                    "shape": [2, 2],
                    "box": [0, 0, 2, 2],
                    "score": 0.9,
                    "label": "apple",
                }
            ]
        }
    )
    client = Sam3Client(_handle("sam3"), text_session)
    result = client.segment_text(np.zeros((2, 2, 3), dtype=np.uint8), "apple")
    np.testing.assert_array_equal(result[0]["mask"], mask.astype(bool))
    assert text_session.calls[0][0] == "http://service/segment"
    assert text_session.calls[0][1]["timeout"] == 7.5

    point_masks = np.stack((mask, 1 - mask)).astype(np.float32)
    point_session = _Session(
        {
            "scores": [0.9, 0.5],
            "masks_base64": base64.b64encode(point_masks.tobytes()).decode("ascii"),
            "masks_shape": list(point_masks.shape),
            "masks_dtype": "float32",
        }
    )
    result = Sam3Client(_handle("sam3"), point_session).segment_point(
        np.zeros((2, 2, 3), dtype=np.uint8), (1.0, 0.0)
    )
    assert [item["score"] for item in result] == [0.9, 0.5]
    np.testing.assert_array_equal(result[1]["mask"], (1 - mask).astype(bool))


def test_sam3_text_service_failure_is_not_reported_as_empty_detection():
    with pytest.raises(RuntimeError, match="Failed to communicate with SAM3"):
        Sam3Client(_handle("sam3"), _FailingSession()).segment_text(
            np.zeros((2, 2, 3), dtype=np.uint8), "apple"
        )


def test_contact_graspnet_numpy_transport_is_lossless():
    expected = (
        np.arange(16, dtype=np.float32).reshape(1, 4, 4),
        np.array([0.8], dtype=np.float64),
        np.array([[1.0, 2.0, 3.0]], dtype=np.float32),
    )
    session = _Session(
        {
            "grasps_base64": _encoded(expected[0]),
            "scores_base64": _encoded(expected[1]),
            "contact_pts_base64": _encoded(expected[2]),
        }
    )
    result = ContactGraspNetClient(_handle("contact_graspnet"), session).plan(
        np.ones((2, 2), dtype=np.float32),
        np.eye(3),
        np.ones((2, 2), dtype=np.uint8),
        1,
    )
    for actual, wanted in zip(result, expected, strict=True):
        np.testing.assert_array_equal(actual, wanted)
        assert actual.dtype == wanted.dtype
    assert session.calls[0][1]["json"]["forward_passes"] == 2
    assert session.calls[0][1]["json"]["max_retries"] == 10
    assert session.calls[0][1]["json"]["rng_seed"] == 0


def test_molmo_openai_protocol_and_coordinate_scaling():
    session = _Session(
        {
            "choices": [
                {"message": {"content": '<points coords="0 1 250 750">apple</points>'}}
            ]
        }
    )
    result = MolmoClient(
        _handle("molmo", "http://service/v1"), session=session
    ).point(
        Image.new("RGB", (200, 100)), ["apple"]
    )
    assert result == {"apple": (50, 75)}
    assert session.calls[0][0] == "http://service/v1/chat/completions"
    assert session.calls[0][1]["json"]["model"] == "allenai/Molmo2-8B"
