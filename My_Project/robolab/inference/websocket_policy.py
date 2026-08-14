"""Small, dependency-local client for OpenPI-compatible policy servers."""

from __future__ import annotations

import logging
import os
import time
from typing import Any

import msgpack
import numpy as np
from websockets.sync.client import ClientConnection, connect


def _pack_numpy(value: Any) -> Any:
    if isinstance(value, (np.ndarray, np.generic)) and value.dtype.kind in ("V", "O", "c"):
        raise ValueError(f"Unsupported NumPy dtype: {value.dtype}")
    if isinstance(value, np.ndarray):
        return {
            b"__ndarray__": True,
            b"data": value.tobytes(),
            b"dtype": value.dtype.str,
            b"shape": value.shape,
        }
    if isinstance(value, np.generic):
        return {
            b"__npgeneric__": True,
            b"data": value.item(),
            b"dtype": value.dtype.str,
        }
    return value


def _unpack_numpy(value: dict) -> Any:
    if b"__ndarray__" in value:
        return np.ndarray(
            buffer=value[b"data"],
            dtype=np.dtype(value[b"dtype"]),
            shape=value[b"shape"],
        )
    if b"__npgeneric__" in value:
        return np.dtype(value[b"dtype"]).type(value[b"data"])
    return value


def pack_message(value: Any) -> bytes:
    return msgpack.packb(value, default=_pack_numpy)


def unpack_message(value: bytes) -> Any:
    return msgpack.unpackb(value, object_hook=_unpack_numpy)


class WebsocketPolicyClient:
    """Connect to a MessagePack policy server without importing another project."""

    def __init__(
        self,
        host: str = "localhost",
        port: int | None = 8000,
        *,
        api_key: str | None = None,
        retry_interval_s: float = 5.0,
    ) -> None:
        if host.startswith(("ws://", "wss://")):
            self.uri = host if port is None else f"{host}:{port}"
        else:
            self.uri = f"ws://{host}" if port is None else f"ws://{host}:{port}"
        self.api_key = api_key or os.environ.get("POLICY_API_KEY")
        self.retry_interval_s = float(retry_interval_s)
        self.connection, self.server_metadata = self._wait_for_server()

    def _wait_for_server(self) -> tuple[ClientConnection, dict]:
        while True:
            try:
                headers = {"Authorization": f"Api-Key {self.api_key}"} if self.api_key else None
                connection = connect(
                    self.uri,
                    compression=None,
                    max_size=None,
                    additional_headers=headers,
                )
                metadata = unpack_message(connection.recv())
                return connection, metadata
            except (ConnectionRefusedError, OSError) as error:
                logging.info("Policy server %s is not ready: %s", self.uri, error)
                time.sleep(self.retry_interval_s)

    def infer(self, observation: dict) -> dict:
        self.connection.send(pack_message(observation))
        response = self.connection.recv()
        if isinstance(response, str):
            raise RuntimeError(f"Policy server returned an error: {response}")
        return unpack_message(response)

    def reset(self) -> None:
        return None

    def close(self) -> None:
        self.connection.close()

