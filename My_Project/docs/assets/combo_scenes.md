# Optimized combo-skill scenes

The canonical 10 combo-skill tasks use 48 frozen seeds each: development `1–12`, validation `13–24`, and evaluation `25–48`.

Each `assets/optimized_combo_skill_tasks/Task_XX_*` directory contains:

- `scene.usda`: evaluation entry point and lightweight physics override;
- `task_manifest.json`: expanded task roles used for generation;
- `physics_report.json`: source/optimized counts, allowlists, and warnings.
- `validation_report.json`: Isaac Sim schema and Play smoke-test result.

The source scenes remain in `assets/combo_skills_tasks`. Regenerate all outputs with:

```bash
scripts/optimize_all_single_skill_tasks.sh --clean
scripts/validate_all_single_skill_tasks.sh
```

Do not edit generated `scene.usda` files manually. Update
`configs/single_skill_scene_optimization_24.json` and regenerate instead.

The validator is intentionally a scene/physics smoke test. It does not load a
RoboLab controller or claim that a policy has completed the task. A non-zero
validation exit means at least one scene-level invariant still needs review.

Role conventions in the task manifest are explicit. In pick-and-place scenes,
the object being carried is dynamic while the plate, basket, or shelf receiving
it is a static collider. In articulated scenes only the listed door, drawer, or
air-fryer basket remains dynamic; the furniture shell is a fixed kinematic base.

For articulated furniture with non-uniform model-root scale, the generator
moves that scale onto each direct rigid link and compensates link translations.
This avoids an unsupported scale-orientation/shear on rotating doors while
keeping the door dynamic, collidable, joint-driven, and physically pushable.
