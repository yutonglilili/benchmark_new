---
name: lift2/zeroshot-transfer/INSTRUCTIONS
description: Frozen-snapshot ASPIRE transfer on RoboLab Lift2.
upstream_source: .claude/libero/zeroshot-transfer/INSTRUCTIONS.md
---

# Lift2 Zero-Shot Transfer

The source and target task sets come from an approved manifest selection, not
hard-coded suite seeds. Build skills only with source development evidence.

1. Source actors use the Fix Loop protocol and return evidence-backed findings.
2. The coordinator performs explicit API-legality/generalizability review,
   records promotion decisions, freezes the snapshot, and hashes the snapshot,
   Tool API manifest, prompts, model, config, and source partitions.
3. Target actors start from fresh contexts and read the frozen snapshot only.
   They cannot read source policies/transcripts beyond promoted skills and
   cannot write the snapshot.
4. Target evaluation uses only the declared target evaluation instances. No
   target result may influence later target prompts, policies, or skills.
5. Report source/target identity, snapshot provenance, every outcome and
   invalidity, and confirmation that target leakage and writeback did not occur.

Changing the snapshot, model, prompt, Tool API contract, task partition, or
protocol creates a new campaign. Use `record_skill_promotion.py` only after the
coordinator has made and documented a review decision.
