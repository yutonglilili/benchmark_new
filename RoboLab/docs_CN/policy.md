# 评测新的 Policy

本指南介绍如何用你自己的 policy 评测 RoboLab benchmark。你**不需要** fork 或修改 RoboLab；所有内容都可以放在你自己的独立仓库中，并将 `robolab` 作为依赖导入。

RoboLab 使用**服务端-客户端架构**：你的模型作为独立 server 运行（任意框架、任意 GPU），仿真器内部的轻量 inference client 发送观测并接收动作。

**前置条件：** 运行评测前需要已经注册好的 environments。对于使用 joint-position actions 的 DROID，RoboLab 提供了可直接使用的内置注册。如果你需要自定义观测、不同机器人或不同仿真参数，请先阅读 [Environment Registration](environment_registration.md) 指南。

## 你的仓库结构

```text
my_policy_eval/
  my_policy/
    __init__.py
    inference_client.py        # Your inference client (Step 1)
  run_eval.py                  # Your evaluation script (Step 2)
  requirements.txt             # includes robolab as a dependency
```

## Step 1：实现 Inference Client

继承 `robolab.eval.InferenceClient`。基类提供控制循环（`infer`、`reset`、chunking、多 env bookkeeping）；子类只需实现四个很窄的 hooks：

```python
# my_policy/inference_client.py

import numpy as np
from robolab.eval import InferenceClient


class MyPolicyClient(InferenceClient):
    open_loop_horizon = 8  # how many actions to consume per server query

    def __init__(self, remote_host: str = "localhost", remote_port: int = 8000) -> None:
        super().__init__()
        # Connect to your model server
        ...

    # --- required hooks ---------------------------------------------------

    def _extract_observation(self, raw_obs, *, env_id=0) -> dict:
        # For the default DROID registration, raw_obs contains:
        #   raw_obs["image_obs"]["over_shoulder_left_camera"]    - (N, H, W, 3) torch tensor, uint8
        #   raw_obs["image_obs"]["wrist_cam"]       - (N, H, W, 3) torch tensor, uint8
        #   raw_obs["proprio_obs"]["arm_joint_pos"] - (N, 7) torch tensor, float32
        #   raw_obs["proprio_obs"]["gripper_pos"]   - (N, 1) torch tensor, float32
        return {
            "image":    raw_obs["image_obs"]["over_shoulder_left_camera"][env_id].cpu().numpy(),
            "joint_pos": raw_obs["proprio_obs"]["arm_joint_pos"][env_id].cpu().numpy(),
        }

    def _pack_request(self, extracted_obs, instruction):
        # Whatever wire format your server expects
        return {"image": extracted_obs["image"], "prompt": instruction}

    def _query_server(self, request):
        return self.client.infer(request)

    def _unpack_response(self, response) -> np.ndarray:
        # Must return a (horizon, action_dim) array; base handles the rest.
        return np.asarray(response["actions"])

    # --- optional hooks (defaults are identity / None) -------------------

    def _postprocess_chunk(self, chunk):
        # Binarize gripper, pad 7->8, flip sign, etc.
        return chunk

    def _build_visualization(self, extracted_obs):
        return extracted_obs["image"]
```

**关键契约：**

- `_extract_observation` + `_pack_request` 将仓库特定的观测整理与后端特定的传输格式分开。ABC 默认的 `infer()` 会把它们串起来：extract → pack → query → unpack → postprocess → cache chunk → step one action。
- `infer()` 返回的 action dict 包含 `"action"`（numpy array，通常是 8 维：7 个关节 + 1 个夹爪）和 `"viz"`（用于实时显示窗口的图像，或 `None`）。
- `reset(env_id=...)` 会清除每个 episode 的状态。只有当你的 server 需要 session 通知时才需要 override；否则基类默认实现就足够。

完整可运行示例见 [existing clients](#existing-clients-as-reference)。

## Step 2：编写评测脚本并运行

完整评测脚本模板、CLI 参考和运行说明见 [Running Environments](environment_run.md#writing-an-evaluation-script)。

简要流程：

1. **将 robolab 安装为依赖：**

   ```bash
   cd /path/to/robolab && uv pip install -e .
   ```

2. **安装你的 package**，使其模块可以被 import：

   ```bash
   cd /path/to/my_policy_eval && uv pip install -e .
   ```

3. **启动你的模型 server**（在单独终端中）：

   ```bash
   python -m my_model.serve --checkpoint /path/to/model --port 8000
   ```

4. **运行评测：**

   ```bash
   # Run on all benchmark tasks
   python run_eval.py --headless

   # Run on a specific task
   python run_eval.py --task BananaInBowlTask

   # Run on a tag of tasks
   python run_eval.py --tag pick_place

   # Run multiple runs with parallel envs (total episodes = num_runs * num_envs)
   python run_eval.py --headless --num-runs 5 --num_envs 2

   # Custom server address
   python run_eval.py --remote-host 10.0.0.1 --remote-port 5555
   ```

5. **查看结果**：结果保存在 `output/<timestamp>_my_policy/`。汇总工具见 [Analysis and Results Parsing](analysis.md)。

## 可参考的现有 Clients

server 设置说明见 [Inference Clients](../policies/README.md)。
