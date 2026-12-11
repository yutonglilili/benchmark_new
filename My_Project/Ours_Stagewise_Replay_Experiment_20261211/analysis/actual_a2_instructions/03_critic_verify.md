Implement the fixed interfaces, then check a few examples and deliver.

critic.py defines classify_case(case, api), evaluate(output, case, api) and
check_effect(event, api). prepare_inputs.py defines prepare_inputs(context).
Use the issued format reference for the complete schema and example file.
evaluate returns score/measurements only. Host aggregates the full formal quality scores
and compares with frozen ready_threshold. Structural checks and self_test never give READY.

Share pure functional measurements between evaluate and output_quality where appropriate.
Use independent recorded/math references; no comparison of one candidate claim with another.
check_effect must implement the declared function's pass/fail/unknown. Physical success needs
actual associated action/observation; missing evidence stays unknown, and checker errors stay
errors. Preserve each effect's relation to its actual call, checkpoint and execution fragment.

Write self_test_cases.json as a JSON list of 1–5 examples. Prefer prepared case_ref with a
sample output, optionally independent score bounds or selected measurements. Use a realistic
bad output and meaningful missing/boundary/rejection case when applicable. Not every diagnostic
needs an exact expected number. Expected answers must be independent, never copied from this
critic's result. atol/rtol default to 1e-6; choose appropriate precision and units when needed.

Effects use an optional object keyed by the declared checker name. Host fills event, roles,
checkpoint structure and ordinary subjects from the sample. Output-quality checks run with
its output. For a physical checker, supply reached, actual-shaped operations and independent
post-action reference examples; for joint goals supply subjects in declared role order. No
action evidence means not_tested/unknown, not physical success. Synthetic events test code only.

Call self_test({}) once on the finished implementation. It checks these examples only; no
full-case sweep, repeated determinism runs, pair calibration or candidate execution. If it
reports a real error, use the short location and actual/expected difference to fix that error
and retest. Required metrics must be returned on their legal scope; optional diagnostics
cannot replace score. Do not fill missing metrics with zero or hide exceptions with zero score.

Submit the six required files after the implementation check. No additional report or
candidate debugging. During an authorized technical repair retain the frozen scientific design,
include the exact failing case/output in the same at-most-five example file, preserve retained
independent expectations and reuse preparation. The existing two continuations and budget apply.

## Authoritative format reference

```json
{
  "signatures": {
    "prepare_inputs": "prepare_inputs(context)",
    "classify_case": "classify_case(case,api)",
    "evaluate": "evaluate(output,case,api)",
    "check_effect": "check_effect(event,api)"
  },
  "returns": {
    "prepare_inputs": "Decoded public context -> input_schema dict; InputUnavailable only for missing public data or out-of-domain inputs, never difficult valid cases. public_bindings contains declared public history.",
    "classify_case": {
      "evaluation_status": [
        "quality",
        "expected_rejection",
        "unscorable"
      ],
      "reason": "text"
    },
    "evaluate": {
      "score": "finite nonnegative number; no ready field",
      "measurements": "dict"
    },
    "check_effect": {
      "status": [
        "pass",
        "fail",
        "unknown"
      ],
      "measurements": "dict",
      "reason": "text"
    }
  },
  "self_test": {
    "tool": "self_test({})",
    "max_cases": 5,
    "sample": "Exactly one case_ref or case:{inputs,context}, output; optional references (synthetic case only), expected, effects, atol, rtol.",
    "expected": "Optional independent evaluation_status, score_min/score_max and selected measurements. No exact answer needed for every diagnostic. Defaults atol=rtol=1e-6; choose units-appropriate tolerances.",
    "effects": "Optional object keyed by declared checker name. Value: expected:{status,measurements}, reached, operations, references, subjects. Host constructs event/checkpoint/roles. A single output defaults to this sample; joint subjects supply [{inputs,output},...] in declared role order. Output-quality checks run automatically; physical evidence must be explicitly supplied.",
    "references": "Synthetic references use declared names and available/value/semantic/frame/unit. Effect references may supply distinct after-action evidence or unavailable values. Synthetic examples prove implementation only, never actual physical success.",
    "execution": "Only selected examples, one classify/preparer per distinct prepared input, one evaluation per example. No full-case sweep, repeat determinism checks, paired calibration or candidate execution. Missing event evidence remains unknown/not_tested.",
    "helper_query": {
      "source": "helper:authoring.py",
      "functions": [
        "effect_sample",
        "write_self_test_cases"
      ]
    }
  },
  "critic": {
    "scoring": {
      "required_fields": [
        "direction",
        "aggregation",
        "ready_threshold",
        "description"
      ],
      "direction": "higher_is_better",
      "aggregation": "seed_balanced_mean",
      "ready_threshold": "finite positive literal",
      "description": "Explain formula, useful scale and independently justified minimum consumer quality."
    },
    "metrics": "List of numeric measurements: name,semantic,unit,reference,applicability,role,missing,scopes. role=ranking/diagnostic/gate; scopes=quality/output_quality/execution_effect. missing=error means required, missing=unknown means optional. Numeric effect gates only; quality defects lower score. Never fill missing metrics with zero.",
    "parameters": "Frozen parameter object used by api.parameters; do not duplicate conflicting values.",
    "references": "List: profile, required:bool, optional name, exact entity_id/entity_binding (robot_id for robot references). visible_mask/visible_geometry need camera_binding and time_binding. camera_state needs camera subject and time_binding. Units and before/after/terminal phase explicit where needed.",
    "effects": "Explicit nonempty list: name,kind,checkpoint,subject_role or subject_roles,references (declared names). Pure output: output_quality/subject_output_available. Action-dependent function: execution_effect/consumer_completed or after_<authorized public operation>. Declare useful functional pass/fail/unknown criteria in check_effect; output existence is not function success.",
    "objects": "case.inputs/context are dicts; api.parameters dict; api.resolve(name) -> available/value/semantic/frame/unit. event.subjects are objects with inputs/output/subject_role; checkpoint has reached/event/ref/seq/operation_invocation_id/operations. Operations are dicts and contain only observed downstream work. Missing required references/checkpoint yields Host unknown."
  },
  "example": [
    {
      "case_ref": "case_01",
      "output": {
        "value": 7
      },
      "expected": {
        "score_min": 0.99
      },
      "effects": {
        "goal_1": {
          "expected": {
            "status": "pass"
          }
        }
      }
    },
    {
      "case_ref": "case_01",
      "output": {
        "value": 0
      },
      "expected": {
        "score_max": 0.1
      },
      "effects": {
        "goal_1": {
          "expected": {
            "status": "fail"
          }
        }
      }
    }
  ],
  "interface_example": {
    "prepare_inputs.py": "def prepare_inputs(context):\n    return {'x': float(context['observation']['x'])}\n",
    "critic.py": "def classify_case(case, api):\n    return {'evaluation_status':'quality','reason':'independent public x'}\n\ndef measure(output, inputs):\n    return abs(output['value']-inputs['x'])\n\ndef evaluate(output, case, api):\n    error=measure(output, case.inputs)\n    return {'score':1.0/(1.0+error),'measurements':{'error':error}}\n\ndef check_effect(event, api):\n    subject=event.subjects[0]\n    error=measure(subject.output,subject.inputs)\n    return {'status':'pass' if error<=api.parameters['tolerance'] else 'fail',\n            'measurements':{'error':error},'reason':'independent public-value error'}\n",
    "critic.json": {
      "parameters": {
        "tolerance": 0.01
      },
      "references": [],
      "metrics": [],
      "scoring": {
        "direction": "higher_is_better",
        "aggregation": "seed_balanced_mean",
        "ready_threshold": 0.99,
        "description": "Illustrative scalar identity: 1/(1+absolute error); .99 is this example only."
      },
      "effects": [
        {
          "name": "value",
          "kind": "output_quality",
          "checkpoint": "subject_output_available",
          "references": []
        }
      ]
    },
    "self_test_cases.json": [
      {
        "case": {
          "inputs": {
            "x": 1
          },
          "context": {
            "observation": {
              "x": 1
            }
          }
        },
        "output": {
          "value": 1
        },
        "expected": {
          "score_min": 1
        },
        "effects": {
          "value": {
            "expected": {
              "status": "pass"
            }
          }
        }
      },
      {
        "case": {
          "inputs": {
            "x": 1
          },
          "context": {
            "observation": {
              "x": 1
            }
          }
        },
        "output": {
          "value": 0
        },
        "expected": {
          "score_max": 0.5
        },
        "effects": {
          "value": {
            "expected": {
              "status": "fail"
            }
          }
        }
      }
    ]
  }
}
```
