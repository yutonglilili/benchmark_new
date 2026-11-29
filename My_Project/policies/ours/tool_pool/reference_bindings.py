"""Versioned name bindings for interpreting sealed evidence, independent of physical capture."""

from pathlib import Path
from functools import lru_cache
import re

from .facts import reference_catalog as captured_catalog, resolve as captured_reference
from .storage import identity, read_json


CATALOG = Path(__file__).with_name("scene_entity_names.json")


def reference_catalog():
    catalog = captured_catalog()
    for profile in catalog.values():
        profile["selectors"]["entity_binding"] = "public context field selecting the subject; entity_id is an alternative; a robot profile also accepts robot_id"
        if profile["subject_kind"] in ("entity", "joint", "camera", "robot"):
            profile["selectors"]["entity_id"] = "exact recorded entity or joint ID, alternative to entity_binding"
        for key, example in (("camera_binding", "context.input_camera"), ("time_binding", "context.input_frame")):
            if key in profile["selectors"]:
                profile["selectors"][key] = "required public-context selector, normally " + example
    return catalog


def package_binding(task_id, issued):
    if issued.is_file():
        previous = read_json(issued)
        return {field: previous[field] for field in ("scene_entity_binding", "scene_entity_names")
                if field in previous}
    task = read_json(CATALOG).get(task_id)
    if not task:
        return {}
    revision = task["current"]
    names = task["versions"][revision]
    return dict(scene_entity_binding=[revision, task_id],
                scene_entity_names={label: entity for label, (entity, _) in names.items()})


@lru_cache(maxsize=64)
def registered_names(revision, task_id):
    try:
        return read_json(CATALOG)[task_id]["versions"][revision]
    except KeyError as exc:
        raise RuntimeError("unknown sealed scene entity binding") from exc


def resolve(spec, context, source, ref, phase):
    if "entity_id" in spec:
        return captured_reference(
            dict(spec, entity_binding="context._reference_entity"),
            dict(context, _reference_entity=spec["entity_id"]), source, ref, phase,
        )
    binding = spec.get("scene_entity_binding")
    if binding is not None and "entity_binding" in spec:
        revision, task_id = binding
        names = registered_names(revision, task_id)
        field = spec["entity_binding"].removeprefix("context.")
        label = context.get(field)
        entry = names.get(label) if isinstance(label, str) else None
        if entry and source.get("private_fact_index"):
            index = read_json(Path(source["private_fact_index"]))
            sample = index["calls"].get(identity(ref), {}).get(spec.get("sample_phase", phase), {})
            entities = sample.get("catalog", {}).get("entities", {})
            entity, prim = entry
            path = entities.get(entity, "")
            if (label not in entities and label not in index.get("entity_aliases", {})
                    and re.fullmatch(r"/World/envs/env_[0-9]+/scene/" + re.escape(prim), path)):
                context = dict(context, **{field: entity})
    # The physical reader verifies the original index and payload digests, units, camera and frame.
    return captured_reference(spec, context, source, ref, phase)
