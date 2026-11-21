TASK
Complete only the current stage and write its complete deliverable units.
The controller owns experiments, scoring, selection, IDs and publication.

READ
Use only the supplied immutable stage_context and its allowed records/services.
Start with the task and stage_interface in inputs/stage_context.json. Choose
the supplied records that help with your decision. Use Python to extract the
relevant fields, calls or observations before printing them into the conversation.
For a detailed claim, inspect the supporting record. The optional read_evidence.read
helper logs whole-object reads for names in inputs/read_plan.json.
References do not grant access to an entire parent directory, wave or old packet.

DO
Cite the supplied evidence IDs supporting your decision. Describe only the evidence you inspected.
Treat the supplied working package as an index, not archive-wide permission.
Use authorized object reads only; shell/code tools obey the same stage view.
For A1/A2/A3, use only this Q's current H_d version and frozen inner_cap.
Do not open another Q package, old feedback details or alter the round cap.
Inspect success/failure entries by exact invocation, tool version and goal.
Q is an index of a goal outcome. Design Q or the last timeout location is not
a proved failure cause. A failed local goal is not automatically a root cause.
Authorized snapshot queries must use the supplied entity, capture and time.

DELIVER
Write the required root JSON and complete referenced files under submission/.
Use UTF-8 JSON without Markdown fences. Do not overwrite accepted/frozen files.
Prefer a complete valid subset over many incomplete units. Explain genuine gaps.

STOP
Stop after saving the requested units. Do not run a new experiment, open an
unselected archive, redesign another stage, or append speculative future work.

Paths in the packet are relative to inputs/. For an authorized snapshot read
snapshots/<execution>/<capture>/facts.json. Import SnapshotScene from inputs/snapshot.py
with phase="after". inputs/l3.py contains the human-authored rules for these snapshots.
For historical IK use the selected capture’s ik/historical_ik.py and its model files, with the historical_ik field from the selected facts.json phase. evaluate_ik accepts a world position_world and quaternion_wxyz_world, optional local offset_translation, arm and include_lift. Missing facts are unavailable. Replay inputs and case windows
are self-contained. On disk the host stores arrays losslessly. At runtime helpers get decoded NumPy
arrays and native Python dictionaries/lists. A recorded box has numeric fields
center, R, extent and color. A recorded cloud has points, colors and normals.
Use those fields directly. The host handles encoding, checksums and version pinning.
Read stage_interface in stage_context for the exact import and call restrictions.
