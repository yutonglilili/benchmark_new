from types import SimpleNamespace

import pytest
import torch

pytest.importorskip("isaaclab.envs")

from robolab.tasks.single_skill_tasks import common


class _World:
    def __init__(self, *, object_z: float, speed: float = 0.0):
        self.env = SimpleNamespace(device="cpu")
        self.object_z = object_z
        self.speed = speed

    def get_bbox(self, name, env_id=None):
        if name == "container":
            corners = [
                [x, y, z]
                for x in (-0.5, 0.5)
                for y in (-0.5, 0.5)
                for z in (-0.1, 0.1)
            ]
            return corners, [0.0, 0.0, 0.0]
        corners = [
            [x, y, self.object_z + z]
            for x in (-0.02, 0.02)
            for y in (-0.02, 0.02)
            for z in (-0.02, 0.02)
        ]
        return corners, [0.0, 0.0, self.object_z]

    def get_pose(self, name, env_id=None):
        position = (
            torch.tensor([0.0, 0.0, 0.0])
            if name == "container"
            else torch.tensor([0.0, 0.0, self.object_z])
        )
        return position, torch.tensor([1.0, 0.0, 0.0, 0.0])

    def get_velocity(self, name, env_id=None):
        return torch.tensor([self.speed, 0.0, 0.0, 0.0, 0.0, 0.0])


def _evaluate(monkeypatch, *, object_z: float, speed: float = 0.0) -> bool:
    world = _World(object_z=object_z, speed=speed)
    monkeypatch.setattr(common, "get_world", lambda _env: world)
    monkeypatch.setattr(common, "object_in_container", lambda *args, **kwargs: True)
    monkeypatch.setattr(common, "released", lambda *args, **kwargs: True)
    return common.into_container(
        object(), object="object", container="container", env_id=0
    )


def test_into_container_rejects_released_object_high_above_rim(monkeypatch):
    assert not _evaluate(monkeypatch, object_z=0.20)


def test_into_container_requires_settled_object(monkeypatch):
    assert _evaluate(monkeypatch, object_z=0.12, speed=0.0)
    assert not _evaluate(monkeypatch, object_z=0.12, speed=0.2)


@pytest.mark.parametrize("left,right,expected", [(True, False, False), (False, True, False), (True, True, False), (False, False, True)])
def test_container_success_requires_both_grippers_released_without_agent_query(monkeypatch, left, right, expected):
    from robolab.core.task import conditionals
    world = _World(object_z=0.0, speed=0.0)
    contacts = {common.LEFT_GRIPPER: left, common.RIGHT_GRIPPER: right}
    reads = []
    def in_contact(obj, gripper, threshold, env_id=None):
        reads.append(gripper)
        return contacts[gripper]
    world.in_contact = in_contact
    monkeypatch.setattr(common, "get_world", lambda env: world)
    monkeypatch.setattr(conditionals, "get_world", lambda env: world)
    monkeypatch.setattr(common, "object_in_container", lambda *args, **kwargs: True)
    result = common.into_container(object(), object="object", container="container", env_id=0)
    assert bool(result) is expected
    assert reads == [common.LEFT_GRIPPER, common.RIGHT_GRIPPER]
    # A later check must observe release, without an agent/tool updating ownership.
    contacts.update({common.LEFT_GRIPPER: False, common.RIGHT_GRIPPER: False})
    assert common.into_container(object(), object="object", container="container", env_id=0)
