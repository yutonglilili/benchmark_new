# GenManip Isaac Sim 6 迁移清单

## 已完成

### 1. 入口脚本接入 Isaac Sim 6 兼容层
- 已在以下入口中注入 `install_legacy_isaacsim_shims()`：
  - `demogen.py`
  - `render.py`
  - `genmanip/core/evaluator/isaac_worker.py`
- 目的：
  - 让原本依赖 `omni.isaac.*` 的旧代码，在 Isaac Sim 6 下优先通过兼容层解析。

### 2. 新增 Isaac Sim 兼容层
- 已新增：
  - `genmanip/utils/isaacsim_compat.py`
  - `genmanip/__init__.py`
- 兼容层当前已覆盖的方向：
  - `World`
  - `Robot`
  - `Franka`
  - `XFormPrim`
  - `RigidPrim`
  - `GeometryPrim`
  - `Articulation`
  - `PhysicsMaterial`
  - `OmniPBR`
  - `VisualCuboid`
  - `Camera`
  - `add_update_semantics`

### 3. 兼容层已从 “view 类” 修正为 “single wrapper 类”
- 已确认 Isaac Sim 6 中：
  - `isaacsim.core.prims.XFormPrim` 是 view
  - GenManip 旧代码实际按 single-prim wrapper 语义使用
- 因此兼容层已改为映射到：
  - `SingleXFormPrim`
  - `SingleRigidPrim`
  - `SingleGeometryPrim`
  - `SingleArticulation`
- 这一步已经修复了此前 `XFormPrim` 无 `.prim` 的不对齐问题。

### 4. 一批直接 Isaac Sim 4 导入已迁移
- 已处理多处脚本中的旧导入，改到 Isaac Sim 6 对应路径或保持走兼容层。
- 已覆盖的范围包括：
  - `demos/example_case/*`
  - `demos/develop/*`
  - `standalone_tools/*`
  - 若干 `assets_process` 脚本

### 5. 安装脚本已去掉 Isaac Sim 4 强绑定
- 已修改 `scripts/install.sh`
- 已移除/弱化：
  - 对 Isaac Sim 4 的 pip 安装假设
  - 对 `torch==2.4.0` 的强制覆盖
- 已改为提示使用本机 Isaac Sim 6 环境：
  - `/home/sim/isaacsim/_build/linux-x86_64/release/setup_conda_env.sh`

### 6. curobo 适配已完成第一轮重构
- 已重写：
  - `genmanip/utils/planner/curobo/base.py`
- 已从旧 API 迁移到当前本地 curobo API：
  - `MotionPlanner`
  - `MotionPlannerCfg`
  - `InverseKinematics`
  - `InverseKinematicsCfg`
  - `JointState`
  - `Pose`
  - `GoalToolPose`
  - `UsdSceneParser`
- 已保留 GenManip 原有对外接口：
  - `update()`
  - `plan()`
  - `ik_single()`
  - `fk_single()`

### 7. 旧 curobo import 已修掉一批
- 已处理：
  - `curobo.types.state -> curobo.types`
  - 缺失的 `curobo.util.trajectory.get_smooth_trajectory`
- 已兼容文件包括：
  - `genmanip/core/robot/dualarm_manip.py`
  - `extensions/skills/default/pick_and_place/pick_and_place.py`
  - `extensions/skills/default/custom_motion/custom_motion.py`

### 8. Python 3.12 dataclass 兼容已修复
- 已修改：
  - `genmanip/utils/pointcloud/utils.py`
- 已将 mutable default 改成 `field(default_factory=...)`

### 9. 依赖补齐已推进
- 已在 Isaac Sim Python 环境中安装过：
  - `mplib`
  - `GenManip/requirements.txt`
  - 本地 `curobo` editable 安装
- 当前不再卡在最初的：
  - `ModuleNotFoundError: isaacsim`
  - `mplib` 缺失
  - 一批旧 curobo import 路径错误

### 10. curobo 旧 schema 兼容层已补到入口
- 已在 `genmanip/utils/planner/curobo/base.py` 中加入统一 sanitize / translate 层
- 当前已兼容的旧字段包括：
  - `use_usd_kinematics`
  - `isaac_usd_path`
  - `usd_path`
  - `usd_robot_root`
  - `usd_flip_joints`
  - `usd_flip_joint_limits`
  - `ee_link`
  - `link_names`
- 已完成的翻译包括：
  - `ee_link -> tool_frames=[ee_link]`
  - `cspace.retract_config -> cspace.default_joint_position`

### 11. Franka collision spheres 缺失已补回退逻辑
- GenManip 老配置引用的 `spheres/franka_mesh.yml` 在当前本地 curobo 包中不存在
- 已在 `genmanip/utils/planner/curobo/base.py` 中加入回退逻辑：
  - 当遇到该旧路径时，自动读取本地 curobo 自带的 Franka 配置中的 `collision_spheres`
- 这样避免了：
  - 复制旧资产文件
  - 手工散改多个机器人 yaml

### 12. 物理场景 GPU broadphase 已改为运行时兼容
- 已修改：
  - `genmanip/utils/usd_utils/physics_utils.py`
- 当前行为：
  - 若任务配置里仍写 `BroadphaseType: GPU`
  - 则在 Isaac Sim 6 下自动降为 `MBP`
- 目的：
  - 避免 PhysX 因 GPU scene 创建/回退导致 scene corruption

### 13. Scene 元信息采集已加入降级路径
- 已修改：
  - `genmanip/core/scene/scene.py`
- 已处理：
  - `collect_meta_infos()` 中的 robot pose / joint state / tcp 采集
- 当前策略：
  - 优先使用原始 articulation 接口
  - 若 tensor view 失效，则对 robot pose 回退到 USD pose 查询
  - joint velocity 回退为零速度

### 14. reset_scene 已加入 articulation view 刷新逻辑
- 已修改：
  - `genmanip/utils/loader/domain_randomization.py`
- 当前策略：
  - 若机器人 articulation tensor view 已失效
  - 先 `world.reset()` 重新绑定 physics view
  - 再恢复 joint positions / velocities / robot pose

### 15. 当前任务已推进到 scene build 与 domain randomization 之后
- `configs/tasks/lyt_first_task.yml` 当前已可推进到：
  - scene initialize
  - robot initialize
  - post initialize
  - reset scene
  - build up scene
  - domain randomization
  - demonstration save dir 生成
- 最近一次运行已打印：
  - `Build up scene and activate/deactivate objects`
  - `Start domain randomization`
  - `Domain randomization finished`
  - `Generated data will be saved to .../saved/demonstrations/lyt_banana_plate/...`

### 16. 自定义任务已能真正跑进 workflow
- 之前命令里写的 `configs/tasks/my_first_task.yml` 本地不存在。
- 已确认仓库存在可用配置：
  - `configs/tasks/lyt_first_task.yml`
- 使用该配置时，程序已经能：
  - 启动 Isaac Sim 6
  - 进入 Demogen workflow
  - 检查到 USD
  - 开始建场景、建机器人、初始化物理

## 当前已定位但未修完

### 1. physics tensor view 仍会在对象删改后失效
- 当前虽然已经能继续跑过 `reset_scene` 和 `domain_randomization`
- 但日志中仍会出现：
  - `prim ... was deleted while being used by a tensor view class`
  - `Simulation view object is invalidated ...`
- 目前我们已经通过降级与重绑让主流程继续往后走，
  但还需要继续确认这些 warning 是否会在后续轨迹生成阶段再次导致硬错误。

### 2. 仍需跑完整个任务，确认最终是否能完整产出 demonstration
- 目前已经确认流程能进入：
  - build up scene
  - domain randomization
  - save dir 生成
- 但还需要继续验证：
  - 规划是否完整执行
  - recorder 是否正常写出
  - 末尾是否还有 Isaac Sim 6 / tensor 相关硬错误

## 下一步待修改

### P0
- 继续把 `lyt_first_task.yml` 从当前的 domain-randomization 阶段跑到完整结束
- 重点确认：
  - demonstration 是否完整写出
  - 末尾是否还有硬错误

### P1
- 若仍出现 tensor view invalidation：
  - 继续定位具体是哪段对象删除/替换触发
  - 视情况补更精确的 reinitialize / refresh 逻辑

### P2
- 若 `lyt_first_task.yml` 跑通：
  - 再验证其他典型 task / robot 组合
  - 确认兼容层不是只对单一 task 有效

### P3
- 收尾整理：
  - 总结最终 Isaac Sim 6 启动方式
  - 总结需要固定的环境变量 / 依赖安装步骤
  - 输出一份最终迁移说明

## 当前建议运行命令

```bash
cd /home/sim/benchmark_lyt/GenManip
/home/sim/isaacsim/_build/linux-x86_64/release/python.sh demogen.py -cfg configs/tasks/lyt_first_task.yml -l
```

## 备注

- 当前主线阻塞已经不再是 Isaac Sim 6 本体，而是 curobo 配置 schema 兼容。
- 这说明迁移方向是对的，后面应该进入“逐步收口剩余接口差异”的阶段，而不是重做整套环境。
