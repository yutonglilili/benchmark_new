# A4 stage brief

Source version: 43f80f79c7c89c928a0b06088f84d016b3be2269e06dcfc51eb89ecf446f1cc6

Evaluation version: None

Registered content paths and diagnostic file locations are workspace relative, including inputs/. Recorded path strings inside public observations are data, not read grants. Case api=None for A3; A12 can resolve its own authorized references.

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
    "version": "0b7921851e04cc6a4a8e99e08d33ace54e9ccf1b5291b8d76ea45048fc446cf7",
    "alias": "trial_w01_p01",
    "signature": "run(inputs)",
    "locked": false,
    "contract": {
      "Q": [
        "manipulation"
      ],
      "input_description": "One saved real public context: the arguments and returned observation of a single sample_grasp_pose call, converted losslessly by prepare_inputs.py. candidates is a list (possibly empty) of {index, pregrasp_position, grasp_position, quaternion_xyzw}. Positions are world-frame XYZ in metres (x then y then z, right-handed world axes); quaternions are unit xyzw (scalar last) in the same world frame. index is the 0-based position in the returned list and must be unique inside candidates. Missing semantics: a null or absent observation is not representable, so prepare_inputs.py raises InputUnavailable and no case is produced; a None/None return is represented as candidates: []. Empty semantics: candidates: [] is valid public input and declares that no grasp candidate exists, so the problem's rejection branch applies. Negative semantics: positions and quaternions may be negative (world coordinates and quaternion components are signed); only pregrasp_distance_m is constrained positive. Degenerate candidates (non-finite coordinate, or pregrasp_position equal to grasp_position so no approach axis exists) are rejected by classify_case as public input insufficiency. Frame/unit truth is bound to the recorded sample_grasp_pose observation replayed from the public capture; the schema itself cannot prove metric truth.",
      "input_schema": {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "additionalProperties": true,
        "properties": {
          "candidates": {
            "description": "Candidates exactly as returned by one sample_grasp_pose call, in returned order. index is the position in that returned list; empty means the call returned no candidate at all.",
            "items": {
              "additionalProperties": true,
              "properties": {
                "grasp_position": {
                  "description": "World-frame XYZ of the grasp TCP, metres, same frame as pregrasp_position.",
                  "items": {
                    "type": "number"
                  },
                  "maxItems": 3,
                  "minItems": 3,
                  "type": "array"
                },
                "index": {
                  "maximum": 63,
                  "minimum": 0,
                  "type": "integer"
                },
                "pregrasp_position": {
                  "description": "World-frame XYZ of the pregrasp TCP, metres, right-handed world axes; pose order is x, y, z.",
                  "items": {
                    "type": "number"
                  },
                  "maxItems": 3,
                  "minItems": 3,
                  "type": "array"
                },
                "quaternion_xyzw": {
                  "description": "Unit quaternion of the grasp TCP in scalar-last order x, y, z, w (the public Lift2 convention).",
                  "items": {
                    "type": "number"
                  },
                  "maxItems": 4,
                  "minItems": 4,
                  "type": "array"
                }
              },
              "required": [
                "index",
                "pregrasp_position",
                "grasp_position",
                "quaternion_xyzw"
              ],
              "type": "object"
            },
            "maxItems": 64,
            "minItems": 0,
            "type": "array"
          },
          "capture_id": {
            "description": "Recorded capture identifier; provenance only, never an input feature.",
            "type": "string"
          },
          "capture_stamp": {
            "description": "Recorded simulation clock of the capture; provenance only.",
            "type": "object"
          },
          "object_name": {
            "description": "Entity name passed to sample_grasp_pose, e.g. 'orange cup'.",
            "minLength": 1,
            "type": "string"
          },
          "operation": {
            "const": "sample_grasp_pose",
            "description": "Recorded public operation name; identifies the capture kind."
          },
          "pregrasp_distance_m": {
            "description": "Optional pregrasp offset in metres that produced these poses; absent when the recorded call omitted it and the tool default applied.",
            "exclusiveMinimum": 0,
            "type": "number"
          }
        },
        "required": [
          "candidates",
          "object_name"
        ],
        "title": "Recorded sample_grasp_pose candidates for the orange cup",
        "type": "object"
      },
      "local_goals": [
        {
          "Q": "manipulation",
          "checker_id": "grasp_candidate_order",
          "checkpoint": "subject_output_available",
          "goal_id": "grasp_candidate_order",
          "goal_kind": "output_quality",
          "kind": "output_quality",
          "name": "grasp_candidate_order",
          "reference_ids": [],
          "subject_role": "output",
          "target_binding": "context.target_entity"
        }
      ],
      "objective": "Order the grasp candidates returned by one recorded sample_grasp_pose call for the orange cup and report the best candidate's approach axis, so that a downstream A4 program can pick the candidate index that is most likely to be a collision-free top grasp before calling grasp_object.",
      "output_description": "Normal branch: ranking is a permutation of the input indices ordered by descending grasp quality Q, ties broken by ascending index; best_index equals ranking[0]; approach_axis is the unit world-frame vector a = (pregrasp_position - grasp_position)/||pregrasp_position - grasp_position|| of that best candidate, pointing from the grasp toward the pregrasp (xyz order). Q is defined per candidate from the public input only: let d = pregrasp_position - grasp_position, a = d/||d||, s_v = a_z (vertical support of the descent; a_z = 1 is a perfectly vertical top grasp and a_z <= 0 is a horizontal or upward approach), z = grasp_position z, z_min/z_max the min/max of grasp z over the candidate set, s_h = (z - z_min)/(z_max - z_min) when z_max - z_min >= 1e-9 else 1.0, m = componentwise median of the grasp x and y values (sorted, element floor((K-1)/2)), c = hypot(x - m_x, y - m_y), c_max = max c over the set, s_c = 1 - c/c_max when c_max >= 1e-9 else 1.0, and Q = 0.5*s_v + 0.3*s_h + 0.2*s_c. Units: Q is dimensionless in [0, 1] because s_v, s_h and s_c are dimensionless; positions are metres and approach_axis is a dimensionless unit vector in the world frame. Missing/null/empty/negative: nulls are not allowed in either branch; the rejection branch is used exactly when the recorded public capture contains no candidate (candidates: []) or when classify_case declares public-input insufficiency; negative quaternion components and negative world coordinates are ordinary values. Branch consumption: the normal branch is consumed by A4 to choose ranking[0] as the shared candidate index for grasp_object and to check pregrasp above grasp along approach_axis; the rejection branch is consumed by A4 as 'do not grasp from this capture' and triggers re-observation/recovery instead of inventing an index.",
      "output_handling": {
        "normal": "A4 takes ranking[0] as the candidate index passed to sample_grasp_pose/grasp_object selection, verifies the remaining indices form a permutation of the observed candidate list, uses approach_axis to confirm the pregrasp lies above the grasp point along the retreat direction, and records the ordering as the grasp decision for the attempt.",
        "rejection": "A4 does not attempt a grasp from this capture: it re-observes or switches to a recovery branch, and never substitutes a fabricated candidate index or an unchanged default."
      },
      "output_schema": {
        "normal": {
          "$schema": "https://json-schema.org/draft/2020-12/schema",
          "additionalProperties": true,
          "properties": {
            "approach_axis": {
              "description": "World-frame unit vector of the best candidate, pointing from its grasp_position toward its pregrasp_position (the direction the gripper retreats).",
              "items": {
                "type": "number"
              },
              "maxItems": 3,
              "minItems": 3,
              "type": "array"
            },
            "best_index": {
              "description": "ranking[0]: the candidate index the program will pass to grasp_object.",
              "maximum": 63,
              "minimum": 0,
              "type": "integer"
            },
            "ranking": {
              "description": "All candidate indices, best first. Must be a permutation of the input candidate indices with no repeats.",
              "items": {
                "maximum": 63,
                "minimum": 0,
                "type": "integer"
              },
              "maxItems": 64,
              "minItems": 1,
              "type": "array"
            },
            "rejected": {
              "const": false,
              "description": "Normal branch never carries the rejection marker."
            }
          },
          "required": [
            "ranking",
            "best_index",
            "approach_axis"
          ],
          "title": "Grasp candidate ordering",
          "type": "object"
        },
        "rejection": {
          "$schema": "https://json-schema.org/draft/2020-12/schema",
          "additionalProperties": true,
          "properties": {
            "approach_axis": {
              "type": "null"
            },
            "best_index": {
              "type": "null"
            },
            "ranking": {
              "type": "null"
            },
            "reason": {
              "description": "Why no ordering was produced, e.g. no candidates returned.",
              "minLength": 1,
              "type": "string"
            },
            "rejected": {
              "const": true
            }
          },
          "required": [
            "rejected",
            "reason"
          ],
          "title": "Declared public-input rejection",
          "type": "object"
        }
      },
      "primary_Q": "manipulation",
      "primary_goal_ids": [
        "grasp_candidate_order"
      ]
    },
    "card_judgment": {
      "applicability": [
        "one recorded real sample_grasp_pose return for the orange cup with 0..64 candidates",
        "candidates in any returned order; GraspNet and geometric-template poses are treated uniformly because the quality is scale- and index-free",
        "downstream A4 consumption: use ranking[0] as the shared candidate index and confirm the pregrasp lies above the grasp along approach_axis",
        "zero third-party dependencies; cheap for K <= 64 and adequate as a reference implementation"
      ],
      "contract": {
        "evaluation_version": "332a03f854ed9bd1264f4f55e069a228a4073a177984b9c28b86cac43de6ce98",
        "primary_Q": "manipulation",
        "problem": "p01",
        "source_version": "6318db6cbbb715e26322bc567a0e3d787a4a961b0f96c9d4332aad41b480ad73"
      },
      "dependencies": [
        "python3 standard library: math"
      ],
      "determinism": "pure function of the public input; independent of wall clock, RNG and candidate arrival order except through the declared index tie-break",
      "id": "scalar_qrank",
      "limitations": [
        "does not call the robot, score real grasp success, or verify contact; it only orders the returned candidates by the declared public-input quality",
        "object identity, pregrasp_distance_m, capture_id and capture_stamp are provenance and are not used as features",
        "a capture with no candidate produces no grasp decision at all (rejection), so A4 must re-observe rather than substitute an index",
        "Q rewards vertical approach and centrality, so a geometrically valid but laterally central low candidate outranks a higher off-centre one exactly as the contract prescribes",
        "O(K log K) Python-level sort; for much larger candidate sets use the vector_qrank candidate"
      ],
      "method": "Direct scalar transcription of the frozen quality: per candidate d = pregrasp - grasp, s_v = d_z/||d||, s_h from grasp z over the set z range, s_c from hypot(x - median_x, y - median_y) over the set maximum, Q = 0.5*s_v + 0.3*s_h + 0.2*s_c in binary64; medians are sorted element (K-1)//2 (never averaged); ranking is a key sort on (-Q, index) so descending Q wins and ties go to the lower index; approach_axis is d/||d|| of ranking[0]. Empty/spread fallbacks use 1.0 exactly as declared (thresholds 1e-9).",
      "numerical_robustness": [
        "single fixed arithmetic order ((0.5*s_v + 0.3*s_h) + 0.2*s_c), no compensated summation, so the result matches a straightforward float64 reference",
        "non-finite positions, non-finite Q and ||pregrasp - grasp|| <= 1e-9 are never ranked; they become the declared rejection instead of a NaN unit axis",
        "duplicate or non-integer candidate indices are rejected because the contract requires ranking to be a permutation of unique indices",
        "all returned numbers are Python int/float (JSON-safe); no NumPy scalars leak into the output"
      ],
      "reusable_function": "run(inputs) -> {'ranking': [int], 'best_index': int, 'approach_axis': [x, y, z], 'rejected': false} on the normal branch, or {'rejected': true, 'reason': str, 'ranking': null, 'best_index': null, 'approach_axis': null} on the declared rejection branch. inputs is the saved sample_grasp_pose capture: candidates[{index, pregrasp_position[3], grasp_position[3], quaternion_xyzw[4]}] plus object_name.",
      "title": "Scalar quality ordering of one sample_grasp_pose return",
      "version": "1.0.0"
    },
    "use_plan": "Public input source: one recorded public sample_grasp_pose capture (operation, args, kwargs and the returned pregrasp/grasp pose lists with world-frame positions and xyzw quaternions), converted by prepare_inputs.py; no private reference, no live read. Invocation condition: invoked after sample_grasp_pose returns at least one candidate for the target (orange cup); if the call returns no candidates (None/None or empty lists) the declared rejection branch is emitted instead of an ordering. Consumption: the returned ranking is consumed by the A4 program to select the shared candidate index (ranking[0]) passed to grasp_object, and approach_axis is used to check that the pregrasp is above the grasp along the descent direction before the attempt. Effect: it changes which sampled candidate is attempted first and whether a grasp is attempted at all, without changing the robot API or any other public read.",
    "dependencies": [],
    "code_file": "inputs/dependencies/tool_0b7921851e04cc6a4a8e99e08d33ace54e9ccf1b5291b8d76ea45048fc446cf7.py",
    "prepare_file": "inputs/dependencies/prepare_0b7921851e04cc6a4a8e99e08d33ace54e9ccf1b5291b8d76ea45048fc446cf7.py",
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
    "version": "0b7921851e04cc6a4a8e99e08d33ace54e9ccf1b5291b8d76ea45048fc446cf7",
    "signature": "run(inputs)",
    "purpose": null,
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
