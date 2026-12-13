"""A2 preview transport over only the snapshots published in the current workspace."""
import hashlib
from pathlib import Path

if __package__:
    from .reference_core import bind_scene_name, binding_context, resolve_reference
else:
    from reference_core import bind_scene_name, binding_context, resolve_reference


class MissingPublishedEvidence(Exception):
    pass


class PublishedEvidence:
    def __init__(self, facts, inputs):
        self.available = facts is not None
        self.facts = facts or {}
        self.inputs = Path(inputs).resolve()
        self.index = {"entity_aliases": self.facts.get("entity_aliases", {})}
        self.scenes = {}
        if facts is not None:
            if __package__:
                from ..inner.snapshot import SnapshotScene
            else:
                from snapshot import SnapshotScene
            root = Path(facts["root"])
            if not root.is_absolute():
                root = self.inputs.parent / root
            if (any(p.is_symlink() for p in (root,*root.parents) if p.is_relative_to(self.inputs))
                    or not root.resolve().is_relative_to(self.inputs)):
                raise ValueError("published snapshot root outside current inputs")
            self.facts = dict(facts, root=str(root.resolve()))
            for phase in ("before", "after", "terminal"):
                if phase in facts:
                    self.scenes[id(facts[phase])] = SnapshotScene(self.facts, phase=phase)

    def sample(self, ref, phase):
        if self.facts.get("call_id") != ref:
            return {}
        return self.facts.get(phase, {})

    def reset_sample(self):
        # An ordinary snapshot does not establish the trusted reset anchor.
        if self.facts.get("call_id") == "capture_1":
            return self.facts.get("after", {})
        return {}

    def read(self, sample, method, args, kwargs=None):
        matching = [q for q in sample.get("queries", [])
                    if q["method"] == method and q["args"] == args and q.get("kwargs", {}) == (kwargs or {})]
        if not matching or matching[0]["status"] != "ok":
            return None
        # Lookup/missing-data is dealt with above. Integrity failures propagate.
        return self.scenes[id(sample)]._read(method, tuple(args), kwargs or {}).data

    def ik_files(self, state):
        root = Path(self.facts["root"]) / "ik"
        files = {}
        for name in ("historical_ik.py", "ik_model.py", "lift2.urdf"):
            path = root / name
            if not path.is_file():
                raise MissingPublishedEvidence("published historical IK asset unavailable: " + name)
            if hashlib.sha256(path.read_bytes()).hexdigest() != state["sha256"][name]:
                raise ValueError("published historical IK asset integrity failure")
            files[name] = path
        return files


def resolve_published(spec, context, evidence, capture_id, packet, *, anchor_context=None):
    if "entity_id" in spec:
        spec = dict(spec, entity_binding="context._reference_entity")
        context = dict(context, _reference_entity=spec["entity_id"])
    elif spec.get("scene_entity_binding") is not None and "entity_binding" in spec:
        phase = spec.get("sample_phase", "after")
        sample = evidence.sample(capture_id, phase)
        names = packet.get("scene_entity_validation")
        label = context.get(spec["entity_binding"].removeprefix("context."))
        entities = sample.get("catalog", {}).get("entities", {})
        aliases = evidence.index.get("entity_aliases", {})
        if isinstance(label, str) and label and label not in entities and label not in aliases and names is None:
            return dict(available=False, value=None, semantic=spec["semantic"], frame=spec["frame"],
                        unit=spec["unit"], capture_id=capture_id, phase=phase,
                        reason="verified scene-name/prim correspondence not published")
        context = bind_scene_name(spec, context, sample, aliases, names or {})
    context = binding_context(spec, context, evidence.sample(capture_id, "after"), evidence.index.get("entity_aliases", {}), anchor_context=anchor_context)
    try:
        result = resolve_reference(spec, context, capture_id, "after", evidence)
    except MissingPublishedEvidence as exc:
        # Only explicit transport unavailability, never checksum/stamp errors.
        result = dict(available=False, value=None, semantic=spec["semantic"], frame=spec["frame"],
                      unit=spec["unit"], capture_id=capture_id, reason=str(exc))
    if not result["available"] and "reason" not in result:
        result["reason"] = "required published query, matching unit, or trusted reset anchor unavailable"
    return result
