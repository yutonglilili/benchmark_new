# Design the capability and its measurement

Goal: decide what a useful tool must return, what independent evidence can judge
it, and how the final score will respond to substantive functional mistakes.

1. Read the A1 capability and consumer. Identify the consumer decision or action
   changed by the output. Separate an integration bug from a reusable capability
   gap. Keep the algorithm choice open for A3.
2. Inspect the relevant public inputs and a representative execution fragment.
   Check frames, units, object identity and time. Check the published offline
   execution mode of needed dependencies. An online API signature does not imply
   arbitrary new offline queries; A2 private references are not candidate inputs.
3. Define the smallest sufficient final input/output schema. Include meaningful
   normal, empty and rejection behavior only where the capability needs them.
   Avoid self-reported provenance/confidence fields that add no consumer value.
4. For each necessary function, record a short mapping in the scoring description:
   function -> independent evidence -> measurement -> effect on final score or
   verdict -> a plausible incorrect output. A diagnostic that is never used by
   the returned score cannot establish that function.
5. Choose a useful score scale and threshold. A substantive failure of a necessary
   function must have a meaningful effect on the score. Formatting must not
   dominate it. Correct equivalent solutions may tie. Do not fit the threshold
   to the candidate or to convenient examples.
6. Define real-call checking. Pure computed outputs may use output_quality at
   subject_output_available. Action-dependent claims require execution_effect at
   an authorized checkpoint with observed downstream evidence. Reuse functional
   measurements where appropriate; prediction is not measured physical success.

Before implementation, establish where necessary evidence actually comes from.
Missing necessary evidence cannot be removed from a denominator to create full
credit. A solver NOT_FOUND does not prove impossibility. A difficult in-domain
case is not automatically a valid rejection.
Declare genuinely necessary private evaluation references as required in the
issued configuration; classify_case receives required references, not arbitrary
optional diagnostics. Keep auxiliary diagnostic references optional.

Finish this activity once the capability, feasible I/O, evidence and score map
are clear. Save concise decisions in the existing scoring description when writing
the critic configuration; do not create a separate handoff protocol.
Do not write a separate long analysis report or
implement A3's candidate algorithm. Continue to the prepare guide.
