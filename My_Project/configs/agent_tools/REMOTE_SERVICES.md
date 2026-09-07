# Remote perception services

`services_remote_models.yaml` treats SAM3, Molmo, and ContactGraspNet as
`external` services. The Isaac Sim host therefore starts no model server and
only sends encoded RGB/depth/mask requests over HTTP.

The default topology follows `QUICK_START.md`: SAM3 is contacted directly on
the remote host, while Molmo and Contact-GraspNet use localhost SSH tunnels.
The loader derives these endpoints from `REMOTE_HOST` and the three port
variables. Explicit `*_BASE_URL` values override the defaults:

```bash
export SAM3_BASE_URL=http://REMOTE_HOST:8114
export MOLMO_BASE_URL=http://127.0.0.1:8123/v1
export CONTACT_GRASPNET_BASE_URL=http://127.0.0.1:8115
export ASPIRE_SERVICE_CONFIG=/home/lyt/benchmark_new/My_Project/configs/agent_tools/services_remote_models.yaml
```

The endpoints must expose the project service protocol and return matching
`protocol_version` and `model_revision` values from their health routes. The
localhost endpoints do not start services because all three entries are
`external`; `scripts/start_ssh_tunnels.sh` must remain running.

On the remote GPU host, from the same project checkout, start SAM3 with:

```bash
bash scripts/setup_remote_environment.sh lyt_remote_models
conda activate lyt_remote_models
export HF_HOME=/data/lyt/huggingface
bash scripts/download_models.sh --role remote
bash scripts/start_remote_sam3.sh
```

The setup and download commands are first-install/update steps; only the final
start command is needed after a normal reboot. `setup_remote_environment.sh`
installs the project-local SAM3 package into `lyt_remote_models` and pins the
`setuptools<81` compatibility required by its model builder.

Or start it from the Isaac host through SSH:

```bash
bash scripts/start_remote_sam3_ssh.sh
```

The remote script binds SAM3 to `0.0.0.0:8114`. Ensure the remote firewall
allows TCP 8114 from the Isaac host. The existing remote Molmo and
ContactGraspNet ports are taken from `.env` (`MOLMO_PORT` and
`CONTACT_GRASPNET_PORT`).
