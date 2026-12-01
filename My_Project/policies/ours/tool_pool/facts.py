"""Bind reference profiles to a single recorded invocation and checkpoint."""

from pathlib import Path
from .storage import identity as fingerprint
from .native import sha_file
from .storage import read_json

from .reference_core import PROFILES, JOINT_READS, reference_catalog, resolve_reference

EVIDENCE_CACHE_BYTES=32*1024*1024


class SealedEvidence:
    """Host-only integrity-checked transport; computations live in reference_core."""
    def __init__(self, source, *, cache_limit=None):
        self.source = source
        self.available = bool(source.get("private_fact_index"))
        self.path = Path(source["private_fact_index"]) if self.available else None
        self._index = None
        self.cache_limit=EVIDENCE_CACHE_BYTES if cache_limit is None else cache_limit
        self.cache_bytes=0
        self._memo={}

    def remember(self,key,value,size):
        if key not in self._memo and self.cache_bytes+size<=self.cache_limit:
            self._memo[key]=value
            self.cache_bytes+=size
        return value

    def bytes(self,path):
        import hashlib
        path=Path(path);expected=self.source['files'].get(str(path))
        key=('bytes',str(path),expected)
        if key in self._memo:return self._memo[key]
        if expected is None or path.is_symlink():raise RuntimeError('unsealed evidence: '+str(path))
        data=path.read_bytes()
        if hashlib.sha256(data).hexdigest()!=expected:raise RuntimeError('evidence payload changed: '+str(path))
        return self.remember(key,data,len(data))

    @property
    def index(self):
        if self._index is None:
            import json
            self._index = json.loads(self.bytes(self.path))
        return self._index

    def sample(self, ref, phase):
        return self.index["calls"].get(fingerprint(ref), {}).get(phase, {})

    def reset_sample(self):
        return self.sample("capture_1", "after")

    def read(self, sample, method, args, kwargs=None):
        import json
        from copy import deepcopy
        from ..privileged.output import load
        def size(value):
            from dataclasses import is_dataclass,fields
            if hasattr(value,'nbytes'):return value.nbytes
            if is_dataclass(value):return sum(size(getattr(value,f.name)) for f in fields(value))
            if isinstance(value,dict):return sum(size(v) for v in value.values())
            if isinstance(value,(list,tuple)):return sum(map(size,value))
            return 0
        for query in sample.get('queries',[]):
            if query['method']!=method or query['status']!='ok' or query['args']!=args or query.get('kwargs',{})!=(kwargs or {}):continue
            key=('query',fingerprint([sample['stamp'],query]))
            if key in self._memo:return deepcopy(self._memo[key])
            file=self.path.parent/query['manifest']
            if not file.resolve().is_relative_to(self.path.parent.resolve()):raise RuntimeError('unsealed reference path')
            if any(Path(name).is_absolute() or '..' in Path(name).parts for name in query['files_sha256']):
                raise RuntimeError('invalid reference payload path')
            payload={name:self.bytes(file.parent/name) for name,expected in query['files_sha256'].items()
                     if self.source['files'].get(str(file.parent/name))==expected}
            if len(payload)!=len(query['files_sha256']):raise RuntimeError('unsealed reference manifest')
            manifest=payload[file.name]
            description=json.loads(manifest)
            arrays_name=description['arrays_file']
            if arrays_name not in payload:raise RuntimeError('unsealed array archive')
            reading=load(file,manifest_bytes=manifest,arrays_bytes=payload[arrays_name])
            if vars(reading.stamp)!=sample['stamp']:raise RuntimeError('reference simulation stamp changed')
            value=reading.data
            if method=='get_pose':
                from ..pose_api import Pose
                value=Pose.from_privileged(value)
            self.remember(key,value,size(value))
            return deepcopy(value)
        return None

    def ik_files(self, state):
        return ik_files(state,self.path,self.source,evidence=self)


def resolve(spec, context, source, ref, phase, *, evidence=None):
    return resolve_reference(spec, context, ref, phase, evidence or SealedEvidence(source))


def sample_reading(index_path, source, sample, method, args, kwargs=None):
    evidence=SealedEvidence(source)
    if evidence.path!=index_path:raise RuntimeError('reference index identity mismatch')
    return evidence.read(sample,method,args,kwargs)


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


def ik_files(state, index, source, *, evidence=None):
    files = {}
    for name in ("historical_ik.py", "ik_model.py", "lift2.urdf"):
        path = index.parent / "ik" / name
        if state["sha256"][name] != source["files"].get(str(path)):
            raise RuntimeError("unsealed historical IK asset")
        files[name] = (evidence or SealedEvidence(source)).bytes(path)
    return files
