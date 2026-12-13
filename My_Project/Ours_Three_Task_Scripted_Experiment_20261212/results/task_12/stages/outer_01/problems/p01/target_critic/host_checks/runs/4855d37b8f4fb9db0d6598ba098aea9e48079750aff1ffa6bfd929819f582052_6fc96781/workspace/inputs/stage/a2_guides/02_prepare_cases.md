Prepare real inputs for the finalized tool and independent evaluation.

Write target.json and prepare_inputs.py from issued public contexts and authorized bindings.
The injected format supplies required fields, signatures and context selectors. Inspect
actual record fields; private evaluation references never become tool inputs.
If extraction needs public history, declare its roles in target.json/context_bindings
before preparing. Only that declaration supplies context["public_bindings"][role],
with the exact status/context/public_call_gap fields in the injected reference.
Without it the preparer receives the anchor alone. Fix a missing declaration instead
of guessing binding aliases or transport containers; supplied contexts are already decoded.

Call prepare_cases({}) and inspect relevant preview inputs, preparation counts/exclusions
and reference availability. Public catalog availability alone is not case evidence.
InputUnavailable is for missing or out-of-domain public data, not difficult valid cases.
quality means in-domain with necessary independent evidence, including historical failures.
expected_rejection means public applicability really requires refusal; unscorable means
necessary evaluation evidence is missing. Rejection format does not define applicability.

Target/preparer changes require a new preparation. Critic or self-test-example changes reuse
prepared inputs. Final formal classification is Host work, once for the frozen evaluation;
your implementation self-test does not classify the entire preview or certify broad coverage.
Do not bulk-prepare unrelated data or invent gold outputs. If the record cannot support the
measurement, explain the precise limit within the issued capability and authorized evidence.

## Authoritative format reference

```json
{
  "io_fields": [
    "input_schema",
    "output_schema",
    "input_description",
    "output_description",
    "output_handling"
  ],
  "schemas": "JSON Schema 2020-12; normal/rejection disjoint; no rejection means rejection/output_handling.rejection=null. Persisted JSON array encoding is {__ours_array__:true,dtype,shape,items}; Python callbacks receive decoded values.",
  "loading": "prepare_inputs(context) and authoring.prepared_case(problem_id,case_ref) receive decoded public values: arrays are numpy.ndarray and tuples remain tuples. Use numpy.asarray or critic_math.finite_array for numeric arrays; a list-only type guard wrongly rejects valid observations. Do not reimplement JSON transport decoding. Cases are not golden outputs; reference catalog presence does not prove availability.",
  "context_bindings": {
    "declaration_path": "target.json/context_bindings",
    "delivery_path": "context[\"public_bindings\"][declared_role]",
    "availability": "Host adds public_bindings only when target.context_bindings is declared; otherwise the preparer receives the anchor context alone. No alternate binding container names or nested transport shapes exist.",
    "fields": [
      "operation",
      "target_entity",
      "required",
      "max_public_calls",
      "invalidated_by"
    ],
    "optional_fields": [
      "target_entity"
    ],
    "role": "ASCII identifier, 1-64 characters",
    "operation": "Exact complete authorized public catalog name or initial_observation",
    "required": "strict bool",
    "max_public_calls": "nonnegative integer, not bool; includes anchor public invocation",
    "invalidated_by": "explicit public operation list, checked against the complete authorized catalog",
    "statuses": [
      "available",
      "missing",
      "too_old",
      "invalidated",
      "order_unavailable"
    ],
    "selection": "Nearest strictly earlier returned public capture from the same execution; no fallback to older values. Unknown legacy order is unavailable.",
    "public_bindings": {
      "status": "one declared status",
      "context": "decoded public context when available, otherwise null",
      "public_call_gap": "public calls after bound completion through anchor completion, or null when unknown",
      "invalidating_operations": "actual public invalidating operation names",
      "order_kind": "public_return/reset or null",
      "order_seq": "completion sequence/reset 0 or null"
    },
    "input_delivery": "Host derives explicit for bindings; target must not declare input_delivery. Online scope.call(alias, inputs=...) supplies real public fields; no automatic history collection."
  },
  "published_inputs": {
    "bundle_fields": [
      "version",
      "preview",
      "preparation_contract",
      "prepare_sha256",
      "input_schemas",
      "summary"
    ],
    "summary": "Preparation counts/coverage/exclusions are not critic quality or READY.",
    "input_schemas": "Sample structures, not the frozen input schema.",
    "reference_profiles_file": "stage_context.reference_profiles_file is relative to inputs/."
  },
  "target": [
    "objective",
    "context_operations",
    "input_schema",
    "output_schema",
    "input_description",
    "output_description",
    "output_handling"
  ],
  "signature": "prepare_inputs(context)",
  "returns": "Decoded public context -> input_schema dict; InputUnavailable only for missing public data or out-of-domain inputs, never difficult valid cases. public_bindings contains declared public history.",
  "context_operations": "Exact public operation names accepted as anchor contexts by prepare_inputs, e.g. [read_value]. History roles belong in context_bindings; do not add their operations here unless they are also valid anchors.",
  "interface_example": {
    "target.json": {
      "objective": "Return both supplied dimensionless values: first=x and second=y.",
      "context_operations": [
        "read_value"
      ],
      "input_schema": {
        "type": "object",
        "required": [
          "x",
          "y"
        ],
        "properties": {
          "x": {
            "type": "number"
          },
          "y": {
            "type": "number"
          }
        },
        "additionalProperties": false
      },
      "input_description": "Public finite dimensionless x/y from read_value; either missing is unavailable.",
      "output_schema": {
        "normal": {
          "type": "object",
          "required": [
            "first",
            "second"
          ],
          "properties": {
            "first": {
              "type": "number"
            },
            "second": {
              "type": "number"
            }
          },
          "additionalProperties": false
        },
        "rejection": null
      },
      "output_description": "Both necessary results, first=x and second=y.",
      "output_handling": {
        "normal": "Use both necessary scalar results.",
        "rejection": null
      }
    },
    "prepare_inputs.py": "from ours_public_api import InputUnavailable\ndef prepare_inputs(context):\n    observation=context.get('observation')\n    if not isinstance(observation,dict) or not {'x','y'}<=observation.keys():\n        raise InputUnavailable('public x/y unavailable')\n    return {k:float(observation[k]) for k in ('x','y')}\n"
  }
}
```

Direct next-guide query (when entering that activity):
```json
{"sections": ["a2_guide_critic"]}
```
