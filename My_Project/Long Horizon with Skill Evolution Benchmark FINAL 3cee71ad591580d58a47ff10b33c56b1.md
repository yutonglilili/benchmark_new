# Long Horizon with Skill Evolution Benchmark FINAL

# Long Horizon with Skill Evolution Benchmark 最终实施版

## 12 个单 Skill + 4 个多 Skill + 9 个 Frozen Test

## 1. 总体结构

| 阶段 | 任务数 | Skill Library | 场景 |
| --- | --- | --- | --- |
| Stage 1：Atomic Skill Evolution | 12 | 可更新 | 仅训练房型 F1-A / F1-B |
| Stage 2：Multi-Skill Evolution | 4 | 可更新 | 仅训练房型 F1-A / F1-B |
| Stage 3：Frozen Test | 9 | 冻结，不可更新 | 仅全新房型 F2-A/B、F3-A/B |
| **总计** | **25** |  |  |

核心 Skill：

1. **Pick & Place**
2. **Drawer / Prismatic Pull & Push**
3. **Door Open & Close**
4. **Navigation**

---

## 2. 场景划分

| Scene ID | 用途 |
| --- | --- |
| F1-A | Evolution：训练房型1，固定大型家具布局A |
| F1-B | Evolution：训练房型1，固定大型家具布局B |
| F2-A | Frozen Test：全新房型2，固定大型家具布局A |
| F2-B | Frozen Test：全新房型2，固定大型家具布局B |
| F3-A | Frozen Test：全新房型3，固定大型家具布局A |
| F3-B | Frozen Test：全新房型3，固定大型家具布局B |

规则：

- 大型家具位置固定。
- 桌高跟随真实桌子/家具资产，不单独随机高度。
- F2/F3 不允许在前16个 Evolution 任务中出现。
- 每个任务绑定固定资产。
- seed 不随机资产型号。

---

## 3. 固定资产登记表

### Evolution 资产

| ID | 类型 | 预定用途 | 最终 Asset Name / Path |
| --- | --- | --- | --- |
| O01 | 可抓物体 | 白色马克杯 | 待填写 |
| O02 | 可抓物体 | 可乐罐 | 待填写 |
| O03 | 可抓物体 | 香蕉 | 待填写 |
| O04 | 可抓物体 | 牛奶盒 | 待填写 |
| O05 | 可抓物体 | 规则瓶状刚体 | 待填写 |
| O06 | 可抓物体 | 其他简单刚体 | 待填写 |
| C01 | 开放目标区域 | 浅托盘 | 待填写 |
| C02 | 开放目标区域 | 开放箱 | 待填写 |
| C03 | 开放目标区域 | 开放柜 / cubby | 待填写 |
| C04 | 开放目标区域 | 小台子 / 小架子 | 待填写 |
| D01 | Prismatic资产 | 小抽屉A | 待填写 |
| D02 | Prismatic资产 | 小抽屉B | 待填写 |
| D03 | Prismatic资产 | 空气炸锅抽拉篮 / 抽拉仓 | 待填写 |
| H01 | Door资产 | 微波炉 | 待填写 |
| H02 | Door资产 | 单门柜 | 待填写 |
| H03 | Door资产 | 冰箱 | 待填写 |

### Frozen Test 资产

| ID | 类型 | 预定用途 | 最终 Asset Name / Path |
| --- | --- | --- | --- |
| O07 | 可抓物体 | Held-out物体1 | 待填写 |
| O08 | 可抓物体 | Held-out物体2 | 待填写 |
| O09 | 可抓物体 | Held-out物体3 | 待填写 |
| O10 | 可抓物体 | Held-out物体4 | 待填写 |
| C05 | 开放目标区域 | Held-out开放箱/柜 | 待填写 |
| C06 | 开放目标区域 | Held-out小架子/小台子 | 待填写 |
| D04 | Prismatic资产 | Held-out抽屉 | 待填写 |
| D05 | Prismatic资产 | Held-out空气炸锅/抽拉资产 | 待填写 |
| H04 | Door资产 | Held-out微波炉/柜门 | 待填写 |
| H05 | Door资产 | Held-out冰箱/柜门 | 待填写 |

---

## 4. Seed 随机化

| 随机项 | 设置 |
| --- | --- |
| 小物体位置 | 工作面6区：左前/中前/右前/左后/中后/右后；区内 X/Y ±3 cm |
| 小物体朝向 | 0°/90°/180°/270°，每档 ±10° jitter |
| Drawer/Door位置 | 左/中/右；区域内 X/Y ±3 cm |
| Drawer/Door朝向 | -15° / 0° / +15° |
| 光照 | 3 preset：0.8× / 1.0× / 1.2× |
| Open任务初始开度 | 0–5% |
| Close任务初始开度 | 35% / 60% / 85% |
| Navigation机器人初始位置 | 任务允许区域内随机 |
| Navigation机器人初始朝向 | 4个基础朝向 + ±10° jitter |

---

## 5. Stage 1：12 个单 Skill Evolution

### Pick & Place ×3

| ID | 场景 | 固定资产 | 完整任务 | Skill | Seed随机项 | 数量 | 设计目的 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| P1 | F1-A/B指定桌面 | O01 马克杯 + C04 小台子 | 抓起 O01，放到 C04 指定区域 | Pick & Place | O01位置/朝向、光照 | 12 Evolution + 6 Validation | 开放空间基础抓放 |
| P2 | F1-A/B指定桌面 | O02 可乐罐 + C02 开放箱 | 从 C02 中抓出 O02，放到桌面目标区 | Pick & Place | O02位置/朝向、C02位置、光照 | 12+6 | 受限空间 Pick |
| P3 | F1-A/B指定桌面 | O03 香蕉 + C03 开放柜/cubby | 抓起 O03，放入 C03 内部目标区域 | Pick & Place | O03位置/朝向、C03位置、光照 | 12+6 | 带碰撞约束的 Place |

### Drawer / Prismatic ×3

| ID | 场景 | 固定资产 | 完整任务 | Skill | Seed随机项 | 数量 | 设计目的 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| D1 | F1-A/B指定桌面 | D01 小抽屉A | 将关闭的 D01 拉开至 ≥80% | Drawer/Prismatic Open | D01位置/朝向、光照 | 12+6 | 学习基础 Pull |
| D2 | F1-A/B指定桌面 | D02 小抽屉B | 将打开的 D02 推回至 ≤10% | Drawer/Prismatic Close | D02位置/朝向、开度、光照 | 12+6 | 学习基础 Push/Close |
| D3 | F1-A/B指定桌面 | D03 空气炸锅抽拉篮 | 根据指令仅执行拉开或推回 | Prismatic Open 或 Close | D03位置/朝向、开度、光照 | 12+6 | 从抽屉迁移到不同 Prismatic 资产 |

### Door Open & Close ×3

| ID | 场景 | 固定资产 | 完整任务 | Skill | Seed随机项 | 数量 | 设计目的 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| H1 | F1-A/B | H01 微波炉 | 将关闭的微波炉门打开至 ≥80% | Door Open | H01位置/朝向、光照 | 12+6 | 学习基础 Door Open |
| H2 | F1-A/B | H02 单门柜 | 将已经打开的柜门关闭至 ≤10% | Door Close | H02位置/朝向、开度、光照 | 12+6 | 学习基础 Door Close |
| H3 | F1-A/B | H03 冰箱 | 根据指令仅执行打开或关闭冰箱门 | Door Open 或 Close | H03位置/朝向、开度、光照 | 12+6 | Door Skill 跨微波炉/柜子/冰箱泛化 |

### Navigation ×3

| ID | 场景 | 固定目标 | 完整任务 | Skill | Seed随机项 | 数量 | 设计目的 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| N1 | F1-A/B单房间 | NAV01 | 从房间内随机起点导航到同一房间指定工作台前 | Navigation | 起点位置、起始朝向、光照 | 12+6 | 基础短距离导航 |
| N2 | F1-A/B单房间 | NAV02 | 从房间一侧导航到另一侧工作区，绕开固定大型家具 | Navigation | 起点位置、起始朝向、光照 | 12+6 | 单房间家具布局导航 |
| N3 | F1-A/B多房间 | NAV03 | 从随机房间起点导航到指定另一房间的工作台前 | Navigation | 起始房间、起点位置、起始朝向、光照 | 12+6 | 跨房间 Navigation |

---

## 6. Stage 2：4 个 Multi-Skill Evolution

| ID | 场景 | 固定资产 | 完整任务 | Skill 链 | Seed随机项 | 数量 | 设计目的 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| C1 | F1-A/B单工作区 | D01 + O04 牛奶盒 + C01 托盘 | 打开抽屉 → 抓取牛奶盒 → 关闭抽屉 → 放入托盘 | Drawer Open → Pick → Drawer Close → Place | D01位置/朝向、O04位置/朝向、C01位置、光照 | 8 Evolution + 6 Validation | 局部 Drawer + PickPlace 连续调用 |
| C2 | F1-A/B单工作区 | H01 微波炉 + O01 马克杯 + C03 开放柜 | 打开微波炉 → 取马克杯 → 关闭微波炉 → 放入开放柜 | Door Open → Pick → Door Close → Place | H01位置/朝向、O01位置/朝向、C03位置、光照 | 8+6 | 局部 Door + PickPlace 连续调用 |
| C3 | F1-A/B同房两工作区 | D03 空气炸锅 + O05 + H02 柜门 | 工作区A拉开空气炸锅 → 取 O05 → 推回 → 移动到工作区B → 打开柜门 → 放入 → 关闭柜门 | Prismatic Open → Pick → Prismatic Close → Local Navigation → Door Open → Place → Door Close | D03/H02位置朝向、O05位置朝向、光照 | 8+6 | 同房间跨工作区多 Skill 组合 |
| C4 | F1-A/B跨房间 | H03 冰箱 + O04 牛奶盒 + D02 抽屉 | 房间A打开冰箱 → 取牛奶盒 → 关闭冰箱 → 导航到房间B → 打开抽屉 → 放入 → 关闭抽屉 | Door Open → Pick → Door Close → Cross-room Navigation → Drawer Open → Place → Drawer Close | H03/D02位置朝向、O04位置朝向、起始朝向、光照 | 8+6 | Evolution阶段最终长程 Skill Composition |

---

## 7. Stage 3：9 个 Frozen Test

完成 C4 后冻结 Skill Library。

每个任务：

- 24 Test Seeds
- F2-A：6
- F2-B：6
- F3-A：6
- F3-B：6

### 单 Skill / 基础泛化 ×4

| ID | 场景 | 固定资产/目标 | 完整任务 | Skill 链 | Seed随机项 | 数量 | 设计目的 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| T1 | F2/F3 | O07 + C05 | 抓 O07，放入全新开放箱/柜 C05 | Pick & Place | O07位置/朝向、C05位置、光照 | 24 | 新场景+新物体 PickPlace |
| T2 | F2/F3 | D04 Held-out抽屉 | 根据指令打开或关闭 D04 | Drawer/Prismatic Open 或 Close | D04位置/朝向、开度、光照 | 24 | 未见 Drawer Skill 泛化 |
| T3 | F2/F3 | H04 Held-out门类资产 | 根据指令打开或关闭 H04 | Door Open 或 Close | H04位置/朝向、开度、光照 | 24 | 未见 Door Skill 泛化 |
| T4 | F2/F3 | NAV04 | 从随机起点导航到新房型指定工作台前 | Navigation | 起点位置、起始朝向、光照 | 24 | 未见房型 Navigation 泛化 |

### 单房间组合 ×2

| ID | 场景 | 固定资产 | 完整任务 | Skill 链 | Seed随机项 | 数量 | 设计目的 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| T5 | F2/F3同房两工作区 | D05 Held-out Prismatic + O08 + C06小架子 | 拉开 D05 → 取 O08 → 关闭 → 导航到另一工作区 → 放到 C06 | Prismatic Open → Pick → Prismatic Close → Local Navigation → Place | D05位置/朝向、O08位置/朝向、起始朝向、光照 | 24 | 未见 Prismatic + Pick + Navigation |
| T6 | F2/F3同房两工作区 | H05 Held-out Door + O09 + C05 | 打开 H05 → 取 O09 → 关闭 → 导航到另一工作区 → 放入 C05 | Door Open → Pick → Door Close → Local Navigation → Place | H05位置/朝向、O09位置/朝向、起始朝向、光照 | 24 | 未见 Door + Pick + Navigation |

### 跨房间最终长程 ×3

| ID | 场景 | 固定资产 | 完整任务 | Skill 链 | Seed随机项 | 数量 | 设计目的 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| T7 | F2/F3跨房 | D04 + O10 + C06 | 房间A打开新抽屉 → 取 O10 → 关闭 → 导航到房间B → 放到小架子 C06 | Drawer Open → Pick → Drawer Close → Cross-room Navigation → Place | D04位置/朝向、O10位置/朝向、起始朝向、光照 | 24 | 跨房 Drawer Transfer |
| T8 | F2/F3跨房 | H04 + O07 + D05 | 房间A打开新 Door → 取 O07 → 关闭 → 导航到房间B → 打开新 Prismatic → 放入 → 关闭 | Door Open → Pick → Door Close → Cross-room Navigation → Prismatic Open → Place → Prismatic Close | H04/D05位置朝向、O07位置朝向、起始朝向、光照 | 24 | 跨房 Door + Prismatic 新组合 |
| T9 | F2/F3多房间 | D04 + O08 + H05 + O09 + C05 | 房间A从 D04 取 O08 → 导航房间B → 从 H05 取 O09 → 导航房间C → 将两个物体放入 C05 | Drawer Open → Pick A → Drawer Close → Navigation → Door Open → Pick B → Door Close → Navigation → Place A → Place B | D04/H05位置朝向、O08/O09位置朝向、起始房间/朝向、光照 | 24 | 最终未见场景、未见资产、Navigation + Manipulation 综合测试 |

---

## 8. Seed / Trial 数量

### Stage 1：12 个 Atomic

- 每任务：12 Evolution + 6 Validation
- Evolution：12 × 12 = **144**
- Validation：12 × 6 = **72**
- 合计：**216 trials**

### Stage 2：4 个 Composition

- 每任务：8 Evolution + 6 Validation
- Evolution：4 × 8 = **32**
- Validation：4 × 6 = **24**
- 合计：**56 trials**

### Stage 3：9 个 Frozen

- 每任务：24 Test Seeds
- 合计：**216 trials**

---

## 9. 正式三种方法实验量

| 方法 | Evolution | Validation / Evaluation | Frozen Test | 总 Trials |
| --- | --- | --- | --- | --- |
| CaP-X | 0 | 前16任务每任务6次 = 96 | 216 | **312** |
| ASPIRE | 176 | 96 | 216 | **488** |
| Ours-Final | 176 | 96 | 216 | **488** |
| **正式总计** | **352** | **288** | **648** | **1288** |

正式 Trial：

- timeout：1000 s
- 最大 code generation / regeneration：10 次

---

## 10. Ours 一周开发迭代

7 天 × 每天 3 版 = **21 版**。

每版 Fast Dev：

- P3 ×2
- D3 ×2
- H3 ×2
- N3 ×2
- C3 ×2
- C4 ×2

共：

- 12 trials/version
- 21 × 12 = **252 trials**

每天最佳版额外：

- 12 Mini-Evolution trials
- 7 × 12 = **84 trials**

Ours 开发阶段总计：

- **336 trials**

---

## 11. 项目总实验量

| 部分 | Trials |
| --- | --- |
| CaP-X 正式 | 312 |
| ASPIRE 正式 | 488 |
| Ours 开发 | 336 |
| Ours-Final 正式 | 488 |
| **全部总计** | **1624 trials** |

---

## 12. 正式实验开始前必须锁定

1. F1-A / F1-B / F2-A / F2-B / F3-A / F3-B 场景文件；
2. O01–O10 的真实 Asset Name / Path；
3. C01–C06 的真实 Asset Name / Path；
4. D01–D05 的真实 Asset Name / Path；
5. H01–H05 的真实 Asset Name / Path；
6. NAV01–NAV04 的导航目标区域；
7. 每个任务的小资产 Spawn Region；
8. 三套 Lighting Preset；
9. 全部 seed manifest。

**锁定后，seed 只改变位置、朝向、光照和开合程度；Navigation 额外随机机器人起点与起始朝向；不改变资产型号，也不改变桌高。**