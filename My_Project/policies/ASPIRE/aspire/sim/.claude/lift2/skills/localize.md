# Lift2 Localization

Use only task-exposed perception Tools and current camera observations. Prefer
text segmentation for a visually distinctive target, use a Molmo point followed
by point-prompt segmentation when text masks are ambiguous, and validate masks
by score, area, depth support, and consistency with the task language. Treat
identity and geometry inferred from one view as hypotheses; re-observe after
base, lift, or arm motion. Never encode seed-specific pixels or world positions.

