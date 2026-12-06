# A3 stage brief

Source version: 5754eeb6061a01a20d7b5f681290aafbb0db6d781fc447694592bc02b9824f4b

Evaluation version: a1ca5fb1456a7169aabaef6e7e80ea53dcc9b09e6330a94473cd6c3678a7261c

Registered content paths and diagnostic file locations are workspace relative, including inputs/. Recorded path strings inside public observations are data, not read grants. Case api=None for A3; A12 can resolve its own authorized references.

## objective

{
  "task": "Put the orange cup into the open cabinet.",
  "problem": {
    "id": "p01",
    "Q": "manipulation",
    "problem": "Program 3efa75b4 finished 10 of 12 recorded executions at progress 0.0; sample_grasp_pose was called 16 times and returned 6-16 world-frame pregrasp/grasp proposals per call, while check_object_in_hand reported no retained object on most grasp attempts. The recorded policy ranked proposals with ad-hoc heuristics (rank_grasps/fallback_grasp) and never checked that the emitted pregrasp/grasp pair is mutually consistent (standoff along the physical approach axis) or that the grasp orientation is a feasible top-down approach for the cup at cabinet height. Missing reusable capability: turn one recorded sample_grasp_pose proposal bundle into a single geometrically self-consistent top-down grasp decision whose poses are the recorded proposal values rather than new or mixed poses.",
    "use_plan": "Public input source: one recorded sample_grasp_pose observation per prepared capture (args ['orange cup', 0.06, 5]; 6-16 pregrasp/grasp pose pairs, world frame, metres and xyzw unit quaternions); prepare_inputs extracts exactly that context into object_name, pregrasp_distance_m, graspnet_top_k and candidates. Invocation condition: at the point where the current policy calls sample_grasp_pose and then ranks candidates, i.e. immediately before every grasp_object attempt. Consumption: when the critic reports ready, A4 passes grasp_pose and pregrasp_pose from the selected candidate verbatim as grasp_object(pregrasp_pose, grasp_pose, object_name); when not ready the decision is discarded and proposals are resampled from a fresh observation instead of executing an inconsistent pair. Effect: grasp_object is only attempted when the emitted pose matches the recorded proposal within 5 mm per component, the emitted pregrasp standoff matches the recorded 0.06 m within 2 mm, and the grasp approach axis is within 35 deg of straight down."
  },
  "target": {
    "objective": "From one recorded sample_grasp_pose proposal bundle for the orange cup, choose one candidate index and emit that candidate's grasp and pregrasp poses as the decision consumed by grasp_object, such that the emitted poses are the recorded proposal values (not fabricated or mixed), the pregrasp standoff matches the recorded pregrasp_distance_m, and the grasp approach axis is a feasible top-down approach.",
    "context_operations": [
      "sample_grasp_pose"
    ],
    "input_schema": {
      "$schema": "https://json-schema.org/draft/2020-12/schema",
      "type": "object",
      "additionalProperties": false,
      "required": [
        "object_name",
        "pregrasp_distance_m",
        "graspnet_top_k",
        "candidates"
      ],
      "properties": {
        "object_name": {
          "type": "string",
          "minLength": 1
        },
        "pregrasp_distance_m": {
          "type": "number",
          "exclusiveMinimum": 0
        },
        "graspnet_top_k": {
          "type": "integer",
          "minimum": 1
        },
        "candidates": {
          "type": "array",
          "minItems": 1,
          "items": {
            "type": "object",
            "additionalProperties": false,
            "required": [
              "pregrasp_position_world",
              "pregrasp_quaternion_xyzw",
              "grasp_position_world",
              "grasp_quaternion_xyzw"
            ],
            "properties": {
              "pregrasp_position_world": {
                "type": "array",
                "items": {
                  "type": "number"
                },
                "minItems": 3,
                "maxItems": 3
              },
              "pregrasp_quaternion_xyzw": {
                "type": "array",
                "items": {
                  "type": "number"
                },
                "minItems": 4,
                "maxItems": 4
              },
              "grasp_position_world": {
                "type": "array",
                "items": {
                  "type": "number"
                },
                "minItems": 3,
                "maxItems": 3
              },
              "grasp_quaternion_xyzw": {
                "type": "array",
                "items": {
                  "type": "number"
                },
                "minItems": 4,
                "maxItems": 4
              }
            }
          }
        }
      }
    },
    "input_description": "One recorded public sample_grasp_pose observation (world frame). object_name is the caller label passed to the tool ('orange cup'); pregrasp_distance_m is the recorded standoff argument in metres (0.06); graspnet_top_k is the recorded candidate cap (integer >= 1); candidates is the recorded aligned proposal list, index 0-based and in recorded order, each element carrying pregrasp_position_world and grasp_position_world as [x_m, y_m, z_m] in the world frame and pregrasp_quaternion_xyzw / grasp_quaternion_xyzw as [qx, qy, qz, qw] unit quaternions (xyzw order, scalar last) in the world frame. No field is nullable: the recorded contexts used here always returned at least one proposal; an empty candidate list is an input-contract violation, not a valid missing case. Values are ordinary JSON numbers in metres or unit-quaternion components; negative coordinates are valid world coordinates and must not be rejected. The list is not sorted by quality and the index space is local to this observation.",
    "output_schema": {
      "normal": {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "type": "object",
        "additionalProperties": false,
        "required": [
          "selected_index",
          "grasp_pose",
          "pregrasp_pose"
        ],
        "properties": {
          "selected_index": {
            "type": "integer",
            "minimum": 0
          },
          "grasp_pose": {
            "type": "object",
            "additionalProperties": false,
            "required": [
              "position_world",
              "quaternion_xyzw"
            ],
            "properties": {
              "position_world": {
                "type": "array",
                "items": {
                  "type": "number"
                },
                "minItems": 3,
                "maxItems": 3
              },
              "quaternion_xyzw": {
                "type": "array",
                "items": {
                  "type": "number"
                },
                "minItems": 4,
                "maxItems": 4
              }
            }
          },
          "pregrasp_pose": {
            "type": "object",
            "additionalProperties": false,
            "required": [
              "position_world",
              "quaternion_xyzw"
            ],
            "properties": {
              "position_world": {
                "type": "array",
                "items": {
                  "type": "number"
                },
                "minItems": 3,
                "maxItems": 3
              },
              "quaternion_xyzw": {
                "type": "array",
                "items": {
                  "type": "number"
                },
                "minItems": 4,
                "maxItems": 4
              }
            }
          }
        }
      },
      "rejection": null
    },
    "output_description": "Normal branch: the grasp decision. selected_index is the chosen 0-based index into inputs.candidates. grasp_pose.position_world and grasp_pose.quaternion_xyzw must be the recorded candidate's grasp_position_world and grasp_quaternion_xyzw (world frame, metres, xyzw); pregrasp_pose.position_world and pregrasp_pose.quaternion_xyzw must be the same candidate's pregrasp_position_world and pregrasp_quaternion_xyzw. Copied values are compared per component: pose_match_error_mm = 1000 * max over the six coordinates (grasp xyz, pregrasp xyz) of |output - recorded|, rounded to 0.001 mm. pregrasp_standoff_error_mm = 1000 * | ||p_grasp - p_pregrasp|| - pregrasp_distance_m | computed from the output positions, rounded to 0.001 mm. approach_tilt_deg = degrees of arccos(clip(-u_z, -1, 1)) where u = R(q_grasp) * [0,0,1] is the grasp approach axis (third column of the rotation matrix of the output grasp quaternion, declared xyzw, non-unit quaternions are normalised first) and world -Z is straight down, rounded to 0.001 deg; if the output quaternion is zero-length or selected_index is outside inputs.candidates this measurement is unavailable (null/absent), which is reported as unknown and can never be ready. Missing/null values, empty arrays or an out-of-range index are not rejection: the branch schema still accepts them and the critic reports the affected metric as unavailable. Rejection branch is undeclared: every recorded context used here contains at least one proposal, so 'no feasible candidate' must be expressed by selecting the least-bad existing index and accepting a not-ready score, not by omitting the decision.",
    "output_handling": {
      "normal": "A4 consumes the decision only when the critic reports ready: it calls grasp_object((pregrasp_pose.position_world, pregrasp_pose.quaternion_xyzw), (grasp_pose.position_world, grasp_pose.quaternion_xyzw), object_name) and records selected_index. When ready is false the decision is discarded and the policy resamples sample_grasp_pose from a fresh observation instead of executing a pose pair whose copied values, standoff or approach tilt failed a gate.",
      "rejection": null
    },
    "target_id": "73b37ece6641a6e5b94c9e4421352ea2673ba7dc69de420bad885eb47bd07312",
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
  "objective": "From one recorded sample_grasp_pose proposal bundle for the orange cup, choose one candidate index and emit that candidate's grasp and pregrasp poses as the decision consumed by grasp_object, such that the emitted poses are the recorded proposal values (not fabricated or mixed), the pregrasp standoff matches the recorded pregrasp_distance_m, and the grasp approach axis is a feasible top-down approach.",
  "input_schema": {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "type": "object",
    "additionalProperties": false,
    "required": [
      "object_name",
      "pregrasp_distance_m",
      "graspnet_top_k",
      "candidates"
    ],
    "properties": {
      "object_name": {
        "type": "string",
        "minLength": 1
      },
      "pregrasp_distance_m": {
        "type": "number",
        "exclusiveMinimum": 0
      },
      "graspnet_top_k": {
        "type": "integer",
        "minimum": 1
      },
      "candidates": {
        "type": "array",
        "minItems": 1,
        "items": {
          "type": "object",
          "additionalProperties": false,
          "required": [
            "pregrasp_position_world",
            "pregrasp_quaternion_xyzw",
            "grasp_position_world",
            "grasp_quaternion_xyzw"
          ],
          "properties": {
            "pregrasp_position_world": {
              "type": "array",
              "items": {
                "type": "number"
              },
              "minItems": 3,
              "maxItems": 3
            },
            "pregrasp_quaternion_xyzw": {
              "type": "array",
              "items": {
                "type": "number"
              },
              "minItems": 4,
              "maxItems": 4
            },
            "grasp_position_world": {
              "type": "array",
              "items": {
                "type": "number"
              },
              "minItems": 3,
              "maxItems": 3
            },
            "grasp_quaternion_xyzw": {
              "type": "array",
              "items": {
                "type": "number"
              },
              "minItems": 4,
              "maxItems": 4
            }
          }
        }
      }
    }
  },
  "output_schema": {
    "normal": {
      "$schema": "https://json-schema.org/draft/2020-12/schema",
      "type": "object",
      "additionalProperties": false,
      "required": [
        "selected_index",
        "grasp_pose",
        "pregrasp_pose"
      ],
      "properties": {
        "selected_index": {
          "type": "integer",
          "minimum": 0
        },
        "grasp_pose": {
          "type": "object",
          "additionalProperties": false,
          "required": [
            "position_world",
            "quaternion_xyzw"
          ],
          "properties": {
            "position_world": {
              "type": "array",
              "items": {
                "type": "number"
              },
              "minItems": 3,
              "maxItems": 3
            },
            "quaternion_xyzw": {
              "type": "array",
              "items": {
                "type": "number"
              },
              "minItems": 4,
              "maxItems": 4
            }
          }
        },
        "pregrasp_pose": {
          "type": "object",
          "additionalProperties": false,
          "required": [
            "position_world",
            "quaternion_xyzw"
          ],
          "properties": {
            "position_world": {
              "type": "array",
              "items": {
                "type": "number"
              },
              "minItems": 3,
              "maxItems": 3
            },
            "quaternion_xyzw": {
              "type": "array",
              "items": {
                "type": "number"
              },
              "minItems": 4,
              "maxItems": 4
            }
          }
        }
      }
    },
    "rejection": null
  },
  "input_description": "One recorded public sample_grasp_pose observation (world frame). object_name is the caller label passed to the tool ('orange cup'); pregrasp_distance_m is the recorded standoff argument in metres (0.06); graspnet_top_k is the recorded candidate cap (integer >= 1); candidates is the recorded aligned proposal list, index 0-based and in recorded order, each element carrying pregrasp_position_world and grasp_position_world as [x_m, y_m, z_m] in the world frame and pregrasp_quaternion_xyzw / grasp_quaternion_xyzw as [qx, qy, qz, qw] unit quaternions (xyzw order, scalar last) in the world frame. No field is nullable: the recorded contexts used here always returned at least one proposal; an empty candidate list is an input-contract violation, not a valid missing case. Values are ordinary JSON numbers in metres or unit-quaternion components; negative coordinates are valid world coordinates and must not be rejected. The list is not sorted by quality and the index space is local to this observation.",
  "output_description": "Normal branch: the grasp decision. selected_index is the chosen 0-based index into inputs.candidates. grasp_pose.position_world and grasp_pose.quaternion_xyzw must be the recorded candidate's grasp_position_world and grasp_quaternion_xyzw (world frame, metres, xyzw); pregrasp_pose.position_world and pregrasp_pose.quaternion_xyzw must be the same candidate's pregrasp_position_world and pregrasp_quaternion_xyzw. Copied values are compared per component: pose_match_error_mm = 1000 * max over the six coordinates (grasp xyz, pregrasp xyz) of |output - recorded|, rounded to 0.001 mm. pregrasp_standoff_error_mm = 1000 * | ||p_grasp - p_pregrasp|| - pregrasp_distance_m | computed from the output positions, rounded to 0.001 mm. approach_tilt_deg = degrees of arccos(clip(-u_z, -1, 1)) where u = R(q_grasp) * [0,0,1] is the grasp approach axis (third column of the rotation matrix of the output grasp quaternion, declared xyzw, non-unit quaternions are normalised first) and world -Z is straight down, rounded to 0.001 deg; if the output quaternion is zero-length or selected_index is outside inputs.candidates this measurement is unavailable (null/absent), which is reported as unknown and can never be ready. Missing/null values, empty arrays or an out-of-range index are not rejection: the branch schema still accepts them and the critic reports the affected metric as unavailable. Rejection branch is undeclared: every recorded context used here contains at least one proposal, so 'no feasible candidate' must be expressed by selecting the least-bad existing index and accepting a not-ready score, not by omitting the decision.",
  "output_handling": {
    "normal": "A4 consumes the decision only when the critic reports ready: it calls grasp_object((pregrasp_pose.position_world, pregrasp_pose.quaternion_xyzw), (grasp_pose.position_world, grasp_pose.quaternion_xyzw), object_name) and records selected_index. When ready is false the decision is discarded and the policy resamples sample_grasp_pose from a fresh observation instead of executing a pose pair whose copied values, standoff or approach tilt failed a gate.",
    "rejection": null
  },
  "local_goals": [
    {
      "name": "grasp_decision_quality",
      "kind": "output_quality",
      "checkpoint": "subject_output_available",
      "subject_role": "output",
      "goal_id": "grasp_decision_quality",
      "checker_id": "grasp_decision_quality",
      "Q": "manipulation",
      "goal_kind": "output_quality",
      "target_binding": "context.target_entity",
      "reference_ids": []
    }
  ],
  "primary_goal_ids": [
    "grasp_decision_quality"
  ]
}

## evaluation

{
  "metrics": [
    {
      "name": "pose_match_error_mm",
      "role": "gate",
      "semantic": "Max per-component deviation between the emitted world positions (grasp_pose.position_world and pregrasp_pose.position_world, metres) and the recorded sample_grasp_pose candidate named by output.selected_index (candidates[selected_index].grasp_position_world and .pregrasp_position_world), converted to millimetres and rounded to 0.001 mm; 0 means the decision re-uses the recorded poses and any nonzero value means geometry was invented or mixed.",
      "unit": "mm",
      "reference": "recorded sample_grasp_pose candidate positions selected by output.selected_index (world frame, metres)",
      "applicability": "output.selected_index is an integer inside inputs.candidates and both emitted poses carry finite length-3 positions",
      "missing": "unknown",
      "scopes": [
        "quality",
        "output_quality"
      ],
      "operator": "le",
      "threshold": 0.001
    },
    {
      "name": "pregrasp_standoff_error_mm",
      "role": "gate",
      "semantic": "Absolute deviation, in millimetres rounded to 0.001 mm, between the emitted pregrasp-to-grasp Euclidean distance ||grasp_pose.position_world - pregrasp_pose.position_world||_2 (world frame, metres) and the recorded inputs.pregrasp_distance_m standoff argument; it proves the emitted pair keeps the recorded approach standoff instead of collapsing or inflating it.",
      "unit": "mm",
      "reference": "recorded sample_grasp_pose pregrasp_distance_m argument (metres) versus the emitted world-frame positions",
      "applicability": "output.selected_index is an integer inside inputs.candidates, both emitted positions are finite, and inputs.pregrasp_distance_m is a positive length",
      "missing": "unknown",
      "scopes": [
        "quality",
        "output_quality"
      ],
      "operator": "le",
      "threshold": 2.0
    },
    {
      "name": "approach_tilt_deg",
      "role": "gate",
      "semantic": "Angle in degrees, rounded to 0.001 deg, between the Lift2 TCP approach axis R(q_grasp) * [1, 0, 0] (first column of the rotation matrix of output.grasp_pose.quaternion_xyzw, normalised, world frame) and world -Z (straight down). The recorded policy's face_down_quat() maps TCP +X to world (0, 0, -1) and sample_grasp_pose's top-down template has +X ~ world -Z, so 0 deg is straight down, 90 deg is a horizontal approach and 180 deg points the approach axis straight up; a candidate whose approach axis points up is not a feasible top-down grasp for a cup standing on a counter.",
      "unit": "deg",
      "reference": "world -Z axis and the emitted grasp quaternion (TCP +X approach axis of the recorded Lift2 pose frame)",
      "applicability": "output.selected_index is an integer inside inputs.candidates and the emitted grasp quaternion has nonzero length",
      "missing": "unknown",
      "scopes": [
        "quality",
        "output_quality"
      ],
      "operator": "le",
      "threshold": 35.0
    }
  ],
  "parameters": {
    "pose_tolerance_mm": 0.001,
    "standoff_tolerance_mm": 2.0,
    "approach_tilt_tolerance_deg": 35.0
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
    "side_effect": "read",
    "interface": {
      "returns": "bool: requires a closed gripper command and either runtime retention bookkeeping or currently detected contact between at least one finger and a task object. The formal grasp_object path creates no retention attachment. True does not verify stable holding, bilateral contact, semantic identity or object elevation; False is absence of the reported condition, not proof of an empty hand."
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "check_object_in_hand"
      ]
    }
  },
  {
    "alias": "close_gripper",
    "version": "lift2.close_gripper@1",
    "signature": "(arm: 'int' = 0) -> 'bool'",
    "purpose": "bool; true when current contact with a task object is detected or both fingers reach the empty closed position; does not prove bilateral contact, stable holding or target identity. False means neither condition was observed; the close command remains active",
    "locked": true,
    "side_effect": "robot_motion",
    "interface": {
      "returns": "bool; true when current contact with a task object is detected or both fingers reach the empty closed position; does not prove bilateral contact, stable holding or target identity. False means neither condition was observed; the close command remains active"
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "close_gripper"
      ]
    }
  },
  {
    "alias": "find_object_base_rotate",
    "version": "lift2.find_object_base_rotate@1",
    "signature": "(object_name: 'str') -> 'bool'",
    "purpose": "bool for a SAM3 detection above the threshold, possibly cached; not verified semantic identity. False does not prove absence outside the scanned views or after scene changes.",
    "locked": true,
    "side_effect": "robot_motion",
    "interface": {
      "returns": "bool for a SAM3 detection above the threshold, possibly cached; not verified semantic identity. False does not prove absence outside the scanned views or after scene changes."
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "find_object_base_rotate"
      ]
    }
  },
  {
    "alias": "get_current_eef_pose",
    "version": "lift2.get_current_eef_pose@1",
    "signature": "(arm: 'int' = 0) -> 'tuple[np.ndarray, np.ndarray]'",
    "purpose": null,
    "locked": true,
    "side_effect": "read",
    "interface": {
      "frame": "world",
      "quaternion": "xyzw"
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "get_current_eef_pose"
      ]
    }
  },
  {
    "alias": "get_current_joint_positions",
    "version": "lift2.get_current_joint_positions@1",
    "signature": "() -> 'np.ndarray'",
    "purpose": "complete 20D Lift2 articulation state in the joint_order below; solve_ik returns targets in this same order",
    "locked": true,
    "side_effect": "read",
    "interface": {
      "index_ranges": "Zero-based Python slices: wheels [0:3], lift index 3, left arm (arm=0) [4:10], right arm (arm=1) [10:16], left fingers [16:18], right fingers [18:20]. Each arm occupies one contiguous six-joint block.",
      "joint_order": [
        "joint1",
        "joint2",
        "joint3",
        "joint4",
        "left_joint11",
        "left_joint12",
        "left_joint13",
        "left_joint14",
        "left_joint15",
        "left_joint16",
        "right_joint21",
        "right_joint22",
        "right_joint23",
        "right_joint24",
        "right_joint25",
        "right_joint26",
        "left_joint17",
        "left_joint18",
        "right_joint27",
        "right_joint28"
      ],
      "returns": "complete 20D Lift2 articulation state in the joint_order below; solve_ik returns targets in this same order",
      "units": "joint4 (index 3) is a prismatic displacement in metres; all other entries are joint angles in radians. The first three entries are wheel-joint angles; use get_robot_position for the world base pose."
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "get_current_joint_positions"
      ]
    }
  },
  {
    "alias": "get_env_observation",
    "version": "lift2.get_env_observation@1",
    "signature": "() -> 'tuple[np.ndarray, np.ndarray]'",
    "purpose": "ego uint8 RGB (120,160,3) and float32 metric depth (120,160); positive infinity is clipped to maximum finite depth",
    "locked": true,
    "side_effect": "read",
    "interface": {
      "returns": "ego uint8 RGB (120,160,3) and float32 metric depth (120,160); positive infinity is clipped to maximum finite depth"
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "get_env_observation"
      ]
    }
  },
  {
    "alias": "get_navigation_pose",
    "version": "lift2.get_navigation_pose@1",
    "signature": "(P_table: 'np.ndarray', P_object: 'np.ndarray') -> 'tuple[float, float, float]'",
    "purpose": "world x, y, yaw tuple",
    "locked": true,
    "side_effect": "read",
    "interface": {
      "failure": "ValueError when neither the support-edge search nor the target-radial search finds a footprint-free reachable pose within its 0.80 m search bounds",
      "input_geometry": "Both arguments are segmented world-frame point clouds, each shaped (N,3), in metres.",
      "returns": "world x, y, yaw tuple"
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "get_navigation_pose"
      ]
    }
  },
  {
    "alias": "get_object_pose",
    "version": "lift2.get_object_pose@1",
    "signature": "(object_name: 'str', return_bbox_extent: 'bool' = False, min_score: 'float | None' = None, mask: 'np.ndarray | None' = None) -> 'tuple[np.ndarray, np.ndarray, np.ndarray | None, np.ndarray, Any] | tuple[None, None, None, None, None]'",
    "purpose": "position, quaternion, optional OBB extent, filtered points, OBB",
    "locked": true,
    "side_effect": "read",
    "interface": {
      "failure": "ValueError when there are no SAM3 detections, min_score is outside [0.05, 0.50], mask is not binary/current-sized, or mask and min_score are both supplied; RuntimeError for insufficient valid depth/inlier 3D points. Other service/geometry errors propagate. Only a below-threshold text detection returns five None values.",
      "geometry_scope": "OBB and points describe the observed segmented surface after depth filtering, not physical object origin, center of mass, full extent or ground-truth orientation. A mask or model score does not verify semantic identity; the caller must ensure same-frame RGB/depth/mask alignment.",
      "low_score": "five None values",
      "mask": "Optional current-head-RGB-D boolean/binary mask, same image dimensions, projected with the normal depth/intrinsics/camera pose path. No text resegmentation or object truth. Caller must preserve frame alignment; omit min_score with mask.",
      "quaternion": "wxyz",
      "return_geometry": "World position (3,), WXYZ quaternion (4,), optional extent (3,), world points (N,3), OBB. Lengths in metres.",
      "returns": "position, quaternion, optional OBB extent, filtered points, OBB"
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "get_object_pose"
      ]
    }
  },
  {
    "alias": "get_robot_position",
    "version": "lift2.get_robot_position@1",
    "signature": "() -> 'tuple[np.ndarray, np.ndarray, np.ndarray]'",
    "purpose": "world position, base-local-to-world quaternion, yaw in radians; yaw is the base +X heading measured from world +X about world +Z; for a level base, base +X points along (cos(yaw), sin(yaw), 0) in world coordinates",
    "locked": true,
    "side_effect": "read",
    "interface": {
      "quaternion": "xyzw",
      "returns": "world position, base-local-to-world quaternion, yaw in radians; yaw is the base +X heading measured from world +X about world +Z; for a level base, base +X points along (cos(yaw), sin(yaw), 0) in world coordinates"
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "get_robot_position"
      ]
    }
  },
  {
    "alias": "get_robot_relative_eef_pose",
    "version": "lift2.get_robot_relative_eef_pose@1",
    "signature": "(arm: 'int' = 0) -> 'tuple[np.ndarray, np.ndarray]'",
    "purpose": null,
    "locked": true,
    "side_effect": "read",
    "interface": {
      "frame": "robot base",
      "quaternion": "xyzw"
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "get_robot_relative_eef_pose"
      ]
    }
  },
  {
    "alias": "get_room_context",
    "version": "lift2.get_room_context@1",
    "signature": "() -> 'dict'",
    "purpose": "current room (or null), 2 cm occupancy-map image with robot marker, base pose, and all fixed transfer/observation destinations",
    "locked": true,
    "side_effect": "read",
    "interface": {
      "map_image_geometry": "The PNG is the occupancy grid flipped vertically and enlarged by an integer nearest-neighbor scale, with colored markers and a legend drawn over cells. With [W,H] = map_size_xy, scale = PNG_width/W = PNG_height/H. For zero-based PNG pixel (u,v), col = floor(u/scale), row = H-1-floor(v/scale). Its cell center in world metres is map_origin_world_xy + map_resolution_m * [col+0.5,row+0.5]. The resolution is metres per GRID CELL, not per enlarged PNG pixel. Use metadata from the same get_room_context result; the colored marker centroids are not calibration points, and annotations can cover occupancy pixels. The published implementation of rendering and grid/world conversion is inputs/public-source/robolab/core/navigation/agent_tool/occupancy_grid.py (OccupancyGrid.render_debug, world_to_grid, grid_to_world).",
      "result_fields": {
        "base_pose_world_xyyaw": "[x_m, y_m, yaw_rad]",
        "current_room": "room name or null",
        "destinations_world_xyyaw": "nested mapping {room_name: {point_name: [x_m, y_m, yaw_rad]}}. Outer keys are rooms, not individual destinations. Iterate each room's inner mapping for transfer/observation points; use room_name + '.' + point_name with get_room_navigation_route, or pass the inner pose directly to navigate_to_pose. Read actual names and coordinates from this result; do not assume every room has the same points.",
        "map_cache_hit": "bool",
        "map_image": "readable PNG file path",
        "map_origin_world_xy": "[x_m, y_m]",
        "map_resolution_m": "metres per cell",
        "map_size_xy": "[width_cells, height_cells]",
        "rooms": "available room names",
        "success": "bool"
      },
      "returns": "current room (or null), 2 cm occupancy-map image with robot marker, base pose, and all fixed transfer/observation destinations",
      "rooms": [
        "kitchen",
        "living_room",
        "dining_room",
        "bedroom"
      ],
      "scope": "Observation only: cached furniture/appliance/wall grid with live articulated-fixture overlay. Registered free manipulation props are excluded, held or released. No full3D clearance guarantee."
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "get_room_context"
      ]
    }
  },
  {
    "alias": "get_room_navigation_route",
    "version": "lift2.get_room_navigation_route@1",
    "signature": "(destination: 'str') -> 'dict'",
    "purpose": "route id, source/destination rooms, fixed world-frame goal, SE(2) waypoints, path length, and route-map image",
    "locked": true,
    "side_effect": "read",
    "interface": {
      "destination": "room.point from get_room_context()['destinations_world_xyyaw']; a bare room name selects its transfer point, not all of that room's observation points",
      "failure_semantics": "FIXED_ROOM_DESTINATION_IN_COLLISION and NO_COLLISION_FREE_ROOM_ROUTE describe checks in the navigation model. A model route does not prove physical connectivity, full-3D collision freedom or completed navigation. Inspect success before consuming route fields.",
      "parameters": [
        "destination"
      ],
      "result_fields": {
        "destination": "room.point",
        "destination_room": "room name",
        "failure_code": "FIXED_ROOM_DESTINATION_IN_COLLISION or NO_COLLISION_FREE_ROOM_ROUTE on failure",
        "goal_pose_world_xyyaw": "[x_m, y_m, yaw_rad]",
        "path_length_m": "float, on success",
        "route_id": "string, on success",
        "route_image": "readable PNG path, on success",
        "source_room": "room name or null",
        "success": "bool",
        "waypoints_world_xyyaw": "list of world [x_m,y_m,yaw_rad], on success"
      },
      "returns": "route id, source/destination rooms, fixed world-frame goal, SE(2) waypoints, path length, and route-map image"
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "get_room_navigation_route"
      ]
    }
  },
  {
    "alias": "get_sam3_mask",
    "version": "lift2.get_sam3_mask@1",
    "signature": "(object_name: 'str') -> 'np.integer'",
    "purpose": "highest-score mask pixel count",
    "locked": true,
    "side_effect": "read",
    "interface": {
      "failure": "ValueError when no detection exists",
      "returns": "highest-score mask pixel count"
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "get_sam3_mask"
      ]
    }
  },
  {
    "alias": "goto_home_joint_position",
    "version": "lift2.goto_home_joint_position@1",
    "signature": "(arm: 'int' = 0, max_steps: 'int' = 300, settle_steps: 'int' = 10) -> 'bool'",
    "purpose": "bool indicating selected-arm joint-target completion within tolerance, not continued object holding or task completion",
    "locked": true,
    "side_effect": "robot_motion",
    "interface": {
      "returns": "bool indicating selected-arm joint-target completion within tolerance, not continued object holding or task completion"
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "goto_home_joint_position"
      ]
    }
  },
  {
    "alias": "grasp_object",
    "version": "lift2.grasp_object@1",
    "signature": "(pregrasp_pose: 'tuple[np.ndarray, np.ndarray]', grasp_pose: 'tuple[np.ndarray, np.ndarray]', object_name: 'str', arm: 'int' = 0) -> 'dict[str, Any]'",
    "purpose": "Structured mapping for ordinary validation, IK, motion, gripper and contact-check failures, containing success, phase flags, sampled contact state, failure_phase, failure_code, error and exception_type. Cancellation, watchdog termination or process failure can interrupt the call instead of returning this mapping.",
    "locked": true,
    "side_effect": "robot_motion",
    "interface": {
      "field_scope": {
        "contact_at_grasp/contact_after_lift": "contact reported at those respective samples, not continuous observations",
        "gripper_closed": "close command state, not measured finger aperture",
        "object_retained": "alias of contact_after_lift, not independently measured sustained retention",
        "retention_established": "false on the formal path; no synthetic attachment is created"
      },
      "object_name": "Input is a descriptive caller label, not a required private simulator ID. Returned value is the post-lift contacted-object identifier when available, then the close-phase identifier, then the input label; it is not a verified semantic identity.",
      "quaternion": "xyzw",
      "returns": "Structured mapping for ordinary validation, IK, motion, gripper and contact-check failures, containing success, phase flags, sampled contact state, failure_phase, failure_code, error and exception_type. Cancellation, watchdog termination or process failure can interrupt the call instead of returning this mapping.",
      "stable_fields": [
        "success",
        "object_name",
        "arm",
        "pregrasp_reached",
        "grasp_reached",
        "gripper_closed",
        "contact_at_grasp",
        "contact_after_lift",
        "contact_mode_at_grasp",
        "contact_mode_after_lift",
        "object_retained",
        "postgrasp_lift_reached",
        "failure_phase",
        "failure_code",
        "error",
        "exception_type"
      ],
      "success": "Boolean conjunction of pregrasp_reached, grasp_reached, postgrasp_lift_reached and contact_after_lift. Contact is a post-lift sample before final settling, not a continuous retention test. It does not require contact_at_grasp, bilateral contact, same-object identity across phases, measured object elevation or stable holding. The full-close target remains active until opened; the formal path creates no synthetic attachment."
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "grasp_object"
      ]
    }
  },
  {
    "alias": "lift_arm",
    "version": "lift2.lift_arm@1",
    "signature": "(arm: 'int' = 0) -> 'bool'",
    "purpose": "bool indicating robot-motion completion, not object elevation or stable holding; the arm planner does not check external scene obstacles",
    "locked": true,
    "side_effect": "robot_motion",
    "interface": {
      "returns": "bool indicating robot-motion completion, not object elevation or stable holding; the arm planner does not check external scene obstacles"
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "lift_arm"
      ]
    }
  },
  {
    "alias": "measure_surface_clearance",
    "version": "lift2.measure_surface_clearance@1",
    "signature": "(P_surface: 'np.ndarray', surface_kind: 'str' = 'tabletop_edge') -> 'dict'",
    "purpose": "structured chassis/torso-to-surface clearance measurement in world coordinates",
    "locked": true,
    "side_effect": "read",
    "interface": {
      "parameters": [
        "P_surface",
        "surface_kind"
      ],
      "returns": "structured chassis/torso-to-surface clearance measurement in world coordinates",
      "scope": "Estimate from the supplied partial point cloud and chassis/torso footprint. Excludes arms, grippers, carried objects and unobserved scene surfaces; it does not certify a safe next motion."
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "measure_surface_clearance"
      ]
    }
  },
  {
    "alias": "move_hand",
    "version": "lift2.move_hand@1",
    "signature": "(target_pose: 'tuple[np.ndarray, np.ndarray]', arm: 'int' = 0, allow_lift: 'bool' = True) -> 'bool'",
    "purpose": "bool",
    "locked": true,
    "side_effect": "robot_motion",
    "interface": {
      "quaternion": "xyzw",
      "returns": "bool"
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "move_hand"
      ]
    }
  },
  {
    "alias": "move_lift",
    "version": "lift2.move_lift@1",
    "signature": "(target_position: 'float', max_steps: 'int' = 240) -> 'bool'",
    "purpose": "bool",
    "locked": true,
    "side_effect": "robot_motion",
    "interface": {
      "returns": "bool"
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "move_lift"
      ]
    }
  },
  {
    "alias": "move_to_joint_positions",
    "version": "lift2.move_to_joint_positions@1",
    "signature": "(target_joint_positions: 'np.ndarray', max_steps: 'int' = 20, settle_steps: 'int' = 10) -> 'bool'",
    "purpose": "bool indicating joint-target completion within tolerance; no external-obstacle path planning or retained-object verification",
    "locked": true,
    "side_effect": "robot_motion",
    "interface": {
      "constraints": "wheel-joint changes are rejected; gripper entries are ignored and the active open/close command is preserved; joint4 and both arms can be executed together from a complete solve_ik target",
      "joint_order": "Complete 20D target in the same order as get_current_joint_positions and solve_ik. Lift is index 3, left arm is [4:10], and right arm is [10:16]; both arm blocks are contiguous.",
      "returns": "bool indicating joint-target completion within tolerance; no external-obstacle path planning or retained-object verification"
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "move_to_joint_positions"
      ]
    }
  },
  {
    "alias": "navigate_relative",
    "version": "lift2.navigate_relative@1",
    "signature": "(forward_m: 'float' = 0.0, lateral_m: 'float' = 0.0, delta_yaw: 'float' = 0.0, *, final_xy_tolerance: 'float' = 0.01, final_yaw_tolerance: 'float' = 0.05235987755982989) -> 'dict'",
    "purpose": "structured navigation mapping with final errors and underlying planner diagnostics; inspect the explicit success field",
    "locked": true,
    "side_effect": "robot_motion",
    "interface": {
      "bounds": {
        "absolute_delta_yaw_degrees": 45.0,
        "final_xy_tolerance_m": [
          0.002,
          0.01
        ],
        "final_yaw_tolerance_radians": [
          0.004363323129985824,
          0.05235987755982989
        ],
        "translation_m": 1.0
      },
      "defaults": [
        0.0,
        0.0,
        0.0,
        0.01,
        0.05235987755982989
      ],
      "parameters": [
        "forward_m",
        "lateral_m",
        "delta_yaw",
        "final_xy_tolerance",
        "final_yaw_tolerance"
      ],
      "returns": "structured navigation mapping with final errors and underlying planner diagnostics; inspect the explicit success field"
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "navigate_relative"
      ]
    }
  },
  {
    "alias": "navigate_to_pose",
    "version": "lift2.navigate_to_pose@1",
    "signature": "(pose_2d)",
    "purpose": "diagnostic mapping with strict requested-goal success, candidate_number 1-5, candidate_count, selected_candidate_pose, requested_goal_reached, alternative_candidate_reached, movement_performed, zero_motion_fallback, final_pose, and candidate_attempts; each candidate attempt contains its planned/executed/reached status",
    "locked": true,
    "side_effect": "robot_motion",
    "interface": {
      "alternative_candidates": "a reached nearby candidate returns success=false, requested_goal_reached=false, and alternative_candidate_reached=true so the calling agent decides whether to continue",
      "failure": "ALL_CANDIDATES_UNREACHABLE when all candidates fail planning; PAYLOAD_CONTACT_LOST explicitly aborts after loss of a previously verified bilateral payload contact, without trying another candidate.",
      "parameters": [
        "pose_2d"
      ],
      "returns": "diagnostic mapping with strict requested-goal success, candidate_number 1-5, candidate_count, selected_candidate_pose, requested_goal_reached, alternative_candidate_reached, movement_performed, zero_motion_fallback, final_pose, and candidate_attempts; each candidate attempt contains its planned/executed/reached status"
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "navigate_to_pose"
      ]
    }
  },
  {
    "alias": "open_gripper",
    "version": "lift2.open_gripper@1",
    "signature": "(arm: 'int' = 0) -> 'None'",
    "purpose": "None",
    "locked": true,
    "side_effect": "robot_motion",
    "interface": {
      "returns": "None"
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "open_gripper"
      ]
    }
  },
  {
    "alias": "point_prompt_molmo",
    "version": "lift2.point_prompt_molmo@1",
    "signature": "(image: 'np.ndarray', text_prompt: 'str') -> 'dict[str, tuple[int | None, int | None]]'",
    "purpose": "mapping from prompt to optional pixel coordinates",
    "locked": true,
    "side_effect": "read",
    "interface": {
      "returns": "mapping from prompt to optional pixel coordinates",
      "scope": "Optional model-estimated image coordinates; do not treat these as verified identity, visibility or world geometry."
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "point_prompt_molmo"
      ]
    }
  },
  {
    "alias": "sample_grasp_pose",
    "version": "lift2.sample_grasp_pose@1",
    "signature": "(object_name: 'str', pregrasp_distance_m: 'float' = 0.06, graspnet_top_k: 'int' = 3, grasp_depth_adjustment_m: 'float' = 0.0) -> 'tuple[list[tuple[np.ndarray, np.ndarray]], list[tuple[np.ndarray, np.ndarray]]] | tuple[None, None]'",
    "purpose": "aligned world-frame Lift2 TCP pregrasp and grasp lists; grasp_depth_adjustment_m applies a bounded signed translation along each candidate's physical approach axis before its pregrasp is computed; up to graspnet_top_k direction-filtered diverse GraspNet poses come first (hard-rejected poses are never backfilled), followed by a pregrasp-IK-screened subset (when supported by the planner) of fourteen geometric templates: robot-relative 44-, 60-, and 72-degree front-down approaches, object-OBB-width-aligned top-down, forward-horizontal, left-side, right-side, two OBB-long-axis diagonal-down approaches with width-aligned closing, visibility-centered front-down, visibility-centered object-OBB-width-aligned top-down, visibility-centered forward-horizontal, visibility-centered clearance left-side, and visibility-centered clearance right-side; known-infeasible templates are omitted, so every candidate index is local to the current observation and fixed negative indices must not be assumed; visibility-centered poses shift 15 mm horizontally away from the camera using only observed geometry, and clearance side poses add 20-25 mm of OBB-scaled table clearance; the caller selects one shared index",
    "locked": true,
    "side_effect": "read",
    "interface": {
      "failure": "ValueError when there are no SAM3 detections or arguments are out of bounds; service/geometry errors propagate. A below-threshold detection returns (None, None). No feasible pose candidates returns two empty lists.",
      "grasp_depth_adjustment_bounds_m": [
        -0.02,
        0.04
      ],
      "graspnet_top_k_bounds": [
        1,
        5
      ],
      "low_score": "(None, None)",
      "no_graspnet_result": "geometric pose proposals, screened by available pregrasp IK support",
      "pregrasp_distance_bounds_m": [
        0.03,
        0.18
      ],
      "quaternion": "xyzw",
      "returns": "aligned world-frame Lift2 TCP pregrasp and grasp lists; grasp_depth_adjustment_m applies a bounded signed translation along each candidate's physical approach axis before its pregrasp is computed; up to graspnet_top_k direction-filtered diverse GraspNet poses come first (hard-rejected poses are never backfilled), followed by a pregrasp-IK-screened subset (when supported by the planner) of fourteen geometric templates: robot-relative 44-, 60-, and 72-degree front-down approaches, object-OBB-width-aligned top-down, forward-horizontal, left-side, right-side, two OBB-long-axis diagonal-down approaches with width-aligned closing, visibility-centered front-down, visibility-centered object-OBB-width-aligned top-down, visibility-centered forward-horizontal, visibility-centered clearance left-side, and visibility-centered clearance right-side; known-infeasible templates are omitted, so every candidate index is local to the current observation and fixed negative indices must not be assumed; visibility-centered poses shift 15 mm horizontally away from the camera using only observed geometry, and clearance side poses add 20-25 mm of OBB-scaled table clearance; the caller selects one shared index"
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "sample_grasp_pose"
      ]
    }
  },
  {
    "alias": "save_current_observation",
    "version": "lift2.save_current_observation@1",
    "signature": "(name: 'str') -> 'None'",
    "purpose": "None",
    "locked": true,
    "side_effect": "artifact",
    "interface": {
      "artifacts": "<name>_rgb.png is saved in the public output directory; its path is printed and archived in Agent Evidence. The full-mode external view is an operator-only artifact, not a public observation.",
      "returns": "None"
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "save_current_observation"
      ]
    }
  },
  {
    "alias": "segment_sam3_point_prompt",
    "version": "lift2.segment_sam3_point_prompt@1",
    "signature": "(rgb: 'np.ndarray', point_coords: 'tuple[float, float]') -> 'list[dict[str, Any]]'",
    "purpose": "SAM3 result list",
    "locked": true,
    "side_effect": "read",
    "interface": {
      "returns": "SAM3 result list",
      "scope": "Masks and scores are model estimates, not verified object identities or exact physical boundaries."
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "segment_sam3_point_prompt"
      ]
    }
  },
  {
    "alias": "segment_sam3_text_prompt",
    "version": "lift2.segment_sam3_text_prompt@1",
    "signature": "(rgb: 'np.ndarray', text_prompt: 'str') -> 'list[dict[str, Any]]'",
    "purpose": "SAM3 result list",
    "locked": true,
    "side_effect": "read",
    "interface": {
      "returns": "SAM3 result list",
      "scope": "Masks and scores are model estimates, not verified object identities or exact physical boundaries."
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "segment_sam3_text_prompt"
      ]
    }
  },
  {
    "alias": "solve_ik",
    "version": "lift2.solve_ik@1",
    "signature": "(position: 'np.ndarray', quaternion_wxyz: 'np.ndarray', arm: 'int' = 0, offset_translation: 'np.ndarray | tuple[float, float, float]' = (0.0, 0.0, 0.0), include_lift: 'bool' = True) -> 'np.ndarray'",
    "purpose": "complete joint target while preserving the mobile base, other arm, and grippers; joint4 is included by default and can be locked with include_lift=false",
    "locked": true,
    "side_effect": "read",
    "interface": {
      "failure": "Solver/validation errors propagate as exceptions; unreachable targets are not represented by a documented None return. Inspect the recorded exception and IK diagnostics.",
      "joint_order": "Same 20D order as get_current_joint_positions: wheels [0:3], lift index 3, left arm [4:10], right arm [10:16], fingers [16:20]. Pass the complete returned target to move_to_joint_positions; the selected arm and lift entries already contain the solution.",
      "offset_translation": "metres in the requested EEF frame; the world gripper-center goal is position - R(quaternion_wxyz) @ offset_translation, where R rotates from the requested EEF frame to world",
      "quaternion": "wxyz",
      "returns": "complete joint target while preserving the mobile base, other arm, and grippers; joint4 is included by default and can be locked with include_lift=false",
      "scope": "A returned target is an IK result, not a planned collision-free trajectory or a grasp certificate."
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "solve_ik"
      ]
    }
  },
  {
    "alias": "write_video",
    "version": "lift2.write_video@1",
    "signature": "(name: 'str') -> 'None'",
    "purpose": "None",
    "locked": true,
    "side_effect": "artifact",
    "interface": {
      "coverage": "Writes already recorded frames for available streams; does not start recording or guarantee continuous full-episode coverage.",
      "returns": "None",
      "streams": "Available public ego/left_wrist/right_wrist streams are saved in the public output directory with paths printed and archived in Agent Evidence. rgb is the shoulder camera; rgb and external_ego are operator-only streams saved under operator_videos."
    },
    "dependencies": [],
    "contract_query": {
      "tools": [
        "write_video"
      ]
    }
  }
]

## fixed hard smoke

{"smoke_case_ids": ["03f3f9aa94b87fa5fb217e79d12642e33984010cf73cf17ecf476cf88614f2a1", "0966e7a4b78970b53dc4b22616a78abba93a27d829a924df51ca80e97da08e50", "5ac25472046ed54c97846f35ebf8384044d0543a3a6cf150727672f2446c07c6", "711820f7b039e34c7fb9f5a588682a2e8f48e770d3c4eccf77c537ee220c74e1", "78b0149cb60203c9a0b81aa4fff04fdd960fe4af04072cbce40c52bfa138c317"], "smoke_coverage": {"smoke_case_ids": ["03f3f9aa94b87fa5fb217e79d12642e33984010cf73cf17ecf476cf88614f2a1", "0966e7a4b78970b53dc4b22616a78abba93a27d829a924df51ca80e97da08e50", "5ac25472046ed54c97846f35ebf8384044d0543a3a6cf150727672f2446c07c6", "711820f7b039e34c7fb9f5a588682a2e8f48e770d3c4eccf77c537ee220c74e1", "78b0149cb60203c9a0b81aa4fff04fdd960fe4af04072cbce40c52bfa138c317"], "actual_count": 5, "insufficient_case_count": false}}

## Available materials

{"available_sections": ["cases", "contract", "deliverables", "evaluation", "feedback", "objective", "program", "tools"], "sources": ["incumbent", "program:code.py", "runtime:runtime.py"], "query_types": ["sections", "tools", "source", "cases"]}

## Deliver and check

["submit.json", "<candidate>/tool.py", "<candidate>/card.json"]

{
  "reader": "packet_read({\"sections\": [\"contract\", \"feedback\"]})",
  "tools": "packet_read({\"tools\":[\"EXACT_ALIAS\"]})",
  "source": "packet_read({\"source\":\"incumbent\"})",
  "self_test": "self_test({})",
  "case_reader": "packet_read({\"cases\":[\"case_01\"]})"
}

Final bytes pass Host self_test; submit and stop. Contract conflict: report exact conflict and end via the existing failure path.

Read only a needed fact with native packet_read. Each page is complete JSON with complete/source_version/next_offset; follow continuation if incomplete. full=true exports original large values; an export is distinct from fully displaying them.
