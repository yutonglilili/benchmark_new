from __future__ import annotations

import numpy as np

from robolab.core.navigation.agent_tool.room_graph import (
    classify_room,
    load_room_config,
    normalize_destination,
    world_destinations,
)


def test_room_config_contains_only_benchmark_rooms_and_valid_points():
    config = load_room_config()
    assert set(config["rooms"]) == {
        "kitchen",
        "living_room",
        "dining_room",
        "bedroom",
    }
    for room_name, room in config["rooms"].items():
        for point_name, pose in room["points"].items():
            classified_room = classify_room(pose[:2], config)
            if point_name == "transfer":
                assert classified_room is not None
            else:
                assert classified_room == room_name

    living_transfer = np.asarray(config["rooms"]["living_room"]["points"]["transfer"])
    dining_transfer = np.asarray(config["rooms"]["dining_room"]["points"]["transfer"])
    assert np.allclose(living_transfer[:2], dining_transfer[:2])
    assert np.isclose(living_transfer[2], np.pi / 2)
    assert np.isclose(dining_transfer[2], 0.0)
    assert np.allclose(
        config["rooms"]["living_room"]["points"]["observation_1"],
        [1.5, 1.5, np.pi],
    )
    assert np.allclose(
        config["rooms"]["living_room"]["points"]["observation_2"],
        [-1.2, 1.9, -np.pi / 2],
    )


def test_room_aliases_and_world_origin_translation():
    config = load_room_config()
    assert normalize_destination("厨房", config) == ("kitchen", "transfer")
    assert normalize_destination("living-room.observation-1", config) == (
        "living_room",
        "observation_1",
    )
    local = np.asarray(config["rooms"]["dining_room"]["points"]["transfer"])
    world = world_destinations(config, (10.0, -2.0))["dining_room"]["transfer"]
    assert np.allclose(world, (local[0] + 10.0, local[1] - 2.0, local[2]))
