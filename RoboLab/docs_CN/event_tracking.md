# 事件跟踪

`EventTracker` 类用于监控并记录机器人操作任务执行过程中发生的重要事件。它提供了一套统一机制，用于检测异常、失败以及任务执行期间的状态转换。

## 概览

该 tracker 会维护内部状态来检测状态转换，并确保每种事件在一次发生过程中只记录一次。当某个条件解除后（例如夹爪离开桌面），tracker 会重置该事件状态，使其在再次发生时可以重新被记录。

事件以 `(info_string, StatusCode)` 元组形式返回，其中 info 字符串提供人类可读的上下文，status code 用于对事件类型进行分类。

## 被跟踪的事件模式

| 事件 | 描述 |
|-------|-------------|
| **WRONG_OBJECT_GRABBED** | 夹爪抓取了不在目标列表中的物体 |
| **GRIPPER_HIT_TABLE** | 夹爪接触到桌面 |
| **GRIPPER_FULLY_CLOSED** | 夹爪完全闭合但没有抓住物体（可能是抓取失败） |
| **OBJECT_STARTED_MOVING** | 非目标物体从静止状态变为运动状态 |
| **OBJECT_BUMPED** | 物体在发生小位移后停止（小于移动阈值） |
| **OBJECT_MOVED** | 物体在发生明显位移后停止（大于等于移动阈值） |
| **OBJECT_OUT_OF_SCENE** | 物体移动到了定义的工作空间包围盒之外 |
| **OBJECT_TIPPED_OVER** | 应保持直立的物体倒下 |
| **TARGET_OBJECT_DROPPED** | 目标物体已成功抓取，但在搬运过程中被释放 |
| **GRIPPER_HIT_OBJECT** | 夹爪与非目标物体发生碰撞 |
| **MULTIPLE_OBJECTS_GRABBED** | 夹爪同时接触多个物体 |
