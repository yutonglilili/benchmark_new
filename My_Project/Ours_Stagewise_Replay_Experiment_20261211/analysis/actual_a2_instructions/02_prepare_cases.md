Prepare real inputs for the finalized tool and independent evaluation.

Write target.json and prepare_inputs.py from issued public contexts and authorized bindings.
The injected format supplies required fields, signatures and context selectors. Inspect
actual record fields; private evaluation references never become tool inputs.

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
  "schemas": "JSON Schema 2020-12; normal/rejection disjoint; no rejection means rejection/output_handling.rejection=null. ndarray={__ours_array__:true,dtype,shape,items}.",
  "loading": "authoring.prepared_case(problem_id,case_ref) loads decoded public inputs/context; these are not golden outputs. Read the prepared index; reference catalog presence does not prove case availability.",
  "context_bindings": {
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
  "returns": "Decoded public context -> input_schema dict; InputUnavailable only for missing public data or out-of-domain inputs, never difficult valid cases. public_bindings contains declared public history."
}
```

Direct next-guide query (when entering that activity):
```json
{"sections": ["a2_guide_critic"]}
```
