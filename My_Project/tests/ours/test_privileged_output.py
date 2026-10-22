"""Bounded output and lossless data contracts, including large collections."""
import json

import numpy as np
import pytest

from policies.ours.privileged.types import PrivilegedDataError, Reading, Stamp, freeze


def reading(data):
    return Reading(data, Stamp(1, 20, 4, .25), "test_source")


class NoExpansion(np.ndarray):
    def tolist(self):
        raise AssertionError("large arrays must never expand into text")


def test_large_arrays_and_collections_have_bounded_text_and_real_pagination():
    vertices = np.zeros((100_000, 3)).view(NoExpansion)
    triangles = np.zeros((90_000, 3), dtype=np.int64).view(NoExpansion)
    result = reading({"shapes": tuple({"prim_path": f"/World/envs/env_0/scene/mesh_{i}",
                                      "vertices_world": vertices, "triangles": triangles,
                                      "bounds_world": np.array([[0, 0, 0], [1, 2, 3]])}
                                     for i in range(800))})
    summary = result.to_dict()
    assert len(json.dumps(summary)) <= 8192
    assert len(repr(result)) <= 8192
    page = summary["data"]["shapes"]
    assert page["count"] == 800 and page["offset"] == 0
    assert len(page["items"]) == page["next_offset"]
    array = page["items"][0]["vertices_world"]
    assert array["shape"] == [100_000, 3] and array["data_path"] == "/shapes/0/vertices_world"
    next_page = result.to_dict(offset=page["next_offset"])["data"]["shapes"]
    assert next_page["items"][0]["prim_path"].endswith(f"mesh_{page['next_offset']}")
    assert next_page["items"][0]["vertices_world"]["data_path"] == f"/shapes/{page['next_offset']}/vertices_world"
    assert result.data["shapes"][799]["vertices_world"] is vertices


def test_small_numerical_readings_remain_directly_readable():
    result = reading({"position": np.array([1., 2., 3.]), "quaternion_wxyz": np.array([1., 0, 0, 0]),
                      "forces_world": np.zeros((2, 3))})
    assert result.to_dict()["data"] == {"position": [1., 2., 3.], "quaternion_wxyz": [1., 0, 0, 0],
                                         "forces_world": [[0., 0., 0.], [0., 0., 0.]]}


def test_budget_applies_to_large_strings_and_nested_containers():
    nested = {"long": "x" * 1_000_000}
    for _ in range(30):
        nested = {"child": nested}
    result = reading({"shapes": [{"name": "y" * 10_000, "child": nested} for _ in range(100)]})
    assert len(result.to_json(max_chars=1024)) <= 1024
    assert result.to_dict(max_chars=1024)["output"]["mode"] == "summary"


def test_snapshots_restore_exact_values_types_stamps_and_all_omitted_items(tmp_path):
    rng = np.random.default_rng(42)
    vertices = rng.normal(size=(1200, 3))
    triangles = rng.integers(0, 1200, (2000, 3), dtype=np.int64)
    mask = rng.random((256, 256)) > .9
    original = reading(freeze({"meshes": [{"vertices_world": vertices, "triangles": triangles}] * 20,
                               "mask": mask, "lower": -np.inf, "upper": np.inf}))
    saved = original.save(tmp_path)
    assert len(json.dumps(saved, allow_nan=False)) <= 8192
    restored = Reading.load(saved["output"]["artifact"]["manifest_path"])
    assert restored.stamp == original.stamp and restored.source == original.source
    assert len(restored.data["meshes"]) == 20
    for mesh in restored.data["meshes"]:
        np.testing.assert_array_equal(mesh["vertices_world"], vertices)
        np.testing.assert_array_equal(mesh["triangles"], triangles)
        assert mesh["triangles"].dtype == np.int64
        assert not mesh["vertices_world"].flags.writeable
    np.testing.assert_array_equal(restored.data["mask"], mask)
    assert restored.data["mask"].dtype == np.bool_
    assert restored.data["lower"] == -np.inf and restored.data["upper"] == np.inf
    assert original.save(tmp_path)["output"]["artifact"] != saved["output"]["artifact"]


def test_snapshot_rejects_mismatching_array_metadata(tmp_path):
    result = reading({"mask": np.ones((8, 8), dtype=bool)})
    saved = result.save(tmp_path)
    from pathlib import Path
    path = Path(saved["output"]["artifact"]["manifest_path"])
    manifest = json.loads(path.read_text())
    manifest["data"]["mask"]["shape"] = [9, 9]
    path.write_text(json.dumps(manifest))
    with pytest.raises(PrivilegedDataError, match="invalid_snapshot"):
        Reading.load(path)


def test_nonfinite_limits_are_strict_json_and_not_silently_replaced():
    result = reading({"lower": -np.inf, "upper": np.float64(np.inf)})
    output = json.loads(result.to_json())
    assert output["data"] == {"lower": {"$float": "-inf"}, "upper": {"$float": "inf"}}
    json.dumps(output, allow_nan=False)


@pytest.mark.parametrize("options", [{"max_chars": 100}, {"max_items": 0}, {"offset": -1}])
def test_invalid_output_parameters_fail_explicitly(options):
    with pytest.raises(ValueError):
        reading({}).to_dict(**options)
