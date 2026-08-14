# 数据处理工具

这里存放不参与实时采集循环的离线数据工具。

`export_hdf5_video.py` 从已有 `teleop_data.hdf5` 的图像数据或 sidecar 视频导出指定 episode 的 MP4。

```bash
python tools/data/export_hdf5_video.py \
  --hdf5 output/lift2_teleop/<run>/<task>/teleop_data.hdf5 \
  --episode 0 \
  --image-key quest
```
