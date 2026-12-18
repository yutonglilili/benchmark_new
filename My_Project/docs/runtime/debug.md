# 调试与数据诊断工具

这里的脚本不参与数采、replay、脚本技能执行或模型评测的正式运行链路。仅在定位已有数据或导航产物的问题时，从工程根目录显式调用。

## `inspect_navigation_map.py`

检查离线导航占据栅格 `.npz` 是否符合预期，并输出可视化 PNG 和 JSON 摘要。适用于排查障碍物膨胀、可通行区域、地图边界和分辨率问题。

```bash
python tools/debug/inspect_navigation_map.py \
  --map /data-training/lyt/outputs/<实验名>/navigation_debug/maps/<scene>.npz
```

## `inspect_subtask_status.py`

读取评测 HDF5 中记录的 subtask 状态，并结合相邻的 `env_cfg.json` 显示步骤与仿真时间。适用于排查任务为何失败、哪一个子任务没有完成。

```bash
python tools/debug/inspect_subtask_status.py \
  /data-training/lyt/outputs/<实验名>/<task>/run_0.hdf5 --episode 0
```
