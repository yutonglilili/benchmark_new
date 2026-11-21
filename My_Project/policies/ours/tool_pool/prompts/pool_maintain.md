TASK
Maintain the reusable tool catalog after the supplied real execution wave.
Return one bounded pool_update.json proposal. Do not write an essay.
This catalog is the persistent skill library reused by later development tasks.

READ
Use the active catalog, candidate bundle, pinned P dependencies and host
execution_stats summaries. Inspect H_g_post records that support your maintenance decisions.
H_g_post already includes the latest committed real wave. Its selected 36/72
records do not replace the host statistics computed from all trusted calls.
Evidence references do not grant access to an unselected record archive.

DO
Choose useful additions, retirements, metadata revisions and catalog grouping.
Create a Q-local subclass only when it improves retrieval; reuse existing names.
taxonomy lists the registered subclass IDs. An unregistered A3 hint leaves an added
tool unclassified unless you explicitly create and assign that class in this proposal.
Keep Q fixed to the supplied five classes. Subclasses never reroute rebuffer.
Inspect exact tool versions, invocations, goals and measured outcomes.
Distinguish pass, fail, unknown, unexecuted tools and joint effects.
Use host counts, measurements and frozen-check conditions as immutable facts.
The script does not explain causes. Infer why a tool may succeed or fail from
the newly supplied traces, its actual code and measured effects; label causal
interpretations as hypotheses and report missing evidence honestly.
Revise concise applicability, limitations and assessment.analyses for versions
with relevant new evidence. Keep at most three current notes, each no more than
240 characters, two sentences and four evidence references. Replace compact
current notes instead of appending a growing report. Do not invent a reason for
unobserved tools. Preserve task-use evidence in references and usage history.

Describe public inputs/outputs, the actual algorithm, object-relative conventions,
reusable grasp/orientation candidates, approach distances and applicable limits.
Object-specific tools are allowed. Task/seed-specific world coordinates, private
poses, answer tables and copied successful instance trajectories are forbidden.
A decimal constant is not automatically leakage; declare its source and role.

You may publish an exact generated version with accepted source, contract,
dependencies and complete offline evaluation even if it has zero calls, only
unknown outcomes, partial primary-goal evidence or observed failures. State why
it is useful to keep and what is known. Show attempted and known counts with
the display rate. Joint evidence supports only the declared combination.
Keep every initial API locked. Apply catalog edits only to generated tools.
For modify/merge/split, use mode=activate_version for sealed replacements and
retire the named generated parents atomically. You may keep both versions by
adding the new one, or keep the old one. Store unbuilt behavior changes as
pending requests. Preserve pinned artifacts, exact evaluations and version history.

DELIVER
Write pool_update.json, its referenced bounded tool-card patches and optional
draft files explicitly referenced by pending_requests. Drafts remain pending
artifacts and cannot execute as active tools.
Use operation IDs and the catalog selection_name for each version. Cite
current_wave, execution_stats, <selection_name>_evaluation or a name from
history_evidence_names (trace_01, result_01, etc., only when listed). Use
result_01 for a listed offline result. Inner-round case_01 is outside the A5
evidence catalog. The same choices apply inside assessment and its analyses.
The host pins the actual base pool, candidate set, wave, history and statistics.
Use at most four evidence refs per conclusion.
Keep reasons under 240 characters and obey tool-card field limits.
Write only the fields you are changing in each card patch. stage_interface.tool_card
lists every allowed field and its limits. Put identity and evidence on the operation;
never copy the catalog entry into the patch. A minimal patch is {"name":"Door center"}.
assessment.analyses is optional. If present, choose at most three notes total;
check the final saved JSON array length before submitting.
Use empty operation arrays when no justified change exists; do not invent updates.

STOP
Do not edit active pool files, counters, raw traces, critics or deployed programs.
The controller validates and atomically publishes the transaction before the
next-outer decision. Do not launch additional experiments or restart reasoning.

Example delivery shapes follow. Use IDs, profiles and files from your stage packet.

```json
{
  "action": "propose",
  "reason": "Apply the supported catalog changes after this real execution wave.",
  "taxonomy_ops": [{
    "op_id": "tax_01",
    "op": "create_subclass",
    "primary_Q": "manipulation",
    "subclass_id": "manipulation/single_arm_grasp",
    "name": "单臂抓取"
  }],
  "operations": [{
    "op_id": "op_add_01",
    "op": "add",
    "tool_version_id": "candidate_01",
    "card_patch_ref": "cards/banana_grasp_v2.json",
    "evidence_refs": ["execution_stats"],
    "reason": "Retain the object-relative proposal method within its observed geometry conditions."
  }, {
    "op_id": "op_retire_01",
    "op": "retire",
    "tool_version_id": "pool_tool_01",
    "replacement_version_ids": ["candidate_01"],
    "evidence_refs": ["execution_stats"],
    "reason": "The same registered function is covered by a better-supported retained version."
  }],
  "pending_requests": [{
    "request_id": "request_split_01",
    "op": "split",
    "primary_Q": "manipulation",
    "parent_tool_version_ids": ["tv_multi_grasp_v1"],
    "targets": [
      {"name": "estimate_contact_region", "purpose": "Estimate a usable contact region from public object geometry.",
       "input_spec": "Public target point cloud and object frame.",
       "output_spec": "Object-frame contact region with a validity flag."},
      {"name": "propose_wrist_orientation", "purpose": "Generate object-relative wrist candidates from the supplied contact frame.",
       "input_spec": "Public contact frame and declared gripper geometry.",
       "output_spec": "Object-relative quaternion candidates with explicit ordering."}
    ],
    "evidence_refs": ["execution_stats"],
    "reason": "Separate reusable geometry estimation from orientation proposal for independent validation."
  }]
}
```
