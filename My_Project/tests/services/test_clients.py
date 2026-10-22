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


def test_sam3_requests_do_not_reuse_idle_connections():
    import json
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    connections = []
    class Handler(BaseHTTPRequestHandler):
        protocol_version = 'HTTP/1.1'
        def log_message(self, *_): pass
        def do_POST(self):
            assert self.headers['Connection'] == 'close'
            self.rfile.read(int(self.headers['Content-Length']))
            connections.append(self.client_address)
            payload = {'results': []} if self.path == '/segment' else {
                'scores': [], 'masks_base64': '', 'masks_shape': [0, 0, 0], 'masks_dtype': 'float32'}
            raw = json.dumps(payload).encode()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(raw)))
            # Announce closure like the deployed HTTP server. Without this
            # header urllib3 can reuse the socket before its FIN arrives.
            self.send_header('Connection', 'close')
            self.end_headers()
            self.wfile.write(raw)
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
    try:
        with requests.Session() as session:
            session.trust_env = False
            client = Sam3Client(_handle('sam3', f'http://127.0.0.1:{server.server_port}'), session)
            image = np.zeros((2, 2, 3), dtype=np.uint8)
            for _ in range(2):
                assert client.segment_text(image, 'apple') == []
                assert client.segment_point(image, (0, 0)) == []
        assert len(connections) == 4  # One HTTP request per call, no retries.
        assert len(set(connections)) == 4
    finally:
        server.shutdown(); server.server_close(); thread.join()


@pytest.mark.parametrize("shape", [(2, 2), (120, 160)])
def test_contact_graspnet_numpy_transport_is_lossless(shape):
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
    depth = np.linspace(0.2, 2.0, np.prod(shape), dtype=np.float32).reshape(shape)
    mask = np.ones(shape, dtype=np.uint8)
    intrinsics = np.array([[83.3, 0, shape[1] / 2], [0, 83.3, shape[0] / 2], [0, 0, 1]])
    result = ContactGraspNetClient(_handle("contact_graspnet"), session).plan(
        depth,
        intrinsics,
        mask,
        1,
    )
    for actual, wanted in zip(result, expected, strict=True):
        np.testing.assert_array_equal(actual, wanted)
        assert actual.dtype == wanted.dtype
    assert session.calls[0][1]["json"]["forward_passes"] == 2
    assert session.calls[0][1]["json"]["max_retries"] == 10
    assert session.calls[0][1]["json"]["rng_seed"] == 0
    payload = session.calls[0][1]["json"]
    for key, original in [("depth_base64", depth), ("cam_K_base64", intrinsics), ("segmap_base64", mask)]:
        transmitted = np.load(io.BytesIO(base64.b64decode(payload[key])), allow_pickle=False)
        np.testing.assert_array_equal(transmitted, original)
        assert transmitted.dtype == original.dtype


def test_sam3_transports_native_small_image_without_upscaling():
    rgb = np.random.default_rng(0).integers(0, 256, (120, 160, 3), dtype=np.uint8)
    mask = np.zeros((120, 160), dtype=np.uint8)
    mask[40:70, 65:95] = 1
    session = _Session({"results": [{
        "mask_base64": base64.b64encode(mask.tobytes()).decode("ascii"),
        "shape": list(mask.shape), "box": [65, 40, 95, 70], "score": 0.9, "label": "cup",
    }]})
    result = Sam3Client(_handle("sam3"), session).segment_text(rgb, "cup")
    sent = session.calls[0][1]["json"]["image_base64"]
    with Image.open(io.BytesIO(base64.b64decode(sent))) as image:
        assert image.size == (160, 120)
        np.testing.assert_array_equal(np.asarray(image), rgb)
    np.testing.assert_array_equal(result[0]["mask"], mask.astype(bool))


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
