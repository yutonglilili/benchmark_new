# A12 stage brief

Source version: baa8f1c00947f8485b74c557efe91af555d23244883f6bd4a5fb34d537765bc4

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
    "file": "inputs/programs/3efa75b43c050b713f77775099d92bd45606e1201c4167aea10531b341aa3769/code.py",
    "inherited_aliases": {}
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
      "failure": 10,
      "success": 2
    }
  }
}

## execution_summary

{
  "current_wave": {
    "executions": [
      {
        "execution_id": "bec8bd823c1392d3263d6625eef02afa313c4f2675cc0a081090d965bc0202e8",
        "program_id": "3efa75b43c050b713f77775099d92bd45606e1201c4167aea10531b341aa3769",
        "seed": 1,
        "task_outcome": "failure",
        "progress": 0.0,
        "public_call_evidence": "recorded",
        "source_identity": "d7e83f66cee2dadbcc229d722a486e0d54611409ba49eac70f1a6f99cd998bcb"
      },
      {
        "execution_id": "16636ce9cfe147c2b802a2a324fe027db2d3ee36c51efb2da6539e098d5e3c25",
        "program_id": "3efa75b43c050b713f77775099d92bd45606e1201c4167aea10531b341aa3769",
        "seed": 7,
        "task_outcome": "failure",
        "progress": 0.0,
        "public_call_evidence": "recorded",
        "source_identity": "18724221bef84a0503597e58a167ba7f82886025f8ac114f328d8e470935b1fa"
      },
      {
        "execution_id": "392889245e529116f75e30d1d3a3ea60d969fdbbbd8f47e7b192b84fb1b4e24a",
        "program_id": "3efa75b43c050b713f77775099d92bd45606e1201c4167aea10531b341aa3769",
        "seed": 2,
        "task_outcome": "failure",
        "progress": 0.0,
        "public_call_evidence": "recorded",
        "source_identity": "192b3606b357f605f099759aff0aaee9a79548776b6b64ef7fc4e124ee9ec3dc"
      },
      {
        "execution_id": "7909c5e71bfd30af6fa173d38638859b14d9713f7aa2fff809daa31994dd00f2",
        "program_id": "3efa75b43c050b713f77775099d92bd45606e1201c4167aea10531b341aa3769",
        "seed": 8,
        "task_outcome": "failure",
        "progress": 0.0,
        "public_call_evidence": "recorded",
        "source_identity": "d0c2efe51dc454a488d195d1a430119ad40601eeb4029cefe997606624e924ec"
      },
      {
        "execution_id": "d2e89bf451ccea49d212cefd8957d68b92bb39ea2af0283aa2577203fc82ac2e",
        "program_id": "3efa75b43c050b713f77775099d92bd45606e1201c4167aea10531b341aa3769",
        "seed": 3,
        "task_outcome": "failure",
        "progress": 0.0,
        "public_call_evidence": "recorded",
        "source_identity": "5147fd38f669c1078b97c50721bd35d89eb0346f33f9e216fb0ef0c89988aeb0"
      },
      {
        "execution_id": "9cc2a519bbfe3265fc209a7a6afb2a6cd9c2452d98d838a93838aa0a69af32d0",
        "program_id": "3efa75b43c050b713f77775099d92bd45606e1201c4167aea10531b341aa3769",
        "seed": 9,
        "task_outcome": "failure",
        "progress": 0.0,
        "public_call_evidence": "recorded",
        "source_identity": "350607e0d726226aa681dfc594cedf1169ec9ac7f64faaff66d88a2766d45937"
      },
      {
        "execution_id": "caa4ef2ad28f999e911b521415ca4ce4893fa9c4aa220783435ab397b017bded",
        "program_id": "3efa75b43c050b713f77775099d92bd45606e1201c4167aea10531b341aa3769",
        "seed": 4,
        "task_outcome": "failure",
        "progress": 0.0,
        "public_call_evidence": "recorded",
        "source_identity": "cb5386a8c33436065260cece5467f94d5e43f44684295080e56f0aee33d6549f"
      },
      {
        "execution_id": "cff8886bfed1a2083d0ea49ec737d9baaf1e36e23fb158952af855e2ccba6f2e",
        "program_id": "3efa75b43c050b713f77775099d92bd45606e1201c4167aea10531b341aa3769",
        "seed": 10,
        "task_outcome": "failure",
        "progress": 0.0,
        "public_call_evidence": "recorded",
        "source_identity": "7682112d11fc2a19951b6876a8bcfcfae1788c85990b5ff9470e4f0c18ed919c"
      },
      {
        "execution_id": "9ad5ff85e962e957a2e532ca0507941ab76da956ddeece53fe9ea71343833e86",
        "program_id": "3efa75b43c050b713f77775099d92bd45606e1201c4167aea10531b341aa3769",
        "seed": 5,
        "task_outcome": "failure",
        "progress": 0.0,
        "public_call_evidence": "recorded",
        "source_identity": "040bb9ed82d7989fecca83837c9c5d52175a85c0c83111c5b1d9161f6b9f64c3"
      },
      {
        "execution_id": "104abd71a9e00f8661306a7326307997c09ce9bd62812c50d30c171a59d00922",
        "program_id": "3efa75b43c050b713f77775099d92bd45606e1201c4167aea10531b341aa3769",
        "seed": 11,
        "task_outcome": "success",
        "progress": 1.0,
        "public_call_evidence": "recorded",
        "source_identity": "c5ce91ca343128abed1e7fd444c399f9d0a53d2fccbbbb2bfed9738ee8cf8391"
      },
      {
        "execution_id": "7ced57ff94a58553b9e13e5f9c49fc2d2c8b90cfda995bd9aadff4fc7d394621",
        "program_id": "3efa75b43c050b713f77775099d92bd45606e1201c4167aea10531b341aa3769",
        "seed": 6,
        "task_outcome": "success",
        "progress": 1.0,
        "public_call_evidence": "recorded",
        "source_identity": "fbe79182f0978a5687ed45a6c38e6f27eec488626de48193415146ce46c4b88a"
      },
      {
        "execution_id": "05a844aeee4ec61dd7cdce98e49c0345fda8ac8392307c14fa4d5f607769c355",
        "program_id": "3efa75b43c050b713f77775099d92bd45606e1201c4167aea10531b341aa3769",
        "seed": 12,
        "task_outcome": "failure",
        "progress": 0.0,
        "public_call_evidence": "recorded",
        "source_identity": "852b0455b9a65dd318ea075e4e35e47047ec70384f2a3305790d0af8ff9b69d0"
      }
    ],
    "execution_count": 12,
    "outcomes": {
      "failure": 10,
      "success": 2
    },
    "seeds": [
      1,
      2,
      3,
      4,
      5,
      6,
      7,
      8,
      9,
      10,
      11,
      12
    ],
    "public_calls": 987,
    "operations": [
      {
        "operation": "check_object_in_hand",
        "calls": 40,
        "statuses": {
          "returned": 40
        },
        "linked_contexts": 40,
        "recorded_errors": {},
        "output_structure_examples": [
          {
            "type": "bool"
          }
        ],
        "examples_count": 1
      },
      {
        "operation": "get_current_eef_pose",
        "calls": 340,
        "statuses": {
          "returned": 340
        },
        "linked_contexts": 340,
        "recorded_errors": {},
        "output_structure_examples": [
          {
            "type": "list",
            "length": 2,
            "item_types": [
              "ndarray"
            ],
            "sampled_items": 2
          }
        ],
        "examples_count": 1
      },
      {
        "operation": "get_current_joint_positions",
        "calls": 33,
        "statuses": {
          "returned": 33
        },
        "linked_contexts": 33,
        "recorded_errors": {},
        "output_structure_examples": [
          {
            "type": "ndarray",
            "shape": [
              20
            ],
            "dtype": "float64"
          }
        ],
        "examples_count": 1
      },
      {
        "operation": "get_env_observation",
        "calls": 66,
        "statuses": {
          "returned": 66
        },
        "linked_contexts": 66,
        "recorded_errors": {},
        "output_structure_examples": [
          {
            "type": "list",
            "length": 2,
            "item_types": [
              "ndarray"
            ],
            "sampled_items": 2
          }
        ],
        "examples_count": 1
      },
      {
        "operation": "get_navigation_pose",
        "calls": 12,
        "statuses": {
          "returned": 12
        },
        "linked_contexts": 12,
        "recorded_errors": {},
        "output_structure_examples": [
          {
            "type": "list",
            "length": 3,
            "item_types": [
              "float"
            ],
            "sampled_items": 3
          }
        ],
        "examples_count": 1
      },
      {
        "operation": "get_object_pose",
        "calls": 260,
        "statuses": {
          "returned": 260
        },
        "linked_contexts": 260,
        "recorded_errors": {},
        "output_structure_examples": [
          {
            "type": "list",
            "length": 5,
            "item_types": [
              "ndarray",
              "oriented_box"
            ],
            "sampled_items": 5
          }
        ],
        "examples_count": 1
      },
      {
        "operation": "get_robot_position",
        "calls": 67,
        "statuses": {
          "returned": 67
        },
        "linked_contexts": 67,
        "recorded_errors": {},
        "output_structure_examples": [
          {
            "type": "list",
            "length": 3,
            "item_types": [
              "ndarray"
            ],
            "sampled_items": 3
          }
        ],
        "examples_count": 1
      },
      {
        "operation": "get_room_context",
        "calls": 12,
        "statuses": {
          "returned": 12
        },
        "linked_contexts": 12,
        "recorded_errors": {},
        "output_structure_examples": [
          {
            "type": "dict",
            "fields": {
              "base_pose_world_xyyaw": {
                "type": "list",
                "length": 3,
                "item_types": [
                  "float"
                ],
                "sampled_items": 3
              },
              "current_room": {
                "type": "str"
              },
              "destinations_world_xyyaw": {
                "type": "dict",
                "fields": {
                  "bedroom": {
                    "type": "dict",
                    "fields": {
                      "observation_1": {
                        "type": "list",
                        "length": 3,
                        "item_types": [
                          "float"
                        ],
                        "sampled_items": 3
                      },
                      "transfer": {
                        "type": "list",
                        "length": 3,
                        "item_types": [
                          "float"
                        ],
                        "sampled_items": 3
                      }
                    }
                  },
                  "dining_room": {
                    "type": "dict",
                    "fields": {
                      "transfer": {
                        "type": "list",
                        "length": 3,
                        "item_types": [
                          "float"
                        ],
                        "sampled_items": 3
                      }
                    }
                  },
                  "kitchen": {
                    "type": "dict",
                    "fields": {
                      "observation_1": {
                        "type": "list",
                        "length": 3,
                        "item_types": [
                          "float"
                        ],
                        "sampled_items": 3
                      },
                      "transfer": {
                        "type": "list",
                        "length": 3,
                        "item_types": [
                          "float"
                        ],
                        "sampled_items": 3
                      }
                    }
                  },
                  "living_room": {
                    "type": "dict",
                    "fields": {
                      "observation_1": {
                        "type": "list",
                        "length": 3,
                        "item_types": [
                          "float"
                        ],
                        "sampled_items": 3
                      },
                      "observation_2": {
                        "type": "list",
                        "length": 3,
                        "item_types": [
                          "float"
                        ],
                        "sampled_items": 3
                      },
                      "transfer": {
                        "type": "list",
                        "length": 3,
                        "item_types": [
                          "float"
                        ],
                        "sampled_items": 3
                      }
                    }
                  }
                }
              },
              "map_cache_hit": {
                "type": "bool"
              },
              "map_image": {
                "type": "str"
              },
              "map_origin_world_xy": {
                "type": "list",
                "length": 2,
                "item_types": [
                  "float"
                ],
                "sampled_items": 2
              },
              "map_resolution_m": {
                "type": "float"
              },
              "map_size_xy": {
                "type": "list",
                "length": 2,
                "item_types": [
                  "int"
                ],
                "sampled_items": 2
              },
              "rooms": {
                "type": "list",
                "length": 4,
                "item_types": [
                  "str"
                ],
                "sampled_items": 4
              },
              "success": {
                "type": "bool"
              }
            }
          }
        ],
        "examples_count": 1
      },
      {
        "operation": "goto_home_joint_position",
        "calls": 8,
        "statuses": {
          "returned": 8
        },
        "linked_contexts": 8,
        "recorded_errors": {},
        "output_structure_examples": [
          {
            "type": "bool"
          }
        ],
        "examples_count": 1
      },
      {
        "operation": "grasp_object",
        "calls": 38,
        "statuses": {
          "returned": 37,
          "raised": 1
        },
        "linked_contexts": 37,
        "recorded_errors": {
          "Robot motion is disabled after termination": 1
        },
        "output_structure_examples": [
          {
            "type": "dict",
            "fields": {
              "arm": {
                "type": "int"
              },
              "contact_after_lift": {
                "type": "bool"
              },
              "contact_at_grasp": {
                "type": "bool"
              },
              "contact_mode_after_lift": {
                "type": "str"
              },
              "contact_mode_at_grasp": {
                "type": "str"
              },
              "error": {
                "type": "NoneType"
              },
              "exception_type": {
                "type": "NoneType"
              },
              "failure_code": {
                "type": "str"
              },
              "failure_phase": {
                "type": "str"
              },
              "grasp_reached": {
                "type": "bool"
              },
              "gripper_closed": {
                "type": "bool"
              },
              "object_name": {
                "type": "str"
              },
              "object_retained": {
                "type": "bool"
              },
              "phase_durations_s": {
                "type": "dict",
                "fields": {
                  "grasp_execute": {
                    "type": "float"
                  },
                  "grasp_ik": {
                    "type": "float"
                  },
                  "open_gripper": {
                    "type": "float"
                  },
                  "pregrasp_plan_execute": {
                    "type": "float"
                  }
                }
              },
              "postgrasp_lift_reached": {
                "type": "bool"
              },
              "pregrasp_reached": {
                "type": "bool"
              },
              "retention_established": {
                "type": "bool"
              },
              "success": {
                "type": "bool"
              },
              "total_duration_s": {
                "type": "float"
              }
            }
          }
        ],
        "examples_count": 1
      },
      {
        "operation": "move_hand",
        "calls": 7,
        "statuses": {
          "returned": 7
        },
        "linked_contexts": 7,
        "recorded_errors": {},
        "output_structure_examples": [
          {
            "type": "bool"
          }
        ],
        "examples_count": 1
      },
      {
        "operation": "move_lift",
        "calls": 6,
        "statuses": {
          "returned": 6
        },
        "linked_contexts": 6,
        "recorded_errors": {},
        "output_structure_examples": [
          {
            "type": "bool"
          }
        ],
        "examples_count": 1
      },
      {
        "operation": "move_to_joint_positions",
        "calls": 20,
        "statuses": {
          "returned": 19,
          "raised": 1
        },
        "linked_contexts": 19,
        "recorded_errors": {
          "Robot motion is disabled after termination": 1
        },
        "output_structure_examples": [
          {
            "type": "bool"
          }
        ],
        "examples_count": 1
      },
      {
        "operation": "navigate_relative",
        "calls": 13,
        "statuses": {
          "returned": 13
        },
        "linked_contexts": 13,
        "recorded_errors": {},
        "output_structure_examples": [
          {
            "type": "dict",
            "fields": {
              "failure_code": {
                "type": "str"
              },
              "fallback_candidates_used": {
                "type": "bool"
              },
              "final_pose": {
                "type": "list",
                "length": 3,
                "item_types": [
                  "float"
                ],
                "sampled_items": 3
              },
              "final_position_error_m": {
                "type": "float"
              },
              "final_yaw_error_rad": {
                "type": "float"
              },
              "planner": {
                "type": "dict",
                "fields": {
                  "angular_ramp_steps": {
                    "type": "int"
                  },
                  "candidate_count": {
                    "type": "int"
                  },
                  "candidate_goal_pose": {
                    "type": "list",
                    "length": 3,
                    "item_types": [
                      "float"
                    ],
                    "sampled_items": 3
                  },
                  "candidate_index": {
                    "type": "int"
                  },
                  "candidate_number": {
                    "type": "int"
                  },
                  "candidate_yaw_error": {
                    "type": "float"
                  },
                  "command_plan_steps": {
                    "type": "int"
                  },
                  "distance_to_candidate_goal": {
                    "type": "float"
                  },
                  "executed": {
                    "type": "bool"
                  },
                  "execution_steps": {
                    "type": "int"
                  },
                  "execution_time_s": {
                    "type": "float"
                  },
                  "execution_waypoint_count": {
                    "type": "int"
                  },
                  "execution_waypoints_xyyaw": {
                    "type": "list",
                    "length": 2,
                    "item_types": [
                      "list"
                    ],
                    "sampled_items": 2
                  },
                  "failure_code": {
                    "type": "str"
                  },
                  "failure_reason": {
                    "type": "str"
                  },
                  "final_pose": {
                    "type": "list",
                    "length": 3,
                    "item_types": [
                      "float"
                    ],
                    "sampled_items": 3
                  },
                  "footprint_radius_m": {
                    "type": "float"
                  },
                  "footprint_scope": {
                    "type": "str"
                  },
                  "goal_cell": {
                    "type": "list",
                    "length": 2,
                    "item_types": [
                      "int"
                    ],
                    "sampled_items": 2
                  },
                  "holding_payload": {
                    "type": "bool"
                  },
                  "map_cache_hit": {
                    "type": "bool"
                  },
                  "max_steps": {
                    "type": "int"
                  },
                  "motion_within_tolerance": {
                    "type": "bool"
                  },
                  "movement_max_steps": {
                    "type": "int"
                  },
                  "navigation_cache": {
                    "type": "dict",
                    "fields": {
                      "carried_record_count": {
                        "type": "int"
                      },
                      "dynamic_record_count": {
                        "type": "int"
                      },
                      "key": {
                        "type": "str"
                      },
                      "path": {
                        "type": "str"
                      },
                      "schema_version": {
                        "type": "str"
                      },
                      "static_seed_status": {
                        "type": "NoneType"
                      },
                      "status": {
                        "type": "str"
                      },
                      "tier": {
                        "type": "str"
                      }
                    }
                  },
                  "navigation_debug_call_number": {
                    "type": "int"
                  },
                  "navigation_debug_movement_number": {
                    "type": "int"
                  },
                  "num_path_cells": {
                    "type": "int"
                  },
                  "num_path_waypoints": {
                    "type": "int"
                  },
                  "path_cells": {
                    "type": "list",
                    "length": 19,
                    "item_types": [
                      "list"
                    ],
                    "sampled_items": 8
                  },
                  "path_cost": {
                    "type": "float"
                  },
                  "path_length": {
                    "type": "float"
                  },
                  "path_waypoints_xy": {
                    "type": "list",
                    "length": 2,
                    "item_types": [
                      "list"
                    ],
                    "sampled_items": 2
                  },
                  "path_waypoints_xyyaw": {
                    "type": "list",
                    "length": 2,
                    "item_types": [
                      "list"
                    ],
                    "sampled_items": 2
                  },
                  "path_xy": {
                    "type": "list",
                    "length": 2,
                    "item_types": [
                      "list"
                    ],
                    "sampled_items": 2
                  },
                  "planned": {
                    "type": "bool"
                  },
                  "planning_time_s": {
                    "type": "float"
                  },
                  "prepared_plan_reused": {
                    "type": "bool"
                  },
                  "reached": {
                    "type": "bool"
                  },
                  "reached_path_waypoint_index": {
                    "type": "int"
                  },
                  "requested_goal_pose": {
                    "type": "list",
                    "length": 3,
                    "item_types": [
                      "float"
                    ],
                    "sampled_items": 3
                  },
                  "snapped_goal": {
                    "type": "bool"
                  },
                  "snapped_start": {
                    "type": "bool"
                  },
                  "start_cell": {
                    "type": "list",
                    "length": 2,
                    "item_types": [
                      "int"
                    ],
                    "sampled_items": 2
                  },
                  "start_footprint_overlap_cell_count": {
                    "type": "int"
                  },
                  "start_overlap_escape_enabled": {
                    "type": "bool"
                  },
                  "start_overlap_escape_used": {
                    "type": "bool"
                  },
                  "start_pose": {
                    "type": "list",
                    "length": 3,
                    "item_types": [
                      "float"
                    ],
                    "sampled_items": 3
                  },
                  "stop_confirmation_max_steps": {
                    "type": "int"
                  },
                  "stop_confirmation_required_steps": {
                    "type": "int"
                  },
                  "stop_confirmation_started": {
                    "type": "bool"
                  },
                  "stop_confirmation_steps": {
                    "type": "int"
                  },
                  "stop_confirmed": {
                    "type": "bool"
                  },
                  "stop_xy_tolerance": {
                    "type": "float"
                  },
                  "stop_yaw_tolerance": {
                    "type": "float"
                  },
                  "sweep_collision_free": {
                    "type": "bool"
                  },
                  "sweep_overlap_cell_count": {
                    "type": "int"
                  },
                  "sweep_sampled_pose_count": {
                    "type": "int"
                  },
                  "task_success_terminated": {
                    "type": "bool"
                  },
                  "translation_ramp_steps": {
                    "type": "int"
                  }
                }
              },
              "requested_goal_pose": {
                "type": "list",
                "length": 3,
                "item_types": [
                  "float"
                ],
                "sampled_items": 3
              },
              "requested_local_delta": {
                "type": "dict",
                "fields": {
                  "delta_yaw": {
                    "type": "float"
                  },
                  "forward_m": {
                    "type": "float"
                  },
                  "lateral_m": {
                    "type": "float"
                  }
                }
              },
              "requested_tolerances": {
                "type": "dict",
                "fields": {
                  "xy_m": {
                    "type": "float"
                  },
                  "yaw_rad": {
                    "type": "float"
                  }
                }
              },
              "success": {
                "type": "bool"
              }
            }
          }
        ],
        "examples_count": 1
      },
      {
        "operation": "navigate_to_pose",
        "calls": 12,
        "statuses": {
          "returned": 12
        },
        "linked_contexts": 12,
        "recorded_errors": {},
        "output_structure_examples": [
          {
            "type": "dict",
            "fields": {
              "alternative_candidate_reached": {
                "type": "bool"
              },
              "candidate_attempts": {
                "type": "list",
                "length": 1,
                "item_types": [
                  "dict"
                ],
                "sampled_items": 1
              },
              "candidate_count": {
                "type": "int"
              },
              "candidate_goal_pose": {
                "type": "list",
                "length": 3,
                "item_types": [
                  "float"
                ],
                "sampled_items": 3
              },
              "candidate_goal_reached": {
                "type": "bool"
              },
              "candidate_index": {
                "type": "int"
              },
              "candidate_number": {
                "type": "int"
              },
              "candidate_yaw_error": {
                "type": "float"
              },
              "distance_from_requested_goal_m": {
                "type": "float"
              },
              "distance_to_candidate_goal": {
                "type": "float"
              },
              "failure_code": {
                "type": "NoneType"
              },
              "failure_reason": {
                "type": "NoneType"
              },
              "final_pose": {
                "type": "list",
                "length": 3,
                "item_types": [
                  "float"
                ],
                "sampled_items": 3
              },
              "message": {
                "type": "str"
              },
              "movement_performed": {
                "type": "bool"
              },
              "navigation_debug_call_number": {
                "type": "int"
              },
              "navigation_progress_m": {
                "type": "float"
              },
              "next_action_allowed": {
                "type": "bool"
              },
              "requested_goal_pose": {
                "type": "list",
                "length": 3,
                "item_types": [
                  "float"
                ],
                "sampled_items": 3
              },
              "requested_goal_reached": {
                "type": "bool"
              },
              "selected_candidate_is_requested_goal": {
                "type": "bool"
              },
              "selected_candidate_pose": {
                "type": "list",
                "length": 3,
                "item_types": [
                  "float"
                ],
                "sampled_items": 3
              },
              "success": {
                "type": "bool"
              },
              "waypoint_index": {
                "type": "int"
              },
              "waypoint_number": {
                "type": "int"
              },
              "waypoint_xyyaw": {
                "type": "list",
                "length": 3,
                "item_types": [
                  "float"
                ],
                "sampled_items": 3
              },
              "zero_motion_fallback": {
                "type": "bool"
              }
            }
          }
        ],
        "examples_count": 1
      },
      {
        "operation": "open_gripper",
        "calls": 2,
        "statuses": {
          "returned": 2
        },
        "linked_contexts": 2,
        "recorded_errors": {},
        "output_structure_examples": [
          {
            "type": "NoneType"
          }
        ],
        "examples_count": 1
      },
      {
        "operation": "point_prompt_molmo",
        "calls": 2,
        "statuses": {
          "returned": 2
        },
        "linked_contexts": 2,
        "recorded_errors": {},
        "output_structure_examples": [
          {
            "type": "dict",
            "fields": {
              "the orange cup": {
                "type": "list",
                "length": 2,
                "item_types": [
                  "NoneType"
                ],
                "sampled_items": 2
              }
            }
          }
        ],
        "examples_count": 1
      },
      {
        "operation": "sample_grasp_pose",
        "calls": 16,
        "statuses": {
          "returned": 16
        },
        "linked_contexts": 16,
        "recorded_errors": {},
        "output_structure_examples": [
          {
            "type": "list",
            "length": 2,
            "item_types": [
              "list"
            ],
            "sampled_items": 2
          }
        ],
        "examples_count": 1
      },
      {
        "operation": "save_current_observation",
        "calls": 6,
        "statuses": {
          "returned": 6
        },
        "linked_contexts": 6,
        "recorded_errors": {},
        "output_structure_examples": [
          {
            "type": "NoneType"
          }
        ],
        "examples_count": 1
      },
      {
        "operation": "segment_sam3_text_prompt",
        "calls": 2,
        "statuses": {
          "returned": 2
        },
        "linked_contexts": 2,
        "recorded_errors": {},
        "output_structure_examples": [
          {
            "type": "list",
            "length": 1,
            "item_types": [
              "dict"
            ],
            "sampled_items": 1
          }
        ],
        "examples_count": 1
      },
      {
        "operation": "solve_ik",
        "calls": 25,
        "statuses": {
          "returned": 22,
          "raised": 3
        },
        "linked_contexts": 22,
        "recorded_errors": {
          "Lift2 left arm+lift IK failed after 20 deterministic starts (best position error=0.0426 m, orientation error=14.80 deg)": 2,
          "Lift2 left arm+lift IK failed after 20 deterministic starts (best position error=0.0398 m, orientation error=13.71 deg)": 1
        },
        "output_structure_examples": [
          {
            "type": "ndarray",
            "shape": [
              20
            ],
            "dtype": "float64"
          }
        ],
        "examples_count": 1
      }
    ],
    "coverage": {
      "monitors_recorded": 12,
      "linked_calls": 982
    },
    "unit": "distinct execution_id; public invocation per execution; no causal attribution"
  },
  "allowed_history": {
    "executions": {
      "same_as": "current_wave.executions"
    },
    "execution_count": 12,
    "outcomes": {
      "failure": 10,
      "success": 2
    },
    "seeds": [
      1,
      2,
      3,
      4,
      5,
      6,
      7,
      8,
      9,
      10,
      11,
      12
    ],
    "public_calls": 987,
    "operations": {
      "same_as": "current_wave.operations"
    },
    "coverage": {
      "monitors_recorded": 12,
      "linked_calls": 982
    },
    "unit": "distinct execution_id; public invocation per execution; no causal attribution"
  },
  "deduplication": "execution_id in last three allowed waves",
  "details_file": "inputs/details/public_execution_facts.json",
  "display_note": "Observed scopes are identical here. Their counts remain separate; identical execution/operation details are displayed once. packet_read returns the complete original facts."
}

## context_catalog

{
  "source_identity": "919d8d81bbdd628ec5946f5de94629eb752efb2260a0f43aa44d608fb8cdf2b3",
  "entry_count": 994,
  "operations": [
    {
      "operation": "check_object_in_hand",
      "contexts": 40
    },
    {
      "operation": "get_current_eef_pose",
      "contexts": 340
    },
    {
      "operation": "get_current_joint_positions",
      "contexts": 33
    },
    {
      "operation": "get_env_observation",
      "contexts": 66
    },
    {
      "operation": "get_navigation_pose",
      "contexts": 12
    },
    {
      "operation": "get_object_pose",
      "contexts": 260
    },
    {
      "operation": "get_robot_position",
      "contexts": 67
    },
    {
      "operation": "get_room_context",
      "contexts": 12
    },
    {
      "operation": "goto_home_joint_position",
      "contexts": 8
    },
    {
      "operation": "grasp_object",
      "contexts": 37
    },
    {
      "operation": "initial_observation",
      "contexts": 12
    },
    {
      "operation": "move_hand",
      "contexts": 7
    },
    {
      "operation": "move_lift",
      "contexts": 6
    },
    {
      "operation": "move_to_joint_positions",
      "contexts": 19
    },
    {
      "operation": "navigate_relative",
      "contexts": 13
    },
    {
      "operation": "navigate_to_pose",
      "contexts": 12
    },
    {
      "operation": "open_gripper",
      "contexts": 2
    },
    {
      "operation": "point_prompt_molmo",
      "contexts": 2
    },
    {
      "operation": "sample_grasp_pose",
      "contexts": 16
    },
    {
      "operation": "save_current_observation",
      "contexts": 6
    },
    {
      "operation": "segment_sam3_text_prompt",
      "contexts": 2
    },
    {
      "operation": "solve_ik",
      "contexts": 22
    }
  ],
  "structure_kind": "example_not_JSON_Schema",
  "examples": [
    {
      "entry_id": "002232a54267513849c7b5739f4cde0fc15321b1ddabcee74736dd502faed6b2",
      "capture_id": "capture_114",
      "execution_id": "7909c5e71bfd30af6fa173d38638859b14d9713f7aa2fff809daa31994dd00f2",
      "seed": 8,
      "outcome": "failure",
      "program": "3efa75b43c050b713f77775099d92bd45606e1201c4167aea10531b341aa3769",
      "operation": "get_current_eef_pose",
      "capture_stamp": {
        "env_id": 0,
        "episode_step": 539,
        "sim_step": 4554,
        "simulation_time_s": 37.950001979246736
      },
      "sha256": "9ffeeb50427b98fdba46f3af495996ae6c2bfd03448ca0e2ebb1b5f82881b4db"
    },
    {
      "entry_id": "005f4949061567508d2dfda03ae7f7dec621feed2504209cdd3545068b6fade7",
      "capture_id": "capture_36",
      "execution_id": "05a844aeee4ec61dd7cdce98e49c0345fda8ac8392307c14fa4d5f607769c355",
      "seed": 12,
      "outcome": "failure",
      "program": "3efa75b43c050b713f77775099d92bd45606e1201c4167aea10531b341aa3769",
      "operation": "get_object_pose",
      "target_entity": "mug",
      "input_camera": "head_camera",
      "input_frame": 5,
      "capture_stamp": {
        "env_id": 0,
        "episode_step": 85,
        "sim_step": 922,
        "simulation_time_s": 7.683333734050393
      },
      "sha256": "66f7fa9c88d152ea8536a75e7afd7634db38544f4ca23c9b93c0c6f0d73cf751"
    },
    {
      "entry_id": "0133e1610ad9943c497d2569a4ae29694eb209150509b5cc8443a849dde60a00",
      "capture_id": "capture_14",
      "execution_id": "7ced57ff94a58553b9e13e5f9c49fc2d2c8b90cfda995bd9aadff4fc7d394621",
      "seed": 6,
      "outcome": "success",
      "program": "3efa75b43c050b713f77775099d92bd45606e1201c4167aea10531b341aa3769",
      "operation": "navigate_to_pose",
      "capture_stamp": {
        "env_id": 0,
        "episode_step": 22,
        "sim_step": 418,
        "simulation_time_s": 3.4833335150033236
      },
      "sha256": "7621b0299f605c369bdf4c9a80f33d074041f8b0b2a0245c826b1e6f572d2821"
    }
  ],
  "displayed_examples": 3,
  "full_catalog_query": {
    "sections": [
      "context_catalog"
    ]
  }
}

## directions

{
  "perception": {
    "trace_count": 0,
    "result_count": 0,
    "scope": "original generated-tool Q/effect Rebuffer selection; zero is not no task failures"
  },
  "navigation": {
    "trace_count": 0,
    "result_count": 0,
    "scope": "original generated-tool Q/effect Rebuffer selection; zero is not no task failures"
  },
  "manipulation": {
    "trace_count": 0,
    "result_count": 0,
    "scope": "original generated-tool Q/effect Rebuffer selection; zero is not no task failures"
  },
  "motion": {
    "trace_count": 0,
    "result_count": 0,
    "scope": "original generated-tool Q/effect Rebuffer selection; zero is not no task failures"
  },
  "recovery": {
    "trace_count": 0,
    "result_count": 0,
    "scope": "original generated-tool Q/effect Rebuffer selection; zero is not no task failures"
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

## scene

{
  "scene_entity_binding": [
    "scene-entities-v7",
    "task_15"
  ],
  "scene_entity_names": {
    "orange cup": "cup",
    "open cabinet": "cabinet",
    "the open cabinet": "cabinet"
  },
  "scene_entity_validation": {
    "orange cup": [
      "cup",
      "kitchen/model_Cup_B0CMPB8FNY_LavaBurst_69323/E_Cup_B0CMPB8FNY_LavaBurst001_2"
    ],
    "open cabinet": [
      "cabinet",
      "kitchen/model_sliding_door_2/E_body_1"
    ],
    "the open cabinet": [
      "cabinet",
      "kitchen/model_sliding_door_2/E_body_1"
    ]
  }
}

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

## Available materials

{"available_sections": ["baseline", "context_catalog", "critic", "deliverables", "directions", "execution_details", "execution_summary", "feedback", "objective", "program", "program_results", "reference_capabilities", "references", "results", "scene", "tools"], "sources": ["incumbent", "program:code.py", "runtime:runtime.py"], "query_types": ["sections", "tools", "source", "cases", "materials"]}

## Deliver and check

["problems.json", "problems/pXX/target.json", "problems/pXX/prepare_inputs.py", "problems/pXX/critic.json", "problems/pXX/critic.py", "problems/pXX/critic_fixtures.jsonl"]

{
  "reader": "packet_read({\"sections\": [\"execution_summary\", \"context_catalog\"]})",
  "tools": "packet_read({\"tools\":[\"EXACT_ALIAS\"]})",
  "source": "packet_read({\"source\":\"incumbent\"})",
  "self_test": "self_test({\"problem_id\":\"p01\"})",
  "materials": "packet_read({\"materials\":{\"operations\":[\"EXACT_OPERATION\"]},\"view\":\"summary\"})",
  "prepared_reader": "packet_read({\"sections\":[\"prepared\"],\"problem_id\":\"p01\"})",
  "case_reader": "packet_read({\"cases\":[\"case_01\"],\"problem_id\":\"p01\"})"
}

Final bytes pass Host self_test; submit and stop. Contract conflict: report exact conflict and end via the existing failure path.

Read only a needed fact with native packet_read. Each page is complete JSON with complete/source_version/next_offset; follow continuation if incomplete. full=true exports original large values; an export is distinct from fully displaying them.
