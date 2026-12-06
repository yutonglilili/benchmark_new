# A4 stage brief

Source version: db95f7d3a0c137e015e872815234892a182a75bef2304c727c73f7f1af7c78fc

Evaluation version: None

All displayed file paths are workspace relative, including inputs/. Case api=None for A3; diagnostics contain public file location only. A12 can resolve its own authorized references.

## objective

{
  "task": "Put the orange cup into the open cabinet.",
  "problem": null,
  "target": null
}

## program

{
  "entry": {
    "program_id": "3efa75b43c050b713f77775099d92bd45606e1201c4167aea10531b341aa3769",
    "file": "inputs/programs/3efa75b43c050b713f77775099d92bd45606e1201c4167aea10531b341aa3769/code.py"
  },
  "functions": [
    {
      "name": "log",
      "line": 81
    },
    {
      "name": "elapsed",
      "line": 88
    },
    {
      "name": "terminated",
      "line": 92
    },
    {
      "name": "call",
      "line": 96
    },
    {
      "name": "flat",
      "line": 116
    },
    {
      "name": "arr3",
      "line": 132
    },
    {
      "name": "finite_points",
      "line": 136
    },
    {
      "name": "base_pose",
      "line": 154
    },
    {
      "name": "base_axes",
      "line": 177
    },
    {
      "name": "tcp_now",
      "line": 182
    },
    {
      "name": "joints_now",
      "line": 195
    },
    {
      "name": "xyzw_to_wxyz",
      "line": 201
    },
    {
      "name": "to_base_xy",
      "line": 208
    },
    {
      "name": "from_base",
      "line": 217
    },
    {
      "name": "base_frame_xy",
      "line": 223
    },
    {
      "name": "tcp_clear_of_self",
      "line": 229
    },
    {
      "name": "support_top_z",
      "line": 243
    },
    {
      "name": "pose_cloud",
      "line": 268
    },
    {
      "name": "locate",
      "line": 307
    },
    {
      "name": "best_mask",
      "line": 317
    },
    {
      "name": "mask_locator",
      "line": 340
    },
    {
      "name": "same_surface",
      "line": 396
    },
    {
      "name": "go_to_pose",
      "line": 418
    },
    {
      "name": "planned_dock",
      "line": 437
    },
    {
      "name": "support_goal",
      "line": 456
    },
    {
      "name": "face_down_quat",
      "line": 479
    },
    {
      "name": "rank_grasps",
      "line": 491
    },
    {
      "name": "fallback_grasp",
      "line": 537
    },
    {
      "name": "grasp_verdict",
      "line": 553
    },
    {
      "name": "verify_hold",
      "line": 560
    },
    {
      "name": "attempt_grasp",
      "line": 594
    },
    {
      "name": "step_ok",
      "line": 629
    },
    {
      "name": "orientation_now",
      "line": 639
    },
    {
      "name": "joint_rung",
      "line": 652
    },
    {
      "name": "tcp_move",
      "line": 677
    },
    {
      "name": "carry_to",
      "line": 703
    },
    {
      "name": "lower_to",
      "line": 722
    },
    {
      "name": "cabinet_geometry",
      "line": 744
    },
    {
      "name": "align_for_insert",
      "line": 816
    },
    {
      "name": "carry_insert",
      "line": 869
    },
    {
      "name": "verify_place",
      "line": 968
    },
    {
      "name": "lift_headroom",
      "line": 1004
    },
    {
      "name": "small_base_align",
      "line": 1029
    },
    {
      "name": "recovery_geom",
      "line": 1072
    },
    {
      "name": "recovery_place",
      "line": 1091
    },
    {
      "name": "recovery_drop",
      "line": 1164
    }
  ],
  "inherited_aliases": {}
}

## program_results

{
  "3efa75b43c050b713f77775099d92bd45606e1201c4167aea10531b341aa3769": {
    "executions": 12,
    "outcomes": {
      "failure": 11,
      "success": 1
    }
  }
}

## candidate_contracts

[
  {
    "version": "a5e325cf489e06fca5aa52d2474ebf30d1b52089ad79548a564b2d784a5adf3c",
    "alias": "trial_w01_p01",
    "signature": "run(inputs)",
    "locked": false,
    "contract": {
      "Q": [
        "manipulation"
      ],
      "input_description": "Input = exactly one saved public observation, converted losslessly from the recorded get_object_pose capture. Fields: (1) cup_cloud_world: canonical float32 array of shape [N,3], N in 8..4096, the filtered cup surface points returned by the recorded tool call, XYZ in metres in the world frame (right-handed, +Z is the gravity-up normal of the counter/floor), point order is arbitrary, duplicate and outlier points are possible and must not be assumed clean; every coordinate is finite, so NaN/inf never appears and negative coordinates are ordinary world coordinates, not errors. (2) cup_obb_extent_m: canonical float32 array of shape [3], the recorded oriented-bounding-box side lengths in metres in the object frame, every entry strictly positive and finite (no zero, no negative extent). (3) source_operation: the constant string 'get_object_pose' naming the recorded public operation the values came from. (4) camera_id: the recorded camera name (a string; empty string when the capture did not record one). (5) camera_frame: the recorded integer frame index (integral; -1 when the capture did not record one). There is no null and no missing field: an incompatible capture (a different operation, a non-cup target label, a cloud with fewer than 8 points, a non-finite value, or an extent with a non-positive entry) is not representable and the preparer raises InputUnavailable instead of emitting a case, so every delivered case is solvable as recorded and no case expects a rejection. Missing/empty semantics inside a case: an empty item list is invalid by schema rather than meaning 'nothing seen'. The recorded object centre and quaternion are deliberately NOT part of the input; only the raw world cloud and the OBB side lengths are.",
      "input_schema": {
        "$id": "urn:ours:a12:p01:input",
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "additionalProperties": false,
        "properties": {
          "camera_frame": {
            "minimum": -1,
            "type": "integer"
          },
          "camera_id": {
            "maxLength": 128,
            "type": "string"
          },
          "cup_cloud_world": {
            "additionalProperties": false,
            "properties": {
              "__ours_array__": {
                "const": true
              },
              "dtype": {
                "const": "float32"
              },
              "items": {
                "items": {
                  "maxItems": 3,
                  "minItems": 3,
                  "prefixItems": [
                    {
                      "type": "number"
                    },
                    {
                      "type": "number"
                    },
                    {
                      "type": "number"
                    }
                  ],
                  "type": "array"
                },
                "maxItems": 4096,
                "minItems": 8,
                "type": "array"
              },
              "shape": {
                "maxItems": 2,
                "minItems": 2,
                "prefixItems": [
                  {
                    "maximum": 4096,
                    "minimum": 8,
                    "type": "integer"
                  },
                  {
                    "const": 3
                  }
                ],
                "type": "array"
              }
            },
            "required": [
              "__ours_array__",
              "dtype",
              "shape",
              "items"
            ],
            "type": "object"
          },
          "cup_obb_extent_m": {
            "additionalProperties": false,
            "properties": {
              "__ours_array__": {
                "const": true
              },
              "dtype": {
                "const": "float32"
              },
              "items": {
                "maxItems": 3,
                "minItems": 3,
                "prefixItems": [
                  {
                    "exclusiveMinimum": 0.0,
                    "type": "number"
                  },
                  {
                    "exclusiveMinimum": 0.0,
                    "type": "number"
                  },
                  {
                    "exclusiveMinimum": 0.0,
                    "type": "number"
                  }
                ],
                "type": "array"
              },
              "shape": {
                "maxItems": 1,
                "minItems": 1,
                "prefixItems": [
                  {
                    "const": 3
                  }
                ],
                "type": "array"
              }
            },
            "required": [
              "__ours_array__",
              "dtype",
              "shape",
              "items"
            ],
            "type": "object"
          },
          "source_operation": {
            "const": "get_object_pose"
          }
        },
        "required": [
          "cup_cloud_world",
          "cup_obb_extent_m",
          "source_operation",
          "camera_id",
          "camera_frame"
        ],
        "title": "One recorded public cup observation converted to a grasp-geometry query",
        "type": "object"
      },
      "local_goals": [
        {
          "Q": "manipulation",
          "checker_id": "grasp_pose_output",
          "checkpoint": "subject_output_available",
          "goal_id": "grasp_pose_output",
          "goal_kind": "output_quality",
          "kind": "output_quality",
          "name": "grasp_pose_output",
          "reference_ids": [
            "cup_origin"
          ],
          "references": [
            "cup_origin"
          ],
          "subject_role": "output",
          "target_binding": "context.target_entity"
        }
      ],
      "objective": "Given one recorded public get_object_pose observation of the orange cup (world-frame filtered cloud plus OBB side lengths), output the world-frame grasp point and approach direction for a top-down Lift2 grasp that is laterally centred on the recorded cup origin and at least 15.625 mm below the observed rim.",
      "output_description": "Normal branch returns the single pose the policy should execute. grasp_position_world: canonical float32 array of shape [3], the TCP position where the gripper closes on the cup, XYZ in metres in the same world frame as the input cloud (+Z up); all three coordinates are finite and any sign is legal (negative values are ordinary world coordinates, never an error code). approach_axis_world: canonical float32 array of shape [3], a finite nonzero world-frame direction pointing from the pregrasp stand-off toward the object, i.e. the direction the gripper travels to reach grasp_position_world; the sign matters and a downward approach has a negative Z component; the vector is interpreted as a direction, so its own magnitude is not a distance. Neither field may be null or empty, and no rejection branch is declared: because the preparer only emits cases whose recorded cloud has at least 8 finite points, a candidate must always answer with a pose and must not invent a 'cannot grasp' answer. Nothing else is read: extra keys are a hard contract error. The critic judges the pose only by geometry - it never re-ranks a candidate's internal score - and never parses free-form reason text. Quality is then measured by three declared quantities, so the answering tolerance is explicit: the horizontal distance from grasp_position_world to the recorded cup origin axis must be <= 0.015625 m, the drop from the highest point of the input cloud to grasp_position_world must be >= 0.015625 m, and the cosine between the normalised approach_axis_world and world -Z must be >= 0.8.",
      "output_handling": {
        "normal": "A4 consumes both fields mechanically: it normalises approach_axis_world, sets pregrasp_pose = grasp_position_world - 0.06 * normalised_axis and grasp_pose = (grasp_position_world, quaternion built from the approach axis with a fixed TCP roll), then passes them to grasp_object(pregrasp, grasp, 'orange cup', arm=0). The returned pose is executed as the top-1 attempt; if the hold verification fails the same branch value is still the only pose the stage has, so a wrong lateral or vertical pose ends the grasp phase with no retry credit.",
        "rejection": null
      },
      "output_schema": {
        "normal": {
          "$id": "urn:ours:a12:p01:output",
          "$schema": "https://json-schema.org/draft/2020-12/schema",
          "additionalProperties": false,
          "properties": {
            "approach_axis_world": {
              "additionalProperties": false,
              "properties": {
                "__ours_array__": {
                  "const": true
                },
                "dtype": {
                  "const": "float32"
                },
                "items": {
                  "maxItems": 3,
                  "minItems": 3,
                  "prefixItems": [
                    {
                      "type": "number"
                    },
                    {
                      "type": "number"
                    },
                    {
                      "type": "number"
                    }
                  ],
                  "type": "array"
                },
                "shape": {
                  "maxItems": 1,
                  "minItems": 1,
                  "prefixItems": [
                    {
                      "const": 3
                    }
                  ],
                  "type": "array"
                }
              },
              "required": [
                "__ours_array__",
                "dtype",
                "shape",
                "items"
              ],
              "type": "object"
            },
            "grasp_position_world": {
              "additionalProperties": false,
              "properties": {
                "__ours_array__": {
                  "const": true
                },
                "dtype": {
                  "const": "float32"
                },
                "items": {
                  "maxItems": 3,
                  "minItems": 3,
                  "prefixItems": [
                    {
                      "type": "number"
                    },
                    {
                      "type": "number"
                    },
                    {
                      "type": "number"
                    }
                  ],
                  "type": "array"
                },
                "shape": {
                  "maxItems": 1,
                  "minItems": 1,
                  "prefixItems": [
                    {
                      "const": 3
                    }
                  ],
                  "type": "array"
                }
              },
              "required": [
                "__ours_array__",
                "dtype",
                "shape",
                "items"
              ],
              "type": "object"
            }
          },
          "required": [
            "grasp_position_world",
            "approach_axis_world"
          ],
          "title": "World-frame top-down grasp pose for the observed cup",
          "type": "object"
        },
        "rejection": null
      },
      "primary_Q": "manipulation",
      "primary_goal_ids": [
        "grasp_pose_output"
      ]
    },
    "card_judgment": {
      "applicability": "One recorded get_object_pose capture of an upright cup-like container on a horizontal support, world frame with +Z up, cloud of at least 8 finite points, OBB extents strictly positive. Useful when the cloud contains a lot of non-wall structure (bottom, table spill, rim annulus) because the score demands both a common radius and angular coverage. Returns a pose for every delivered case (no rejection branch).",
      "dependencies": [
        "numpy"
      ],
      "inputs": "cup_cloud_world float32 [N,3] world metres; cup_obb_extent_m float32 [3] metres; source_operation, camera_id, camera_frame are accepted but only used as record metadata.",
      "limitations": "Coarser than a direct fit (2.5 mm search grid, 1 mm radius bins) and it can lock onto a second ring such as table spill or a handle loop; clouds sampled from only part of the rim, very sparse clouds (<25 points) and strongly non-circular bodies (handle, spout) can bias the centre beyond the 15.625 mm lateral tolerance. Geometric only: no reachability, collision or gripper-width check and no prediction of grasp success.",
      "method": "Radial-band consensus (parameter-space voting) axis search. For every trial centre on a 2.5 mm grid within +/-35 mm of the cloud centroid, the radial distances are histogrammed over a radius range derived from the OBB side lengths and the cloud size; a centre scores by how many points fall in its densest annulus plus a reward for the angular sectors those inliers cover. Ring structure (the cup wall) therefore beats interior patches, table spill and handles, which cannot put many points at one radius from many directions. The winning annulus is refined by a local centre search and a least-squares circle through its inliers. The grasp point sits on that axis 24 mm below a rim proxy taken from rim-band points (clamped to stay >= 16 mm under the cloud top and >= 3 mm above its bottom); approach_axis_world is world -Z.",
      "name": "radial_vote_axis",
      "outputs": "grasp_position_world float32 [3] (metres, world frame); approach_axis_world float32 [3] unit-length (0,0,-1).",
      "reusable_function": "Turn one recorded segmented cup cloud (world-frame points + OBB side lengths) into the single top-down Lift2 grasp pose the policy should execute: a laterally centred grasp point on the cup axis, rim-deep below the observed rim, with a straight-down approach direction.",
      "runtime": "up to ~0.05 s per call, numpy only, no state"
    },
    "use_plan": "Public input source: the recorded public operation get_object_pose('orange cup', True) capture saved in this workspace (world-frame filtered cup cloud, OBB extent, camera id and frame). Invocation condition: one such capture is convertible (operation is get_object_pose and the requested target is a cup label with >= 8 finite world points); otherwise the preparer raises InputUnavailable and no case is produced. Consumption: A4/A5 feeds the returned grasp_position_world / approach_axis_world into grasp_object as the grasp pose (pregrasp = grasp point offset 0.06 m back along -approach_axis_world) instead of sampling+ranking its own candidates; the critic then compares that pose against the trusted recorded cup origin and the observed rim height, so a grasp point that is off-centre or above the rim fails the gates and the answer is not READY.",
    "dependencies": [],
    "code_file": "inputs/dependencies/tool_a5e325cf489e06fca5aa52d2474ebf30d1b52089ad79548a564b2d784a5adf3c.py",
    "prepare_file": "inputs/dependencies/prepare_a5e325cf489e06fca5aa52d2474ebf30d1b52089ad79548a564b2d784a5adf3c.py",
    "source": "inputs/details/candidates.json"
  }
]

## tools

[
  {
    "alias": "check_object_in_hand",
    "version": "lift2.check_object_in_hand@1",
    "signature": "(arm: 'int' = 0) -> 'bool'",
    "purpose": "bool: requires a closed gripper command and either runtime retention bookkeeping or currently detected contact between at least one finger and a task object. The formal grasp_object path creates no retention attachment. True does not verify stable holding, bilateral contact, semantic identity or object elevation; False is absence of the reported condition, not proof of an empty hand.",
    "locked": true,
    "side_effect": "read"
  },
  {
    "alias": "close_gripper",
    "version": "lift2.close_gripper@1",
    "signature": "(arm: 'int' = 0) -> 'bool'",
    "purpose": "bool; true when current contact with a task object is detected or both fingers reach the empty closed position; does not prove bilateral contact, stable holding or target identity. False means neither condition was observed; the close command remains active",
    "locked": true,
    "side_effect": "robot_motion"
  },
  {
    "alias": "find_object_base_rotate",
    "version": "lift2.find_object_base_rotate@1",
    "signature": "(object_name: 'str') -> 'bool'",
    "purpose": "bool for a SAM3 detection above the threshold, possibly cached; not verified semantic identity. False does not prove absence outside the scanned views or after scene changes.",
    "locked": true,
    "side_effect": "robot_motion"
  },
  {
    "alias": "get_current_eef_pose",
    "version": "lift2.get_current_eef_pose@1",
    "signature": "(arm: 'int' = 0) -> 'tuple[np.ndarray, np.ndarray]'",
    "purpose": null,
    "locked": true,
    "side_effect": "read"
  },
  {
    "alias": "get_current_joint_positions",
    "version": "lift2.get_current_joint_positions@1",
    "signature": "() -> 'np.ndarray'",
    "purpose": "complete 20D Lift2 articulation state in the joint_order below; solve_ik returns targets in this same order",
    "locked": true,
    "side_effect": "read"
  },
  {
    "alias": "get_env_observation",
    "version": "lift2.get_env_observation@1",
    "signature": "() -> 'tuple[np.ndarray, np.ndarray]'",
    "purpose": "ego uint8 RGB (120,160,3) and float32 metric depth (120,160); positive infinity is clipped to maximum finite depth",
    "locked": true,
    "side_effect": "read"
  },
  {
    "alias": "get_navigation_pose",
    "version": "lift2.get_navigation_pose@1",
    "signature": "(P_table: 'np.ndarray', P_object: 'np.ndarray') -> 'tuple[float, float, float]'",
    "purpose": "world x, y, yaw tuple",
    "locked": true,
    "side_effect": "read"
  },
  {
    "alias": "get_object_pose",
    "version": "lift2.get_object_pose@1",
    "signature": "(object_name: 'str', return_bbox_extent: 'bool' = False, min_score: 'float | None' = None, mask: 'np.ndarray | None' = None) -> 'tuple[np.ndarray, np.ndarray, np.ndarray | None, np.ndarray, Any] | tuple[None, None, None, None, None]'",
    "purpose": "position, quaternion, optional OBB extent, filtered points, OBB",
    "locked": true,
    "side_effect": "read"
  },
  {
    "alias": "get_robot_position",
    "version": "lift2.get_robot_position@1",
    "signature": "() -> 'tuple[np.ndarray, np.ndarray, np.ndarray]'",
    "purpose": "world position, base-local-to-world quaternion, yaw in radians; yaw is the base +X heading measured from world +X about world +Z; for a level base, base +X points along (cos(yaw), sin(yaw), 0) in world coordinates",
    "locked": true,
    "side_effect": "read"
  },
  {
    "alias": "get_robot_relative_eef_pose",
    "version": "lift2.get_robot_relative_eef_pose@1",
    "signature": "(arm: 'int' = 0) -> 'tuple[np.ndarray, np.ndarray]'",
    "purpose": null,
    "locked": true,
    "side_effect": "read"
  },
  {
    "alias": "get_room_context",
    "version": "lift2.get_room_context@1",
    "signature": "() -> 'dict'",
    "purpose": "current room (or null), 2 cm occupancy-map image with robot marker, base pose, and all fixed transfer/observation destinations",
    "locked": true,
    "side_effect": "read"
  },
  {
    "alias": "get_room_navigation_route",
    "version": "lift2.get_room_navigation_route@1",
    "signature": "(destination: 'str') -> 'dict'",
    "purpose": "route id, source/destination rooms, fixed world-frame goal, SE(2) waypoints, path length, and route-map image",
    "locked": true,
    "side_effect": "read"
  },
  {
    "alias": "get_sam3_mask",
    "version": "lift2.get_sam3_mask@1",
    "signature": "(object_name: 'str') -> 'np.integer'",
    "purpose": "highest-score mask pixel count",
    "locked": true,
    "side_effect": "read"
  },
  {
    "alias": "goto_home_joint_position",
    "version": "lift2.goto_home_joint_position@1",
    "signature": "(arm: 'int' = 0, max_steps: 'int' = 300, settle_steps: 'int' = 10) -> 'bool'",
    "purpose": "bool indicating selected-arm joint-target completion within tolerance, not continued object holding or task completion",
    "locked": true,
    "side_effect": "robot_motion"
  },
  {
    "alias": "grasp_object",
    "version": "lift2.grasp_object@1",
    "signature": "(pregrasp_pose: 'tuple[np.ndarray, np.ndarray]', grasp_pose: 'tuple[np.ndarray, np.ndarray]', object_name: 'str', arm: 'int' = 0) -> 'dict[str, Any]'",
    "purpose": "Structured mapping for ordinary validation, IK, motion, gripper and contact-check failures, containing success, phase flags, sampled contact state, failure_phase, failure_code, error and exception_type. Cancellation, watchdog termination or process failure can interrupt the call instead of returning this mapping.",
    "locked": true,
    "side_effect": "robot_motion"
  },
  {
    "alias": "lift_arm",
    "version": "lift2.lift_arm@1",
    "signature": "(arm: 'int' = 0) -> 'bool'",
    "purpose": "bool indicating robot-motion completion, not object elevation or stable holding; the arm planner does not check external scene obstacles",
    "locked": true,
    "side_effect": "robot_motion"
  },
  {
    "alias": "measure_surface_clearance",
    "version": "lift2.measure_surface_clearance@1",
    "signature": "(P_surface: 'np.ndarray', surface_kind: 'str' = 'tabletop_edge') -> 'dict'",
    "purpose": "structured chassis/torso-to-surface clearance measurement in world coordinates",
    "locked": true,
    "side_effect": "read"
  },
  {
    "alias": "move_hand",
    "version": "lift2.move_hand@1",
    "signature": "(target_pose: 'tuple[np.ndarray, np.ndarray]', arm: 'int' = 0, allow_lift: 'bool' = True) -> 'bool'",
    "purpose": "bool",
    "locked": true,
    "side_effect": "robot_motion"
  },
  {
    "alias": "move_lift",
    "version": "lift2.move_lift@1",
    "signature": "(target_position: 'float', max_steps: 'int' = 240) -> 'bool'",
    "purpose": "bool",
    "locked": true,
    "side_effect": "robot_motion"
  },
  {
    "alias": "move_to_joint_positions",
    "version": "lift2.move_to_joint_positions@1",
    "signature": "(target_joint_positions: 'np.ndarray', max_steps: 'int' = 20, settle_steps: 'int' = 10) -> 'bool'",
    "purpose": "bool indicating joint-target completion within tolerance; no external-obstacle path planning or retained-object verification",
    "locked": true,
    "side_effect": "robot_motion"
  },
  {
    "alias": "navigate_relative",
    "version": "lift2.navigate_relative@1",
    "signature": "(forward_m: 'float' = 0.0, lateral_m: 'float' = 0.0, delta_yaw: 'float' = 0.0, *, final_xy_tolerance: 'float' = 0.01, final_yaw_tolerance: 'float' = 0.05235987755982989) -> 'dict'",
    "purpose": "structured navigation mapping with final errors and underlying planner diagnostics; inspect the explicit success field",
    "locked": true,
    "side_effect": "robot_motion"
  },
  {
    "alias": "navigate_to_pose",
    "version": "lift2.navigate_to_pose@1",
    "signature": "(pose_2d)",
    "purpose": "diagnostic mapping with strict requested-goal success, candidate_number 1-5, candidate_count, selected_candidate_pose, requested_goal_reached, alternative_candidate_reached, movement_performed, zero_motion_fallback, final_pose, and candidate_attempts; each candidate attempt contains its planned/executed/reached status",
    "locked": true,
    "side_effect": "robot_motion"
  },
  {
    "alias": "open_gripper",
    "version": "lift2.open_gripper@1",
    "signature": "(arm: 'int' = 0) -> 'None'",
    "purpose": "None",
    "locked": true,
    "side_effect": "robot_motion"
  },
  {
    "alias": "point_prompt_molmo",
    "version": "lift2.point_prompt_molmo@1",
    "signature": "(image: 'np.ndarray', text_prompt: 'str') -> 'dict[str, tuple[int | None, int | None]]'",
    "purpose": "mapping from prompt to optional pixel coordinates",
    "locked": true,
    "side_effect": "read"
  },
  {
    "alias": "sample_grasp_pose",
    "version": "lift2.sample_grasp_pose@1",
    "signature": "(object_name: 'str', pregrasp_distance_m: 'float' = 0.06, graspnet_top_k: 'int' = 3, grasp_depth_adjustment_m: 'float' = 0.0) -> 'tuple[list[tuple[np.ndarray, np.ndarray]], list[tuple[np.ndarray, np.ndarray]]] | tuple[None, None]'",
    "purpose": "aligned world-frame Lift2 TCP pregrasp and grasp lists; grasp_depth_adjustment_m applies a bounded signed translation along each candidate's physical approach axis before its pregrasp is computed; up to graspnet_top_k direction-filtered diverse GraspNet poses come first (hard-rejected poses are never backfilled), followed by a pregrasp-IK-screened subset (when supported by the planner) of fourteen geometric templates: robot-relative 44-, 60-, and 72-degree front-down approaches, object-OBB-width-aligned top-down, forward-horizontal, left-side, right-side, two OBB-long-axis diagonal-down approaches with width-aligned closing, visibility-centered front-down, visibility-centered object-OBB-width-aligned top-down, visibility-centered forward-horizontal, visibility-centered clearance left-side, and visibility-centered clearance right-side; known-infeasible templates are omitted, so every candidate index is local to the current observation and fixed negative indices must not be assumed; visibility-centered poses shift 15 mm horizontally away from the camera using only observed geometry, and clearance side poses add 20-25 mm of OBB-scaled table clearance; the caller selects one shared index",
    "locked": true,
    "side_effect": "read"
  },
  {
    "alias": "save_current_observation",
    "version": "lift2.save_current_observation@1",
    "signature": "(name: 'str') -> 'None'",
    "purpose": "None",
    "locked": true,
    "side_effect": "artifact"
  },
  {
    "alias": "segment_sam3_point_prompt",
    "version": "lift2.segment_sam3_point_prompt@1",
    "signature": "(rgb: 'np.ndarray', point_coords: 'tuple[float, float]') -> 'list[dict[str, Any]]'",
    "purpose": "SAM3 result list",
    "locked": true,
    "side_effect": "read"
  },
  {
    "alias": "segment_sam3_text_prompt",
    "version": "lift2.segment_sam3_text_prompt@1",
    "signature": "(rgb: 'np.ndarray', text_prompt: 'str') -> 'list[dict[str, Any]]'",
    "purpose": "SAM3 result list",
    "locked": true,
    "side_effect": "read"
  },
  {
    "alias": "solve_ik",
    "version": "lift2.solve_ik@1",
    "signature": "(position: 'np.ndarray', quaternion_wxyz: 'np.ndarray', arm: 'int' = 0, offset_translation: 'np.ndarray | tuple[float, float, float]' = (0.0, 0.0, 0.0), include_lift: 'bool' = True) -> 'np.ndarray'",
    "purpose": "complete joint target while preserving the mobile base, other arm, and grippers; joint4 is included by default and can be locked with include_lift=false",
    "locked": true,
    "side_effect": "read"
  },
  {
    "alias": "write_video",
    "version": "lift2.write_video@1",
    "signature": "(name: 'str') -> 'None'",
    "purpose": "None",
    "locked": true,
    "side_effect": "artifact"
  },
  {
    "alias": "trial_w01_p01",
    "version": "a5e325cf489e06fca5aa52d2474ebf30d1b52089ad79548a564b2d784a5adf3c",
    "signature": "run(inputs)",
    "purpose": "radial_vote_axis",
    "locked": false,
    "side_effect": null
  }
]

## Deliver and check

["<program>/policy.py", "<program>/tool_requirements.json"]

{
  "reader": "python inputs/packet_reader.py --sections objective tools",
  "tools": "python inputs/packet_reader.py --tools EXACT_ALIAS_A EXACT_ALIAS_B",
  "source": "python inputs/packet_reader.py --source incumbent --functions QUALIFIED_FUNCTION",
  "self_test": "self_test({})",
  "integration": "context=tools.latest_observation()\nwith tools.effect(context) as scope:\n    value=scope.call(exact_alias) # or scope.call(exact_alias, inputs=declared_public_inputs)\n    # Consume normal/rejection by the frozen schema and output_handling."
}

Final bytes pass Host self_test; submit and stop. Contract conflict: report exact conflict and end via the existing failure path.

Read only a needed fact with packet_reader. Each page is complete JSON with complete/source_version/next_offset; follow continuation if incomplete. --full exports original large values; an export is distinct from fully displaying them.
