Prepare the data needed by the chosen tool inputs and score.
1. Implement target.json and prepare_inputs.py using the issued public context
   fields and authorized bindings. Preserve frames, units, quaternion order and
   the online consumer's input meaning. Never put private references into tool inputs.
2. Call native prepare_cases. It uses the fixed Host source selection; do not run
   another preparation CLI or hand-pick easy examples.
3. Inspect coverage, exclusions, representative decoded inputs and actual reference
   availability. A reference catalog entry alone does not prove a case has that data.
4. Keep valid difficult inputs. Use InputUnavailable only for genuinely unavailable
   or out-of-domain public input, not failed execution or an inconvenient answer.
5. If target or preparer changes, prepare again. Critic/fixture/threshold-only changes
   reuse the existing input preparation but require a fresh final self-test receipt.

Actual candidate outputs will be produced by A3. Do not prepare them as gold labels.
Use the existing prepared bundle; do not copy a second evaluation dataset.
