# CAVE图表与结题报告：2026年11月5日版

本版共34组图、113个独立子图。原始数据、算法及已有实验结果保持冻结。图型沿用已确认方案，正文、图注和引用已同步更新。历史单轨迹七组实验放入附录A，未与十条最终留出轨迹合并计算独立重复。

## 文件与版式

`documents/`包含合并稿、理论与实验修订稿的PDF、Word、HTML、Markdown，以及结构化正文JSON。CAVE_结题报告_合并稿_20261105.pdf：52页；CAVE_结题报告_理论与实验修订稿_20261105.pdf：37页。PDF中直接嵌入矢量图。Word使用360 dpi PNG，并统一插入为15.5厘米宽。

`figures/`的34个同名文件各有PDF、SVG、PNG三种格式。独立图宽180毫米，最高210.0毫米。`panels/`保留113个独立子图，`legends/`保留可单独放置的图例。PDF文字使用嵌入式TrueType字体，SVG文字保持可编辑。中文采用微软雅黑，拉丁文字采用Arial。

## 落版检查

报告插图宽155毫米。坐标与刻度约9.00 pt，图内数据注释约9.50 pt，子图字母约10.33 pt。包含数学上下标后，实际最小字号约6.30 pt，最大约10.33 pt。全部图宽、真实Text对象和导出PDF均已检查。PNG为RGB、360 dpi，正文插入后的有效分辨率约418 dpi。

最终检查：文字越界0处，Type 3字体0个，SVG引用缺失0处，CRITICAL/MAJOR/MINOR均为0。独立图中文字比传统5—7 pt的出版字号更大，以适应中文报告阅读；上下标仍保持在5 pt以上。`audit/report_font_audit.json`记录实际报告页中的字号，`图表落版清单.csv`逐图列出尺寸和字号。

## 图型与编码

历史原字段改为全量ECDF，保留零值、极值及尾部局部窗。能力矩阵与质量矩阵保持离散编码，历史覆盖改用两个会话的真实经过时间。多源信号以节点×时间热图配合同一节点波形展示。逐日ECDF使用节点·分钟等权。

空间图分列三个时刻的均值风险与一幅共享速度标准差。无支持域使用灰色。标准差色标为0—0.18毫米/秒，覆盖有效支持域的最大值0.17488。风险分数和速度标准差保持不同量纲。隐藏位置密度图按三个位置分面，同时给出区间宽度。

模态组合使用成员矩阵与配对差值。故障类型使用类别×方法点阵。区域关联展示六条验证筛选规则的留出收益，保留两个负均值。模式编号采用类别栅格，原型总数另用阶梯曲线。消融图同时提供全范围和零附近放大图，二因素交互沿用原报告R10+R01−R11−R00的方向。

## 统计与来源

模型种子先在轨迹内平均。除图注另有说明，新增误差棒为独立轨迹均值或配对差值的95% t区间。原数值表保留原有bootstrap区间与Wilcoxon检验，两者在文中分别标明。跨种子ARI每个粒度只有一个汇总值，未将重复行视为独立重复。单轨迹时间块与随机种子不作为独立工程场景。

`source_data/`保存绘图数值和轴信息，空间风险另提供逐六边形CSV。旧串联编码图的三个配置补算了冻结模型逐块推理，汇总误差与原结果一致；未重新训练。`production_manifest.json`对应图型、子图、来源和图注。`audit/`保存字体、几何、SVG引用、数据哈希及数值检查。55个直接来源、31个旧版受保护文件及46条扩充轨迹的哈希检查均通过。

## 可重复运行

在项目根目录依次运行绘图、矢量组装与报告、审查、打包。保留当前项目的原数据与结果目录。绘图环境需要numpy、scipy、matplotlib、scikit-learn、threadpoolctl和torch；文档环境需要reportlab、pypdf、pdfplumber、python-docx和Pillow。PNG组装预览使用Poppler。中文字体来自本机Windows字体。

```powershell
.\research\.venv\Scripts\python.exe .\research\figure_production_20261105\produce_panels.py
```

其余三个脚本使用安装了文档依赖的Python依次执行：`assemble_report.py assemble reports`、`audit_delivery.py figures sources reports`、`deliver.py`。绘图风格模块保存在`research/figure_production_20261105/vendor/`，附原作者MIT许可。两种运行环境的版本信息保存在审查目录。

## 逐图清单

| 文件名 | 子图数 | 独立图尺寸/mm | 正文宽度/mm |
|---|---:|---:|---:|
| legacy_F03_sensor_capability | 1 | 180 × 91.0 | 155 |
| legacy_F06_real_distributions | 6 | 180 × 191.0 | 155 |
| legacy_F09_quality | 3 | 180 × 147.0 | 155 |
| legacy_F11_multimodal_history | 10 | 180 × 202.0 | 155 |
| legacy_F12_distribution_shift | 3 | 180 × 138.0 | 155 |
| legacy_F13_risk_functions | 3 | 180 × 136.0 | 155 |
| legacy_F15_spatial_risk_uncertainty | 4 | 180 × 134.0 | 155 |
| legacy_F16_local_gp | 2 | 180 × 91.0 | 155 |
| legacy_F17_spatial_validation | 5 | 180 × 210.0 | 155 |
| legacy_F18_feedback_drift | 4 | 180 × 138.0 | 155 |
| legacy_F19_adaptive_schedule | 2 | 180 × 139.0 | 155 |
| 01_framework | 1 | 180 × 146.0 | 155 |
| 02_active_quality | 2 | 180 × 135.0 | 155 |
| 03_granulation_scheme | 4 | 180 × 152.0 | 155 |
| 04_dataset | 3 | 180 × 124.0 | 155 |
| 05_topology | 3 | 180 × 154.0 | 155 |
| 06_active_budget | 3 | 180 × 153.0 | 155 |
| 07_sampling_timeline | 4 | 180 × 190.0 | 155 |
| 08_multimodal | 3 | 180 × 183.0 | 155 |
| 09_faults | 4 | 180 × 162.0 | 155 |
| 10_codec | 3 | 180 × 142.0 | 155 |
| 11_grain_forecast | 4 | 180 × 196.0 | 155 |
| 12_relations | 1 | 180 × 114.0 | 155 |
| 13_grain_evolution | 4 | 180 × 204.0 | 155 |
| 14_ablation | 3 | 180 × 209.0 | 155 |
| 15_robustness | 4 | 180 × 209.0 | 155 |
| 16_advanced_cost | 2 | 180 × 152.0 | 155 |
| legacy_E01_forecast | 6 | 180 × 191.0 | 155 |
| legacy_E02_fault_quality | 2 | 180 × 84.0 | 155 |
| legacy_E03_active_budget | 2 | 180 × 85.0 | 155 |
| legacy_E04_compression | 3 | 180 × 128.0 | 155 |
| legacy_E05_knowledge_evolution | 3 | 180 × 174.0 | 155 |
| legacy_E06_knowledge_feedback | 3 | 180 × 193.0 | 155 |
| legacy_E07_joint_pipeline | 3 | 180 × 156.0 | 155 |
