# Lift2 Generated-Code API Reference

The exact API is task-specific. It is the ordered selection declared by the
task's `agent_tools` field and resolved through the project registry. The
canonical name, Python signature, summary, privilege metadata, service
requirements, and lifecycle rules come from `robolab/agent_tools`.

At runtime, the adapter renders documentation from the selected
`BoundToolPool.specs` and injects the corresponding bound callables. It does
not maintain a second list of signatures.

Generated code may use:

- the documented project functions;
- ordinary installed Python libraries imported by the program;
- `INPUTS`, `obs`, and `RESULT` supplied by ASPIRE's native code executor.

Generated code may not use:

- `env`, `APIS`, `_backend`, `low_level_env`, Isaac/RoboLab scene objects, or
  direct joint/action methods;
- original ASPIRE Franka/R1Pro/LIBERO/Robosuite/BEHAVIOR APIs;
- task success predicates, simulator ground truth, or service clients except
  through a selected project tool.

`agent_tool_manifest.json` is the run-local record of selected tool contracts,
implementation hashes, required services, and model revisions. Treat calls
after episode termination according to the project tool lifecycle: robot-motion
tools fail closed after termination.
