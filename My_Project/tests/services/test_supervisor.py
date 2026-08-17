from __future__ import annotations

from types import SimpleNamespace

import pytest

from robolab.services.contracts import ServiceSpec, load_service_specs
from robolab.services.supervisor import ServiceSupervisor


class _Response:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload


def test_service_config_closes_all_three_project_protocols():
    specs = load_service_specs("configs/agent_tools/services.yaml")
    assert {spec.service_id for spec in specs} == {
        "sam3",
        "contact_graspnet",
        "molmo",
    }
    assert all(spec.command for spec in specs)
    assert all("capx" not in " ".join(spec.command).lower() for spec in specs)


def test_external_service_requires_semantic_revision(monkeypatch, tmp_path):
    spec = ServiceSpec(
        "sam3",
        "external",
        "http://service",
        startup_timeout_s=0.001,
        protocol_version="1",
        model_revision="expected",
    )
    monkeypatch.setattr(
        "robolab.services.supervisor.requests.get",
        lambda *args, **kwargs: _Response(
            {"status": "ok", "protocol_version": "1", "model_revision": "wrong"}
        ),
    )
    monkeypatch.setattr("robolab.services.supervisor.time.sleep", lambda _: None)
    supervisor = ServiceSupervisor((spec,), tmp_path)
    with pytest.raises(TimeoutError, match="failed health check"):
        supervisor.start(("sam3",))


def test_external_service_returns_injected_handle(monkeypatch, tmp_path):
    spec = ServiceSpec(
        "sam3",
        "external",
        "http://service/",
        protocol_version="1",
        model_revision="expected",
    )
    monkeypatch.setattr(
        "robolab.services.supervisor.requests.get",
        lambda *args, **kwargs: _Response(
            {"status": "ok", "protocol_version": "1", "model_revision": "expected"}
        ),
    )
    handles = ServiceSupervisor((spec,), tmp_path).start(("sam3",))
    assert handles["sam3"].base_url == "http://service"
    assert handles["sam3"].model_revision == "expected"
