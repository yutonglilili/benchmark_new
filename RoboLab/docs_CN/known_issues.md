# 已知问题

## 非 headless 模式下环境反复重载会导致 GPU 显存泄漏

当运行时**不使用** `--headless`，也就是启用 GUI 视口时，每次创建并销毁环境，GPU 显存占用都会增长。循环加载足够多的场景后，最终会导致显存不足崩溃。

**根本原因：** 在 GUI 模式下，Omniverse Kit 视口会创建 Hydra render product 以及相关 GPU 纹理，用于显示场景。调用 `env.close()` 时，IsaacLab 会清理 `SimulationContext` 单例并删除 `ViewportCameraController`，但**底层 Kit 视口及其 Hydra render product 会在 stage 重载之间继续存在**。后续每次调用 `create_env()` 都会触发 `omni.usd.get_context().new_stage()`，从而为视口分配新的 Hydra scene delegate 和 GPU 侧纹理，但旧资源没有被完整释放。这是 IsaacLab 2.2.0 / Omniverse Kit 的问题：视口生命周期没有和 `SimulationContext` 生命周期绑定。

在 headless 模式下，不会创建视口 context 和窗口（`_viewport_context = None`，`_viewport_window = None`），因此不存在会泄漏的视口 render product。

**规避方法：** 当运行会循环创建大量环境的多任务评测时，始终使用 `--headless`。如果调试时需要 GUI，请把运行场景数量限制在较小范围内（通常少于 10 个，具体取决于 GPU 显存和相机分辨率）。

## 渲染伪影

创建并加载新环境时，上一场景的伪影可能会残留并缓慢消失。这是 IsaacLab/RTX 问题。请参考 IsaacLab/Sim 来源中相应的 bug 报告。

使用 [Isaac Sim/Lab 推荐 GPU](https://docs.isaacsim.omniverse.nvidia.com/5.1.0/installation/requirements.html) 时，这种现象很少观察到。

3090 上的一次示例运行：
<video src="https://github.com/user-attachments/assets/beb3ef86-9c57-454a-bc6c-48e75390fd12" controls width="800"></video>
