"""Project-owned lifecycle for one task-scoped Lift2 Tool Pool."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
import os
import json
from pathlib import Path
from typing import Any, Callable, Iterable

from robolab.agent_tools import (
    BoundToolPool,
    ToolContext,
    create_default_registry,
    validate_tool_selection,
)
from robolab.core.capabilities import Lift2ToolCapabilities
from robolab.core.motion.lift2_base_curobo import Lift2BaseMotionPlanner
from robolab.core.motion.lift2_curobo import Lift2ArmMotionPlanner
from robolab.core.runtime import Lift2RuntimeFacade
from robolab.eval.runtime_contract import runtime_contract
from robolab.services import ServiceSupervisor, load_service_specs
from robolab.services.clients import ContactGraspNetClient, MolmoClient, Sam3Client


PROJECT_ROOT = Path(__file__).resolve().parents[2]
# Keep the default aligned with the coordinator/launcher.  A caller can still
# pass an explicit service_config for local development, while campaign
# processes inherit ASPIRE_SERVICE_CONFIG from the selected manifest/.env.
DEFAULT_SERVICE_CONFIG = Path(
    os.environ.get(
        "ASPIRE_SERVICE_CONFIG",
        str(PROJECT_ROOT / "configs/agent_tools/services_remote_models.yaml"),
    )
)
CUROBO_CONFIG_FILES = (
    PROJECT_ROOT / "assets/robots/ARX-lift2/curobo/robot.yaml",
    PROJECT_ROOT / "assets/robots/ARX-lift2/urdf/lift2.urdf",
    PROJECT_ROOT / "configs/agent_tools/lift2_curobo.yaml",
)
TOOL_CONTRACT_FILE = (
    PROJECT_ROOT / "configs/agent_tools/contracts/lift2_tool_contract.json"
)
LIFT2_TOOL_IMPLEMENTATION_FILES = (
    PROJECT_ROOT / "robolab/eval/tool_session.py",
    PROJECT_ROOT / "robolab/eval/runtime_contract.py",
    PROJECT_ROOT / "robolab/core/sensors/contact_sensor_utils.py",
    PROJECT_ROOT / "robolab/registrations/full_scene.py",
    PROJECT_ROOT / "robolab/robots/lift2.py",
    *(sorted((PROJECT_ROOT / "robolab/registrations/routes").rglob("*.py"))),
    *(sorted((PROJECT_ROOT / "robolab/core/environments").rglob("*.py"))),
    *(sorted((PROJECT_ROOT / "robolab/core/task").rglob("*.py"))),
    *(sorted((PROJECT_ROOT / "robolab/agent_tools").glob("*.py"))),
    *(sorted((PROJECT_ROOT / "robolab/agent_tools/tools").glob("*.py"))),
    PROJECT_ROOT / "robolab/core/capabilities/lift2.py",
    PROJECT_ROOT / "robolab/core/runtime/grasp_debug.py",
    PROJECT_ROOT / "robolab/core/runtime/isaac_lift2.py",
    PROJECT_ROOT / "robolab/core/runtime/lift2.py",
    PROJECT_ROOT / "robolab/core/world/world_state.py",
    PROJECT_ROOT / "robolab/core/utils/usd_utils.py",
    PROJECT_ROOT / "robolab/core/motion/frames.py",
    PROJECT_ROOT / "robolab/core/motion/lift2_base_curobo.py",
    PROJECT_ROOT / "robolab/core/motion/lift2_curobo.py",
    PROJECT_ROOT / "robolab/core/motion/lift2_model.py",
    PROJECT_ROOT / "robolab/core/motion/trajectory_executor.py",
    *(sorted((PROJECT_ROOT / "robolab/services").rglob("*.py"))),
    *(sorted((PROJECT_ROOT / "robolab/core/navigation").rglob("*.py"))),
    PROJECT_ROOT / "robolab/eval/runtime_setup.py",
)


def _hash_files(paths: Iterable[Path]) -> str:
    digest = sha256()
    for path in paths:
        resolved = path.resolve()
        if not resolved.is_file():
            raise FileNotFoundError(f"Required Lift2 tool asset not found: {resolved}")
        digest.update(str(resolved.relative_to(PROJECT_ROOT)).encode("utf-8"))
        digest.update(b"\0")
        digest.update(resolved.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


@dataclass
class Lift2ToolSession:
    """Own services, planner, capabilities, bound tools, and their manifest."""

    selected_tool_ids: tuple[str, ...]
    runtime: Lift2RuntimeFacade
    capabilities: Lift2ToolCapabilities
    bound_tools: BoundToolPool
    service_supervisor: ServiceSupervisor
    motion_planner: Any | None
    navigation_planner: Any | None
    manifest_path: Path
    _closed: bool = False

    @classmethod
    def create(
        cls,
        backend: Any,
        requested_tool_ids: tuple[str, ...],
        *,
        output_dir: str | Path,
        service_config: str | Path = DEFAULT_SERVICE_CONFIG,
        device: str = "cuda:0",
        evaluation_mode: str = "full",
        record_agent_evidence: bool = True,
        execution_check: Callable[[], None] | None = None,
        registry=None,
        supervisor_factory: Callable[..., ServiceSupervisor] = ServiceSupervisor,
        planner_factory: Callable[..., Any] = Lift2ArmMotionPlanner.create,
        navigation_planner_factory: Callable[..., Any] = (
            Lift2BaseMotionPlanner.create
        ),
    ) -> "Lift2ToolSession":
        registry = registry or create_default_registry()
        selected = validate_tool_selection(requested_tool_ids, registry)
        definitions = tuple(registry.definition(tool_id) for tool_id in selected)
        required_services = sorted(
            {
                service_id
                for definition in definitions
                for service_id in definition.spec.required_services
            }
        )
        required_capabilities = {
            capability
            for definition in definitions
            for capability in definition.spec.required_capabilities
        }
        run_dir = Path(output_dir).expanduser().resolve()
        run_dir.mkdir(parents=True, exist_ok=True)
        specs = load_service_specs(service_config)
        supervisor = supervisor_factory(specs, run_dir / "services")
        planner = None
        navigation_planner = None
        try:
            handles = supervisor.start(required_services)
            runtime = Lift2RuntimeFacade(backend)
            if "curobo_arm_planner" in required_capabilities:
                _hash_files(CUROBO_CONFIG_FILES)
                planner = planner_factory(runtime, device=device)
            if "curobo_base_planner" in required_capabilities:
                _hash_files(CUROBO_CONFIG_FILES)
                navigation_planner = navigation_planner_factory(
                    runtime, device=device
                )
                runtime.set_navigation_planner(navigation_planner)

            sam3 = Sam3Client(handles["sam3"]) if "sam3" in handles else None
            graspnet = (
                ContactGraspNetClient(handles["contact_graspnet"])
                if "contact_graspnet" in handles
                else None
            )
            molmo = MolmoClient(handles["molmo"]) if "molmo" in handles else None
            capabilities = Lift2ToolCapabilities(
                runtime,
                sam3_segment=None if sam3 is None else sam3.segment_text,
                sam3_point_segment=None if sam3 is None else sam3.segment_point,
                graspnet_plan=None if graspnet is None else graspnet.plan,
                molmo_point=None if molmo is None else molmo.point,
                motion_planner=planner,
            )
            context = ToolContext(
                runtime=capabilities,
                perception=capabilities,
                motion=capabilities,
                manipulation=capabilities,
                navigation=capabilities,
                platform=capabilities,
                diagnostic_output_dir=run_dir,
                diagnostic_level=evaluation_mode,
                record_agent_evidence=record_agent_evidence,
                execution_check=execution_check,
            )
            pool = registry.bind(selected, context)
            manifest = {
                "manifest_version": 2,
                "runtime_contract": runtime_contract(backend, evaluation_mode=evaluation_mode),
                "created_at": datetime.now(timezone.utc).isoformat(),
                "tool_ids": list(selected),
                "tool_contracts": registry.manifest(selected),
                "tool_schema_sha256": registry.schema_hash(selected),
                "lift2_tool_implementation_sha256": _hash_files(
                    LIFT2_TOOL_IMPLEMENTATION_FILES
                ),
                "tool_contract_path": str(
                    TOOL_CONTRACT_FILE.relative_to(PROJECT_ROOT)
                ),
                "tool_contract_sha256": sha256(
                    TOOL_CONTRACT_FILE.read_bytes()
                ).hexdigest(),
                "service_models": {
                    service_id: {
                        "base_url": handle.base_url,
                        "protocol_version": handle.protocol_version,
                        "model_revision": handle.model_revision,
                    }
                    for service_id, handle in sorted(handles.items())
                },
                "curobo_config_sha256": (
                    _hash_files(CUROBO_CONFIG_FILES)
                    if planner is not None or navigation_planner is not None
                    else None
                ),
                "record_agent_evidence": bool(record_agent_evidence),
            }
            manifest_path = run_dir / "agent_tool_manifest.json"
            manifest_path.write_text(
                json.dumps(manifest, indent=2, sort_keys=True) + "\n",
                encoding="utf-8",
            )
            return cls(
                selected_tool_ids=selected,
                runtime=runtime,
                capabilities=capabilities,
                bound_tools=pool,
                service_supervisor=supervisor,
                motion_planner=planner,
                navigation_planner=navigation_planner,
                manifest_path=manifest_path,
            )
        except Exception:
            if planner is not None:
                planner.destroy()
            if navigation_planner is not None:
                navigation_planner.destroy()
            supervisor.stop()
            raise

    def begin_episode(
        self,
        *,
        output_dir: str | Path | None = None,
        evaluation_mode: str | None = None,
    ) -> None:
        if self._closed:
            raise RuntimeError("Lift2 tool session is closed")
        run_dir = None
        if output_dir is not None:
            run_dir = Path(output_dir).expanduser().resolve()
            run_dir.mkdir(parents=True, exist_ok=True)
            target = run_dir / "agent_tool_manifest.json"
            if self.manifest_path.resolve() != target.resolve():
                target.write_bytes(self.manifest_path.read_bytes())
        # These are episode-local diagnostic buffers/counters. Keeping them
        # across resident jobs would grow memory and make artifact numbering
        # depend on which policies previously occupied the worker.
        self.capabilities.begin_episode()
        for planner in (self.motion_planner, self.navigation_planner):
            if planner is not None:
                planner.begin_episode()
        self.bound_tools.begin_episode(
            output_dir=None if run_dir is None else str(run_dir),
            diagnostic_level=evaluation_mode,
        )

    def mark_terminated(self) -> None:
        self.bound_tools.mark_terminated()

    def close(self) -> None:
        if self._closed:
            return
        self.bound_tools.close()
        if self.motion_planner is not None:
            self.motion_planner.destroy()
        if self.navigation_planner is not None:
            self.navigation_planner.destroy()
        self.service_supervisor.stop()
        self._closed = True

    def __enter__(self) -> "Lift2ToolSession":
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        self.close()


__all__ = ["DEFAULT_SERVICE_CONFIG", "Lift2ToolSession"]
