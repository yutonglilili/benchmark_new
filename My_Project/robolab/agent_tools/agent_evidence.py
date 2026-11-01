"""Mode-invariant, non-privileged evidence for Lift2 reasoning agents.

This recorder is deliberately independent of the operator-facing
``fast``/``diagnostic``/``full`` modes.  Those modes may change videos and
debug visualizations, but never the evidence used to repair or evolve a
policy.
"""

from __future__ import annotations

from datetime import datetime, timezone
from contextlib import contextmanager
from contextvars import ContextVar
import math
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import mimetypes
import tempfile
import zipfile
from typing import Any, Mapping

import numpy as np
from PIL import Image
from .evidence_profiles import profile_for, NONE


CAMERA_NAMES = ("head_camera", "left_wrist_camera", "right_wrist_camera")
CAMERA_PAYLOAD_NAMES = (
    "rgb",
    "depth",
    "intrinsics",
    "extrinsics_world",
    "extrinsics_base",
)
SCHEMA_VERSION = 2
PRIVILEGED_KEYS = frozenset(
    {
        "task_success_terminated",
        "task_success",
        "success_predicate",
        "success_predicates",
        "reward",
        "scene_usd",
        "seed_file",
        "task_file",
        "prim_path",
        "prim_paths",
        # Operator-only artifacts and switches are intentionally excluded
        # from the mode-invariant reasoning record.
        "debug_enabled",
        "raw_artifact",
        "overlay_artifact",
        "artifact",
        "artifacts",
        "artifact_error",
        "debug_artifacts",
        "debug_head_camera_video",
        "navigation_debug_artifacts",
        "execution_trace_debug_image",
        # Contact sensor implementation bookkeeping.  The Agent may receive
        # aggregate tactile evidence, but never simulator object-slot IDs or
        # the runtime's privileged object-ownership label.
        "sensor_name",
        "contact_object_names",
        "bilateral_contact_indices",
        "bilateral_contact_objects",
        "tracked_object_in_hand",
        "held_object",
        "force_norms_by_finger_and_object",
    }
)

def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _slug(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", value.strip())
    return cleaned.strip("._") or "phase"


_verification_hashes = ContextVar("evidence_verification_hashes", default=None)


def _sha256_file(path: Path) -> str:
    cache = _verification_hashes.get()
    stat = path.stat()
    key = (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
    if cache is not None and key in cache:
        return cache[key]
    digest = sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    result = digest.hexdigest()
    if cache is not None:
        cache[key] = result
    return result


def _atomic_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    # Policies can iterate returned mappings; evidence must retain that order.
    temporary.write_text(
        json.dumps(value, indent=2) + "\n", encoding="utf-8"
    )
    os.replace(temporary, path)


def _json_scalar(value: Any) -> Any:
    if value is None or isinstance(value, (str, bool, int, float)):
        return value
    if isinstance(value, np.generic):
        return _json_scalar(value.item())
    if isinstance(value, Path):
        return str(value)
    return None


@contextmanager
def _atomic_media_file(path: Path):
    """Replacing a media path must never alter a sealed, shared inode."""
    fd, name = tempfile.mkstemp(prefix=".media-", dir=path.parent)
    temporary = Path(name)
    try:
        with os.fdopen(fd, "wb") as stream:
            yield stream
        # Published observations are immutable versions. Re-recording the same
        # path replaces its inode, so Actor and frozen snapshots can share it.
        temporary.chmod(0o444)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


class AgentEvidenceRecorder:
    """Persist complete public Tool evidence with immutable file references."""

    def __init__(self, output_dir: str | Path) -> None:
        self.run_dir = Path(output_dir).expanduser().resolve()
        self.public_dir = Path(os.environ.get('ROBOLAB_PUBLIC_OUTPUT_DIR', str(self.run_dir / 'public'))).resolve()
        self.root = self.run_dir / "agent_evidence"
        self.operations_dir = self.root / "operations"
        self.index_path = self.root / "evidence-index.jsonl"
        self.observations_dir = self.root / "observations"
        self._active_operation_id: str | None = None
        self._profile = NONE
        self._active_side_effect: str | None = None
        self._before_snapshot: dict[str, Any] | None = None
        self._phase_index = 0
        self._phase_records: list[dict[str, Any]] = []
        existing_observations = []
        if self.observations_dir.is_dir():
            for path in self.observations_dir.glob("obs_*"):
                suffix = path.name.removeprefix("obs_")
                if suffix.isdigit():
                    existing_observations.append(int(suffix))
        self._observation_index = max(existing_observations, default=0)
        self._last_observation_revision: int | None = None
        self._last_observation: dict[str, Any] | None = None
        self.root.mkdir(parents=True, exist_ok=True)
        protocol_path = self.root / "protocol.json"
        if not protocol_path.exists():
            _atomic_json(
                protocol_path,
                {
                    "schema_version": SCHEMA_VERSION,
                    "mode_invariant": True,
                    "operator_artifact_mode_controls_agent_evidence": False,
                    "cameras": list(CAMERA_NAMES),
                    "capture_policy": "explicit-per-tool-v2",
                    "camera_payload": [
                        "rgb",
                        "metric_depth",
                        "intrinsics",
                        "extrinsics_world",
                        "extrinsics_base",
                    ],
                    "privilege_boundary": (
                        "public observations and Tool diagnostics only; hidden reward, "
                        "task predicates, simulator prim paths, and scene files excluded"
                    ),
                },
            )

    def _relative(self, path: Path) -> str:
        return path.relative_to(self.root).as_posix()

    def _write_array(self, path: Path, value: np.ndarray) -> dict[str, Any]:
        path.parent.mkdir(parents=True, exist_ok=True)
        array = np.asarray(value)
        with _atomic_media_file(path) as stream:
            if path.suffix == '.npz':
                # Level 1 keeps the synchronous evidence path inexpensive;
                # NPY inside ZIP preserves every float bit, including NaNs.
                with zipfile.ZipFile(stream, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=1) as archive:
                    with archive.open('depth.npy', 'w') as member:
                        np.save(member, array, allow_pickle=False)
            else:
                np.save(stream, array, allow_pickle=False)
        return {
            "path": self._relative(path),
            "sha256": _sha256_file(path),
            "shape": list(array.shape),
            "dtype": str(array.dtype),
            **({"array_name": "depth", "compression": "deflate-1-lossless"} if path.suffix == '.npz' else {}),
        }

    def _write_rgb(self, path: Path, value: np.ndarray) -> dict[str, Any]:
        path.parent.mkdir(parents=True, exist_ok=True)
        array = np.asarray(value)
        if array.ndim != 3 or array.shape[-1] < 3:
            raise ValueError(f"RGB image has invalid shape {array.shape}")
        rgb = np.asarray(array[..., :3], dtype=np.uint8)
        with _atomic_media_file(path) as stream:
            Image.fromarray(rgb).save(stream, format="PNG", compress_level=6)
        return {
            "path": self._relative(path),
            "sha256": _sha256_file(path),
            "shape": list(rgb.shape),
            "dtype": str(rgb.dtype),
        }

    def _externalize(
        self,
        value: Any,
        directory: Path,
        stem: str,
        *,
        allow_public_artifacts: bool = False,
    ) -> Any:
        if isinstance(value, (str, Path)):
            text = str(value)
            candidate = Path(text).expanduser()
            if allow_public_artifacts and candidate.is_absolute():
                try:
                    resolved = candidate.resolve(strict=True)
                    if not (resolved.is_relative_to(self.run_dir) or resolved.is_relative_to(self.public_dir)):
                        raise ValueError('not a public execution artifact')
                except (OSError, ValueError):
                    resolved = None
                if resolved is not None and resolved.is_file():
                    target = directory / f"{_slug(stem)}{resolved.suffix}"
                    target.parent.mkdir(parents=True, exist_ok=True)
                    # Snapshot the writable tool artifact once. Publishing can
                    # then share this sealed version without freezing the live
                    # file or letting later saves alter historical evidence.
                    with resolved.open("rb") as source, _atomic_media_file(target) as snapshot:
                        shutil.copyfileobj(source, snapshot)
                    metadata = {}
                    if resolved.suffix.lower() in {'.png', '.jpg', '.jpeg', '.webp'}:
                        with Image.open(target) as image:
                            array = np.asarray(image)
                            metadata = {'shape': list(array.shape), 'dtype': str(array.dtype)}
                    return {"public_file": {
                        **metadata,
                        "source_path": (resolved.relative_to(self.run_dir).as_posix()
                                        if resolved.is_relative_to(self.run_dir) else str(resolved)),
                        "path": self._relative(target),
                        "sha256": _sha256_file(target),
                        "media_type": mimetypes.guess_type(target.name)[0] or "application/octet-stream",
                    }}
            return text
        scalar = _json_scalar(value)
        if scalar is not None or value is None:
            return scalar
        if isinstance(value, np.ndarray):
            if value.dtype.hasobject:
                # Object arrays (including np.asarray(None)) cannot be saved
                # without pickle. Preserve their public values recursively so
                # evidence recording does not replace Tool argument handling.
                return {"object_array": {
                    "shape": list(value.shape),
                    "values": self._externalize(
                        value.tolist(), directory, stem,
                        allow_public_artifacts=allow_public_artifacts,
                    ),
                }}
            if value.dtype == np.uint8 and value.ndim == 3 and value.shape[-1] == 3:
                return {"public_file": self._write_rgb(directory / f"{_slug(stem)}.png", value)}
            return {"array": self._write_array(directory / f"{_slug(stem)}.npy", value)}
        if hasattr(value, "detach") and hasattr(value, "cpu"):
            try:
                array = value.detach().cpu().numpy()
                return self._externalize(array, directory, stem, allow_public_artifacts=allow_public_artifacts)
            except Exception:
                pass
        if isinstance(value, Mapping):
            return {
                str(key): self._externalize(
                    item,
                    directory,
                    f"{stem}_{key}",
                    allow_public_artifacts=allow_public_artifacts,
                )
                for key, item in value.items()
                if str(key) not in PRIVILEGED_KEYS
            }
        if isinstance(value, (list, tuple)):
            return [
                self._externalize(
                    item,
                    directory,
                    f"{stem}_{index:04d}",
                    allow_public_artifacts=allow_public_artifacts,
                )
                for index, item in enumerate(value)
            ]
        # Open3D objects and other non-public implementation handles are not
        # serializable observations.  Record their type without repr(), which
        # can contain simulator paths or memory addresses.
        return {"python_type": type(value).__name__}

    def _capture_observation(self, context: Any, directory: Path) -> dict[str, Any]:
        if not self._profile.cameras:
            return {"status": "not_requested", "complete": True}
        capability = getattr(context, "runtime", None)
        runtime = getattr(capability, "runtime", None)
        capture = getattr(runtime, "capture_public_observation", None)
        if not callable(capture):
            return {
                "status": "unavailable",
                "error": "runtime does not implement capture_public_observation",
                "complete": False,
            }
        revision_reader = getattr(runtime, "get_public_observation_revision", None)
        revision = None
        if callable(revision_reader):
            try:
                revision = int(revision_reader())
            except Exception:
                revision = None
        if (
            revision is not None
            and self._last_observation_revision == revision
            and isinstance(self._last_observation, Mapping)
            and self._last_observation.get("camera_payloads") == dict(self._profile.cameras)
            and self._last_observation.get("complete")
        ):
            return {
                "status": "reused",
                "reference": self._last_observation.get("manifest"),
                "sim_step": revision,
                "complete": True,
            }
        try:
            observation = capture(camera_payloads=dict(self._profile.cameras))
        except Exception as error:
            return {
                "status": "capture_failed",
                "error": f"{type(error).__name__}: {error}",
                "complete": False,
            }
        # Store each synchronized simulator state once.  Operation manifests
        # reference this content-addressable timeline, so consecutive read-only
        # Tools do not duplicate three RGB-D camera payloads.
        self._observation_index += 1
        directory = self.observations_dir / f"obs_{self._observation_index:06d}"
        record: dict[str, Any] = {
            "status": "captured",
            "captured_at": _utc_now(),
            "sim_step": observation.get("sim_step"),
            "cameras": {},
            "camera_payloads": dict(self._profile.cameras),
            "complete": True,
        }
        cameras = observation.get("cameras", observation)
        for camera_name, payload_mode in self._profile.cameras:
            camera = cameras.get(camera_name) if isinstance(cameras, Mapping) else None
            if not isinstance(camera, Mapping):
                record["cameras"][camera_name] = {"error": "camera missing"}
                record["complete"] = False
                continue
            images = camera.get("images")
            rgb = images.get("rgb") if isinstance(images, Mapping) else None
            depth = images.get("depth") if isinstance(images, Mapping) else None
            camera_dir = directory / camera_name
            camera_record: dict[str, Any] = {}
            try:
                if rgb is None:
                    raise ValueError("RGB missing")
                camera_record["rgb"] = self._write_rgb(camera_dir / "rgb.png", rgb)
                if payload_mode == "rgb":
                    record["cameras"][camera_name] = camera_record
                    continue
                if depth is None:
                    raise ValueError("depth missing")
                camera_record["depth"] = self._write_array(camera_dir / "depth.npz", depth)
                intrinsics = camera.get("intrinsics")
                pose_world = camera.get("pose_mat")
                pose_base = camera.get("pose_mat_base")
                if intrinsics is None or pose_world is None or pose_base is None:
                    raise ValueError("camera intrinsics or extrinsics missing")
                camera_record["intrinsics"] = self._write_array(
                    camera_dir / "intrinsics.npy", intrinsics
                )
                camera_record["extrinsics_world"] = self._write_array(
                    camera_dir / "extrinsics_world.npy", pose_world
                )
                camera_record["extrinsics_base"] = self._write_array(
                    camera_dir / "extrinsics_base.npy", pose_base
                )
            except Exception as error:
                camera_record["error"] = f"{type(error).__name__}: {error}"
                record["complete"] = False
            record["cameras"][camera_name] = camera_record
        _atomic_json(directory / "observation.json", record)
        record["manifest"] = self._relative(directory / "observation.json")
        self._last_observation_revision = (
            int(record["sim_step"])
            if record.get("sim_step") is not None
            else revision
        )
        self._last_observation = record
        return record

    def begin_operation(
        self,
        *,
        operation_id: str,
        tool_id: str,
        public_name: str,
        side_effect: str,
        arguments: Mapping[str, Any],
        context: Any,
        state_before: Mapping[str, Any],
    ) -> dict[str, Any]:
        if self._active_operation_id is not None:
            raise RuntimeError("nested Agent evidence operations are not supported")
        self._active_operation_id = operation_id
        self._active_side_effect = side_effect
        self._profile = profile_for(public_name)
        self._phase_index = 0
        self._phase_records = []
        try:
            operation_dir = self.operations_dir / operation_id
            operation_dir.mkdir(parents=True, exist_ok=True)
            before = (self._capture_observation(context, operation_dir / "before")
                      if self._profile.before else {"status": "not_requested", "complete": True})
            self._before_snapshot = before
            initial = {
                "schema_version": SCHEMA_VERSION,
                "operation_id": operation_id,
                "tool_id": tool_id,
                "public_name": public_name,
                "side_effect": side_effect,
                "capture_profile": {"cameras": dict(self._profile.cameras), "before": self._profile.before, "after": self._profile.after, "phases": list(self._profile.phases)},
                "started_at": _utc_now(),
                "status": "running",
                "arguments": self._externalize(arguments, operation_dir / "data", "argument"),
                "state_before": state_before,
                "observation_before": before,
                "during": [],
            }
            _atomic_json(operation_dir / "manifest.json", initial)
            return before
        except BaseException:
            self._reset_active_operation()
            raise

    def _reset_active_operation(self) -> None:
        self._active_operation_id = None
        self._active_side_effect = None
        self._before_snapshot = None
        self._phase_records = []
        self._phase_index = 0

    def capture_phase(self, phase: str, details: Mapping[str, Any], context: Any) -> None:
        try:
            self._capture_phase(phase, details, context)
        except Exception as error:
            # Evidence I/O must not alter the robot action or its score.  The
            # incomplete marker is fail-closed later, before an Agent may
            # reason over this attempt.
            self._phase_records.append(
                {
                    "index": self._phase_index,
                    "phase": phase,
                    "phase_name": details.get("phase_name") or phase,
                    "details": {},
                    "observation": {
                        "status": "capture_failed",
                        "error": f"{type(error).__name__}: {error}",
                        "complete": False,
                    },
                }
            )
            self._phase_index += 1

    def _capture_phase(self, phase: str, details: Mapping[str, Any], context: Any) -> None:
        if self._active_operation_id is None or phase not in self._profile.phases:
            return
        operation_dir = self.operations_dir / self._active_operation_id
        index = self._phase_index
        self._phase_index += 1
        phase_name = details.get("phase_name") or phase
        directory = operation_dir / "during" / f"{index:03d}_{_slug(str(phase_name))}"
        observation = self._capture_observation(context, directory)
        self._phase_records.append(
            {
                "index": index,
                "phase": phase,
                "phase_name": phase_name,
                "details": self._externalize(
                    details, operation_dir / "data", f"phase_{index:03d}"
                ),
                "observation": observation,
            }
        )

    def finish_operation(
        self,
        *,
        event: Mapping[str, Any],
        raw_result: Any,
        context: Any,
    ) -> Path:
        operation_id = str(event["operation_id"])
        if self._active_operation_id != operation_id:
            raise RuntimeError("Agent evidence operation identity mismatch")
        try:
            operation_dir = self.operations_dir / operation_id
            # Read-only and artifact calls cannot advance the simulator.  Link the
            # exact before observation instead of rendering and duplicating it.
            interrupted = (event.get('recording_interrupted') is True
                           or (event.get('exception') or {}).get('type') == 'KeyboardInterrupt')
            if self._profile.after and interrupted:
                # The policy has stopped. A fresh render/state read can block
                # teardown and is not already-captured execution evidence.
                before = self._before_snapshot or {}
                after = {
                    'status': 'same_as_before',
                    'reference': before.get('manifest') or before.get('reference'),
                    'complete': bool(before.get('complete')),
                    'reason': 'execution_interrupted; no new final observation captured',
                }
            elif self._profile.after:
                after = self._capture_observation(context, operation_dir / "after")
            else:
                after = {"status": "not_requested", "complete": True}
            initial_manifest = json.loads(
                (operation_dir / "manifest.json").read_text(encoding="utf-8")
            )
            manifest = self._externalize(
                dict(event), operation_dir / "data", "event", allow_public_artifacts=True
            )
            manifest.update(
                schema_version=SCHEMA_VERSION,
                public_name=initial_manifest["public_name"],
                capture_profile=initial_manifest["capture_profile"],
                arguments=initial_manifest["arguments"],
                result=self._externalize(
                    raw_result,
                    operation_dir / "data",
                    "result",
                    allow_public_artifacts=True,
                ),
                observation_before=self._before_snapshot,
                during=self._phase_records,
                observation_after=after,
            )
            required_observations = [self._before_snapshot, after]
            required_observations.extend(
                item.get("observation") for item in self._phase_records
            )
            observations_complete = all(
                isinstance(item, Mapping) and bool(item.get("complete"))
                for item in required_observations
            )
            manifest["evidence_complete"] = observations_complete
            manifest_path = operation_dir / "manifest.json"
            _atomic_json(manifest_path, manifest)
            self.root.mkdir(parents=True, exist_ok=True)
            index_record = {
                "schema_version": SCHEMA_VERSION,
                "operation_id": operation_id,
                "tool_id": event["tool_id"],
                "status": event["status"],
                "failure_code": event.get("failure_code"),
                "evidence_complete": manifest["evidence_complete"],
                "manifest": self._relative(manifest_path),
            }
            with self.index_path.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(index_record, sort_keys=True) + "\n")
                stream.flush()
                os.fsync(stream.fileno())
            return manifest_path
        finally:
            self._reset_active_operation()


def validate_agent_evidence(root: str | Path) -> list[str]:
    token = _verification_hashes.set({})
    try:
        return _validate_agent_evidence(root)
    finally:
        _verification_hashes.reset(token)


def _validate_agent_evidence(root: str | Path) -> list[str]:
    """Return strict integrity issues for one ``agent_evidence`` directory."""

    root = Path(root).resolve()
    issues: list[str] = []
    protocol_path = root / "protocol.json"
    if not protocol_path.is_file():
        issues.append("missing protocol.json")
    else:
        try:
            protocol = json.loads(protocol_path.read_text(encoding="utf-8"))
            if protocol.get("schema_version") not in {1, SCHEMA_VERSION}:
                issues.append("unsupported protocol schema_version")
            if protocol.get("mode_invariant") is not True:
                issues.append("protocol is not mode-invariant")
            if tuple(protocol.get("cameras", ())) != CAMERA_NAMES:
                issues.append("protocol camera set is incomplete")
            if tuple(protocol.get("camera_payload", ())) != (
                "rgb",
                "metric_depth",
                "intrinsics",
                "extrinsics_world",
                "extrinsics_base",
            ):
                issues.append("protocol camera payload is incomplete")
        except json.JSONDecodeError as error:
            issues.append(f"invalid protocol.json: {error}")
    index = root / "evidence-index.jsonl"
    if not index.is_file():
        issues.append("missing evidence-index.jsonl")
        return issues
    records = []
    operation_ids: set[str] = set()
    for line_number, line in enumerate(index.read_text(encoding="utf-8").splitlines(), 1):
        try:
            record = json.loads(line)
            if not isinstance(record, Mapping):
                issues.append(f"index line {line_number}: record is not an object")
                continue
            records.append(record)
            operation_id = record.get("operation_id")
            if not isinstance(operation_id, str) or not operation_id:
                issues.append(f"index line {line_number}: invalid operation_id")
            elif operation_id in operation_ids:
                issues.append(f"duplicate operation_id in index: {operation_id}")
            else:
                operation_ids.add(operation_id)
        except json.JSONDecodeError as error:
            issues.append(f"invalid index line {line_number}: {error}")
    if not records:
        issues.append("evidence index contains no Tool operations")
    indexed_manifests: set[str] = set()
    for record in records:
        manifest_rel = record.get("manifest")
        if not isinstance(manifest_rel, str):
            issues.append(f"{record.get('operation_id')}: missing manifest reference")
            continue
        indexed_manifests.add(manifest_rel)
        manifest_path = _safe_evidence_path(root, manifest_rel)
        if manifest_path is None:
            issues.append(
                f"{record.get('operation_id')}: unsafe manifest path {manifest_rel}"
            )
            continue
        if not manifest_path.is_file():
            issues.append(f"{record.get('operation_id')}: missing {manifest_rel}")
            continue
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as error:
            issues.append(f"{record.get('operation_id')}: invalid manifest JSON: {error}")
            continue
        if not isinstance(manifest, Mapping):
            issues.append(f"{record.get('operation_id')}: manifest is not an object")
            continue
        operation_id = record.get("operation_id")
        if manifest.get("operation_id") != operation_id:
            issues.append(f"{operation_id}: manifest operation_id mismatch")
        if manifest.get("tool_id") != record.get("tool_id"):
            issues.append(f"{operation_id}: manifest tool_id mismatch")
        if manifest.get("status") != record.get("status"):
            issues.append(f"{operation_id}: manifest status mismatch")
        if manifest.get("schema_version") not in {1, SCHEMA_VERSION}:
            issues.append(f"{operation_id}: unsupported manifest schema_version")
        if bool(record.get("evidence_complete")) != bool(
            manifest.get("evidence_complete")
        ):
            issues.append(f"{operation_id}: index completeness mismatch")
        if not manifest.get("evidence_complete"):
            issues.append(f"{record.get('operation_id')}: evidence is incomplete")
        if manifest.get("schema_version") == 2:
            # Validate an archived observation against its recorded policy,
            # not the policy currently installed in the reader's process.
            profile = manifest.get("capture_profile")
            if not isinstance(profile, dict) or not isinstance(profile.get("cameras"), dict) or not isinstance(profile.get("phases"), list) or any(type(profile.get(k)) is not bool for k in ("before", "after")):
                issues.append(f"{operation_id}: invalid capture profile")
                continue
            for field, required in (("observation_before", profile["before"]), ("observation_after", profile["after"])):
                value = manifest.get(field) or {}
                if required == (value.get("status") == "not_requested"):
                    issues.append(f"{operation_id}: {field} does not match Tool capture policy")
            for item in manifest.get("during", []):
                if item.get("phase") not in profile["phases"]:
                    issues.append(f"{operation_id}: unexpected captured phase")
        for phase_name in ("observation_before", "observation_after"):
            phase = manifest.get(phase_name)
            if not isinstance(phase, Mapping) or not phase.get("complete"):
                issues.append(f"{record.get('operation_id')}: {phase_name} incomplete")
            else:
                _validate_observation_record(
                    root,
                    phase,
                    f"{operation_id}: {phase_name}",
                    issues,
                    expected_cameras=profile["cameras"] if manifest.get("schema_version") == 2 else None,
                )
        during = manifest.get("during")
        if not isinstance(during, list):
            issues.append(f"{operation_id}: during is not a list")
            during = []
        for phase_index, phase in enumerate(during):
            observation = phase.get("observation") if isinstance(phase, Mapping) else None
            if not isinstance(observation, Mapping) or not observation.get("complete"):
                issues.append(f"{operation_id}: during[{phase_index}] incomplete")
                continue
            _validate_observation_record(
                root,
                observation,
                f"{operation_id}: during[{phase_index}]",
                issues,
                expected_cameras=profile["cameras"] if manifest.get("schema_version") == 2 else None,
            )
        if (
            manifest.get("schema_version") == 1
            and manifest.get("side_effect") == "robot_motion"
            and manifest.get("status") not in {"exception", "interrupted"}
            and not during
        ):
            issues.append(f"{operation_id}: robot motion has no phase evidence")
        for path_record in _walk_file_records(manifest):
            artifact = _safe_evidence_path(root, path_record["path"])
            if artifact is None:
                issues.append(
                    f"{record.get('operation_id')}: unsafe path {path_record['path']}"
                )
                continue
            if not artifact.is_file():
                issues.append(f"{record.get('operation_id')}: missing {path_record['path']}")
            elif _sha256_file(artifact) != path_record["sha256"]:
                issues.append(f"{record.get('operation_id')}: hash mismatch {path_record['path']}")
            else:
                _validate_artifact_metadata(
                    artifact,
                    path_record,
                    str(record.get("operation_id")),
                    issues,
                )
        for reference in _walk_observation_references(manifest):
            referenced = _safe_evidence_path(root, reference)
            if referenced is None:
                issues.append(
                    f"{record.get('operation_id')}: unsafe observation reference {reference}"
                )
                continue
            if not referenced.is_file():
                issues.append(
                    f"{record.get('operation_id')}: missing observation reference {reference}"
                )
    actual_manifests = {
        path.relative_to(root).as_posix()
        for path in (root / "operations").glob("*/manifest.json")
    }
    for orphan in sorted(actual_manifests - indexed_manifests):
        issues.append(f"unindexed operation manifest: {orphan}")
    for missing in sorted(indexed_manifests - actual_manifests):
        issues.append(f"indexed operation manifest is absent: {missing}")
    observations_root = root / "observations"
    if observations_root.is_dir():
        for observation_dir in sorted(observations_root.glob("obs_*")):
            if not observation_dir.is_dir():
                issues.append(f"invalid observation entry: {observation_dir.name}")
                continue
            label = observation_dir.name
            observation_path = observation_dir / "observation.json"
            if not observation_path.is_file():
                issues.append(f"{label}: missing observation.json")
                continue
            try:
                observation = json.loads(observation_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError as error:
                issues.append(f"{label}: invalid observation JSON: {error}")
                continue
            if not isinstance(observation, Mapping):
                issues.append(f"{label}: observation JSON is not an object")
                continue
            _validate_observation_record(root, observation, label, issues)
    return issues


def seal_interrupted_agent_evidence(
    root: str | Path,
    *,
    failure_code: str = "POLICY_EXECUTION_INTERRUPTED",
) -> list[str]:
    """Seal Tools interrupted by an external policy timeout or worker stop.

    A hard process deadline can land after ``begin_operation`` persisted its
    manifest but before Python executes the ``finally`` block that indexes the
    operation.  That is a valid failed trial, not corrupt campaign state.  This
    function converts only unindexed, still-running manifests into explicit
    terminal ``interrupted`` records while preserving every captured frame.
    """
    root = Path(root).resolve()
    index_path = root / "evidence-index.jsonl"
    # A hard policy deadline can also land inside ``_capture_observation``:
    # camera files are written first and observation.json is the commit
    # marker.  Such an uncommitted directory is not Agent evidence and must
    # not poison an otherwise valid completed trial.  Preserve it next to the
    # evidence tree for operator forensics, but only when no committed Tool
    # manifest references it.  Referenced partial observations remain a hard
    # integrity failure.
    observation_references: set[str] = set()
    for manifest_path in sorted((root / "operations").glob("*/manifest.json")):
        try:
            manifest_payload = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        observation_references.update(_walk_observation_references(manifest_payload))
    observations_root = root / "observations"
    if observations_root.is_dir():
        for observation_dir in sorted(observations_root.glob("obs_*")):
            if not observation_dir.is_dir() or (observation_dir / "observation.json").is_file():
                continue
            relative = observation_dir.relative_to(root).as_posix()
            if any(
                reference == f"{relative}/observation.json"
                or reference.startswith(f"{relative}/")
                for reference in observation_references
            ):
                continue
            archive_root = root.with_name(root.name + "-interrupted-partials")
            target = archive_root / "observations" / observation_dir.name
            target.parent.mkdir(parents=True, exist_ok=True)
            suffix = 1
            while target.exists():
                target = target.with_name(f"{observation_dir.name}_{suffix:02d}")
                suffix += 1
            observation_dir.replace(target)
            _atomic_json(
                target / "partial-evidence.json",
                {
                    "schema_version": SCHEMA_VERSION,
                    "status": "interrupted_before_observation_commit",
                    "original_path": relative,
                    "archived_at": _utc_now(),
                },
            )
    indexed: set[str] = set()
    if index_path.is_file():
        for line in index_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            operation_id = record.get("operation_id")
            if isinstance(operation_id, str):
                indexed.add(operation_id)
    sealed: list[str] = []
    for manifest_path in sorted((root / "operations").glob("*/manifest.json")):
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        operation_id = manifest.get("operation_id")
        if not isinstance(operation_id, str) or operation_id in indexed:
            continue
        if manifest.get("status") != "running":
            continue
        before = manifest.get("observation_before")
        during = manifest.get("during") if isinstance(manifest.get("during"), list) else []
        complete = bool(isinstance(before, Mapping) and before.get("complete")) and all(
            isinstance(item, Mapping)
            and isinstance(item.get("observation"), Mapping)
            and item["observation"].get("complete")
            for item in during
        )
        manifest.update({
            "status": "interrupted",
            "failure_code": failure_code,
            "duration_s": None,
            "result": None,
            "planner": None,
            "exception": {
                "type": "ExternalPolicyInterruption",
                "message": "policy execution ended before Tool return",
            },
            "observation_after": {
                "status": "same_as_before",
                "reference": (
                    before.get("manifest") or before.get("reference")
                    if isinstance(before, Mapping)
                    else None
                ),
                "complete": complete,
            },
            "evidence_complete": complete,
            "evidence_terminalization": "controller_sealed_external_interruption",
        })
        if manifest.get("schema_version") == 2 and not (manifest.get("capture_profile") or {}).get("after"):
            manifest["observation_after"] = {"status": "not_requested", "complete": True}
        _atomic_json(manifest_path, manifest)
        index_record = {
            "schema_version": SCHEMA_VERSION,
            "operation_id": operation_id,
            "tool_id": manifest.get("tool_id"),
            "status": "interrupted",
            "failure_code": failure_code,
            "evidence_complete": complete,
            "manifest": manifest_path.relative_to(root).as_posix(),
        }
        index_path.parent.mkdir(parents=True, exist_ok=True)
        with index_path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(index_record, sort_keys=True) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        indexed.add(operation_id)
        sealed.append(operation_id)
    return sealed


def _safe_evidence_path(root: Path, relative: str) -> Path | None:
    if not isinstance(relative, str) or not relative:
        return None
    candidate = (root / relative).resolve()
    try:
        candidate.relative_to(root)
    except ValueError:
        return None
    return candidate


def _validate_observation_record(
    root: Path,
    observation: Mapping[str, Any],
    label: str,
    issues: list[str],
    seen_references: set[Path] | None = None,
    expected_cameras: Mapping[str, str] | None = None,
) -> None:
    status = observation.get("status")
    if status == "not_requested":
        if expected_cameras is None:
            issues.append(f"{label}: legacy evidence cannot omit observations")
        return
    if status in {"reused", "same_as_before"}:
        reference = observation.get("reference")
        referenced = _safe_evidence_path(root, reference) if isinstance(reference, str) else None
        if referenced is None or not referenced.is_file():
            issues.append(f"{label}: invalid observation reference")
            return
        seen = set() if seen_references is None else seen_references
        if referenced in seen:
            issues.append(f"{label}: cyclic observation reference")
            return
        seen.add(referenced)
        try:
            canonical = json.loads(referenced.read_text(encoding="utf-8"))
        except json.JSONDecodeError as error:
            issues.append(f"{label}: invalid referenced observation JSON: {error}")
            return
        if not isinstance(canonical, Mapping):
            issues.append(f"{label}: referenced observation is not an object")
            return
        _validate_observation_record(
            root,
            canonical,
            f"{label} reference",
            issues,
            seen,
            expected_cameras,
        )
        return
    if status != "captured":
        issues.append(f"{label}: unsupported observation status {status!r}")
        return
    if not isinstance(observation.get("sim_step"), int):
        issues.append(f"{label}: missing integer sim_step")
    cameras = observation.get("cameras")
    if not isinstance(cameras, Mapping):
        issues.append(f"{label}: cameras missing")
        return
    selected = observation.get("camera_payloads", {name: "rgbd" for name in CAMERA_NAMES})
    if not isinstance(selected, Mapping) or any(name not in CAMERA_NAMES or mode not in {"rgb", "rgbd"} for name, mode in selected.items()):
        issues.append(f"{label}: invalid camera selection")
        return
    if expected_cameras is not None and selected != expected_cameras:
        issues.append(f"{label}: camera payloads differ from Tool capture policy")
    if set(cameras) != set(selected):
        issues.append(f"{label}: camera set is incomplete or contains extras")
    for camera_name, mode in selected.items():
        camera = cameras.get(camera_name)
        if not isinstance(camera, Mapping):
            issues.append(f"{label}: {camera_name} missing")
            continue
        for payload_name in (("rgb",) if mode == "rgb" else CAMERA_PAYLOAD_NAMES):
            payload = camera.get(payload_name)
            if not (
                isinstance(payload, Mapping)
                and isinstance(payload.get("path"), str)
                and isinstance(payload.get("sha256"), str)
                and isinstance(payload.get("shape"), list)
                and isinstance(payload.get("dtype"), str)
            ):
                issues.append(
                    f"{label}: {camera_name}.{payload_name} metadata incomplete"
                )
                continue
            artifact = _safe_evidence_path(root, payload["path"])
            if artifact is None:
                issues.append(
                    f"{label}: unsafe {camera_name}.{payload_name} path"
                )
            elif not artifact.is_file():
                issues.append(
                    f"{label}: missing {camera_name}.{payload_name} artifact"
                )
            elif _sha256_file(artifact) != payload["sha256"]:
                issues.append(
                    f"{label}: hash mismatch {camera_name}.{payload_name}"
                )
            else:
                _validate_artifact_metadata(artifact, payload, label, issues)


def _validate_artifact_metadata(
    artifact: Path,
    record: Mapping[str, Any],
    operation_id: str,
    issues: list[str],
) -> None:
    expected_shape = tuple(record.get("shape", ()))
    expected_dtype = record.get("dtype")
    # Generic public documents/videos have a content hash but no array schema.
    if "shape" not in record:
        return
    try:
        if artifact.suffix.lower() == ".npy":
            array = np.load(artifact, allow_pickle=False, mmap_mode="r")
            actual_shape = tuple(array.shape)
            actual_dtype = str(array.dtype)
        elif artifact.suffix.lower() == ".npz":
            # The complete archive hash was checked above. Shape and dtype
            # only need the NPY header, not decompression of every pixel.
            with zipfile.ZipFile(artifact) as archive:
                member = str(record.get("array_name", "depth")) + ".npy"
                info = archive.getinfo(member)
                with archive.open(member) as stream:
                    version = np.lib.format.read_magic(stream)
                    if version == (1, 0):
                        shape, _, dtype = np.lib.format.read_array_header_1_0(stream)
                    elif version == (2, 0):
                        shape, _, dtype = np.lib.format.read_array_header_2_0(stream)
                    else:
                        raise ValueError(f"unsupported NPY header {version}")
                    if dtype.hasobject or stream.tell() + math.prod(shape) * dtype.itemsize != info.file_size:
                        raise ValueError("unsafe or truncated depth array")
                    actual_shape, actual_dtype = tuple(shape), str(dtype)
        elif artifact.suffix.lower() == ".png":
            with Image.open(artifact) as image:
                width, height = image.size
                channels = len(image.getbands())
            actual_shape = (height, width, channels)
            actual_dtype = "uint8"
        else:
            return
    except Exception as error:
        issues.append(
            f"{operation_id}: unreadable artifact {record.get('path')}: "
            f"{type(error).__name__}: {error}"
        )
        return
    if actual_shape != expected_shape:
        issues.append(
            f"{operation_id}: shape mismatch {record.get('path')} "
            f"({actual_shape} != {expected_shape})"
        )
    if actual_dtype != expected_dtype:
        issues.append(
            f"{operation_id}: dtype mismatch {record.get('path')} "
            f"({actual_dtype} != {expected_dtype})"
        )


def _walk_file_records(value: Any):
    if isinstance(value, Mapping):
        if isinstance(value.get("path"), str) and isinstance(value.get("sha256"), str):
            yield value
        for item in value.values():
            yield from _walk_file_records(item)
    elif isinstance(value, list):
        for item in value:
            yield from _walk_file_records(item)


def _walk_observation_references(value: Any):
    if isinstance(value, Mapping):
        if value.get("status") in {"reused", "same_as_before"} and isinstance(
            value.get("reference"), str
        ):
            yield value["reference"]
        for item in value.values():
            yield from _walk_observation_references(item)
    elif isinstance(value, list):
        for item in value:
            yield from _walk_observation_references(item)


__all__ = [
    "AgentEvidenceRecorder",
    "CAMERA_NAMES",
    "SCHEMA_VERSION",
    "VISUAL_PHASES",
    "seal_interrupted_agent_evidence",
    "validate_agent_evidence",
]
