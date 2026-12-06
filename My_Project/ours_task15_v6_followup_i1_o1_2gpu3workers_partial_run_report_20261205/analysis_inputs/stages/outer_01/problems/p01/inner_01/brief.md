# A3 stage brief

Source version: c3b22b88b370587e2188c61de8efa598f2f1444f4cd5a3ae0a7ffff458e28a82

Evaluation version: 282767affc8e1253d4fba2377ba8802ea33986c14d9eaee80b9cd10f75c1bb35

All displayed file paths are workspace relative, including inputs/. Case api=None for A3; diagnostics contain public file location only. A12 can resolve its own authorized references.

## objective

{
  "task": "Put the orange cup into the open cabinet.",
  "problem": {
    "id": "p01",
    "Q": "manipulation",
    "problem": "Measured bottleneck: the incumbent Lift2 policy 'put the orange cup into the open cabinet' failed 11 of 12 recorded seeds with progress 0.0 (program_results). The failure baseline trace ends inside the grasp step: call 41 grasp_object, call 42 check_object_in_hand, call 43 get_env_observation, calls 44-46 get_object_pose (the three recheck prompts of verify_hold), i.e. the executed grasp pose did not retain the cup and no measured rise was seen. The grasp pose that the policy executes is produced by rank_grasps/attempt_grasp, which selects among sampler candidates using the observed cup cloud (top = 98th percentile z, centre = median of the cloud) and then executes only the top-1 candidate. The reusable function is therefore 'turn one recorded segmented cup cloud into the top-down grasp point + approach direction that the gripper should close at': a laterally centred, rim-deep grasp point. Its output changes three task decisions: which candidate is executed first (attempt_grasp), whether a second/third attempt is spent at all (bounded by T_GRASP_END_S), and hence whether the grasp phase can hand a held cup to the carry/insert phase at all.",
    "use_plan": "Public input source: the recorded public operation get_object_pose('orange cup', True) capture saved in this workspace (world-frame filtered cup cloud, OBB extent, camera id and frame). Invocation condition: one such capture is convertible (operation is get_object_pose and the requested target is a cup label with >= 8 finite world points); otherwise the preparer raises InputUnavailable and no case is produced. Consumption: A4/A5 feeds the returned grasp_position_world / approach_axis_world into grasp_object as the grasp pose (pregrasp = grasp point offset 0.06 m back along -approach_axis_world) instead of sampling+ranking its own candidates; the critic then compares that pose against the trusted recorded cup origin and the observed rim height, so a grasp point that is off-centre or above the rim fails the gates and the answer is not READY."
  },
  "target": {
    "objective": "Given one recorded public get_object_pose observation of the orange cup (world-frame filtered cloud plus OBB side lengths), output the world-frame grasp point and approach direction for a top-down Lift2 grasp that is laterally centred on the recorded cup origin and at least 15.625 mm below the observed rim.",
    "context_operations": [
      "get_object_pose"
    ],
    "input_schema": {
      "$schema": "https://json-schema.org/draft/2020-12/schema",
      "$id": "urn:ours:a12:p01:input",
      "title": "One recorded public cup observation converted to a grasp-geometry query",
      "type": "object",
      "required": [
        "cup_cloud_world",
        "cup_obb_extent_m",
        "source_operation",
        "camera_id",
        "camera_frame"
      ],
      "additionalProperties": false,
      "properties": {
        "cup_cloud_world": {
          "type": "object",
          "required": [
            "__ours_array__",
            "dtype",
            "shape",
            "items"
          ],
          "additionalProperties": false,
          "properties": {
            "__ours_array__": {
              "const": true
            },
            "dtype": {
              "const": "float32"
            },
            "shape": {
              "type": "array",
              "prefixItems": [
                {
                  "type": "integer",
                  "minimum": 8,
                  "maximum": 4096
                },
                {
                  "const": 3
                }
              ],
              "minItems": 2,
              "maxItems": 2
            },
            "items": {
              "type": "array",
              "minItems": 8,
              "maxItems": 4096,
              "items": {
                "type": "array",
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
                "minItems": 3,
                "maxItems": 3
              }
            }
          }
        },
        "cup_obb_extent_m": {
          "type": "object",
          "required": [
            "__ours_array__",
            "dtype",
            "shape",
            "items"
          ],
          "additionalProperties": false,
          "properties": {
            "__ours_array__": {
              "const": true
            },
            "dtype": {
              "const": "float32"
            },
            "shape": {
              "type": "array",
              "prefixItems": [
                {
                  "const": 3
                }
              ],
              "minItems": 1,
              "maxItems": 1
            },
            "items": {
              "type": "array",
              "prefixItems": [
                {
                  "type": "number",
                  "exclusiveMinimum": 0.0
                },
                {
                  "type": "number",
                  "exclusiveMinimum": 0.0
                },
                {
                  "type": "number",
                  "exclusiveMinimum": 0.0
                }
              ],
              "minItems": 3,
              "maxItems": 3
            }
          }
        },
        "source_operation": {
          "const": "get_object_pose"
        },
        "camera_id": {
          "type": "string",
          "maxLength": 128
        },
        "camera_frame": {
          "type": "integer",
          "minimum": -1
        }
      }
    },
    "input_description": "Input = exactly one saved public observation, converted losslessly from the recorded get_object_pose capture. Fields: (1) cup_cloud_world: canonical float32 array of shape [N,3], N in 8..4096, the filtered cup surface points returned by the recorded tool call, XYZ in metres in the world frame (right-handed, +Z is the gravity-up normal of the counter/floor), point order is arbitrary, duplicate and outlier points are possible and must not be assumed clean; every coordinate is finite, so NaN/inf never appears and negative coordinates are ordinary world coordinates, not errors. (2) cup_obb_extent_m: canonical float32 array of shape [3], the recorded oriented-bounding-box side lengths in metres in the object frame, every entry strictly positive and finite (no zero, no negative extent). (3) source_operation: the constant string 'get_object_pose' naming the recorded public operation the values came from. (4) camera_id: the recorded camera name (a string; empty string when the capture did not record one). (5) camera_frame: the recorded integer frame index (integral; -1 when the capture did not record one). There is no null and no missing field: an incompatible capture (a different operation, a non-cup target label, a cloud with fewer than 8 points, a non-finite value, or an extent with a non-positive entry) is not representable and the preparer raises InputUnavailable instead of emitting a case, so every delivered case is solvable as recorded and no case expects a rejection. Missing/empty semantics inside a case: an empty item list is invalid by schema rather than meaning 'nothing seen'. The recorded object centre and quaternion are deliberately NOT part of the input; only the raw world cloud and the OBB side lengths are.",
    "output_schema": {
      "normal": {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": "urn:ours:a12:p01:output",
        "title": "World-frame top-down grasp pose for the observed cup",
        "type": "object",
        "required": [
          "grasp_position_world",
          "approach_axis_world"
        ],
        "additionalProperties": false,
        "properties": {
          "grasp_position_world": {
            "type": "object",
            "required": [
              "__ours_array__",
              "dtype",
              "shape",
              "items"
            ],
            "additionalProperties": false,
            "properties": {
              "__ours_array__": {
                "const": true
              },
              "dtype": {
                "const": "float32"
              },
              "shape": {
                "type": "array",
                "prefixItems": [
                  {
                    "const": 3
                  }
                ],
                "minItems": 1,
                "maxItems": 1
              },
              "items": {
                "type": "array",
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
                "minItems": 3,
                "maxItems": 3
              }
            }
          },
          "approach_axis_world": {
            "type": "object",
            "required": [
              "__ours_array__",
              "dtype",
              "shape",
              "items"
            ],
            "additionalProperties": false,
            "properties": {
              "__ours_array__": {
                "const": true
              },
              "dtype": {
                "const": "float32"
              },
              "shape": {
                "type": "array",
                "prefixItems": [
                  {
                    "const": 3
                  }
                ],
                "minItems": 1,
                "maxItems": 1
              },
              "items": {
                "type": "array",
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
                "minItems": 3,
                "maxItems": 3
              }
            }
          }
        }
      },
      "rejection": null
    },
    "output_description": "Normal branch returns the single pose the policy should execute. grasp_position_world: canonical float32 array of shape [3], the TCP position where the gripper closes on the cup, XYZ in metres in the same world frame as the input cloud (+Z up); all three coordinates are finite and any sign is legal (negative values are ordinary world coordinates, never an error code). approach_axis_world: canonical float32 array of shape [3], a finite nonzero world-frame direction pointing from the pregrasp stand-off toward the object, i.e. the direction the gripper travels to reach grasp_position_world; the sign matters and a downward approach has a negative Z component; the vector is interpreted as a direction, so its own magnitude is not a distance. Neither field may be null or empty, and no rejection branch is declared: because the preparer only emits cases whose recorded cloud has at least 8 finite points, a candidate must always answer with a pose and must not invent a 'cannot grasp' answer. Nothing else is read: extra keys are a hard contract error. The critic judges the pose only by geometry - it never re-ranks a candidate's internal score - and never parses free-form reason text. Quality is then measured by three declared quantities, so the answering tolerance is explicit: the horizontal distance from grasp_position_world to the recorded cup origin axis must be <= 0.015625 m, the drop from the highest point of the input cloud to grasp_position_world must be >= 0.015625 m, and the cosine between the normalised approach_axis_world and world -Z must be >= 0.8.",
    "output_handling": {
      "normal": "A4 consumes both fields mechanically: it normalises approach_axis_world, sets pregrasp_pose = grasp_position_world - 0.06 * normalised_axis and grasp_pose = (grasp_position_world, quaternion built from the approach axis with a fixed TCP roll), then passes them to grasp_object(pregrasp, grasp, 'orange cup', arm=0). The returned pose is executed as the top-1 attempt; if the hold verification fails the same branch value is still the only pose the stage has, so a wrong lateral or vertical pose ends the grasp phase with no retry credit.",
      "rejection": null
    },
    "target_id": "78d8ca30e47454bee8fbd1d79061eeea05f8e999e871182ce95575f70bdecb5c",
    "primary_Q": "manipulation",
    "Q": [
      "manipulation"
    ]
  }
}

## contract

{
  "primary_Q": "manipulation",
  "Q": [
    "manipulation"
  ],
  "objective": "Given one recorded public get_object_pose observation of the orange cup (world-frame filtered cloud plus OBB side lengths), output the world-frame grasp point and approach direction for a top-down Lift2 grasp that is laterally centred on the recorded cup origin and at least 15.625 mm below the observed rim.",
  "input_schema": {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": "urn:ours:a12:p01:input",
    "title": "One recorded public cup observation converted to a grasp-geometry query",
    "type": "object",
    "required": [
      "cup_cloud_world",
      "cup_obb_extent_m",
      "source_operation",
      "camera_id",
      "camera_frame"
    ],
    "additionalProperties": false,
    "properties": {
      "cup_cloud_world": {
        "type": "object",
        "required": [
          "__ours_array__",
          "dtype",
          "shape",
          "items"
        ],
        "additionalProperties": false,
        "properties": {
          "__ours_array__": {
            "const": true
          },
          "dtype": {
            "const": "float32"
          },
          "shape": {
            "type": "array",
            "prefixItems": [
              {
                "type": "integer",
                "minimum": 8,
                "maximum": 4096
              },
              {
                "const": 3
              }
            ],
            "minItems": 2,
            "maxItems": 2
          },
          "items": {
            "type": "array",
            "minItems": 8,
            "maxItems": 4096,
            "items": {
              "type": "array",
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
              "minItems": 3,
              "maxItems": 3
            }
          }
        }
      },
      "cup_obb_extent_m": {
        "type": "object",
        "required": [
          "__ours_array__",
          "dtype",
          "shape",
          "items"
        ],
        "additionalProperties": false,
        "properties": {
          "__ours_array__": {
            "const": true
          },
          "dtype": {
            "const": "float32"
          },
          "shape": {
            "type": "array",
            "prefixItems": [
              {
                "const": 3
              }
            ],
            "minItems": 1,
            "maxItems": 1
          },
          "items": {
            "type": "array",
            "prefixItems": [
              {
                "type": "number",
                "exclusiveMinimum": 0.0
              },
              {
                "type": "number",
                "exclusiveMinimum": 0.0
              },
              {
                "type": "number",
                "exclusiveMinimum": 0.0
              }
            ],
            "minItems": 3,
            "maxItems": 3
          }
        }
      },
      "source_operation": {
        "const": "get_object_pose"
      },
      "camera_id": {
        "type": "string",
        "maxLength": 128
      },
      "camera_frame": {
        "type": "integer",
        "minimum": -1
      }
    }
  },
  "output_schema": {
    "normal": {
      "$schema": "https://json-schema.org/draft/2020-12/schema",
      "$id": "urn:ours:a12:p01:output",
      "title": "World-frame top-down grasp pose for the observed cup",
      "type": "object",
      "required": [
        "grasp_position_world",
        "approach_axis_world"
      ],
      "additionalProperties": false,
      "properties": {
        "grasp_position_world": {
          "type": "object",
          "required": [
            "__ours_array__",
            "dtype",
            "shape",
            "items"
          ],
          "additionalProperties": false,
          "properties": {
            "__ours_array__": {
              "const": true
            },
            "dtype": {
              "const": "float32"
            },
            "shape": {
              "type": "array",
              "prefixItems": [
                {
                  "const": 3
                }
              ],
              "minItems": 1,
              "maxItems": 1
            },
            "items": {
              "type": "array",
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
              "minItems": 3,
              "maxItems": 3
            }
          }
        },
        "approach_axis_world": {
          "type": "object",
          "required": [
            "__ours_array__",
            "dtype",
            "shape",
            "items"
          ],
          "additionalProperties": false,
          "properties": {
            "__ours_array__": {
              "const": true
            },
            "dtype": {
              "const": "float32"
            },
            "shape": {
              "type": "array",
              "prefixItems": [
                {
                  "const": 3
                }
              ],
              "minItems": 1,
              "maxItems": 1
            },
            "items": {
              "type": "array",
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
              "minItems": 3,
              "maxItems": 3
            }
          }
        }
      }
    },
    "rejection": null
  },
  "input_description": "Input = exactly one saved public observation, converted losslessly from the recorded get_object_pose capture. Fields: (1) cup_cloud_world: canonical float32 array of shape [N,3], N in 8..4096, the filtered cup surface points returned by the recorded tool call, XYZ in metres in the world frame (right-handed, +Z is the gravity-up normal of the counter/floor), point order is arbitrary, duplicate and outlier points are possible and must not be assumed clean; every coordinate is finite, so NaN/inf never appears and negative coordinates are ordinary world coordinates, not errors. (2) cup_obb_extent_m: canonical float32 array of shape [3], the recorded oriented-bounding-box side lengths in metres in the object frame, every entry strictly positive and finite (no zero, no negative extent). (3) source_operation: the constant string 'get_object_pose' naming the recorded public operation the values came from. (4) camera_id: the recorded camera name (a string; empty string when the capture did not record one). (5) camera_frame: the recorded integer frame index (integral; -1 when the capture did not record one). There is no null and no missing field: an incompatible capture (a different operation, a non-cup target label, a cloud with fewer than 8 points, a non-finite value, or an extent with a non-positive entry) is not representable and the preparer raises InputUnavailable instead of emitting a case, so every delivered case is solvable as recorded and no case expects a rejection. Missing/empty semantics inside a case: an empty item list is invalid by schema rather than meaning 'nothing seen'. The recorded object centre and quaternion are deliberately NOT part of the input; only the raw world cloud and the OBB side lengths are.",
  "output_description": "Normal branch returns the single pose the policy should execute. grasp_position_world: canonical float32 array of shape [3], the TCP position where the gripper closes on the cup, XYZ in metres in the same world frame as the input cloud (+Z up); all three coordinates are finite and any sign is legal (negative values are ordinary world coordinates, never an error code). approach_axis_world: canonical float32 array of shape [3], a finite nonzero world-frame direction pointing from the pregrasp stand-off toward the object, i.e. the direction the gripper travels to reach grasp_position_world; the sign matters and a downward approach has a negative Z component; the vector is interpreted as a direction, so its own magnitude is not a distance. Neither field may be null or empty, and no rejection branch is declared: because the preparer only emits cases whose recorded cloud has at least 8 finite points, a candidate must always answer with a pose and must not invent a 'cannot grasp' answer. Nothing else is read: extra keys are a hard contract error. The critic judges the pose only by geometry - it never re-ranks a candidate's internal score - and never parses free-form reason text. Quality is then measured by three declared quantities, so the answering tolerance is explicit: the horizontal distance from grasp_position_world to the recorded cup origin axis must be <= 0.015625 m, the drop from the highest point of the input cloud to grasp_position_world must be >= 0.015625 m, and the cosine between the normalised approach_axis_world and world -Z must be >= 0.8.",
  "output_handling": {
    "normal": "A4 consumes both fields mechanically: it normalises approach_axis_world, sets pregrasp_pose = grasp_position_world - 0.06 * normalised_axis and grasp_pose = (grasp_position_world, quaternion built from the approach axis with a fixed TCP roll), then passes them to grasp_object(pregrasp, grasp, 'orange cup', arm=0). The returned pose is executed as the top-1 attempt; if the hold verification fails the same branch value is still the only pose the stage has, so a wrong lateral or vertical pose ends the grasp phase with no retry credit.",
    "rejection": null
  },
  "local_goals": [
    {
      "name": "grasp_pose_output",
      "kind": "output_quality",
      "checkpoint": "subject_output_available",
      "subject_role": "output",
      "references": [
        "cup_origin"
      ],
      "goal_id": "grasp_pose_output",
      "checker_id": "grasp_pose_output",
      "Q": "manipulation",
      "goal_kind": "output_quality",
      "target_binding": "context.target_entity",
      "reference_ids": [
        "cup_origin"
      ]
    }
  ],
  "primary_goal_ids": [
    "grasp_pose_output"
  ]
}

## evaluation

{
  "metrics": [
    {
      "name": "lateral_offset_m",
      "role": "gate",
      "operator": "le",
      "threshold": 0.015625,
      "semantic": "horizontal distance in the world XY plane between the reported grasp point and the trusted recorded cup origin axis",
      "unit": "m",
      "reference": "cup_origin",
      "applicability": "cup_origin available and both reported arrays finite; a grasp point further than 15.625 mm from the recorded cup axis is off the cup body",
      "missing": "unknown",
      "scopes": [
        "quality",
        "output_quality"
      ]
    },
    {
      "name": "grip_depth_m",
      "role": "gate",
      "operator": "ge",
      "threshold": 0.015625,
      "semantic": "vertical drop in world z from the highest point of the public input cloud (observed rim proxy) down to the reported grasp point; negative means the gripper would close above the rim",
      "unit": "m",
      "reference": "cup_origin",
      "applicability": "cloud readable and reported grasp point finite; a top-down grasp must close at least 15.625 mm below the observed rim to contact the cup wall",
      "missing": "unknown",
      "scopes": [
        "quality",
        "output_quality"
      ]
    },
    {
      "name": "approach_down_cos",
      "role": "gate",
      "operator": "ge",
      "threshold": 0.8,
      "semantic": "cosine between the reported approach direction and world -Z (1.0 is straight down, 0 horizontal, negative upward); a nonzero-magnitude axis is normalised",
      "unit": "1",
      "reference": "cup_origin",
      "applicability": "approach axis finite and of nonzero length; below 0.8 the approach is more than about 37 degrees from the local vertical and is a side/tilted approach, not a top-down grasp",
      "missing": "unknown",
      "scopes": [
        "quality",
        "output_quality"
      ]
    }
  ],
  "parameters": {
    "lateral_tolerance_m": 0.015625,
    "target_grip_depth_m": 0.015625,
    "down_cos_gate": 0.8,
    "lateral_weight": 50.0,
    "depth_weight": 20.0,
    "tilt_weight": 2.0
  }
}

## feedback

null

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
  }
]

## fixed hard smoke

{"smoke_case_ids": ["00378f33d32259852154b4157fd755a6ca6821b731aeed059a45891a0a974462", "0495093bc4642be5e218ee91f312a60875b60c3a13b65d1001c78ecfa1781009", "14477f782f299f56bcdcfed56dfcf5e451c989d1620d62774d0a355278287d03", "203c572ed8ebbff481219813989c7a817ba55f3fa8abffdd6ed9502a5cbdc469", "3dbc5e451e4e344d263d31bf6a4c95f084ae9afcaf64cc261df84853205ddaf8"], "smoke_coverage": {"smoke_case_ids": ["00378f33d32259852154b4157fd755a6ca6821b731aeed059a45891a0a974462", "0495093bc4642be5e218ee91f312a60875b60c3a13b65d1001c78ecfa1781009", "14477f782f299f56bcdcfed56dfcf5e451c989d1620d62774d0a355278287d03", "203c572ed8ebbff481219813989c7a817ba55f3fa8abffdd6ed9502a5cbdc469", "3dbc5e451e4e344d263d31bf6a4c95f084ae9afcaf64cc261df84853205ddaf8"], "actual_count": 5, "insufficient_case_count": false}}

## Deliver and check

["submit.json", "<candidate>/tool.py", "<candidate>/card.json"]

{
  "reader": "python inputs/packet_reader.py --sections objective contract feedback",
  "tools": "python inputs/packet_reader.py --tools EXACT_ALIAS_A EXACT_ALIAS_B",
  "source": "python inputs/packet_reader.py --source incumbent --functions QUALIFIED_FUNCTION",
  "self_test": "self_test({})",
  "case_reader": "from packet_reader import read_case; r=read_case('case_01'); case,api,diagnostics=r.case,r.api,r.diagnostics"
}

Final bytes pass Host self_test; submit and stop. Contract conflict: report exact conflict and end via the existing failure path.

Read only a needed fact with packet_reader. Each page is complete JSON with complete/source_version/next_offset; follow continuation if incomplete. --full exports original large values; an export is distinct from fully displaying them.
