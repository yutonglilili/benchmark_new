# Prepare inputs that support the intended evaluation

Goal: produce real, correctly bound tool inputs and verify the availability of
the evidence required by the design.

1. Use the complete target/preparer example and fixed public API reference.
   Write target.json and prepare_inputs.py. Match the actual public record shape;
   do not guess field aliases or implement a second codec. Private critic
   references must not be copied into candidate-visible tool inputs.
2. Call prepare_cases after the target and extractor are consistent. Read its
   summary and batch-read representative prepared inputs needed to resolve
   specific data questions. Inspect exclusions and actual reference availability.
3. For temporal measurements, verify the resolved capture identities and order.
   Different role names with identical selectors can resolve to the same capture.
   Never manufacture a later observation or treat a copied start as an end state.
4. Fix concrete schema, field, binding or extraction errors. Re-run preparation
   only when target/preparer or their effective preparation inputs change.
   Critic-only and self-test-example changes reuse the valid preparation.
5. Keep difficult but valid inputs. InputUnavailable is for genuinely missing
   public data or out-of-domain inputs. Classify in-domain cases lacking necessary
   evaluation evidence as unscorable, not as correct tool rejection.

Preparation coverage is not functional quality. Published reference capability
does not establish availability on every case. If the chosen measurement cannot
be supported, revise the evidence/input design within the same capability before
freezing it; do not silently substitute formatting or self-report for function.

Completion: final target/preparer exist, preparation matches their versions,
representative inputs and necessary evidence have been inspected, and the short
functional score map is ready for implementation.
Continue in the same A2 conversation with the critic guide. Reading another
guide does not start a new Agent, a fresh budget or another repair allowance.
