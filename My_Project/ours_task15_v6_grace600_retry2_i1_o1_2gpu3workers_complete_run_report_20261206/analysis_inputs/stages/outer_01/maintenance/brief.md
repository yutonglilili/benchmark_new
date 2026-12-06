# A5 stage brief

Source version: dee880539206f1cd99939ccc30320171e99dcc3d9074e4233509d52666a34b68

Evaluation version: None

Registered content paths and diagnostic file locations are workspace relative, including inputs/. Recorded path strings inside public observations are data, not read grants. Case api=None for A3; A12 can resolve its own authorized references.

## objective

{
  "task": "Put the orange cup into the open cabinet.",
  "problem": null,
  "target": null
}

## program_results

{
  "3efa75b43c050b713f77775099d92bd45606e1201c4167aea10531b341aa3769": {
    "executions": 12,
    "outcomes": {
      "failure": 11,
      "success": 1
    }
  },
  "04be68e9bc4a75cf26550cdc07b23f3f6168c1787442032e0de56f09deb3bc86": {
    "executions": 12,
    "outcomes": {
      "failure": 10,
      "success": 2
    }
  },
  "99c7a1a8cea0a049e4377dc9e0110ca25f6d3a1fea0321b7ee755fabe28cceb3": {
    "executions": 12,
    "outcomes": {
      "failure": 11,
      "success": 1
    }
  },
  "0505716394827e71386d2d6ee78254cc5313f837cc2476f5429e53b10b0e9f5c": {
    "executions": 12,
    "outcomes": {
      "failure": 9,
      "success": 3
    }
  },
  "5e2f3ecbf80570ffe2940340c3cd7f2471a1dcd119c08fc3103a6ce19556eea2": {
    "executions": 12,
    "outcomes": {
      "failure": 12
    }
  },
  "9e7c5dc7fb92b6ae8368e97c50bb5e4b689e532cf7589b79eac1058687ca839a": {
    "executions": 12,
    "outcomes": {
      "failure": 11,
      "success": 1
    }
  }
}

## maintenance_evidence

[
  {
    "version": "0b7921851e04cc6a4a8e99e08d33ace54e9ccf1b5291b8d76ea45048fc446cf7",
    "alias": "trial_w01_p01",
    "active": false,
    "current_candidate": true,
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
    "dependencies": [],
    "current_wave": {
      "runtime": {
        "attempted": 89,
        "statuses": {
          "returned": 89
        }
      },
      "output_quality": {
        "requested": true,
        "outcomes": {
          "pass": 89
        },
        "joint_outcomes": {},
        "reasons": {
          "criterion_observed": 89
        },
        "error_domains": {},
        "known_coverage": 1.0,
        "observed_pass_rate": 1.0,
        "status": "observed"
      },
      "execution_effect": {
        "requested": false,
        "outcomes": {},
        "joint_outcomes": {},
        "reasons": {},
        "error_domains": {},
        "known_coverage": null,
        "observed_pass_rate": null,
        "status": "not_requested"
      },
      "task_outcomes": {
        "task_15": {
          "failure": 53,
          "success": 7
        }
      },
      "goals": {
        "060e0763f532e2c698f3d72d3b03abed94a032e72f08764a46bace8371c5f901": {
          "goal_id": "grasp_candidate_order",
          "checker_id": "grasp_candidate_order",
          "epoch_id": "332a03f854ed9bd1264f4f55e069a228a4073a177984b9c28b86cac43de6ce98",
          "contract_hash": "0903ccc6131a62175b3304136cd67e2a4e76db49ae54077a08f6fc144630e4c9",
          "Q": "manipulation",
          "goal_kind": "output_quality",
          "outcomes": {
            "pass": 89
          },
          "reasons": {
            "criterion_observed": 89
          },
          "conditions": {
            "86f1ced3fb4e3d20dfe511e99d7f427a1919c1995aa0a54b7a2b6614953f2e51": {
              "reason": "same public-input ordering rule as evaluate",
              "reason_code": "criterion_observed",
              "status": "pass",
              "error_domain": null,
              "measurement_names": [
                "approach_axis_error",
                "optimal_index_ok",
                "quality_regret",
                "rank_concordance"
              ],
              "checkpoint_ref": "call_31",
              "reference_availability": {},
              "evidence_ref": "execution_stats/0b7921851e04cc6a4a8e99e08d33ace54e9ccf1b5291b8d76ea45048fc446cf7/060e0763f532e2c698f3d72d3b03abed94a032e72f08764a46bace8371c5f901/86f1ced3fb4e3d20dfe511e99d7f427a1919c1995aa0a54b7a2b6614953f2e51",
              "count": 89
            }
          },
          "known_coverage": 1.0
        }
      },
      "joint_goals": {},
      "primary_goals": {
        "grasp_candidate_order": {
          "independent_known": 89,
          "joint_known": 0,
          "observation_mode": "independent"
        }
      }
    },
    "deduplicated_history": {
      "runtime": {
        "attempted": 89,
        "statuses": {
          "returned": 89
        }
      },
      "output_quality": {
        "requested": true,
        "outcomes": {
          "pass": 89
        },
        "joint_outcomes": {},
        "reasons": {
          "criterion_observed": 89
        },
        "error_domains": {},
        "known_coverage": 1.0,
        "observed_pass_rate": 1.0,
        "status": "observed"
      },
      "execution_effect": {
        "requested": false,
        "outcomes": {},
        "joint_outcomes": {},
        "reasons": {},
        "error_domains": {},
        "known_coverage": null,
        "observed_pass_rate": null,
        "status": "not_requested"
      },
      "task_outcomes": {
        "task_15": {
          "failure": 53,
          "success": 7
        }
      },
      "goals": {
        "060e0763f532e2c698f3d72d3b03abed94a032e72f08764a46bace8371c5f901": {
          "goal_id": "grasp_candidate_order",
          "checker_id": "grasp_candidate_order",
          "epoch_id": "332a03f854ed9bd1264f4f55e069a228a4073a177984b9c28b86cac43de6ce98",
          "contract_hash": "0903ccc6131a62175b3304136cd67e2a4e76db49ae54077a08f6fc144630e4c9",
          "Q": "manipulation",
          "goal_kind": "output_quality",
          "outcomes": {
            "pass": 89
          },
          "reasons": {
            "criterion_observed": 89
          },
          "conditions": {
            "86f1ced3fb4e3d20dfe511e99d7f427a1919c1995aa0a54b7a2b6614953f2e51": {
              "reason": "same public-input ordering rule as evaluate",
              "reason_code": "criterion_observed",
              "status": "pass",
              "error_domain": null,
              "measurement_names": [
                "approach_axis_error",
                "optimal_index_ok",
                "quality_regret",
                "rank_concordance"
              ],
              "checkpoint_ref": "call_31",
              "reference_availability": {},
              "evidence_ref": "execution_stats/0b7921851e04cc6a4a8e99e08d33ace54e9ccf1b5291b8d76ea45048fc446cf7/060e0763f532e2c698f3d72d3b03abed94a032e72f08764a46bace8371c5f901/86f1ced3fb4e3d20dfe511e99d7f427a1919c1995aa0a54b7a2b6614953f2e51",
              "count": 89
            }
          },
          "known_coverage": 1.0
        }
      },
      "joint_goals": {},
      "primary_goals": {
        "grasp_candidate_order": {
          "independent_known": 89,
          "joint_known": 0,
          "observation_mode": "independent"
        }
      }
    },
    "evidence_ref": "details/execution_stats.json",
    "scope": "real development executions; joint outcomes remain joint"
  }
]

## problem_summaries

[
  {
    "problem": {
      "Q": "manipulation",
      "id": "p01",
      "problem": "Grasp-candidate ordering from a recorded sample_grasp_pose capture. The incumbent program fails 19 of 29 grasp_object calls (11 GRASP_EXECUTION_FAILED with pregrasp_reached true but grasp_reached false, 8 TRAJECTORY_EXECUTION_FAILED, 3 OBJECT_NOT_RETAINED_AFTER_LIFT) while pose sampling returns usable world-frame candidates, so the reusable bottleneck is deciding which returned candidate index to attempt first. sample_grasp_pose returns a list whose length and order are local to each observation (GraspNet poses first, then 14 geometric templates), so fixed indices and ad hoc 'down-ness' tiers are not reproducible across observations. This problem fixes a deterministic, scale-free quality Q over the returned candidates (vertical approach, grasp height within the returned set, lateral centrality) and asks for the induced ordering and the best candidate's approach axis.",
      "use_plan": "Public input source: one recorded public sample_grasp_pose capture (operation, args, kwargs and the returned pregrasp/grasp pose lists with world-frame positions and xyzw quaternions), converted by prepare_inputs.py; no private reference, no live read. Invocation condition: invoked after sample_grasp_pose returns at least one candidate for the target (orange cup); if the call returns no candidates (None/None or empty lists) the declared rejection branch is emitted instead of an ordering. Consumption: the returned ranking is consumed by the A4 program to select the shared candidate index (ranking[0]) passed to grasp_object, and approach_axis is used to check that the pregrasp is above the grasp along the descent direction before the attempt. Effect: it changes which sampled candidate is attempted first and whether a grasp is attempted at all, without changing the robot API or any other public read."
    },
    "objective": "Order the grasp candidates returned by one recorded sample_grasp_pose call for the orange cup and report the best candidate's approach axis, so that a downstream A4 program can pick the candidate index that is most likely to be a collision-free top grasp before calling grasp_object.",
    "epoch_id": "332a03f854ed9bd1264f4f55e069a228a4073a177984b9c28b86cac43de6ce98",
    "handoff": [
      {
        "version": "0b7921851e04cc6a4a8e99e08d33ace54e9ccf1b5291b8d76ea45048fc446cf7",
        "ranking": {
          "case_count": 12,
          "coverage": {
            "all_fixed_cases_verified": true,
            "case_count": 12,
            "eligible": true,
            "evaluable_cases_ready": true,
            "expected_rejection_count": 0,
            "hard_contract_pass_rate": 1.0,
            "quality_count": 12,
            "ready": true,
            "rejection_correct_rate": null,
            "score_q": 1000000,
            "seed_coverage": {
              "1": {
                "quality": 1
              },
              "10": {
                "quality": 1
              },
              "11": {
                "quality": 1
              },
              "12": {
                "quality": 1
              },
              "2": {
                "quality": 1
              },
              "3": {
                "quality": 1
              },
              "4": {
                "quality": 1
              },
              "5": {
                "quality": 1
              },
              "6": {
                "quality": 1
              },
              "7": {
                "quality": 1
              },
              "8": {
                "quality": 1
              },
              "9": {
                "quality": 1
              }
            },
            "unscorable_count": 0
          },
          "rank": 1,
          "score_q": 1000000,
          "valid_case_count": 12
        }
      }
    ]
  }
]

## Deliver and check

["pool_update.json"]

{
  "reader": "python inputs/packet_reader.py --sections objective tools",
  "tools": "python inputs/packet_reader.py --tools EXACT_ALIAS_A EXACT_ALIAS_B",
  "source": "python inputs/packet_reader.py --source incumbent --functions QUALIFIED_FUNCTION",
  "self_test": "self_test({})"
}

Final bytes pass Host self_test; submit and stop. Contract conflict: report exact conflict and end via the existing failure path.

Read only a needed fact with packet_reader. Each page is complete JSON with complete/source_version/next_offset; follow continuation if incomplete. --full exports original large values; an export is distinct from fully displaying them.
