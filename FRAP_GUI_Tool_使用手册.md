# FRAP GUI Analyzer — 使用说明

Fiji 内运行的 Jython 图形化 FRAP 分析工具：GUI 内角色化 ROI 管理 → 可选内置 NCC 漂移对齐（独立按钮触发，Bleach ROI 锚定）→ ROI 逐帧强度采集 → 背景扣除 → pre-bleach 归一化 → 参照区光漂白校正 → 单/双指数拟合（多初值 OLS 网格搜索，带收敛标志）→ 输出 $k$、$\tau$、$t_{1/2}$、平台强度 $F_\infty$、Mobile fraction（Recovery %，可移动组分率）、固定组分率、R²；双指数模型另给快/慢组分 $k_1/k_2$、$\tau_1/\tau_2$ 与占比。拟合端点可在动态窗口用滑块实时截尾重拟合，支持 ResultsTable、CSV（曲线 / 汇总 / 审计留痕）与矢量 PDF / 高分辨率 PNG 导出。支持显式设置漂白前段帧数、漂白帧、拟合结束帧。

## 1. 文件清单

| 文件                   | 说明                         |
| -------------------- | -------------------------- |
| `FRAP_GUI_Tool.py`   | 主程序（GUI + 分析一体，Jython 2.7） |
| `FRAP_GUI_工具规划.md`   | 设计规划：口径、公式、边界情况、风险         |
| `README_FRAP_GUI.md` | 本说明                        |

## 2. 运行环境

* Fiji（本机已核验：ij-1.54p、Jython 2.7.4、bio-formats）；漂移对齐为内置 NCC 实现，无需额外配准插件；

* 输入图像：单通道时序栈（多通道由工具内拆分）；漂白前、漂白、恢复各段帧均需包含在内；

* 工具内置 NCC 纯平移对齐，默认以 Bleach ROI 为锚点；工具不反演扩散系数 $D$。

> 说明：为兼容 Jython 2.7 源码编码，脚本内界面标签与提示均为英文 ASCII；指标中文口径见第 6 节。

## 3. 启动方式（二选一）

### 方式 A：Script Editor（推荐，便于调试）

1. Fiji 菜单 `Plugins > Scripting > New > Python`（或直接 `File > Open` 打开 `FRAP_GUI_Tool.py`）；
2. 点击编辑器工具栏 **Run**（绿色三角），弹出 "FRAP GUI Analyzer" 窗口。

### 方式 B：安装到 Plugins 菜单

将 `FRAP_GUI_Tool.py` 复制到：

```
Fiji.app\plugins\Scripts\FRAP_GUI_Tool.py
```

重启 Fiji（或 `Plugins > Refresh Menus`）后，在 `Plugins > Scripts` 下找到并运行。

> 工具界面点 **Help** 按钮可打开内置的可滚动使用手册（ROI 角色、参数、模型、指标、导出与注意事项），口径与本文档一致。

## 4. 操作步骤

1. **打开图像**：拖入或用 bio-formats 打开 FRAP 时序栈（含漂白前、漂白、恢复各段）；

2. **圈选并分配 ROI**：用 ImageJ 主工具栏画好面 ROI，在左侧 **ROI roles** 面板点对应角色的 **Assign** 抓取当前 ROI（自动上色、命名并存入 RoiManager）：

| 角色         | 颜色 | 是否必需 |
| ---------- | -- | ---- |
| Bleach     | 红  | 必需（漂白区目标区域） |
| Reference  | 绿  | 可选，未漂白参照区（同细胞、远离漂白处），缺失则跳过参照校正 |
| Background | 蓝  | 可选，无信号背景区，缺失则背景按 0 |

   - **Show**：在图像上选中并高亮该 ROI；
   - **Clear**：从 RoiManager 移除该角色 ROI，同时清除图像上的 ROI 选取与高亮并强制重绘；
   - **Reload from RoiManager**：重新扫描；按名称识别角色，旧版手动按 `T` 加入的 ROI 回退按 RM 下标 `[0]/[1]/[2]` 对应漂白 / 参照 / 背景。

3. **设置参数**（见下表）；如需漂移对齐，点击 **Drift correction** 按钮，在弹窗中设置半径 / 参考帧数 / 亮暗极性后点 **Apply**；对齐以 Bleach ROI 外接矩形为锚点做纯平移归一化互相关匹配，无外部插件弹窗；

4. 点击 **Analyze**：分析在后台线程执行（进度提示 Working...）；完成后弹出动态拟合窗口——顶部实时显示指标，中部为黑色 + X 标记曲线与蓝色拟合线，底部为拟合结束帧滑块；同时生成 ResultsTable；

5. 拖动滑块改变拟合结束帧，$k$、$\tau$、$t_{1/2}$、$F_\infty$、Mobile fraction（Recovery %）与 R² 实时刷新；未手动填写结束帧时，初始拟合与滑块默认采用自动建议的平台结束帧（Suggested），结果区同时显示该建议帧；需要留存时点击 **Export CSV**（曲线 / 汇总 / 审计三个文件）或 **Export Figure** 同时导出当前曲线图的可缩放矢量 PDF 与高分辨率 PNG。

## 5. 参数说明

| 参数 | 含义 | 默认 |
| -- | -- | -- |
| 通道 Channel | 多通道栈拆分后选取的通道 | 1 |
| 帧间隔 dt (s/frame) | 只影响时间轴与 $k$ 单位（s⁻¹），不改变归一化曲线形状。读取顺序：ImageJ 标定间隔 → bio-formats 原始元数据 CZI 实测 T 增量（`Information|Image|T|Interval|Increment`，秒；缺省回退配置 TimeSpan 值并按单位 s/ms/us/min 自动换算成秒）→ 常见属性键 → 退化 1（按帧号计）；手动填写值覆盖元数据、按均匀间隔处理。结果区括号内标注来源：`metadata`（元数据）/ `manual`（手动）/ `default`（退化值） | 元数据 |
| 漂白前帧数 Pre-bleach frames | 漂白帧之前取最近几帧均值作为基线；0 = 漂白帧之前全部帧 | 0（全部） |
| 拟合结束帧 Fit end frame (1-based) | 参与拟合的最后一帧；空 = 自动建议的平台结束帧；分析后可在动态窗口滑块内继续调节；须晚于漂白帧 | 自动建议帧 |
| 谷底基线帧数 Baseline frames (F0) | 漂白谷底起取几帧均值作为 $F_0$ | 1 |
| 拟合模型 | 带平台偏移 `Offset plateau` / 不带偏移 `No offset` / 双指数 `Double exp`（快+慢双组分） | 带偏移 |
| 自动检测漂白帧 | 在“前至少 1 帧、后至少留 2 帧”的候选内，找局部谷底（比前后两帧都暗、且明显低于首帧亮度），取前一帧到该帧下降幅度最大者；持续走低的尾部不是谷底、不会被选中；找不到合格谷底时退回取最暗帧。取消后用手动帧号 | 开 |
| 手动漂白帧 (1-based) | 自动关闭时生效，按图像帧号输入 | 2 |
| 漂移校正 NCC | 独立按钮；弹窗内以 Bleach ROI 外接矩形为锚点做纯平移 NCC 对齐（可设搜索半径、参考帧数、亮暗极性），Apply 写回当前栈后再 Analyze；锚点可用矩形 / 椭圆 / 自由手绘等面 ROI；锚点对比度不足或像素过少时跳过并警告 | 不自动执行 |

> 帧号均为 1 基（按 ImageJ 显示帧号计数，第一帧 = 1），脚本内部转 0 基处理。

## 6. 分析口径与输出指标

### 6.0 图像维度与帧间隔识别

* 工具读取 ImageJ 的通道 C、Z 切片、时间帧 T 维度：`T>1` 判为 time-lapse 时序栈；`T=1` 且单通道、单切片、单帧时判定为纯 2D 图像，直接报错并提示先打开 FRAP 时序栈（CZI/TIF 序列）；
* 帧间隔读取顺序：① ImageJ 标定 `Calibration.frameInterval`（bio-formats 写入）；② 经 bio-formats 重新打开源文件，从原始元数据表读 CZI 实测 T 增量 `Information|Image|T|Interval|Increment`（秒），缺省时回退配置项 `TimeSeriesSetup|Interval|TimeSpan|Value`（按其单位 s/ms 换算）；③ 常见图像属性键（FrameInterval 等）；④ 再缺失时退化值 1.0。注意：bio-formats 6.5.1 对部分 CZI 的 OME 元数据存储为 DummyMetadata，逐帧 PlaneDeltaT/PixelsTimeIncrement 取不到，因此时间轴仍按均匀常量 dt 处理；GUI 输入框在打开图像时已用元数据预填，手动填写值优先于元数据；
* 若原始元数据只提供名义/平均间隔，不等距的实际采集波动无法还原；如需逐帧真实时刻，需另行解析 CZI 二进制时间戳块；
* 结果区 `Dimensions` 行标注 `time-lapse` 或 `single time point`，帧间隔后括号内为来源（`metadata` / `manual` / `default`）。

### 6.1 归一化

记漂白区 $M_R(t)$、参照区 $M_N(t)$、背景区 $M_B(t)$：

* 背景扣除：$B(t)=M_R-M_B$，$N(t)=M_N-M_B$；

* pre-bleach 均值：$\bar B_{pre}$、$\bar N_{pre}$，取漂白帧之前最近 $n_{pre}$ 帧（界面 "Pre-bleach frames" 设置；0 表示漂白帧之前全部帧）；可用帧数不足时按实际帧数并给出警告；

* 有参照区：$F_{norm}(t)=\dfrac{B(t)/\bar B_{pre}}{N(t)/\bar N_{pre}}$；无参照区：$F_{norm}(t)=B(t)/\bar B_{pre}$。

> 归一化后是**漂白前段的均值**等于 1，并非每一帧都严格等于 1：前段各帧在 1 附近波动；启用参照区校正时，首帧还会受参照区帧间比值影响而偏离 1。若前段整体明显低于 1、谷底几乎不降（$F_0$ 接近 1、移动组分率为负），通常是 Bleach ROI 指到了背景/参照区，或参照区落入了漂白细胞。

### 6.2 拟合模型与求解

* 带偏移：$F(\tilde t)=c+a(1-e^{-k\tilde t})$，平台 $F_\infty=a+c$；

* 无偏移：$F(\tilde t)=a(1-e^{-k\tilde t})$，平台 $F_\infty=a$；

* 双指数（快+慢双组分）：$F(\tilde t)=c+a_1(1-e^{-k_1\tilde t})+a_2(1-e^{-k_2\tilde t})$，平台 $F_\infty=a_1+a_2+c$；快/慢组分占比按振幅 $a_1/(a_1+a_2)$、$a_2/(a_1+a_2)$ 归一化；

* 求解为纯 Python OLS 网格多初值：对速率常数在物理范围内取对数网格，固定 $k$ 后线性项由最小二乘闭式求解，取 SSE 最小者并在最优 $k$ 附近局部细化；结果区标注 `converged` 或 `boundary hit`（最优 $k$ 落在网格边界，可能未受约束，需复核）。

* $\tilde t=(t-b_f)\Delta t$，拟合段为漂白帧至拟合结束帧之间的有效帧；结束帧初始由 "Fit end frame" 给定（空 = 自动建议的平台帧），分析后可用动态窗口滑块截尾重拟合。
* 滑块只改变拟合段端点；基线 $\bar B_{pre}/\bar N_{pre}$ 与谷底 $F_0$ 在首次 Analyze 后固定，截尾重拟合时不重新计算。

### 6.3 指标

| 指标 | 公式 | 单位 |
| -- | -- | -- |
| 速率常数 $k$ | 拟合参数（双指数取快组分 $k_1$ 为主 $k$） | s⁻¹（帧间隔缺失时 per frame） |
| 时间常数 $\tau$ | $1/k$ | s |
| 半恢复时间 $t_{1/2}$ | $\ln 2/k$ | s |
| 平台强度 $F_\infty$ | 见模型 | 归一化单位 |
| 谷底强度 $F_0$ | 漂白谷底起 nb 帧归一化均值，自动剔除 NaN 帧；有效帧不足记 NA。**F0 为固定值，滑块截尾重拟合时不重新计算** | 归一化单位 |
| 移动组分率 $f_{mobile}$ | $(F_\infty-F_0)/(1-F_0)$ | 比例 |
| Mobile fraction（Recovery %，可移动组分率） | $100\,(F_\infty-F_0)/(1-F_0)$，即 $f_{mobile}\times100$（平台拟合口径，不依赖末帧实测）；论文术语以 Mobile fraction 为主，Recovery % 为同义百分比备注 | % |
| 固定组分率 $f_{immobile}$ | $1-f_{mobile}$ | 比例 |
| 双指数 $k_1,k_2$ / $\tau_1,\tau_2$ | 快、慢组分速率常数与时间常数；快/慢占比按振幅归一化 | s⁻¹ / s |
| 收敛标志 Converged | 最优 $k$ 是否落在网格内部；`boundary` 提示复核 | — |
| 拟合优度 $R^2$ | $1-\mathrm{SSE}/\mathrm{SST}$（OLS 网格求解器） | — |

### 6.4 曲线显示

* 黑色叉号 + 折线：归一化实测曲线；蓝色实线：OLS 网格求解器给出的拟合曲线；
* 坐标网格为 50% 透明度的灰色虚线；
* 纵轴按实测值与拟合值自适应留边，不再固定 0–1.2，避免高值帧被裁到坐标轴外；
* 拟合曲线按确认后的模型闭式求值，逐帧对应拟合段。

### 6.5 导出文件

点击 **Export CSV** 后在所选路径生成三个文件；导出时显式关闭并刷新文件句柄，避免缓冲未落盘产生空或残缺的 CSV。

* `***_curve.csv`：逐帧 `Frame, Time(单位), I_roi, I_ref, I_bg, B_corr, N_corr, Norm`；

* `***_summary.csv`：单样本汇总 `Image, Channel, Frame_interval_s, Time_unit, Bleach_frame, Pre_frames, Fit_end, Model, k_s-1, tau_s, t12_s, Plateau, F0, Mobile_fraction, Recovery_pct, Immobile_fraction, R2, Has_ref, Has_bg, Converged, k1, k2, tau1, tau2, Frac_fast, Frac_slow, Warnings`（`Fit_end` 为本次拟合实际采用的结束帧，1 基；`Recovery_pct` = 移动组分率 ×100；`Has_ref/Has_bg` 标注本次是否使用参照 / 背景 ROI；双指数列在单指数模型下为 NA；`Time_unit` 为帧间隔与时间轴单位，缺省 frame）；

* `***_audit.csv`：本次会话每次 Analyze 的参数留痕（时间、图像、通道、dt、时间单位 Time_unit、dt 来源、前段帧数、基线帧数、模型、自动/手动漂白帧、结束帧、是否含参照/背景、关键拟合指标、收敛标志、滑块重拟次数 Refit_count、末次重拟时间 Last_refit、告警），追加记录，便于复核与回溯；时间单位按每条记录各自保存，跨不同单位批次不会串标；

* **Export Figure**：将当前动态窗口曲线图（实测点 + 拟合线）同时保存为可缩放矢量 PDF 与高分辨率 PNG（2×，1520×1000）；线条、文字与网格在 PDF 中为矢量对象，放大不糊。

### 6.6 参照 / 背景缺失口径

* 参照 ROI 可选：缺失时归一化仅按漂白区基线 $B(t)/\bar B_{pre}$，不做参照校正；结果区与 summary CSV 的 `Has_ref` 标注为 `no`；
* 背景 ROI 可选：缺失时不做背景扣除（按原始强度处理），结果区与 `Has_bg` 标注为 `no`；
* 分析 / 重拟失败时保留上一次成功结果，不覆盖已得指标。

## 7. 注意事项与常见问题

* **无漂白 ROI**：在 ROI 面板 Assign 一个 Bleach ROI；面板缺少 RoiManager 时 Assign 会自动创建；

* **线 ROI / 点 ROI**：工具拒绝，请使用面 ROI（矩形 / 椭圆 / 自由手绘）；

* **漂白帧为第 1 帧**：缺少 pre-bleach 段，无法归一化，需检查图像顺序；

* 背景扣除后漂白前非正：多为背景 ROI 选偏或图像质量问题；

* **拟合不收敛 / 指标为 NA**：曲线与绘图照常输出，$\tau$、$t_{1/2}$ 记为 NA，结果区给出警告；

* **移动组分率越出 [0,1]**：保留原值并警告，优先回看噪声、漂白帧定位与模型选择；

* **低信噪比**：建议先做高斯 / 中值滤波，或调整基线帧数；$F_0$ 用少帧均值，单点最小值容易被噪声带偏；

* **多通道**：确认通道拆分后选取的是目标通道；参照区须在同一通道内；

* **拟合段晚于漂白帧却仍报错 / 无恢复帧**：报错会区分两种情况——① 手动填的结束帧早于漂白帧：把结束帧改为漂白帧之后，或留空由工具取自动建议帧；② 自动谷底误落到末尾暗帧（持续光漂白使尾部更暗）：取消“Auto detect bleach frame”，手动输入真实漂白帧号。报错与结果区会给出“全段最低背景扣除 ROI 均值所在帧及数值”（Min B-corrected ROI mean）：若该值接近 0、落在暗背景区，说明 Bleach 角色 ROI 指到了背景/参照区，需要在面板重新 Assign 到明亮的漂白细胞；结果区同时显示 C/Z/T 维度，便于判断是否被当成多切片栈；

* **NCC 对齐被跳过 / 弱匹配**：锚点 ROI 内对比度不足、像素过少，或搜索半径内找不到对应特征；结果区给出警告并按未对齐栈继续。复核 Bleach ROI 是否紧套目标、排除邻近亮点；弱相关或峰间距过小的帧会计入 `NCC registration: x/y frames weak/ambiguous` 警告。目标自身独立运动时，按目标锚定会跟随其运动，背景未必被稳住，这是目标锚定的固有取舍。
* **对齐效果判断**：NCC 逐帧在 ±5 px 内枚举整数平移，取归一化互相关主峰；漂白谷底对比度低、相关系数下降属正常，可结合警告帧回看对齐是否跳变。

## 8. 已知限制与后续扩展

* 双指数（快 / 慢组分）模型已提供；若两时间常数接近、采样间隔较粗，快/慢组分可能难以稳定区分，结果区会给出收敛边界提示，需结合 SNR 与采样率复核；

* 不做批量多文件分析；当前 audit CSV 记录本会话逐次 Analyze，组间检验（t / Mann-Whitney U）需后续另接；

* 不计算扩散系数 $D$；需要定量 $D$ 时走 PyFRAP 这类 PDE 仿真反演路线；

* 时序对齐为内置 NCC 纯平移（首帧参考、Bleach ROI 锚定）；仅支持平移，不含旋转 / 缩放 / 非刚性形变；

* 滑块截尾仍以人工判断为准；未手动指定结束帧时，工具默认按平台段自动建议端点（Suggested）拟合，若尾部仍有明显漂移应收紧端点并复核模型。

## 9. 故障排查

| 现象 | 可能原因 | 处理 |
| -- | -- | -- |
| Run 后无窗口 | 脚本未以 Python/Jython 语言打开 | Script Editor 确认语言为 Python，重新 Run |
| 指标全 NA | 拟合段点数不足或曲线无恢复 | 检查漂白帧、ROI 位置与图像质量；滑块留出 ≥3 个拟合点 |
| 参照校正后曲线 >1 持续上漂 | 参照区也被漂白或选入运动结构 | 重选未漂白参照区 |
| Apply 对齐后仍按未对齐栈分析 | 锚点对比度不足 / 像素过少 / 弱匹配 | 复核 Bleach ROI 紧套目标、排除邻近亮点；查看结果区 Warnings 中的弱匹配帧 |
| 中文乱码 | 系统编码 | 不影响计算；结果以 CSV/ResultsTable 为准 |
| 导出 CSV 为空 / 残缺 | 文件句柄未关闭未落盘，或保存路径只读、未先 Analyze | 已改为显式关闭落盘；先点 Analyze，再选有写权限的路径；若仍为空，反馈保存路径与报错提示 |
