# Experiment output storage

- User preference (2026-10-20): all new experiment outputs belong under `/data-training/lyt/outputs/`, with a descriptive directory per experiment.
- Keep logs, videos, model sessions, simulator caches and scratch on that filesystem. Check framework paths based on `Path.home()` as well as `TMPDIR`.
- For native runs explicitly set `LYT_NAVIGATION_MAP_CACHE_DIR` inside the experiment; the shared seed cache is `/data-training/lyt/outputs/navigation_cache`. Never relocate a cache during evaluation.
- Historical records have been consolidated into `/data-training/lyt/outputs/`. Keep project `outputs/` empty; do not create compatibility symlinks. Update current indexes and defaults when paths change. Never overwrite results or remove unique execution evidence.
- Preserve evaluation protocols and methods when changing storage. Model weights are not experiment records and may remain under `/data-training/lyt/models/`.

# Ours architecture documentation

- User instruction (2026-11-03): `OURS_IMPLEMENTATION_PLAN_new.md` is the sole workspace document for Ours target architecture, method decisions, implementation changes, acceptance status and change history. Update its relevant sections together; do not create competing design, audit or version-summary Markdown documents.
- Ask the user to resolve conflicting method choices. Pending decisions in the canonical document must remain pending until answered; existing implementation, suggested defaults and elapsed time are not decisions.
- Keep complete superseded documents and checksum manifests under `/data-training/lyt/`; do not restore them as competing workspace specifications. Runtime prompt templates remain executable assets and must follow the confirmed method without copying the whole architecture document into agent context.

- 项目内各方法的 token 和费用报告统一引用 [Ours 文档 §1.4](OURS_IMPLEMENTATION_PLAN_new.md#token-cost)。
