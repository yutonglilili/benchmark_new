# A12 stage brief

Source version: 6c8a9619ba62d068453f85e8d5bacc4d715a21589b9f836911a4bcd396952c97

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

## baseline

{
  "examples_by_task_outcome": {
    "failure": {
      "call_count": 65,
      "last_calls": [
        {
          "call_no": 58,
          "call_site": "get_current_joint_positions",
          "status": "returned"
        },
        {
          "call_no": 59,
          "call_site": "get_env_observation",
          "status": "returned"
        },
        {
          "call_no": 60,
          "call_site": "get_object_pose",
          "status": "returned"
        },
        {
          "call_no": 61,
          "call_site": "get_object_pose",
          "status": "returned"
        },
        {
          "call_no": 62,
          "call_site": "get_object_pose",
          "status": "returned"
        },
        {
          "call_no": 63,
          "call_site": "get_object_pose",
          "status": "returned"
        },
        {
          "call_no": 64,
          "call_site": "get_object_pose",
          "status": "returned"
        },
        {
          "call_no": 65,
          "call_site": "get_object_pose",
          "status": "returned"
        }
      ],
      "seed": 1
    },
    "success": {
      "call_count": 44,
      "last_calls": [
        {
          "call_no": 37,
          "call_site": "get_current_eef_pose",
          "status": "returned"
        },
        {
          "call_no": 38,
          "call_site": "grasp_object",
          "status": "returned"
        },
        {
          "call_no": 39,
          "call_site": "check_object_in_hand",
          "status": "returned"
        },
        {
          "call_no": 40,
          "call_site": "get_env_observation",
          "status": "returned"
        },
        {
          "call_no": 41,
          "call_site": "get_object_pose",
          "status": "returned"
        },
        {
          "call_no": 42,
          "call_site": "get_current_eef_pose",
          "status": "returned"
        },
        {
          "call_no": 43,
          "call_site": "get_current_eef_pose",
          "status": "returned"
        },
        {
          "call_no": 44,
          "call_site": "grasp_object",
          "status": "raised"
        }
      ],
      "seed": 10
    }
  },
  "public_operations": {
    "check_object_in_hand": {
      "capture_id": "capture_34",
      "context_fields": [
        "args",
        "capture_id",
        "capture_stamp",
        "kwargs",
        "observation",
        "operation"
      ],
      "example_file": "bootstrap/observation_010.json",
      "keyword_names": [],
      "observation": {
        "type": "bool"
      },
      "positional_args": 1,
      "seed": 8
    },
    "get_current_eef_pose": {
      "capture_id": "capture_5",
      "context_fields": [
        "args",
        "capture_id",
        "capture_stamp",
        "kwargs",
        "observation",
        "operation"
      ],
      "example_file": "bootstrap/observation_001.json",
      "keyword_names": [],
      "observation": {
        "item_types": [
          "ndarray",
          "ndarray"
        ],
        "length": 2,
        "type": "list"
      },
      "positional_args": 1,
      "seed": 3
    },
    "get_current_joint_positions": {
      "capture_id": "capture_59",
      "context_fields": [
        "args",
        "capture_id",
        "capture_stamp",
        "kwargs",
        "observation",
        "operation"
      ],
      "example_file": "bootstrap/observation_013.json",
      "keyword_names": [],
      "observation": {
        "type": "ndarray"
      },
      "positional_args": 0,
      "seed": 1
    },
    "get_env_observation": {
      "capture_id": "capture_34",
      "context_fields": [
        "args",
        "capture_id",
        "capture_stamp",
        "kwargs",
        "observation",
        "operation"
      ],
      "example_file": "bootstrap/observation_008.json",
      "keyword_names": [],
      "observation": {
        "item_types": [
          "ndarray",
          "ndarray"
        ],
        "length": 2,
        "type": "list"
      },
      "positional_args": 0,
      "seed": 11
    },
    "get_navigation_pose": {
      "capture_id": "capture_16",
      "context_fields": [
        "args",
        "capture_id",
        "capture_stamp",
        "kwargs",
        "observation",
        "operation"
      ],
      "example_file": "bootstrap/observation_014.json",
      "keyword_names": [],
      "observation": {
        "item_types": [
          "float",
          "float",
          "float"
        ],
        "length": 3,
        "type": "list"
      },
      "positional_args": 2,
      "seed": 8
    },
    "get_object_pose": {
      "capture_id": "capture_7",
      "context_fields": [
        "args",
        "capture_id",
        "capture_stamp",
        "input_camera",
        "input_frame",
        "kwargs",
        "observation",
        "operation",
        "target_entity"
      ],
      "example_file": "bootstrap/observation_007.json",
      "keyword_names": [],
      "observation": {
        "item_types": [
          "ndarray",
          "ndarray",
          "ndarray",
          "ndarray",
          "oriented_box"
        ],
        "length": 5,
        "type": "list"
      },
      "positional_args": 2,
      "seed": 4
    },
    "get_robot_position": {
      "capture_id": "capture_53",
      "context_fields": [
        "args",
        "capture_id",
        "capture_stamp",
        "kwargs",
        "observation",
        "operation"
      ],
      "example_file": "bootstrap/observation_005.json",
      "keyword_names": [],
      "observation": {
        "item_types": [
          "ndarray",
          "ndarray",
          "ndarray"
        ],
        "length": 3,
        "type": "list"
      },
      "positional_args": 0,
      "seed": 6
    },
    "get_room_context": {
      "capture_id": "capture_3",
      "context_fields": [
        "args",
        "capture_id",
        "capture_stamp",
        "kwargs",
        "observation",
        "operation"
      ],
      "example_file": "bootstrap/observation_006.json",
      "keyword_names": [],
      "observation": {
        "field_count": 10,
        "fields": [
          "base_pose_world_xyyaw",
          "current_room",
          "destinations_world_xyyaw",
          "map_cache_hit",
          "map_image",
          "map_origin_world_xy",
          "map_resolution_m",
          "map_size_xy",
          "rooms",
          "success"
        ],
        "type": "dict"
      },
      "positional_args": 0,
      "seed": 1
    },
    "goto_home_joint_position": {
      "capture_id": "capture_51",
      "context_fields": [
        "args",
        "capture_id",
        "capture_stamp",
        "kwargs",
        "observation",
        "operation"
      ],
      "example_file": "bootstrap/observation_011.json",
      "keyword_names": [],
      "observation": {
        "type": "bool"
      },
      "positional_args": 1,
      "seed": 8
    },
    "grasp_object": {
      "capture_id": "capture_38",
      "context_fields": [
        "args",
        "capture_id",
        "capture_stamp",
        "input_camera",
        "input_frame",
        "kwargs",
        "observation",
        "operation"
      ],
      "example_file": "bootstrap/observation_012.json",
      "keyword_names": [],
      "observation": {
        "field_count": 20,
        "fields": [
          "arm",
          "contact_after_lift",
          "contact_at_grasp",
          "contact_mode_after_lift",
          "contact_mode_at_grasp",
          "error",
          "exception_type",
          "failure_code",
          "failure_phase",
          "grasp_reached",
          "gripper_closed",
          "object_name"
        ],
        "type": "dict"
      },
      "positional_args": 4,
      "seed": 2
    },
    "initial_observation": {
      "capture_id": "capture_1",
      "context_fields": [
        "args",
        "capture_id",
        "capture_stamp",
        "kwargs",
        "observation",
        "operation"
      ],
      "example_file": "bootstrap/observation_019.json",
      "keyword_names": [],
      "observation": {
        "field_count": 3,
        "fields": [
          "head_camera",
          "left_wrist_camera",
          "right_wrist_camera"
        ],
        "type": "dict"
      },
      "positional_args": 0,
      "seed": 3
    },
    "move_hand": {
      "capture_id": "capture_75",
      "context_fields": [
        "args",
        "capture_id",
        "capture_stamp",
        "kwargs",
        "observation",
        "operation"
      ],
      "example_file": "bootstrap/observation_009.json",
      "keyword_names": [],
      "observation": {
        "type": "bool"
      },
      "positional_args": 3,
      "seed": 3
    },
    "move_lift": {
      "capture_id": "capture_85",
      "context_fields": [
        "args",
        "capture_id",
        "capture_stamp",
        "kwargs",
        "observation",
        "operation"
      ],
      "example_file": "bootstrap/observation_016.json",
      "keyword_names": [],
      "observation": {
        "type": "bool"
      },
      "positional_args": 2,
      "seed": 5
    },
    "move_to_joint_positions": {
      "capture_id": "capture_67",
      "context_fields": [
        "args",
        "capture_id",
        "capture_stamp",
        "kwargs",
        "observation",
        "operation"
      ],
      "example_file": "bootstrap/observation_002.json",
      "keyword_names": [],
      "observation": {
        "type": "bool"
      },
      "positional_args": 3,
      "seed": 6
    },
    "navigate_relative": {
      "capture_id": "capture_47",
      "context_fields": [
        "args",
        "capture_id",
        "capture_stamp",
        "kwargs",
        "observation",
        "operation"
      ],
      "example_file": "bootstrap/observation_003.json",
      "keyword_names": [
        "forward_m",
        "lateral_m"
      ],
      "observation": {
        "field_count": 10,
        "fields": [
          "failure_code",
          "fallback_candidates_used",
          "final_pose",
          "final_position_error_m",
          "final_yaw_error_rad",
          "planner",
          "requested_goal_pose",
          "requested_local_delta",
          "requested_tolerances",
          "success"
        ],
        "type": "dict"
      },
      "positional_args": 0,
      "seed": 12
    },
    "navigate_to_pose": {
      "capture_id": "capture_17",
      "context_fields": [
        "args",
        "capture_id",
        "capture_stamp",
        "kwargs",
        "observation",
        "operation"
      ],
      "example_file": "bootstrap/observation_004.json",
      "keyword_names": [],
      "observation": {
        "field_count": 27,
        "fields": [
          "alternative_candidate_reached",
          "candidate_attempts",
          "candidate_count",
          "candidate_goal_pose",
          "candidate_goal_reached",
          "candidate_index",
          "candidate_number",
          "candidate_yaw_error",
          "distance_from_requested_goal_m",
          "distance_to_candidate_goal",
          "failure_code",
          "failure_reason"
        ],
        "type": "dict"
      },
      "positional_args": 1,
      "seed": 8
    },
    "open_gripper": {
      "capture_id": "capture_150",
      "context_fields": [
        "args",
        "capture_id",
        "capture_stamp",
        "kwargs",
        "observation",
        "operation"
      ],
      "example_file": "bootstrap/observation_020.json",
      "keyword_names": [],
      "observation": {
        "type": "NoneType"
      },
      "positional_args": 1,
      "seed": 3
    },
    "point_prompt_molmo": {
      "capture_id": "capture_102",
      "context_fields": [
        "args",
        "capture_id",
        "capture_stamp",
        "kwargs",
        "observation",
        "operation"
      ],
      "example_file": "bootstrap/observation_021.json",
      "keyword_names": [],
      "observation": {
        "field_count": 1,
        "fields": [
          "the orange cup"
        ],
        "type": "dict"
      },
      "positional_args": 2,
      "seed": 5
    },
    "sample_grasp_pose": {
      "capture_id": "capture_31",
      "context_fields": [
        "args",
        "capture_id",
        "capture_stamp",
        "kwargs",
        "observation",
        "operation"
      ],
      "example_file": "bootstrap/observation_017.json",
      "keyword_names": [],
      "observation": {
        "item_types": [
          "list",
          "list"
        ],
        "length": 2,
        "type": "list"
      },
      "positional_args": 3,
      "seed": 4
    },
    "save_current_observation": {
      "capture_id": "capture_47",
      "context_fields": [
        "args",
        "capture_id",
        "capture_stamp",
        "kwargs",
        "observation",
        "operation"
      ],
      "example_file": "bootstrap/observation_015.json",
      "keyword_names": [],
      "observation": {
        "type": "NoneType"
      },
      "positional_args": 1,
      "seed": 7
    },
    "segment_sam3_text_prompt": {
      "capture_id": "capture_103",
      "context_fields": [
        "args",
        "capture_id",
        "capture_stamp",
        "kwargs",
        "observation",
        "operation"
      ],
      "example_file": "bootstrap/observation_022.json",
      "keyword_names": [],
      "observation": {
        "item_types": [
          "dict"
        ],
        "length": 1,
        "type": "list"
      },
      "positional_args": 2,
      "seed": 5
    },
    "solve_ik": {
      "capture_id": "capture_78",
      "context_fields": [
        "args",
        "capture_id",
        "capture_stamp",
        "kwargs",
        "observation",
        "operation"
      ],
      "example_file": "bootstrap/observation_018.json",
      "keyword_names": [
        "include_lift"
      ],
      "observation": {
        "type": "ndarray"
      },
      "positional_args": 3,
      "seed": 12
    }
  },
  "seeds": [
    {
      "execution_id": "4147eb1fd4cbb87d8e65b547e6dedcaeb5d4e309ec39ffb721866f7bbbfabf02",
      "progress": 0.0,
      "seed": 1,
      "task_outcome": "failure"
    },
    {
      "execution_id": "a50b65a29d3d6715af7c1ab5b7734b5f6ee474b0de41cbbcafc3deac08982e8c",
      "progress": 0.0,
      "seed": 2,
      "task_outcome": "failure"
    },
    {
      "execution_id": "1f2bea1bc4ffab487b62536a8d47e440cf50671b31527297870c1720ce5c8dd1",
      "progress": 0.0,
      "seed": 3,
      "task_outcome": "failure"
    },
    {
      "execution_id": "0cd4edc217229ee77871bf3eccc5a8955c581735fd0850d8b65ec0c7b2c47d0f",
      "progress": 0.0,
      "seed": 4,
      "task_outcome": "failure"
    },
    {
      "execution_id": "e63726e400ee46eb9762cbd1e9df0aba2317445a4ff633e0b0c0695314fbf121",
      "progress": 0.0,
      "seed": 5,
      "task_outcome": "failure"
    },
    {
      "execution_id": "b3cf9f4eb77803bfb8faad0ab70bab7342574893c89e254c8ae7114ebeda5046",
      "progress": 0.0,
      "seed": 6,
      "task_outcome": "failure"
    },
    {
      "execution_id": "dc3be45f7826af0b1e25f49a36c05226288acfbf6b783255753c1f0f28c8321a",
      "progress": 0.0,
      "seed": 7,
      "task_outcome": "failure"
    },
    {
      "execution_id": "6396c8d05ece7caf9cb9c4e129405a22b5865032b26d4116e6598f08107ded8f",
      "progress": 0.0,
      "seed": 8,
      "task_outcome": "failure"
    },
    {
      "execution_id": "44b72a69b8684ea760f1f503ef436b85c7e315981916ccce1186f4746667530f",
      "progress": 0.0,
      "seed": 9,
      "task_outcome": "failure"
    },
    {
      "execution_id": "5bb85b1b8ddf8be4c5a714fbc6c5d18a62dced7bedb172d7d07dbffdb118affe",
      "progress": 1.0,
      "seed": 10,
      "task_outcome": "success"
    },
    {
      "execution_id": "6ad48b586a9b0e75319d2667f0dff78b94e727842f81f67cc90195cfbe9fa0bf",
      "progress": 0.0,
      "seed": 11,
      "task_outcome": "failure"
    },
    {
      "execution_id": "90f14944e9483cef6c03eda62c998c8b469c9d9a35ecff5c7d06e52245883f3e",
      "progress": 0.0,
      "seed": 12,
      "task_outcome": "failure"
    }
  ]
}

## directions

{
  "perception": {
    "trace_count": 0,
    "result_count": 0
  },
  "navigation": {
    "trace_count": 0,
    "result_count": 0
  },
  "manipulation": {
    "trace_count": 0,
    "result_count": 0
  },
  "motion": {
    "trace_count": 0,
    "result_count": 0
  },
  "recovery": {
    "trace_count": 0,
    "result_count": 0
  }
}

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

## reference_capabilities

[
  {
    "profile": "body_angular_velocity",
    "semantic": "body_angular_velocity",
    "frame": "world",
    "unit": "rad/s",
    "subject_kind": "entity"
  },
  {
    "profile": "body_linear_velocity",
    "semantic": "body_com_linear_velocity",
    "frame": "world",
    "unit": "m/s",
    "subject_kind": "entity"
  },
  {
    "profile": "camera_state",
    "semantic": "camera_pose_calibration_and_frame",
    "frame": "world",
    "unit": "record",
    "subject_kind": "camera"
  },
  {
    "profile": "closed_angle_residual",
    "semantic": "closed_angle_residual",
    "frame": "joint",
    "unit": "deg",
    "subject_kind": "entity"
  },
  {
    "profile": "closed_distance_residual",
    "semantic": "closed_distance_residual",
    "frame": "joint",
    "unit": "m",
    "subject_kind": "entity"
  },
  {
    "profile": "collider_bounds",
    "semantic": "conservative_collider_aabb_min_max",
    "frame": "world",
    "unit": "m",
    "subject_kind": "entity"
  },
  {
    "profile": "contact_forces",
    "semantic": "sensor_normal_force_vectors",
    "frame": "world",
    "unit": "N",
    "subject_kind": "entity"
  },
  {
    "profile": "contact_points",
    "semantic": "sensor_contact_point_records",
    "frame": "world",
    "unit": "record",
    "subject_kind": "entity"
  },
  {
    "profile": "entity_orientation",
    "semantic": "entity_orientation_xyzw",
    "frame": "world",
    "unit": "unit_quaternion",
    "subject_kind": "entity"
  },
  {
    "profile": "entity_origin",
    "semantic": "entity_origin",
    "frame": "world",
    "unit": "m",
    "subject_kind": "entity"
  },
  {
    "profile": "held_target",
    "semantic": "native_target_held",
    "frame": "robot",
    "unit": "bool",
    "subject_kind": "entity"
  },
  {
    "profile": "historical_ik",
    "semantic": "historical_ik_state",
    "frame": "robot",
    "unit": "snapshot",
    "subject_kind": "robot"
  },
  {
    "profile": "joint_anchor",
    "semantic": "joint_anchor",
    "frame": "world",
    "unit": "m",
    "subject_kind": "joint"
  },
  {
    "profile": "joint_axis",
    "semantic": "joint_axis",
    "frame": "world",
    "unit": "unit_vector",
    "subject_kind": "joint"
  },
  {
    "profile": "joint_geometric_position",
    "semantic": "geometric_joint_coordinate",
    "frame": "joint",
    "unit": null,
    "subject_kind": "joint"
  },
  {
    "profile": "joint_limits",
    "semantic": "authored_lower_upper",
    "frame": "joint",
    "unit": null,
    "subject_kind": "joint"
  },
  {
    "profile": "joint_position",
    "semantic": "joint_position",
    "frame": "joint",
    "unit": null,
    "subject_kind": "joint"
  },
  {
    "profile": "joint_transverse_distance",
    "semantic": "joint_transverse_distance",
    "frame": "joint",
    "unit": "m",
    "subject_kind": "entity"
  },
  {
    "profile": "opening_angle_from_closed",
    "semantic": "opening_angle_from_closed",
    "frame": "joint",
    "unit": "deg",
    "subject_kind": "entity"
  },
  {
    "profile": "opening_distance_from_closed",
    "semantic": "opening_distance_from_closed",
    "frame": "joint",
    "unit": "m",
    "subject_kind": "entity"
  },
  {
    "profile": "part_structure",
    "semantic": "authored_part_records",
    "frame": "asset",
    "unit": "record",
    "subject_kind": "entity"
  },
  {
    "profile": "robot_state",
    "semantic": "articulation_links_and_joints",
    "frame": "robot",
    "unit": "record",
    "subject_kind": "robot"
  },
  {
    "profile": "rotation_since_reset",
    "semantic": "rotation_since_reset",
    "frame": "world",
    "unit": "deg",
    "subject_kind": "entity"
  },
  {
    "profile": "surface_bounds",
    "semantic": "visual_vertex_aabb_min_max",
    "frame": "world",
    "unit": "m",
    "subject_kind": "entity"
  },
  {
    "profile": "visible_geometry",
    "semantic": "visible_obb_center",
    "frame": "world",
    "unit": "m",
    "subject_kind": "entity"
  },
  {
    "profile": "visible_mask",
    "semantic": "visible_mask",
    "frame": "image",
    "unit": "bool",
    "subject_kind": "entity"
  }
]

## critic

{
  "flow": "same frozen public input -> each independent candidate output -> same critic/context/references/parameters -> Host common-case comparison",
  "interfaces": {
    "classify_case": "classify_case(case,api) -> {evaluation_status,reason}",
    "evaluate": "evaluate(output,case,api) -> {score,ready,measurements}",
    "check_effect": "check_effect(event,api) -> {status,measurements,reason}"
  },
  "fixture_protocol": "Same-case pair_id better/worse with different outputs; independent answer_source; boundary and gate satisfied/failed/missing tests. Event records require no dummy case.",
  "input_protocol": "Full canonical JSON Schema plus descriptions for fields, units/frame/pose order, missing/null/empty/negative and output_handling. value_schema is only a sample structure preview."
}

## Deliver and check

["problems.json", "problems/pXX/target.json", "problems/pXX/prepare_inputs.py", "problems/pXX/critic.json", "problems/pXX/critic.py", "problems/pXX/critic_fixtures.jsonl"]

{
  "reader": "python inputs/packet_reader.py --sections objective tools",
  "tools": "python inputs/packet_reader.py --tools EXACT_ALIAS_A EXACT_ALIAS_B",
  "source": "python inputs/packet_reader.py --source incumbent --functions QUALIFIED_FUNCTION",
  "self_test": "self_test({\"problem_id\":\"p01\"})",
  "case_reader": "from packet_reader import read_case; r=read_case('case_01', problem_id='p01'); case,api,diagnostics=r.case,r.api,r.diagnostics",
  "prepared_reader": "python inputs/packet_reader.py --sections prepared --problem-id p01"
}

Final bytes pass Host self_test; submit and stop. Contract conflict: report exact conflict and end via the existing failure path.

Read only a needed fact with packet_reader. Each page is complete JSON with complete/source_version/next_offset; follow continuation if incomplete. --full exports original large values; an export is distinct from fully displaying them.
