# Frozen fixed navigation points

The Frozen assets contain two house layouts. The room polygons and points are layout-specific and are selected at runtime from the navigation-map dimensions.

| layout | config | representative image |
|---|---|---|
| A | `configs/navigation/lift2_rooms_frozen_layout_a.json` | [layout A](./frozen_fixed/frozen_layout_a_task42_seed0025.png) |
| B | `configs/navigation/lift2_rooms_frozen_layout_b.json` | [layout B](./frozen_fixed/frozen_layout_b_task51_seed0025.png) |

The markers use the same semantic room names and point names as the single-skill and combo-skill configuration. The dining room retains its transfer point only, matching `lift2_rooms_v1.json`.
The translucent room colors show semantic room ownership. They are overlays and do not certify that every cell in the colored area is path-reachable. The fixed markers passed body-footprint collision checks, while route reachability still depends on the current robot pose, doors, and dynamic scene state.

## Coordinates

| layout | destination | x | y | yaw (rad) |
|---|---|---:|---:|---:|
| A | `kitchen.transfer` | 1.200 | 3.800 | 0.000000 |
| A | `living_room.transfer` | -0.400 | 0.650 | 3.141593 |
| A | `living_room.observation_1` | -4.060 | 1.500 | -1.570796 |
| A | `dining_room.transfer` | 1.200 | -0.350 | 0.000000 |
| A | `bedroom.transfer` | -1.800 | -4.500 | 3.141593 |
| B | `kitchen.transfer` | 5.420 | 0.300 | 0.000000 |
| B | `living_room.transfer` | -0.500 | 0.300 | 3.141593 |
| B | `living_room.observation_1` | -2.200 | -1.450 | 0.000000 |
| B | `dining_room.transfer` | 4.000 | 1.400 | 3.141593 |
| B | `bedroom.transfer` | 4.000 | 3.750 | 1.570796 |

The selected coordinates passed body-footprint collision checks with one-cell translational and five-degree yaw margins on all 432 cached layout-A maps and all 288 cached layout-B maps.

![Frozen layouts contact sheet](./frozen_fixed/frozen_fixed_layouts_contact_sheet.png)
