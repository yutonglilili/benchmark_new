import numpy as np

from robolab.inference.websocket_policy import pack_message, unpack_message


def test_numpy_messagepack_round_trip():
    payload = {
        "image": np.arange(24, dtype=np.uint8).reshape(2, 3, 4),
        "state": np.asarray([1.25, -2.0], dtype=np.float32),
        "scalar": np.float32(3.5),
    }

    restored = unpack_message(pack_message(payload))

    np.testing.assert_array_equal(restored["image"], payload["image"])
    np.testing.assert_array_equal(restored["state"], payload["state"])
    assert restored["scalar"] == payload["scalar"]

