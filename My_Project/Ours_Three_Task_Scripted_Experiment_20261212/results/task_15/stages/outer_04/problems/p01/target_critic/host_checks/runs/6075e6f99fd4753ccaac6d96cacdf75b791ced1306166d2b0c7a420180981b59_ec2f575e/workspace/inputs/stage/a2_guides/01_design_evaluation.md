Define the useful tool and how independent evidence can establish its function.

Read A1's capability, suggested inputs/outputs, consumer and a representative record.
Finalize the I/O that can actually be obtained and consumed online, preserving units,
frames and normal/rejection meaning. A1 field suggestions are not an executable contract.
A3 chooses the implementation; do not write its full algorithm here.

Identify independent measurements before inventing cases or scores. Measure the function
that changes the consumer decision. Candidate confidence, source/probe/residual claims,
nonempty output and formatting cannot prove that function. A geometric approximation
is not an actual IK result; a predicted pose is not measured contact or completed motion.

Define a functional score and minimum useful READY threshold in scoring.description.
Choose a scale where a realistic substantive defect lowers score. Independent good/bad
examples can check direction without mandatory pair IDs, exact gaps or threshold calibration.
Correct discrete answers may tie. Do not tune the threshold around convenient examples.
Keep only measurements needed by the consumer. A wrong or omitted necessary result must
lower final score below useful quality; do not let unrelated correct fields compensate.
For multiple necessary results, a simple min of their quality values is often sufficient.
Use weights only when the consumer really permits that tradeoff; no universal formula is required.

Define real-call judging as part of this same critic. Pure output functions use independent
output_quality at subject_output_available. A function requiring action evidence declares
execution_effect at consumer_completed or after_<authorized public operation>. State useful
success/failure criteria and the references needed at that observation point. Missing
checkpoint/evidence means unknown; no local label proves whole-task success or causality.
Use the existing effects fields and check_effect, not another online Agent or report.

## Authoritative format reference

```json
{
  "numerical_helpers": {
    "finite_array": {
      "signature": "finite_array(value, shape=None)",
      "semantic": "Detached float64 array; optional exact shape, finite real values only."
    },
    "distance3": {
      "signature": "distance3(a, b)",
      "semantic": "Euclidean distance between (3,) positions in the same frame/unit."
    },
    "rotate_vector_xyzw": {
      "signature": "rotate_vector_xyzw(quaternion, vector)",
      "semantic": "Active right-handed XYZW rotation; normalize q, return detached float64 (3,).\n\nFinite nonzero quaternions of any usable scale are accepted. A zero vector\nis valid; API-specific frames and quaternion ordering remain the caller's job."
    },
    "direction_error": {
      "signature": "direction_error(a, b, *, unoriented=False)",
      "semantic": "Angle [0, pi] in radians between nonzero (3,) directions."
    },
    "orientation_error_xyzw": {
      "signature": "orientation_error_xyzw(a, b)",
      "semantic": "Shortest rotation angle [0, pi] in radians; normalized XYZW quaternions."
    },
    "axial_transverse": {
      "signature": "axial_transverse(point, origin, axis)",
      "semantic": "Signed axial and nonnegative transverse distances; common frame/unit."
    },
    "boundary_distance": {
      "signature": "boundary_distance(point, bounds)",
      "semantic": "Signed distance to (2,3) AABB surface: positive outside, negative inside."
    },
    "ratio_uncertainty": {
      "signature": "ratio_uncertainty(numerator, denominator, numerator_sigma, denominator_sigma)",
      "semantic": "Independent first-order quotient standard uncertainty, valid at numerator=0.\n\nDenominator must be nonzero; sigmas finite and nonnegative. This does not\ninfer independence, units, measurement availability or task tolerances."
    },
    "chord_radius": {
      "signature": "chord_radius(chord, angle_rad, chord_sigma, angle_sigma_rad)",
      "semantic": "Radius and independent first-order sigma from a rigid circular chord.\n\nAssumes a tracked material point, common plane and 0 < abs(angle) <= pi.\nVisible OBB centres or unconstrained hand travel need not satisfy that model.\nLengths share units; angle and its sigma use radians. Returns (radius, sigma).\nThe caller owns identifiability, minimum-angle resolution and independence."
    },
    "score_result": {
      "signature": "score_result(score, measurements=None)",
      "semantic": "Score-only evaluation; legacy READY/helper arguments are not supported."
    },
    "effect_result": {
      "signature": "effect_result(status, measurements=None, reason='')",
      "semantic": null
    }
  },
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
  "effects": "Explicit nonempty list: name,kind,checkpoint,subject_role or subject_roles,references (declared names). Pure output: output_quality/subject_output_available. Action-dependent function: execution_effect/consumer_completed or after_<authorized public operation>. Declare useful functional pass/fail/unknown criteria in check_effect; output existence is not function success.",
  "io_authority": "A1 suggests; A2 finalizes without weakening the consumer capability.",
  "api": {
    "resolve": "api.resolve(name): available/value/semantic/frame/unit",
    "parameters": "api.parameters",
    "evaluate_ik": "Historical read-only solve: FOUND/NOT_FOUND/UNAVAILABLE, collision_checked=False. NOT_FOUND is not proof of impossibility; no arbitrary live robot or solver calls."
  }
}
```

Direct next-guide query (when entering that activity):
```json
{"sections": ["a2_guide_prepare"]}
```
