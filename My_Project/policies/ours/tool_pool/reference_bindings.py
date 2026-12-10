"""Versioned name bindings for interpreting sealed evidence, independent of physical capture."""

from pathlib import Path
from functools import lru_cache

from .facts import reference_catalog as captured_catalog, resolve as captured_reference
from .storage import identity, read_json
from .reference_core import bind_scene_name, binding_context


CATALOG = Path(__file__).with_name("scene_entity_names.json")


def reference_catalog():
    catalog = captured_catalog()
    for profile in catalog.values():
        profile["selectors"]["entity_binding"] = "public context field selecting the subject; entity_id is an alternative; a robot profile also accepts robot_id"
        if profile["subject_kind"] in ("entity", "joint", "camera", "robot"):
            profile["selectors"]["entity_id"] = "exact recorded entity or joint ID, alternative to entity_binding"
        for key, example in (("camera_binding", "context.input_camera"), ("time_binding", "context.input_frame")):
            if key in profile["selectors"]:
                profile["selectors"][key] = ("Host reference-binding selector from the verified anchor capture; not a required public tool input"
                    if key == "time_binding" else "required public-context selector, normally " + example)
    return catalog


def package_binding(task_id, issued):
    if issued.is_file():
        previous = read_json(issued)
        return {field: previous[field] for field in ("scene_entity_binding", "scene_entity_names", "scene_entity_validation")
                if field in previous}
    task = read_json(CATALOG).get(task_id)
    if not task:
        return {}
    revision = task["current"]
    names = task["versions"][revision]
    return dict(scene_entity_binding=[revision, task_id],
                scene_entity_names={label: entity for label, (entity, _) in names.items()},
                scene_entity_validation=names)


@lru_cache(maxsize=64)
def registered_names(revision, task_id):
    try:
        return read_json(CATALOG)[task_id]["versions"][revision]
    except KeyError as exc:
        raise RuntimeError("unknown sealed scene entity binding") from exc


def resolve(spec, context, source, ref, phase, *, evidence=None, anchor_context=None):
    from .facts import SealedEvidence
    evidence=evidence or SealedEvidence(source)
    if "entity_id" in spec:
        context = dict(context, _reference_entity=spec["entity_id"])
        spec = dict(spec, entity_binding="context._reference_entity")
    if not evidence.available:
        return captured_reference(spec, context, source, ref, phase, evidence=evidence)
    binding = spec.get("scene_entity_binding")
    if "entity_id" not in spec and binding is not None and "entity_binding" in spec:
        revision, task_id = binding
        names = registered_names(revision, task_id)
        if source.get("private_fact_index"):
            index = evidence.index
            sample = index["calls"].get(identity(ref), {}).get(spec.get("sample_phase", phase), {})
            context = bind_scene_name(spec, context, sample, index.get("entity_aliases", {}), names)
    anchor = anchor_context if anchor_context is not None else context
    capture = anchor.get("capture_id")
    if capture is not None and (anchor_context is not None or capture == ref):
        context = binding_context(spec, context, evidence.sample(capture, "after"), evidence.index.get("entity_aliases", {}))
    # The physical reader verifies the original index and payload digests, units, camera and frame.
    return captured_reference(spec, context, source, ref, phase,evidence=evidence)
