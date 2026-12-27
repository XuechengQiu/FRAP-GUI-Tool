# FRAP GUI Analyzer 使用手册

> 对应程序：`FRAP_GUI_Tool.py`（Fiji / ImageJ 1.x，Jython 2.7）
> 本手册依据最终版本代码核对编写，界面标签、参数、公式、导出列名与告警提示均与程序一致。程序界面内的 **Help** 按钮内置了同口径的英文简版手册。

---

## 1. 工具简介

本工具用于分析 FRAP（荧光漂白后恢复）时序图像，自动完成：

1. **背景扣除**；
2. **漂白前归一化**（漂白前基线归一化为 1）；
3. **参照区域校正**（可选，校正整体光漂白/光照漂移）；
4. **曲线拟合**：单指数（含/不含偏移项）或双指数；
5. 输出恢复速度、平台、移动组分、R² 等指标，并支持结果表、CSV、矢量 PDF / 高分辨率 PNG 导出与动态截尾重拟。

**工具不做的事**：

- 不计算扩散系数 **D**；
- 不自动跟踪独立运动的目标（NCC 按 Bleach ROI 锚定会跟随目标运动，见 §10.2）；
- 不做多通道合并，仅在选定通道内分析。

---

## 2. 安装与启动

### 2.1 环境要求

| 项目 | 说明 |
|---|---|
| Fiji / ImageJ | 1.53c（ImageJ 1.x API） |
| 脚本语言 | Jython 2.7 |
| 读取 CZI/TIF 等 | bio-formats（6.5.1） |
| 漂移对齐（可选） | 内置 NCC 纯平移，Bleach ROI 锚定；无需外部配准插件 |

### 2.2 放置与启动

- 把脚本放入 `Fiji.app/plugins/` 下任意子目录（如 `plugins/Analyze/` 或 `plugins/Scripts/`）；
- 启动方式二选一：
  1. 在 **Script Editor** 中打开该 `.py`，点击 **Run**；
  2. 放入 plugins 目录后，在 Fiji 菜单 **Plugins** 下找到并运行（必要时先 `Plugins > Refresh Menus`）。

> 脚本顶层直接调用 `FrapGui()`，启动即弹出主窗口，无需在命令行传参。

---

## 3. 界面总览

主窗口分为四个区域：

| 区域 | 内容 |
|---|---|
| **左上：ROI 角色面板** | Bleach（红，必需）、Reference（绿，可选）、Background（蓝，可选）三行，每行含状态、Assign / Show / Clear / Set pos；下方为 Reload 按钮与手动跟随选项 |
| **左下：参数区** | 通道、帧间隔、漂白前帧数、拟合端点、F0 基线帧、拟合模型、漂白帧自动/手动、Drift correction 按钮（NCC） |
| **右侧：结果文本区** | 只读、可滚动；显示当前结果的模型、公式、各指标、双指数快慢组分、R² 与告警 |
| **底部：按钮与进度条** | Analyze、Export CSV、Export Figure、Clear、Help；运行时显示进度标签与不确定进度条。**Clear** 在重置结果与动态曲线窗的同时，一并移除 Bleach/Reference/Background 三个 ROI（含 RoiManager 条目、图像选区与手动关键点） |
| **动态窗口** | 分析成功后弹出，标题 *FRAP dynamic fit*，内含拟合曲线与“拟合端点”滑块，可拖动实时重拟 |

---

## 4. 快速开始（标准流程）

1. **打开时序栈**：在 Fiji 中打开 FRAP 时间序列（CZI、TIF 序列等），需包含漂白前、漂白帧、恢复段。
2. **画 ROI**：用 ImageJ 工具栏在图像上画一个**面积 ROI**（矩形 / 椭圆 / 自由手绘）。
3. **分配角色**：在 ROI 面板点 **Assign** 把当前 ROI 绑定到对应角色；Bleach 必需，Reference、Background 可选。
4. **设置参数**：选择通道、必要时修改帧间隔；选择拟合模型；确认漂白帧检测方式（默认自动）。
5. **漂移对齐（可选）**：点击 **Drift correction**，弹窗内设半径 / 参考帧数 / 亮暗极性，点 **Apply** 按 Bleach ROI 外接矩形做 NCC 纯平移对齐并写回当前栈；
6. **Analyze**：点击 **Analyze** 进入分析。
7. **查看与导出**：在右侧文本区和动态窗口查看结果；拖动滑块调整拟合端点；最后 **Export CSV** 或 **Export Figure**。

---

## 5. ROI 角色与手动跟随

### 5.1 三个角色

| 角色 | 颜色 | 是否必需 | 说明 |
|---|---|---|---|
| **Bleach** | 红 | 必需 | 被漂白的目标区域；缺失时无法分析并报错 |
| **Reference** | 绿 | 可选 | 同一细胞内、远离漂白点的未漂白区域；用于参照校正。缺失则不做参照校正 |
| **Background** | 蓝 | 可选 | 无信号背景区域；缺失则背景按 0 处理 |

> 只接受**面积 ROI**；线 ROI、点 ROI 会被拒绝并提示 “Line/point ROI is not supported.”

### 5.2 角色行按钮

| 按钮 | 作用 |
|---|---|
| **Assign** | 把图像上当前 ROI 绑定到该角色；重复 Assign 会**先清除该角色旧 ROI，再加入新 ROI**（覆盖式）。同时清空该角色已记录的手动位置关键点 |
| **Show** | 在图像上重新选中并显示该角色 ROI，恢复其角色颜色 |
| **Clear** | 删除该角色的 ROI（等同删除图像上的 ROI 与 RoiManager 条目），并清空其手动位置关键点 |
| **Set pos** | 在当前帧把 ROI 位置记录为手动关键点（用于目标轻微移动时的手动跟随） |

### 5.3 Reload from RoiManager

- 点击后从 RoiManager 重新扫描 ROI；**优先按名称定位**（`FRAP_Bleach` / `FRAP_Ref` / `FRAP_BG`）；
- 若没有命名 ROI，再按 RoiManager 顺序回退：第 1 个 → Bleach，第 2 个 → Reference，第 3 个 → Background。

### 5.4 手动跟随（Manual ROI follow）

| 控件 | 说明 |
|---|---|
| **Manual ROI follow** 复选框 | 默认勾选；勾选后允许记录手动关键点。取消勾选会禁用 Set pos 与清关键点按钮 |
| **Set pos** | 先在时间轴上翻到某一帧，把 ROI 移到目标位置，再点 Set pos；该帧的 ROI 边界（x, y, 宽, 高）被记为关键点 |
| **Clear all manual positions** | 清空三个角色的全部手动关键点 |
| 状态提示 | 面板显示各角色关键点数量，如 `Bleach:2` |

- 两个关键点之间，ROI 边界按帧线性插值；首个关键点之前沿用首个关键点位置；
- 重新 Assign 某角色会使该角色的旧关键点失效（清空）；
- 导出的曲线 CSV 中含 `roi_x / roi_y / roi_w / roi_h / roi_keyframe`，可核对每帧 ROI 位置与关键点来源。

> 手动跟随只能在关键点之间插值，不能自动追踪目标；目标漂移较大时应在更多帧上补关键点，或先做 NCC 漂移对齐。

---

## 6. 参数逐项说明

| 参数（界面标签） | 含义 | 默认 / 取值 | 备注 |
|---|---|---|---|
| **Channel** | 多通道栈中参与分析的通道 | 1 起始，下拉列出全部通道 | 内部按通道拆分后分析 |
| **Frame interval dt (s/frame)** | 相邻两帧时间间隔，单位秒/帧 | 自动取元数据；缺失时退化为 1.0（按帧号计） | 手动输入数值会覆盖元数据；只影响时间轴与 k 的单位，不改变归一化曲线形状 |
| **Pre-bleach frames (0=all before bleach)** | 漂白帧之前用于估计基线均值的帧数 | 0 | 0 = 漂白帧之前的全部帧；最多 50 帧；不足时给出告警并使用实际可用帧数 |
| **Fit end frame (1-based, blank=suggested)** | 纳入拟合的最后一帧（1 起始） | 空白 | 空白 = 使用自动建议的平台端点；也可在动态窗口用滑块调整 |
| **Baseline frames (F0)** | 漂白谷底后用于计算 F0 的帧数 | 1（范围 1–50） | 窗口内剔除 NaN 帧后取均值 |
| **Fit model** | 拟合模型 | **Offset plateau** | 三选一：Offset plateau / No offset / Double exp（见 §7.7） |
| **Auto detect bleach frame** | 自动检测漂白帧（谷底） | 勾选 | 取消勾选后启用手动漂白帧输入框 |
| **Manual bleach frame (1-based)** | 手动指定漂白帧（1 起始） | 2 | 仅在取消自动检测时可用；漂白帧不能是第 1 帧（否则没有漂白前基线） |
| **Drift correction** 按钮 | 独立触发的 NCC 漂移对齐，弹窗内设半径 / 参考帧数 / 亮暗极性 | 不自动执行 | 以 Bleach ROI 外接矩形为锚点做纯平移归一化互相关，Apply 写回当前栈；锚点支持矩形 / 椭圆 / 自由手绘等面 ROI；锚点对比度不足或像素过少时跳过并告警（见 §10.2） |

### 帧间隔（dt）的取值顺序

程序按以下优先级依次取值，取到第一个正值即停止：

1. ImageJ 标定 `Calibration.frameInterval`；
2. CZI 等原始全局元数据 `Information|Image|T|Interval|Increment`（秒）；
3. `TimeSeriesSetup|Interval|TimeSpan|Value` 配合 `DefaultUnitFormat`，自动把 **ms / us / min** 换算为秒；
4. 常见数值属性键（`FrameInterval` 等）；
5. 都取不到时退化为 **1.0（按帧号计）**，并提示 k 的单位为每帧。

> 元数据解析出的是**名义帧间隔**；若采集本身存在帧间不均一，工具按均匀常量 dt 处理。对结果时间精度要求高时，请核对 dt 与实际采集节奏，必要时在框内手动修正。

---

## 7. 计算口径与公式

### 7.1 背景扣除与参照校正

记第 i 帧各 ROI 原始均值为 `I_roi_i`、`I_ref_i`、`I_bg_i`：

- 漂白区域背景扣除后：`B_i = I_roi_i − I_bg_i`
- 参照区域背景扣除后：`N_i = I_ref_i − I_bg_i`
- 无 Reference 时，`N` 记为 0（不做参照校正）。

以下情况参照校正会被自动关闭并给出告警：

- Reference 与 Background 是同一区域；
- Reference 不比背景亮（`ref − bg ≤ 0`）。

### 7.2 漂白前归一化

取漂白前窗口内 `B` 的均值 `Bpre`、`N` 的均值 `Npre`（无参照时 `Npre = 1`）：

- **有参照**：`Norm_i = (B_i / Bpre) / (N_i / Npre)`
- **无参照**：`Norm_i = B_i / Bpre`

归一化后漂白前段均值为 **1**。若某帧参照校正后均值 ≤ 0，该帧记为 NaN 并提示归一化可能有偏。

### 7.3 F0 与平台 F∞

- **F0**：漂白谷底之后前 `Baseline frames` 帧的归一化强度均值（剔除 NaN）；首次 Analyze 后**固定**，滑块重拟时不重新计算。
- **F∞（Plateau）**：拟合得到的平台渐近值。

### 7.4 恢复速度 k / τ / t½

- 速率常数 `k`；
- 时间常数 `τ = 1/k`；
- 半恢复时间 `t½ = ln2 / k`。

> `k`、`τ`、`t½` 是同一恢复速度的不同表达，统计作图时 **τ 与 t½ 只报其一**（多数 FRAP 论文用 t½，建模类文章用 τ）。

### 7.5 Mobile fraction 与固定组分

- **Mobile fraction（移动组分）**：

  ```
  Mobile fraction = (F∞ − F0) / (1 − F0)
  ```

- **Recovery %（恢复百分比）**：= Mobile fraction × 100，是同一量的百分比形式，**不是两个独立指标**。
- **Immobile fraction（固定组分）**：= 1 − Mobile fraction。

边界处理：F0 为 NA、或 F0 接近 1（分母≈0）时，Mobile fraction 记为 NA；若计算结果落在 [0,1] 之外，给出告警并提示检查噪声或模型选择。

### 7.6 双指数快慢组分

双指数模型：

```
y = c + a1·(1 − e^(−k1·t)) + a2·(1 − e^(−k2·t))
```

- 平台 `F∞ = a1 + a2 + c`；
- 约定 `k1 ≥ k2`：`k1 / τ1` 为快组分，`k2 / τ2` 为慢组分；
- 快组分占比 `Frac_fast = a1 / (a1 + a2)`，慢组分占比 `Frac_slow = a2 / (a1 + a2)`；
- 振幅 `a1`、`a2` 为负时给出告警（提示噪声或模型选择问题）。

### 7.7 三个拟合模型

| 模型 | 公式 | 平台 F∞ | 适用场景 |
|---|---|---|---|
| **Offset plateau**（默认） | `y = c + a·(1 − e^(−k·t))` | `a + c` | 恢复不完全、存在残留偏移/残余背景；**优先默认** |
| **No offset** | `y = a·(1 − e^(−k·t))` | `a` | 理论上应回到基线、无可测偏移时 |
| **Double exp** | 见 §7.6 | `a1 + a2 + c` | 曲线明显双相（快、慢两段恢复）；帧数少或两个时间常数接近时组分可能不稳，需结合振幅符号与边界告警判断 |

**拟合方法**：对速率常数在对数网格上做多初值搜索；对固定的 k，模型关于系数是线性的，用普通最小二乘（OLS）求解系数；双指数在粗搜最优值附近再做局部细化。若最优 k 命中搜索边界，提示 “best k hit the search boundary”，拟合可能未被约束。

---

## 8. 动态窗口与滑块重拟

分析成功后弹出 *FRAP dynamic fit* 窗口：

- **拟合端点滑块**：范围为漂白帧后第 3 帧 ～ 最后一帧；拖动即按当前模型重新拟合；
- **防抖**：拖动过程中计时暂停，松开（或停顿）后提交一次重拟；
- **建议端点**：程序先用单指数快速估计到达平台 98% 的时间（`t98 = ln50/k`）；曲线不像指数恢复时，回退为平滑平台判定；界面与参数行显示 `Fit end: 当前/总数 (suggest 建议值)`；
- **F0 固定**：重拟只改变拟合段与平台，不重算 F0；
- **失败回滚**：若某次重拟失败且上一次结果拟合成功，自动恢复上一次结果，不会把坏结果覆盖好结果；
- **留痕**：每次成功重拟累计 `Refit_count`，并记录 `Last_refit` 时间（写入审计 CSV）。

---

## 9. 结果与导出

### 9.1 ResultsTable（结果表）

每次 Analyze 自动在 ImageJ 结果表中输出逐帧数据，列包括：

| 列 | 含义 |
|---|---|
| `Frame` | 帧号（1 起始） |
| `Time(单位)` | 时间轴，单位取当前时间单位 |
| `I_roi / I_ref / I_bg` | 三个 ROI 的原始均值 |
| `B_corr` | 背景扣除后的漂白区域值 `B` |
| `N_corr` | 背景扣除后的参照区域值 `N`（无参照时为 0） |
| `Norm` | 归一化强度 |
| `roi_x / roi_y / roi_w / roi_h` | 该帧 ROI 边界（手动跟随时） |
| `roi_keyframe` | 该帧是否对应手动关键点 |

### 9.2 CSV 文件与命名

点 **Export CSV** 后，按所选基名生成三个文件：

| 文件 | 命名 | 内容 |
|---|---|---|
| 曲线表 | `<图像名>_FRAP_curve.csv` | 逐帧曲线数据（同 §9.1） |
| 汇总表 | `<图像名>_FRAP_summary.csv` | 每个样本一行：模型、拟合指标、标志位、双指数组分、告警 |
| 审计表 | `<图像名>_FRAP_audit.csv` | 本会话内每次 Analyze / 重拟的留痕记录 |

### 9.3 summary 表主要列

`Image, Channel, Frame_interval_s, Time_unit, Bleach_frame, Pre_frames, Fit_end, Model, k_s-1, tau_s, t12_s, Plateau, F0_norm, Mobile_fraction, Recovery_pct, Immobile_fraction, R2, Has_ref, Has_bg, Converged, k1, k2, tau1, tau2, Frac_fast, Frac_slow, Warnings`

- `Mobile_fraction` 为分数（0–1），`Recovery_pct` 为其百分比（0–100）；
- `Has_ref / Has_bg` 为 yes/no；`Converged` 为 yes/no；
- 双指数相关列在单指数模型下为 NA。

### 9.4 audit 表主要列

`Time, Image, Channel, dt, Time_unit, dt_source, Pre_frames, Baseline, Model, Auto_bf, Bleach_frame, Fit_end, Has_ref, Has_bg, k, tau, t12, Plateau, F0, Mobile, R2, Converged, Refit_count, Last_refit, Warnings`

- `dt_source` 标注 `metadata / manual / default`；
- `Refit_count` 为该结果累计滑块重拟次数，`Last_refit` 为最近一次重拟时间。

### 9.5 导出图件（PDF + PNG）

点 **Export Figure** 同时保存当前拟合曲线图（实测点 + 拟合线）的两份文件，文件名默认 `<图像名>_FRAP_figure.pdf` 与 `<图像名>_FRAP_figure.png`；优先使用动态窗口中的当前曲线。PDF 内线条、文字与坐标网格均为可缩放矢量对象，放大不失真；PNG 为 2× 分辨率（1520×1000）；网格为 50% 透明度的灰色虚线。若目标文件正被 Illustrator/Reader 占用，会自动另存为 `_v2`、`_v3` 等新文件名并提示。

### 9.6 导出目录配置

脚本顶部常量 `DEFAULT_EXPORT_DIR`：

- 留空 `r""`：记住上次使用的文件夹，否则使用当前打开图像所在文件夹；
- 写死路径（如 `r"D:\Data\FRAP_results"`）：每次导出默认进入该目录；
- 使用 `r"..."` 原始字符串，反斜杠按字面处理。

---

## 10. 注意事项与限制

### 10.1 输入图像要求

- 必须是**时间序列栈（2D+t）**；
- 单张 2D 图像会被拦截并提示先打开时间序列；帧数少于 2 帧同样报错；
- 纯 **Z 堆叠**没有时间轴时，工具会按 2D+t 处理并给出告警；若确实是 Z 栈，应先平均/投影 Z 后再分析；
- 多通道图像在 Channel 中选择目标通道。

### 10.2 NCC 漂移对齐的边界

- 对齐为**纯平移**（无旋转 / 缩放 / 形变），在 ±5 px 内枚举整数位移取归一化互相关主峰；锚点用 Bleach ROI 外接矩形内全像素；
- 锚定的是 Bleach 目标本身：目标独立运动时对齐会跟随其运动，背景未必被稳住；多个目标不同步漂移时，单锚点无法同时对齐所有目标；
- ROI 框内若含邻近亮点暂不剔除；若各亮点独立散乱漂移，框内邻居仍可能干扰相关，需结合弱匹配告警复核；
- 锚点 ROI 支持矩形 / 椭圆 / 自由手绘等面 ROI，按形状轮廓取点；ROI 内对比度不足、像素过少或搜索范围内无对应特征时跳过对齐并告警，结果按未对齐栈计算；
- 漂白谷底对比度低、相关系数下降属正常；弱相关或主峰 / 次峰间距过小的帧计入 `NCC registration: x/y frames weak/ambiguous` 告警，可回看这些帧是否跳变。
- 对齐写回沿用原始位深（8/16/32 位），不做强度量程拉伸或归一化，ROI 内原始像素值保持不变；仅移出画面的边缘像素补 0。

### 10.3 模型选择建议

- **单指数优先**：曲线接近单相恢复时先用 Offset plateau；仅在理论上确无残留偏移时再用 No offset；
- **双指数从严**：只有曲线明显双相（快段 + 慢段）时使用；帧数少、快慢时间常数接近时，组分占比可能不稳，需检查振幅符号、边界标志与 R²；
- 恢复不完全、存在明显平台偏移时，优先 offset 模型，不要把漂白谷底强行压到 0（否则移动组分恒为 1，丢失固定组分信息）。

### 10.4 失败与回滚

- 拟合失败时，**保留上一次成功结果**；右侧文本区与动态窗口不会被坏结果覆盖；
- 参数读取错误（非数字、非整数等）会弹参数错误提示，不进入分析。

### 10.5 帧间隔精度

- 自动 dt 取自元数据，属于名义间隔；元数据缺失时退化为按帧号（dt=1）；
- 时间轴单位、k/τ/t½ 的单位都跟随 dt；作图与跨样本比较前，请核对 dt 单位与数值。

---

## 11. 告警与报错对照

| 提示（代码原文要点） | 含义 | 处理建议 |
|---|---|---|
| `No active image window. Open a FRAP stack first.` | 没有活动图像窗口 | 先打开 FRAP 时序栈 |
| `This is a single 2D image, not a time-lapse stack.` | 单张 2D，不是时序栈 | 打开时间序列（CZI/TIF 序列） |
| `Stack has fewer than 2 frames; not a valid FRAP stack.` | 帧数不足 2 | 检查栈是否完整 |
| `Stack has N Z slices; this tool treats it as a 2D+t stack.` | 检测到 Z 维，按 2D+t 处理 | 确为 Z 栈时先平均/投影 Z |
| `No bleach ROI. Assign it in the ROI panel.` | 缺少 Bleach 角色 ROI | 画面积 ROI 并 Assign 到 Bleach |
| `Line/point ROI is not supported. Use an area ROI.` | 用了线/点 ROI | 改用矩形/椭圆/自由手绘面积 ROI |
| `Bleach frame is frame 1: no pre-bleach frames to normalize.` | 漂白帧被判定为第 1 帧 | 取消自动检测，手动指定真实漂白帧；核对 Bleach ROI 是否指对目标 |
| `No recovery frame after the detected bleach frame ...` | 漂白帧后没有恢复帧 | 手动指定真实漂白帧，或检查 Bleach/Ref/BG 是否指反 |
| `No pre-bleach frame available before frame ...` | 漂白帧前无可用基线帧 | 检查漂白帧编号 |
| `Pre-bleach background-corrected mean <= 0.` | 漂白前背景扣除均值 ≤ 0 | 检查 Background ROI 或图像质量/信号方向 |
| `Requested N pre-bleach frames; only M exist ...` | 申请的漂白前帧数不足 | 正常现象；必要时调小 Pre-bleach frames |
| `Frame interval is 0/missing; using frame index. k unit is per frame.` | 取不到 dt，按帧号计 | 核对采集元数据，或在 dt 框手动输入秒/帧 |
| `Reference ROI and Background ROI are the same region ...` | 参照与背景同区 | 重新分别选取 Ref 与 BG |
| `Reference ROI is not brighter than the background ...` | 参照不比背景亮 | 换选有信号的未漂白区域；已自动关闭参照校正 |
| `Frame N: reference corrected mean <= 0 ...` | 某帧参照值 ≤ 0 | 该帧记为 NaN；检查 Ref/BG 选择与信噪比 |
| `No valid non-NaN frame in the F0 baseline window; F0 is NA.` | F0 窗口无有效帧 | 增大 Baseline frames 或检查恢复段信号 |
| `Fewer than 3 fit points; fit skipped.` | 拟合点数不足 3 | 检查漂白帧与拟合端点 |
| `Fit failed: OLS system singular.` | 最小二乘系统奇异 | 检查曲线形态/噪声，换模型或调整端点 |
| `Double-exp has negative amplitude ...` | 双指数振幅为负 | 检查噪声或改回单指数 |
| `Fit rate constant k <= 0; tau and t1/2 are NA.` | k 非正 | 检查恢复方向与模型选择 |
| `Best k hit the search boundary; fit may be unconstrained.` | k 命中搜索边界 | 扩大观察窗口/检查噪声；该拟合需谨慎采用 |
| `F0 is close to 1; mobile fraction cannot be computed.` | F0 接近 1，分母≈0 | 检查漂白程度与 F0 窗口 |
| `Mobile fraction outside [0,1] ...` | 移动组分越界 | 检查噪声、模型选择或 ROI 选择 |
| `Registration skipped: anchor has too few pixels / no contrast ...` | 锚点 ROI 内像素过少或无对比度 | 收紧 Bleach ROI 套住明亮目标；排除背景与邻近亮点 |
| `NCC registration: x/y frames weak/ambiguous ...` | 弱相关或主峰 / 次峰间距过小 | 回看这些帧是否跳变；检查锚点是否跨到邻近相似亮点 |
| Apply 对齐后仍按未对齐栈分析 | 锚点不足 / 对比度不足 / 弱匹配 | 复核 Bleach ROI；查看结果区 Warnings 中的弱匹配帧 |

---

## 12. 结果指标与作图建议

### 12.1 选哪些指标做统计

FRAP 组间统计通常选：

- **Mobile fraction**（= Recovery %，同一量）；
- **恢复速度**：τ 或 t½（二选一）。

平台 F∞、F0、R²、固定组分一般用于质控与正文说明，不作为主统计指标。

### 12.2 纵坐标标签写法

| 指标 | 量纲 | 推荐纵轴标签 | 刻度 |
|---|---|---|---|
| τ（时间常数） | 时间（跟随 dt 单位） | `Recovery time constant, τ (s)` 或 `τ (s)` | ≥0，按数据定 |
| t½（半恢复时间） | 时间 | `Half-time, t½ (s)` 或 `t1/2 (s)` | ≥0，按数据定 |
| Mobile fraction | 无量纲（分数） | `Mobile fraction` | 0–1 |
| Recovery（百分比） | 无量纲（%） | `Recovery (%)` | 0–100 |

约定：

- τ 与 t½ 不要并列重复；
- Mobile fraction 用分数就全程 0–1，用百分比就全程 0–100，不要混刻度；
- 时间单位跟随 dt：dt 为秒写 `(s)`，保留分钟写 `(min)`；除非 dt 真的按帧号退化，否则不要写 “frames”；
- 这是组间统计图：x 轴放组别/条件，y 轴放单一指标，可用点图/蜂群图 + 组均值与误差线。

---

## 13. 术语表

| 术语 | 含义 |
|---|---|
| **F0** | 漂白谷底后的归一化强度基线；首次分析后固定 |
| **F∞ / Plateau** | 拟合得到的恢复平台渐近值 |
| **k** | 恢复速率常数 |
| **τ（tau）** | 时间常数，`τ = 1/k` |
| **t½（t1/2）** | 半恢复时间，`t½ = ln2/k` |
| **Mobile fraction** | 移动组分，可在膜/基质间交换的分子比例；与 Recovery % 为同一量 |
| **Immobile fraction** | 固定组分，`1 − Mobile fraction` |
| **Reference ROI** | 未漂白参照区域，用于校正整体光漂白/光照漂移 |
| **Background ROI** | 背景区域，用于扣除暗背景 |
| **NCC 漂移对齐** | 内置纯平移归一化互相关配准，首帧参考、Bleach ROI 锚定 |
| **审计表（audit）** | 记录本会话每次分析与重拟参数、指标与告警的 CSV |
| **Converged** | 拟合是否收敛（未命中搜索边界） |

---

*本手册与程序内置 Help 简版同口径；如界面与本手册出现不一致，以最终程序代码与实际运行结果为准。*
