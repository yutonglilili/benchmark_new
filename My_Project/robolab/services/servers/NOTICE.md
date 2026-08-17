# Model server dependency notice

The My_Project SAM3, Contact-GraspNet, and Molmo server entry points, HTTP
contracts, health checks, and process lifecycle are project-owned.

The inference implementations and checkpoints remain third-party dependencies:

- SAM3 is loaded from the installed `sam3` package under its upstream license.
- Contact-GraspNet is loaded from the project vendored
  `third_party/contact_graspnet_pytorch` checkout. The project server imports
  the upstream package directly and does not import agent-framework modules or
  launch scripts. Its upstream license files remain in that vendor directory.
- Molmo inference is provided by an external OpenAI-compatible runtime such as
  vLLM. `molmo_gateway.py` owns the project protocol and semantic health
  endpoint while proxying model requests to that runtime.

The Contact-GraspNet checkout has one project-owned location; there is no
second copy under an agent adapter.
