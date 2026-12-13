Implement the fixed interfaces, then check a few examples and deliver.

critic.py defines classify_case(case, api), evaluate(output, case, api) and
check_effect(event, api). prepare_inputs.py defines prepare_inputs(context).
Use the issued format reference for the complete schema and example file.
evaluate returns score/measurements only. Host aggregates the full formal quality scores
and compares with frozen ready_threshold. Structural checks and self_test never give READY.

Share pure functional measurements between evaluate and output_quality where appropriate.
Use independent recorded/math references; no comparison of one candidate claim with another.
For each necessary measured result, compare its numeric value with that reference;
checking only finite/non-null values or the presence of an uncertainty is not accuracy.
Preserve every explicit capability requirement when finalizing I/O. A required quantity
or its named unavailability cannot be omitted or demoted to an optional diagnostic.
For per-quantity availability, require all necessary entries: averaging correct entries
must not let one missing reason or invented measurement reach useful quality.
Derive availability from the inputs: a named missing reason cannot excuse a null result
when the declared measurement is available. Check this with an existing good/bad example.
Implement the declared quantity exactly, including sign, axis, units and sample ordering.
Do not accept both signs or substitute an unsigned magnitude for a signed measurement.
Choose a key-error example that would expose such a semantic mismatch when applicable.
check_effect must implement the declared function's pass/fail/unknown. Physical success needs
actual associated action/observation; missing evidence stays unknown, and checker errors stay
errors. Preserve each effect's relation to its actual call, checkpoint and execution fragment.

Write self_test_cases.json as a JSON list of 1–5 examples. Prefer prepared case_ref with a
sample output. For a scorable normal result and a key functional error, check independent
final score bounds and, when declared, the synonymous output_quality status. Include missing/boundary/rejection
cases when the implementation has a separate missing/out-of-range/refusal branch; exercise
that branch within the same five-example limit, including evaluate and output_quality.
Compute shared references before branching, or initialize them on every path.
Other diagnostics need no exact answer. Expected values come from
independent evidence, never this critic's result. atol/rtol default to 1e-6; choose units-aware
tolerances at design time and preserve them with retained expectations during technical repair.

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
Reuse the passing check when no scientific file changed; finish without another read/check loop.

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
    "expected": "For scorable normal/key-error examples check independent final score bounds and any declared synonymous output_quality status; other diagnostics are optional. Rejection/unscorable checks use their actual status. Defaults atol=rtol=1e-6; retained expectations and effective tolerances stay frozen during technical repair.",
    "effects": "Optional object keyed by declared checker name. Value: expected:{status,measurements}, reached, operations, references, subjects. Host constructs event/checkpoint/roles. A single output defaults to this sample; joint subjects supply [{inputs,output},...] in declared role order. Output-quality checks run automatically; physical evidence must be explicitly supplied.",
    "references": "Synthetic references use declared names and available/value/semantic/frame/unit. Effect references may supply distinct after-action evidence or unavailable values. Synthetic examples prove implementation only, never actual physical success.",
    "execution": "Only selected examples, one classify per distinct prepared input, one evaluation per quality example; no preparer execution for prepared or synthetic examples. No full-case sweep, repeat determinism checks, paired calibration or candidate execution. Missing event evidence remains unknown/not_tested.",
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
      "description": "Explain the necessary consumer function, independent measurement, formula and minimum useful quality. Necessary failures cannot be compensated by unrelated diagnostics."
    },
    "metrics": "List of numeric measurements: name,semantic,unit,reference,applicability,role,missing,scopes. role=ranking/diagnostic/gate; scopes=quality/output_quality/execution_effect. missing=error means required, missing=unknown means optional. Numeric effect gates only; quality defects lower score. Never fill missing metrics with zero.",
    "parameters": "Frozen parameter object used by api.parameters; do not duplicate conflicting values.",
    "references": "List: profile, required:bool, optional name, exact entity_id/entity_binding (robot_id for robot references). visible_mask/visible_geometry need camera_binding and time_binding. camera_state needs camera subject and time_binding. Units and before/after/terminal phase explicit where needed.",
    "effects": "Explicit nonempty list: name,kind,checkpoint,subject_role or subject_roles,references (declared names). Pure output: output_quality/subject_output_available. Action-dependent function: execution_effect/consumer_completed or after_<authorized public operation>. Declare useful functional pass/fail/unknown criteria in check_effect; output existence is not function success.",
    "objects": "case.inputs/context are dicts; api.parameters dict; api.resolve(name) -> available/value/semantic/frame/unit. event.subjects are objects with inputs/output/subject_role; checkpoint has reached/event/ref/seq/operation_invocation_id/operations. Operations are dicts with name, inputs, output (the actual return type), status (returned/raised/interrupted); observation belongs to public context, never an operation. Formal identity/order metadata are Host-generated; synthetic examples must not invent them. Missing required references/checkpoint yields Host unknown."
  },
  "example": [
    {
      "case": {
        "inputs": {
          "x": 1,
          "y": 2
        },
        "context": {}
      },
      "output": {
        "first": 1,
        "second": 2
      },
      "expected": {
        "score_min": 1,
        "score_max": 1
      },
      "effects": {
        "values": {
          "expected": {
            "status": "pass"
          }
        }
      }
    },
    {
      "case": {
        "inputs": {
          "x": 1,
          "y": 2
        },
        "context": {}
      },
      "output": {
        "first": 2,
        "second": 2
      },
      "expected": {
        "score_min": 0,
        "score_max": 0
      },
      "effects": {
        "values": {
          "expected": {
            "status": "fail"
          }
        }
      }
    },
    {
      "case": {
        "inputs": {
          "x": 1,
          "y": 2
        },
        "context": {}
      },
      "output": {
        "first": 1,
        "second": 3
      },
      "expected": {
        "score_min": 0,
        "score_max": 0
      },
      "effects": {
        "values": {
          "expected": {
            "status": "fail"
          }
        }
      }
    }
  ],
  "interface_example": {
    "submit.json": {
      "status": "prepared"
    },
    "critic.json": {
      "parameters": {
        "e_bad": 1.0,
        "effect_min_quality": 0.9
      },
      "references": [],
      "metrics": [
        {
          "name": "first_error",
          "semantic": "Independent necessary absolute error",
          "unit": "1",
          "reference": "public input",
          "applicability": "in-domain",
          "role": "ranking",
          "missing": "error",
          "scopes": [
            "quality",
            "output_quality"
          ]
        },
        {
          "name": "second_error",
          "semantic": "Independent necessary absolute error",
          "unit": "1",
          "reference": "public input",
          "applicability": "in-domain",
          "role": "ranking",
          "missing": "error",
          "scopes": [
            "quality",
            "output_quality"
          ]
        }
      ],
      "scoring": {
        "direction": "higher_is_better",
        "aggregation": "seed_balanced_mean",
        "ready_threshold": 0.9,
        "description": "Teaching example only: q_i=max(0,1-error_i/1); score=min(q_i). Both results are necessary and cannot compensate. Minimum useful quality 0.9 means both errors <=0.1. Synonymous effect uses the same quality >=0.9; these scales are not task defaults."
      },
      "effects": [
        {
          "name": "values",
          "kind": "output_quality",
          "checkpoint": "subject_output_available",
          "references": []
        }
      ]
    },
    "critic.py": "def classify_case(case, api):\n    return {'evaluation_status':'quality','reason':'independent public x and y'}\n\ndef measure(output, inputs, parameters):\n    errors={'first_error':abs(output['first']-inputs['x']),\n            'second_error':abs(output['second']-inputs['y'])}\n    quality=min(max(0.0,1.0-e/parameters['e_bad']) for e in errors.values())\n    return quality,errors\n\ndef evaluate(output, case, api):\n    quality,errors=measure(output,case.inputs,api.parameters)\n    return {'score':quality,'measurements':errors}\n\ndef check_effect(event, api):\n    subject=event.subjects[0]\n    quality,errors=measure(subject.output,subject.inputs,api.parameters)\n    return {'status':'pass' if quality>=api.parameters['effect_min_quality'] else 'fail',\n            'measurements':errors,'reason':'both independent necessary results'}\n",
    "self_test_cases.json": [
      {
        "case": {
          "inputs": {
            "x": 1,
            "y": 2
          },
          "context": {}
        },
        "output": {
          "first": 1,
          "second": 2
        },
        "expected": {
          "score_min": 1,
          "score_max": 1
        },
        "effects": {
          "values": {
            "expected": {
              "status": "pass"
            }
          }
        }
      },
      {
        "case": {
          "inputs": {
            "x": 1,
            "y": 2
          },
          "context": {}
        },
        "output": {
          "first": 2,
          "second": 2
        },
        "expected": {
          "score_min": 0,
          "score_max": 0
        },
        "effects": {
          "values": {
            "expected": {
              "status": "fail"
            }
          }
        }
      },
      {
        "case": {
          "inputs": {
            "x": 1,
            "y": 2
          },
          "context": {}
        },
        "output": {
          "first": 1,
          "second": 3
        },
        "expected": {
          "score_min": 0,
          "score_max": 0
        },
        "effects": {
          "values": {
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
