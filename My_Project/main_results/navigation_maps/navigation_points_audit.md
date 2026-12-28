# Navigation room-point audit

Generated from cached occupancy maps. Each per-task image uses seed 25 when available. The gray cells include the cached inflated obstacle mask. Colored markers are the fixed room destinations from `configs/navigation/lift2_rooms_v1.json`. Dashed polygons are the configured semantic-room overlays, not room boundaries inferred from the USD scene.

## Current fixed-point configuration

| room | points |
|---|---|
| `kitchen` | `transfer`, `observation_1`
| `living_room` | `transfer`, `observation_1`, `observation_2`
| `dining_room` | `transfer`
| `bedroom` | `transfer`, `observation_1`

| point | x | y | yaw (rad) |
|---|---:|---:|---:|
| `kitchen.transfer` | 3.600 | -3.500 | 0.000000 |
| `kitchen.observation_1` | 3.600 | -4.800 | -1.570796 |
| `living_room.transfer` | 2.600 | -2.000 | 1.570796 |
| `living_room.observation_1` | 1.500 | 1.500 | 3.141593 |
| `living_room.observation_2` | -1.200 | 1.900 | -1.570796 |
| `dining_room.transfer` | 2.600 | -2.000 | 0.000000 |
| `bedroom.transfer` | 0.700 | -4.100 | 3.141593 |
| `bedroom.observation_1` | -1.700 | -5.500 | 3.141593 |

The current configuration contains four semantic rooms only. `dining_room` has a transfer point but no dedicated observation point. `dining_room.transfer` is the configured shared transfer destination at `[2.6, -2.0]`, so it is shown as a shared-boundary point in the images.

## What the maps show

- The single and combo representative maps show all eight configured fixed points in bounds and free in the cached inflated-cell check for seed 25.
- Across the full cached suites, the same point-cell check is free for all 9,216 single-task checks (24 tasks × 48 seeds), all 3,840 combo-task checks (10 × 48), and all 5,760 frozen-task checks (30 × 24).
- This cell check tests the point cell only. It does not prove full robot-footprint clearance or path connectivity. Route traces must be checked separately for `FIXED_ROOM_DESTINATION_IN_COLLISION` and `NO_COLLISION_FREE_ROOM_ROUTE`.
- `second_room` and `second_bedroom` in task asset prim paths are normalized to the semantic room `bedroom`. They do not represent an additional room type and do not imply missing bedroom points.
- The USD files for all 24 single-skill tasks and all 10 combo-skill tasks expose the same top-level layout. The relevant open task areas are `kitchen`, `living_room`, and `second_room`, while other scene namespaces such as `master_room`, `toilet`, and `study` are not used by these task assets. The navigation API intentionally exposes `second_room` as the semantic room `bedroom`.
- The USD bounds for `second_room` in single task 06 and combo tasks 30 and 34 are the same, approximately `x=[-3.03, 1.20]`, `y=[-8.30, -3.30]`, which aligns with the configured bedroom polygon and its two points.

## Route-level evidence already observed in frozen traces

The separate frozen route-trace audit contains 7,386 route requests. Only 1,887 were planning successes. It recorded 3,477 `NO_COLLISION_FREE_ROOM_ROUTE`, 1,811 `FIXED_ROOM_DESTINATION_IN_COLLISION`, and 211 requests with a missing destination. These route-level failures can coexist with a free single-cell marker, because the planner checks the complete robot footprint and connectivity.

For a direct combo check, combo task 34 seed 10 returned `bedroom.observation_1` from `get_room_context` at `[-1.7, -5.5, π]`. The corresponding `get_room_navigation_route` call used exactly `bedroom.observation_1` and returned success. This confirms the bedroom point is registered and the tool call spelling is correct.

## Contact sheets

- [single contact sheet](./single/single_task_maps_contact_sheet.png)
- [combo contact sheet](./combo/combo_task_maps_contact_sheet.png)
- [frozen contact sheet](./frozen/frozen_task_maps_contact_sheet.png)

## single task maps

| task | scene key | seed | map | asset room namespaces | missing semantic rooms |
|---:|---|---:|---|---|---|
| 1 | `nav2_microwave` | 25 | [task_01_seed_0025.png](./single/task_01_seed_0025.png) | kitchen | — |
| 2 | `nav2_apple` | 25 | [task_02_seed_0025.png](./single/task_02_seed_0025.png) | kitchen | — |
| 3 | `banana_plate` | 25 | [task_03_seed_0025.png](./single/task_03_seed_0025.png) | kitchen | — |
| 4 | `bowl_basket` | 25 | [task_04_seed_0025.png](./single/task_04_seed_0025.png) | furnished_living_and_dining,kitchen | furnished_living_and_dining |
| 5 | `open_drawerA1` | 25 | [task_05_seed_0025.png](./single/task_05_seed_0025.png) | kitchen | — |
| 6 | `open_doorA1` | 25 | [task_06_seed_0025.png](./single/task_06_seed_0025.png) | second_room | — |
| 7 | `nav2_dining_table_with_drawer` | 25 | [task_07_seed_0025.png](./single/task_07_seed_0025.png) | kitchen | — |
| 8 | `coke_opened_basket` | 25 | [task_08_seed_0025.png](./single/task_08_seed_0025.png) | kitchen | — |
| 9 | `fender_opened_basket` | 25 | [task_09_seed_0025.png](./single/task_09_seed_0025.png) | furnished_living_and_dining,kitchen | furnished_living_and_dining |
| 10 | `close_drawerA1` | 25 | [task_10_seed_0025.png](./single/task_10_seed_0025.png) | kitchen | — |
| 11 | `open_drawerB1` | 25 | [task_11_seed_0025.png](./single/task_11_seed_0025.png) | second_room | — |
| 12 | `open_doorB1` | 25 | [task_12_seed_0025.png](./single/task_12_seed_0025.png) | kitchen | — |
| 13 | `nav2_apple_in_drawer` | 25 | [task_13_seed_0025.png](./single/task_13_seed_0025.png) | furnished_living_and_dining | furnished_living_and_dining |
| 14 | `nav2_pink_bowl_livingroom` | 25 | [task_14_seed_0025.png](./single/task_14_seed_0025.png) | kitchen | — |
| 15 | `cup_opened_cabinet` | 25 | [task_15_seed_0025.png](./single/task_15_seed_0025.png) | kitchen | — |
| 16 | `cup_opened_drawer` | 25 | [task_16_seed_0025.png](./single/task_16_seed_0025.png) | furnished_living_and_dining,kitchen | furnished_living_and_dining |
| 17 | `open_airfryerA` | 25 | [task_17_seed_0025.png](./single/task_17_seed_0025.png) | kitchen | — |
| 18 | `open_microwaveA` | 25 | [task_18_seed_0025.png](./single/task_18_seed_0025.png) | kitchen | — |
| 19 | `nav2_apple_dining_table` | 25 | [task_19_seed_0025.png](./single/task_19_seed_0025.png) | kitchen | — |
| 20 | `close_drawerB1` | 25 | [task_20_seed_0025.png](./single/task_20_seed_0025.png) | second_room | — |
| 21 | `close_airfryerA` | 25 | [task_21_seed_0025.png](./single/task_21_seed_0025.png) | kitchen | — |
| 22 | `close_doorA1` | 25 | [task_22_seed_0025.png](./single/task_22_seed_0025.png) | second_room | — |
| 23 | `close_doorB1` | 25 | [task_23_seed_0025.png](./single/task_23_seed_0025.png) | kitchen | — |
| 24 | `close_microwaveA` | 25 | [task_24_seed_0025.png](./single/task_24_seed_0025.png) | kitchen | — |

## combo task maps

| task | scene key | seed | map | asset room namespaces | missing semantic rooms |
|---:|---|---:|---|---|---|
| 25 | `drawer_apple_basket` | 25 | [task_25_seed_0025.png](./combo/task_25_seed_0025.png) | kitchen | — |
| 26 | `door_bbottle` | 25 | [task_26_seed_0025.png](./combo/task_26_seed_0025.png) | kitchen | — |
| 27 | `banana_redbull_plate_basket` | 25 | [task_27_seed_0025.png](./combo/task_27_seed_0025.png) | kitchen | — |
| 28 | `snack_captainer` | 25 | [task_28_seed_0025.png](./combo/task_28_seed_0025.png) | kitchen | — |
| 29 | `potato_plate_microwave` | 25 | [task_29_seed_0025.png](./combo/task_29_seed_0025.png) | kitchen | — |
| 30 | `fenda_desk` | 25 | [task_30_seed_0025.png](./combo/task_30_seed_0025.png) | second_room | — |
| 31 | `biscuit_table` | 25 | [task_31_seed_0025.png](./combo/task_31_seed_0025.png) | kitchen,living_room | — |
| 32 | `drawer_snack_drawer` | 25 | [task_32_seed_0025.png](./combo/task_32_seed_0025.png) | furnished_living_and_dining,kitchen | furnished_living_and_dining |
| 33 | `table_drink_snack_door` | 25 | [task_33_seed_0025.png](./combo/task_33_seed_0025.png) | kitchen,living_room | — |
| 34 | `fenda_redbull_trashcan` | 25 | [task_34_seed_0025.png](./combo/task_34_seed_0025.png) | kitchen,living_room,second_room | — |

## frozen task maps

| task | scene key | seed | map | asset room namespaces | missing semantic rooms |
|---:|---|---:|---|---|---|
| 35 | `stapler_knife_basket` | 25 | [task_35_seed_0025.png](./frozen/task_35_seed_0025.png) | living_room | — |
| 36 | `potato_airfryer` | 25 | [task_36_seed_0025.png](./frozen/task_36_seed_0025.png) | kitchen | — |
| 37 | `cup_table` | 25 | [task_37_seed_0025.png](./frozen/task_37_seed_0025.png) | kitchen | — |
| 38 | `open_fridge_door` | 25 | [task_38_seed_0025.png](./frozen/task_38_seed_0025.png) | kitchen | — |
| 39 | `drawer_changer` | 25 | [task_39_seed_0025.png](./frozen/task_39_seed_0025.png) | living_room | — |
| 40 | `apple_beverages_fridge` | 25 | [task_40_seed_0025.png](./frozen/task_40_seed_0025.png) | kitchen | — |
| 41 | `remote_control_plate` | 25 | [task_41_seed_0025.png](./frozen/task_41_seed_0025.png) | living_room | — |
| 42 | `cube_drawer_table` | 25 | [task_42_seed_0025.png](./frozen/task_42_seed_0025.png) | second_bedroom | — |
| 43 | `bread_microwave` | 25 | [task_43_seed_0025.png](./frozen/task_43_seed_0025.png) | kitchen | — |
| 44 | `2can_cabinet` | 25 | [task_44_seed_0025.png](./frozen/task_44_seed_0025.png) | kitchen | — |
| 45 | `cube_box_drawer` | 25 | [task_45_seed_0025.png](./frozen/task_45_seed_0025.png) | second_bedroom | — |
| 46 | `apple_plate` | 25 | [task_46_seed_0025.png](./frozen/task_46_seed_0025.png) | kitchen | — |
| 47 | `corn_kitchenware` | 25 | [task_47_seed_0025.png](./frozen/task_47_seed_0025.png) | kitchen | — |
| 48 | `2toy_basket` | 25 | [task_48_seed_0025.png](./frozen/task_48_seed_0025.png) | living_room | — |
| 49 | `milk_cup` | 25 | [task_49_seed_0025.png](./frozen/task_49_seed_0025.png) | kitchen | — |
| 50 | `apple_pear_bowl` | 25 | [task_50_seed_0025.png](./frozen/task_50_seed_0025.png) | kitchen,living_room | — |
| 51 | `juice_table` | 25 | [task_51_seed_0025.png](./frozen/task_51_seed_0025.png) | kitchen,second_room | — |
| 52 | `drawer_shoe_box` | 25 | [task_52_seed_0025.png](./frozen/task_52_seed_0025.png) | kitchen,second_room | — |
| 53 | `washer_machine_plate` | 25 | [task_53_seed_0025.png](./frozen/task_53_seed_0025.png) | kitchen | — |
| 54 | `cup_boal_wash_machine` | 25 | [task_54_seed_0025.png](./frozen/task_54_seed_0025.png) | kitchen,living_room,second_bedroom | — |
| 55 | `clock_chair_cube` | 25 | [task_55_seed_0025.png](./frozen/task_55_seed_0025.png) | living_room,second_room | — |
| 56 | `trush_computer_container` | 25 | [task_56_seed_0025.png](./frozen/task_56_seed_0025.png) | kitchen,living_room,second_room | — |
| 57 | `apple_fridge_coke` | 25 | [task_57_seed_0025.png](./frozen/task_57_seed_0025.png) | kitchen,living_room,second_bedroom | — |
| 58 | `3cup_3plate` | 25 | [task_58_seed_0025.png](./frozen/task_58_seed_0025.png) | kitchen,living_room | — |
| 59 | `ball_basket_can` | 25 | [task_59_seed_0025.png](./frozen/task_59_seed_0025.png) | kitchen,living_room,second_bedroom | — |
| 60 | `cup_microwave_desk` | 25 | [task_60_seed_0025.png](./frozen/task_60_seed_0025.png) | kitchen,living_room,second_room | — |
| 61 | `detergent_brush_toy` | 25 | [task_61_seed_0025.png](./frozen/task_61_seed_0025.png) | kitchen,living_room,second_room | — |
| 62 | `apple_airfryer_plate` | 25 | [task_62_seed_0025.png](./frozen/task_62_seed_0025.png) | kitchen,living_room | — |
| 63 | `bowl_drawer_banana` | 25 | [task_63_seed_0025.png](./frozen/task_63_seed_0025.png) | kitchen,living_room | — |
| 64 | `cup_remote_control` | 25 | [task_64_seed_0025.png](./frozen/task_64_seed_0025.png) | kitchen,living_room,second_room | — |

## Cached layout variants

The representative maps cover every task and expose the distinct cached grid layouts through their origin and dimensions.

| suite | origin `(x,y)` | grid `(height,width)` | resolution | representative tasks |
|---|---|---|---:|---|
| combo | `(-3.53, -8.8)` | `(881, 554)` | 0.02 | 25, 26, 27, 28, 29, 30, 31, 32, 33, 34 |
| frozen | `(-8.774, -8.281)` | `(867, 1055)` | 0.02 | 47, 48, 49, 50, 51, 52, 53, 55, 56, 60, 61, 64 |
| frozen | `(-7.99, -13.246)` | `(1057, 758)` | 0.02 | 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 54, 57, 58, 59, 62, 63 |
| single | `(-3.53, -8.8)` | `(881, 554)` | 0.02 | 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24 |

## Files

- `navigation_point_cell_audit.csv` contains fixed-point cell status for every cached seed, separated from route-level failures.
- `representative_map_index.json` records the scene path, grid origin, and image for every task.
