# Harness + Qwen3.8 评测说明

## 当前状态

2026-09-22 已停止旧的 ASPIRE A/B 实验控制器、Isaac worker 和本次实验专用的
本地模型池（18881--18884）。停止记录在
outputs/harness_ab_20260922/operator-stop-*.json；这些记录只保存进程树和
PID，不删除结果。

没有停止 Qwen 服务、Molmo/SAM3/GraspNet 或其他用户进程。当前已确认可用的
MTP3 Qwen 是 node1 的 8104/8105：

- 128K 上下文（max_model_len=131072）
- Qwen thinking 开启，Harness reasoning_effort=medium
- 原生思考预算 8192，响应上限 20480
- max_num_seqs=32、max_num_batched_tokens=8192、prefix cache
- MTP3：num_speculative_tokens=3
- temperature 1.0、top_p 0.95、top_k 20、repetition_penalty 1.0

这两个端点是当前“速度优先且仍保留 medium/128K/思考”的首选。普通 FP8
（无 MTP）只用于对照，不建议作为正式 Aspire 主池。

## 本次实际修改

修改集中在 Harness/部署适配层，未修改 Aspire 的 Fix、EvoSearch、候选数、
种子划分、评测器、得分计算或任务逻辑。

1. 接入固定版本 DeepSeek Harness @deepseek-ai/dsh@0.1.5-rc.2，由
   deepseek_harness_agent.py 调用 Harness 原生 Agent create/resume、
   session、工具注册和 compaction；Python 只保留原有工作区工具权限。
2. 保留每个 actor 独立 session、workspace/model/endpoint 绑定和 owner lock，
   防止不同 worker 串上下文。
3. Harness transport 显式保留 controller 的 max_tokens，避免长输入时
   pi-ai 估算器把响应上限错误压成 1；单次 Qwen 请求上限当前为 400 秒，
   自动 HTTP 重试为 0，超时保留 session 供原控制器续接。
4. 长工具结果逐段原样归档，使用 read_tool_output 精确续读；Harness
   compaction 在 128K 窗口约 0.68 处触发，保留最近 16000 token，摘要最多
   8192 token。原始 session 事件仍保留。
5. 新增受工作区权限限制的 copy_file：源文件只能在当前 workspace 内，
   目标只能在 outputs/ 下。模型可以先复制大代码文件，再用 edit_file
   修改差异，避免重复生成上千行未改变代码。
6. 新增模型池配置 configs/harness/qwen_mtp3_node1.json，以及已有的阶段
   启动、恢复、审计和停止脚本。

copy_file 已通过本地权限回归测试；node1 上用真实 8104 Qwen 做了
39,163-byte Python 文件的 Harness 精确复制测试，exact_copy=true，
terminal_reason=completed。这是工具链验证，不是机器人任务成功率或
32-worker 容量验收。

## Harness 是否自动工作

是。启动 Aspire 时只要同时设置以下变量，Controller 会自动选择
deepseek_harness，每个 actor turn 自动进入 Harness；不需要手工为每个
query 单独运行 dsh：

~~~
export PATH=/home/lyt/.nvm/versions/node/v22.23.2/bin:$PATH
export ASPIRE_AGENT_PROVIDER=deepseek_harness
export ASPIRE_DSH_BIN=/home/lyt/.local/share/qwen-harness-20260921/node_modules/.bin/dsh
export ASPIRE_OPENAI_API_KEY=local
export QWEN_MAX_TOKENS=20480
~~~

如果使用模型池，再加：

~~~
export DSH_MODEL_POOL_URL=http://127.0.0.1:18884
export DSH_MODEL_POOL_NAME=aspire
~~~

模型池只负责路由和并发租约；session、上下文、工具和恢复仍由每个
Harness actor 独立管理。

## 推荐启动顺序（node4 控制评测）

先确认 node1 8104/8105 的 /v1/models 返回上面列出的完整 served-model
名称和 max_model_len=131072，再在 node4 启动模型池：

~~~
cd /home/lyt/benchmark_new/My_Project
mkdir -p outputs/qwen_mtp3_pool
/home/lyt/miniconda3/envs/lyt_isaac50/bin/python -m robolab.benchmark.harness_model_pool \
  --config configs/harness/qwen_mtp3_node1.json \
  --port 18884 \
  --events outputs/qwen_mtp3_pool/routing.events.jsonl
~~~

然后每个评测 GPU 启动一个隔离的 8-worker Aspire replica。下面命令只改变
部署位置、输出目录和模型路由；任务控制器仍使用原生流程：

~~~
python scripts/run_node4_harness_stage.py \
  --architecture aspire --node node4 --gpu 2 --workers 8 \
  --task task_01_banana_plate --all-three-tasks \
  --endpoint http://172.31.0.119:8104/v1 \
  --model Qwen3.8-27B-FP8-abB-mtp3-gpu6 \
  --pool-url http://127.0.0.1:18884 --pool-name aspire \
  --output outputs/aspire_mtp3_gpu2
~~~

把 --gpu 和 --output 换成其它空闲评测卡和独立目录即可。启动前脚本会
检查 Isaac 显存、感知服务健康、模型 served name 和 Harness 配置；检查失败
时不会驱逐其他用户进程。

CAP-X 使用同一模型池但保持自己的原始 candidate/code-generation contract：
把 --architecture aspire --pool-name aspire 改为 --architecture capx
--pool-name capx，不要把 Aspire 的 workspace tools 注入 CAP-X。

## 速度和质量结论

当前 A/B 记录显示模型池 pending=0，慢的主因不是排队，而是 Aspire 的长链
Agent turn：中位输入约 54K token，单 turn 会连续发出多个模型请求；普通
FP8 的单请求更容易达到 400 秒。MTP3 的历史 decode 速度约为普通 FP8 的
1.9 倍，且模型请求超时率更低，因此正式部署优先 MTP3。

实测失败主要是超时或产物未写入，不是模型进程 OOM、worker 串 session 或
格式解析崩溃。新增 copy_file 解决的是高频“分析完成但重复重写长文件”
路径；它不会改变任务算法，也不能保证任务成功率。正式 4 GPU × 8 worker
验收仍需在评测卡空闲后重新跑完整任务并记录每个 worker 的超时、产物和
Isaac 结果。

## 不要使用的旧入口

scripts/run_aspire_qwen_layout.py 是早期 native openai_responses 布局，不会
自动接入 DeepSeek Harness。正式 Harness 运行请使用带
ASPIRE_AGENT_PROVIDER=deepseek_harness 的阶段启动器，或按上面的环境变量
直接调用 run_aspire_campaign.py。
