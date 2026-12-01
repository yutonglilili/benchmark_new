"""Bind reference profiles to a single recorded invocation and checkpoint."""

from pathlib import Path
from .storage import identity as fingerprint
from .native import sha_file
from .storage import read_json

from .reference_core import PROFILES, JOINT_READS, reference_catalog, resolve_reference


class SealedEvidence:
    """Host-only integrity-checked transport; computations live in reference_core."""
    def __init__(self, source):
        self.source = source
        self.available = bool(source.get("private_fact_index"))
        self.path = Path(source["private_fact_index"]) if self.available else None
        self._index = None

    @property
    def index(self):
        if self._index is None:
            if self.source["files"].get(str(self.path)) != sha_file(self.path):
                raise RuntimeError("fact index changed")
            self._index = read_json(self.path)
        return self._index

    def sample(self, ref, phase):
        return self.index["calls"].get(fingerprint(ref), {}).get(phase, {})

    def reset_sample(self):
        return self.sample("capture_1", "after")

    def read(self, sample, method, args, kwargs=None):
        return sample_reading(self.path, self.source, sample, method, args, kwargs)

    def ik_files(self, state):
        return ik_files(state, self.path, self.source)


def resolve(spec, context, source, ref, phase):
    return resolve_reference(spec, context, ref, phase, SealedEvidence(source))


def sample_reading(index_path, source, sample, method, args, kwargs=None):
    from policies.ours.privileged.output import load

    for query in sample.get("queries", []):
        if (query["method"] != method or query["status"] != "ok" or query["args"] != args
                or query.get("kwargs", {}) != (kwargs or {})):
            continue
        file = index_path.parent / query["manifest"]
        if not file.resolve().is_relative_to(index_path.parent.resolve()) or str(file) not in source["files"]:
            raise RuntimeError("unsealed reference")
        if query["files_sha256"].get(file.name) != source["files"][str(file)]:
            raise RuntimeError("unsealed reference manifest")
        for name, sha in query["files_sha256"].items():
            payload = file.parent / name
            if source["files"].get(str(payload)) != sha or sha_file(payload) != sha:
                raise RuntimeError("reference payload changed")
        reading = load(file)
        if vars(reading.stamp) == sample["stamp"]:
            if method == "get_pose":
                from ..pose_api import Pose
                return Pose.from_privileged(reading.data)
            return reading.data
        raise RuntimeError("reference simulation stamp changed")
    return None


def seal_ik_model(backend, directory):
    """Seal the exact read-only model once for all checkpoints of this trial."""
    from importlib.metadata import version
    from robolab.core.motion import lift2_model
    from .storage import publish_bytes

    files = {
        "ik_model.py": Path(lift2_model.__file__),
        "lift2.urdf": backend._kinematics.urdf_path,
        "historical_ik.py": Path(__file__).with_name("historical_ik.py"),
    }
    return dict(
        sha256={
            name: sha_file(publish_bytes(directory / "ik" / name, path.read_bytes())) for name, path in files.items()
        },
        dependencies={name: version(name) for name in ("numpy", "scipy", "yourdfpy", "trimesh")},
        joint_names=list(lift2_model.FULL_JOINT_NAMES),
        tcp_links=[lift2_model.TCP_LINK_NAMES[i] for i in (0, 1)],
    )


def capture_ik(backend, model):
    position, quaternion, _ = backend.get_base_pose_world()
    return dict(
        model,
        base_position_world=position.tolist(),
        base_quaternion_wxyz_world=quaternion.tolist(),
        joint_positions=backend.get_joint_positions().tolist(),
    )


def ik_files(state, index, source):
    files = {}
    for name in ("historical_ik.py", "ik_model.py", "lift2.urdf"):
        path = index.parent / "ik" / name
        if state["sha256"][name] != source["files"].get(str(path)) or sha_file(path) != state["sha256"][name]:
            raise RuntimeError("unsealed historical IK asset")
        files[name] = path
    return files
