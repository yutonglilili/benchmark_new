# 64K / 32K 上下文对照准备

本目录按原方案日期 20261211 命名；实际准备继续于北京时间 2026-12-12。这里只进行了代码修改和离线 CPU 检查，模型调用为 0，机器人实验为 0。生产默认仍为 131072 容量、104857 压缩阈值；没有把小容量设置成默认。

先完成 A2/A3 稳定性与任务总 token 预算判断，再使用冻结代码、提示、材料和模型路由运行以下上下文对照。每个拟采用的改动都需要基线与候选配对重复，并计入压缩、修复和重复读取的全部成本。

| 臂 | CLI 声明容量 | 压缩阈值 | 对照 |
|---|---:|---:|---|
| R128 | 131072 | 104857 | 当前上下文设置 |
| C64 | 131072 | 65536 | 对 R128，仅提前压缩 |
| C48 | 131072 | 49152 | 64K 容量的同阈值基线 |
| L64 | 65536 | 49152 | 对 C48，仅降低容量 |
| C24 | 131072 | 24576 | 32K 容量的同阈值基线 |
| L32 | 32768 | 24576 | 对 C24，仅降低容量 |

`context_matrix.json` 是准备文件，没有可执行任务队列。L64 不能只与 R128/C64 比较并声称容量单变量收益；L32 也必须补 C24。小容量不会以 P2/W2 必须先取得收益为前提。

## 完整输入入场检查

`scripts/ours/experiments/stagewise_replay.py context-check` 使用真实 `Stages.run` 装配，只在首次 `backend.run` 边界截获，不提交模型任务。它读取原样本、生成临时材料、计入完整 system prompt、workspace instructions、brief（含必要合同）和实际 native tool schemas；不会截断必要合同。报告覆盖 3 个原样本、A1/A2/A3、3 种容量，共 27 次实际装配，展开成 6 臂共 54 行。

明确预留 8192 token 供规划/后续输出与交互，另留 2048 token 供 CLI 封装。容量是入场边界；达到压缩阈值只记录早压缩风险，不能作为容量不适配的理由。现有 `render_brief` 的展示预算不随容量变化；报告比较实际完整输入 SHA，必须保持 `material_fixed_across_capacities=true` 才能解释为单纯容量对照。

没有找到已核验的本地 DeepSeek tokenizer，未下载或调用服务端。默认估算明确标注为 `utf8_bytes_conservative_proxy`，不是实际 token 数。超出容量时记为 `needs_tokenizer_verification`，不认定模型实际装不下；未来可在 `context_admission.tokenizer_json` 中提供本地文件的绝对路径和 SHA256，以收窄估算。

任意本地 tokenizer 不能作为准入证据。即使数值可容纳，尚未核验模型匹配时状态仍为 `needs_tokenizer_model_verification`。只有来源、版本和目标模型对应关系已有可审查证据后，才能显式登记 `model_name`、`model_match_verified=true` 及非空 `verification_evidence`；代码核对声明的模型名与实际 `model.name`，并把声明和 SHA 绑定到检查。`model_match_verified` 是操作者的有证据声明，不是代码自行证明 tokenizer 来源，更不是 CLI 原生读回。单测构造的 WordLevel tokenizer 只用于测试，不是 DeepSeek 准入证据。即使模型匹配已核验，结果仍是带明确封装余量的离线估算。

`native_value=unknown` 保持原义：TOML 与 catalog 写入了指定配置，不等于服务端真实最大长度改变，也不保证所有请求严格小于该容量。CPU 测试已验证 64K/32K 值同时进入 TOML/catalog，且不同容量/阈值使用隔离的会话配置目录。

## 使用边界与记录

离线报告 `context_readiness.json` 不等于可执行 arm 的 `check` 收据；不检查 API 凭据、GPU 或全量原数据清单，也不允许启动实验。完整 `check/run` 仍保留原冻结提交、源内容和运行配置绑定。

未来上下文实验必须在 manifest 显式声明 `context_admission`，并为各臂显式给出两个整数配置。此时入场政策、tokenizer SHA、检查实现源码 SHA 会进入 check/run 绑定，未确认可容纳的初始材料不能启动该新臂。既有 manifest 没有这个字段，其 check/run 身份与行为不改变。

离线报告生成命令：

```bash
/home/lyt/miniconda3/envs/lyt_isaac50/bin/python -B \
  scripts/ours/experiments/stagewise_replay.py context-check \
  --manifest Ours_A2_Lightweight_Experiment_20261211/manifest.json \
  --arm E0 \
  --output Ours_Stage_Stability_Budget_20261211/context_readiness.json
```

这里 E0 只用于读取历史样本和模型配置模板；实际组装使用当前工作区源码，报告明确记录 `implementation_project_root` 与 `runtime_revision`，没有修改任何冻结 E0/E1/E2 工作树。提示或材料代码改动后应重新生成报告。

验证记录：`validation/context_cpu.log`（上下文/回放 17 项 CPU 测试），`validation/context_assembly.log`（零模型实际组装）。文件均为小型文本/JSON，未导出模型私有推理。

## 本次离线状态

最新报告为 54 行，初始材料在 128K、64K、32K 下 SHA 完全一致，未截断。它们都是估算状态，尚无任一上下文臂的真实模型实验结果。

| 臂 | 保守估算可容纳 | 仍需 tokenizer 核验 |
|---|---:|---:|
| R128 | 3 | 6 |
| C64 | 3 | 6 |
| C48 | 3 | 6 |
| L64 | 0 | 9 |
| C24 | 3 | 6 |
| L32 | 0 | 9 |

完整 system、brief 和 schema 共 98,433–159,593 UTF-8 字节；此处字节数不能称为实际 token 数。64K/32K 的全部样本均待 tokenizer 核验，不能把这些 pending 状态写成配置失败或功能不适配。
