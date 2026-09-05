# Remote perception services

`services_remote_models.yaml` treats SAM3, Molmo, and ContactGraspNet as
`external` services. The Isaac Sim host therefore starts no model server and
only sends encoded RGB/depth/mask requests over HTTP.

Set all endpoints before launching a campaign:

```bash
export SAM3_BASE_URL=http://REMOTE_HOST:8114
export MOLMO_BASE_URL=http://REMOTE_HOST:8123/v1
export CONTACT_GRASPNET_BASE_URL=http://REMOTE_HOST:8115
export ASPIRE_SERVICE_CONFIG=/home/lyt/benchmark_new/My_Project/configs/agent_tools/services_remote_models.yaml
```

The endpoints must expose the project service protocol and return matching
`protocol_version` and `model_revision` values from their health routes. The
localhost values in the YAML are compatibility fallbacks only; they do not
start local services because all three entries are `external`.

On the remote GPU host, from the same project checkout, start SAM3 with:

```bash
bash scripts/start_remote_sam3.sh
```

Or start it from the Isaac host through SSH:

```bash
bash scripts/start_remote_sam3_ssh.sh
```

The remote script binds SAM3 to `0.0.0.0:8114`. Ensure the remote firewall
allows TCP 8114 from the Isaac host. The existing remote Molmo and
ContactGraspNet ports are taken from `.env` (`MOLMO_PORT` and
`CONTACT_GRASPNET_PORT`).
