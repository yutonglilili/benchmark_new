# Lift2 Evolutionary Search Clean Slate

1. Verify the task's frozen Fix Loop policy, skill library, manifest, model,
   prompts, budgets, ToolSpec schema, and source hashes.
2. Require nonempty, disjoint development, validation, and evaluation instance
   lists. Record their order.
3. Create a fresh EvoSearch task root; never reuse an old `iterations/`,
   `validation/`, or `evaluation/` directory.
4. Confirm K, maximum iterations, candidate naming, stopping and tie-break
   rules before writing candidates.
5. Confirm the selected GPU has no stale Isaac process and externally managed
   services pass health checks.
6. During evolution expose only development artifacts. Before validation stop
   the Actor, freeze policies/library/contract, and verify hashes.
7. Before held-out evaluation require a complete deterministic validation
   record and read-only winner policy.
8. Never delete, move, rename, or overwrite evidence to simulate a clean run.
