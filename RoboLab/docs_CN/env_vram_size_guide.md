# 48 GB 显存 GPU 上每任务 `num_envs` 上限

这是一份报告，记录了每个 RoboLab benchmark 任务在单张 L40 GPU（48GB 显存）上以 headless 模式运行时可使用的最大 `num_envs`。根据 GPU 还被其他应用占用的程度，你可以把本指南作为 48GB 显存 RTX GPU 上 `--num-envs` 的**上界**参考。

## 摘要

## 每任务上限（每个分组内按字母排序）

### `num_envs = 100`（31 个任务）

- `BagelsOnPlateTask`
- `BananaInBowlTask`
- `BananaOnPlateTask`
- `BananaThenRubiksCubeTask`
- `BlockStackingOrderAgnosticTask`
- `BlockStackingSpecifiedOrderTask`
- `BowlInBinTask`
- `BowlStackingLeftOnRightTask`
- `BowlStackingRightOnLeftTask`
- `ButterAboveRaisinTask`
- `ClampInRightBinTask`
- `FoodPacking1BoxesTask`
- `FoodPacking1CansTask`
- `LargerObjectRaisinBoxInBinTask`
- `MustardAboveRaisinTask`
- `MustardInLeftBinTask`
- `MustardInRightBinTask`
- `NonHammerToolsInRightBinTask`
- `RedDishesInBinTask`
- `RedItemsInBinTask`
- `RubiksCubeAndBananaTask`
- `RubiksCubeBehindBowlTask`
- `RubiksCubeInFrontOfBowlTask`
- `RubiksCubeLeftOfBowlTask`
- `RubiksCubeOrBananaTask`
- `RubiksCubeRightOfBowlTask`
- `RubiksCubeThenBananaTask`
- `SauceBottlesCrateTask`
- `SmallerObjectButterInBinTask`
- `Stack3RubiksCubeTask`
- `ToolOrganizationTask`

### `num_envs = 90`（20 个任务）

- `AnimalsInBinTask`
- `BlocksInBinTask`
- `CleanUpToysTask`
- `CubesAndBlocksInBinTask`
- `GreenSpoonsInPotTask`
- `HammersInLeftBinTask`
- `PickUpBluePitcherTask`
- `PickUpGreenObjectTask`
- `PutBowlOnShelfTopTask`
- `PutMugsOnShelfTask`
- `PutTwoMugsOnShelfTask`
- `RecycleCartonTask`
- `RecycleCartonsVerticalCrateTask`
- `RubiksCubeTask`
- `RubiksCubesInBinTask`
- `StackYellowOnRedTask`
- `TakeMugsOffOfShelfTask`
- `ToolOrganizationBothTask`
- `UnstackRubiksCubeTask`
- `YellowAndWhiteObjectsInBinTask`

### `num_envs = 80`（42 个任务）

- `BananasInBinOneMoreTask`
- `BananasInBinThreeTotalTask`
- `BananasInCrateTask`
- `BananasOutOfBinTask`
- `BigPumpkinInBinTask`
- `BlackItemsInBinTask`
- `ClearOrganicObjectsTask`
- `ClutterPlasticTask`
- `ClutterPumpkinTask`
- `CookingClearPlateTask`
- `CookingPickPastaToolTask`
- `DishesInBinTask`
- `ElectronicsInBinTask`
- `FruitsMovingOrangeOrLimeTask`
- `FruitsMovingTask`
- `FruitsOnionTask`
- `FruitsOnionToPlateTask`
- `GrabABagelTask`
- `GrabAFruitTask`
- `KeyboardOutOfBinTask`
- `MarkerInMugTask`
- `MouseOnKeyboardTask`
- `MoveBananaToBagelPlateTask`
- `PhoneOrRemoteInBinTask`
- `PickDrillTask`
- `PickGlassesTask`
- `PickOrangeObjectTask`
- `ReorientAllMugsTask`
- `ReorientRedMugTask`
- `ReorientWhiteMugsTask`
- `SmallPumpkinInBinTask`
- `SmartphoneInBinTask`
- `SpoonInMugTask`
- `SpoonsInPotTask`
- `StackWhiteMugsTask`
- `TakeMeasuringSpoonOutTask`
- `TakeSpatulaOffShelfTask`
- `ToyInBinTask`
- `UtensilsInMugTask`
- `WhiteMugInCenterOfTableTask`
- `WhiteMugsInBinTask`
- `YogurtInBowlTask`

### `num_envs = 70`（26 个任务）

- `AppleAndYogurtInBowlTask`
- `BBQSauceInBinTask`
- `CannedFoodInBinTask`
- `CoffeePotInBinTask`
- `CondimentsInBinTask`
- `FoodPacking2BoxesTask`
- `FoodPacking2CansTask`
- `FoodPacking3BoxesTask`
- `FoodPacking3CansTask`
- `FoodPackingByColorTask`
- `FruitsGreenLimesOnPlateTask`
- `FruitsOnPlate3Task`
- `FruitsOrangesOnPlateTask`
- `JugsOnShelfTask`
- `OneBottleInSquarePailTask`
- `OneBottleOnShelfTask`
- `PinkSpoonInPotTask`
- `PlasticBottlesInSquarePailTask`
- `RecycleCartonsOnBoxTask`
- `ReorientJugTask`
- `ThrowAwayAppleTask`
- `ThrowAwaySnacksTask`
- `ToolsPickingAllHammersTask`
- `ToolsPickingDrillTask`
- `ToolsPickingHammerTask`
- `WoodSpatulaToBowlTask`

### `num_envs = 60`（1 个任务）

- `FruitsOnPlateTask`

## 测量方法

monitor regex 从每个 job 日志尾部扫描并识别以下 OOM 特征：

- `out of memory`、`OOMKilled`、`cudaErrorOutOfMemory`、`CUDA error: out of memory`（标准）
- `Warp CUDA error: Failed to get driver entry point.*cuDeviceGetUuid`（Warp 初始化 OOM，不透明）
- `ERROR_OUT_OF_DEVICE_MEMORY`、`vkAllocateMemory failed`、`Out of GPU memory allocating resource`、`Failed to execute RenderGraph`、`HydraEngine::render failed`（Vulkan render-graph 静默挂起）
- `omni.physx.tensors.*CUDA error: an illegal memory access`（高 env 数下 PhysX tensor 损坏）
- `PhysX error: GPU.*Kernel fail to launch`（PhysX narrow-phase kernel launch failure）

## 什么时候参考本指南

- 在 L40 上设置 `--num-envs` 时 — 选择每任务上限。
- 为同一 workflow 中的一**批**任务确定规模时 — 使用该批任务中 `ceiling` 的最小值。
- 在不同 GPU 上运行同一任务时 — 这些数值是 L40 专用的。
