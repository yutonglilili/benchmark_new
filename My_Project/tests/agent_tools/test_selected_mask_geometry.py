from types import SimpleNamespace

import numpy as np
import pytest

from robolab.agent_tools import create_default_registry
from robolab.core.capabilities.lift2 import Lift2ToolCapabilities, segmented_world_points


def capability():
    depth = np.arange(42, dtype=float).reshape(6, 7) * .001 + 1.
    pose = np.eye(4); pose[:3, 3] = [2., -1., .5]
    camera = {'images': {'rgb': np.zeros((6, 7, 3), dtype=np.uint8), 'depth': depth},
              'intrinsics': np.array([[10., 0., 3.], [0., 10., 2.], [0., 0., 1.]]),
              'pose_mat': pose}
    runtime = SimpleNamespace(get_camera_observation=lambda name: camera, debug_enabled=False)
    cap = Lift2ToolCapabilities(runtime)
    def geometry(frame, mask):
        points = segmented_world_points(frame, mask)
        return points, SimpleNamespace(center=points.mean(axis=0), R=np.eye(3), extent=np.ptp(points, axis=0))
    cap._filtered_object_geometry = geometry
    cap.segment_sam3_text_prompt = lambda *_: pytest.fail('A supplied mask must not be replaced by text segmentation')
    return cap, camera


def test_selected_mask_projects_only_its_public_depth_pixels():
    cap, camera = capability()
    mask = np.zeros((6, 7), dtype=bool); mask[1:4, 4:6] = True
    position, quaternion, extent, points, _ = cap.get_object_pose('chosen handle', True, mask=mask)
    rows, cols = np.nonzero(mask); depth = camera['images']['depth'][rows, cols]
    expected = np.column_stack(((cols-3)*depth/10+2, (rows-2)*depth/10-1, depth+.5))
    np.testing.assert_allclose(points, expected)
    np.testing.assert_allclose(position, expected.mean(axis=0))
    np.testing.assert_allclose(quaternion, [1., 0., 0., 0.])
    np.testing.assert_allclose(extent, np.ptp(expected, axis=0))
    # Robot motion is absent. Changing a public pixel selection changes the
    # geometric target rather than querying any object's simulator identity.
    other = np.zeros_like(mask); other[1:4, 1:3] = True
    assert cap.get_object_pose('same descriptive label', mask=other)[0][0] < position[0]


@pytest.mark.parametrize('mask', [np.ones((5, 7)), np.ones((1, 6, 7)),
                               np.full((6, 7), 2), np.full((6, 7), np.nan),
                               np.full((6, 7), 'yes')])
def test_incompatible_masks_are_rejected(mask):
    cap, _ = capability()
    with pytest.raises(ValueError, match='[Mm]ask|binary'):
        cap.get_object_pose('handle', mask=mask)


def test_empty_or_invalid_depth_does_not_invent_geometry():
    cap, camera = capability()
    with pytest.raises(RuntimeError, match='valid depth'):
        cap.get_object_pose('handle', mask=np.zeros((6, 7), dtype=bool))
    camera['images']['depth'][:] = np.inf
    with pytest.raises(RuntimeError, match='valid depth'):
        cap.get_object_pose('handle', mask=np.ones((6, 7), dtype=bool))


def test_text_path_preserves_confidence_gate_and_mask_option_is_shared():
    cap, _ = capability()
    mask = np.ones((6, 7), dtype=bool)
    cap.segment_sam3_text_prompt = lambda *_: [{'mask': mask, 'score': .08}]
    assert cap.get_object_pose('handle') == (None,) * 5
    assert len(cap.get_object_pose('handle', min_score=.05)[3]) == 42
    with pytest.raises(ValueError, match='omit it with mask'):
        cap.get_object_pose('handle', min_score=.05, mask=mask)
    # All methods render this same registry definition into the tool prompt.
    public = create_default_registry().definition('lift2.get_object_pose@1')
    assert public.signature.parameters['mask'].default is None
    assert 'mask=selected_mask' in public.spec.summary
