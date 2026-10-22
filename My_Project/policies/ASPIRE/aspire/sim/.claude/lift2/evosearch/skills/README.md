# Lift2 EvoSearch Companion Skills

These files adapt the original LIBERO EvoSearch candidate mechanics to the
task-selected project Tool API. They do not define a second robot API or a
project-owned search algorithm.

- `evosearch-iteration.md`: population, evaluation, evidence analysis,
  survivor, iteration, selection, and isolation rules.
- `trace-diagnosis.md`: project Agent Evidence signals used to test hypotheses.
- `development-replay.md`: Evo-only replay/REPL commands, published with the live execution service; Fix receives recorded-evidence guidance only.
- `motion-efficiency.md`: upstream motion-call budget and anti-patterns adapted
  to synchronous project Lift2 Tools.
- `push-contact-tasks.md`: approach corridor, contact geometry, blocking, and
  structural reconfiguration for non-prehensile tasks.
- `wrist-rotation-blocking.md`: Lift2-safe arm-configuration alternatives for
  IK-success/execution-blocked failures; it deliberately removes Franka joint
  indexing.
