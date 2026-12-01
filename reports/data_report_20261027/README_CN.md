# CAVE 数据可视化报告

2026-10-27，历史采集与Dataset0分别统计。

- CAVE_Data_Report_CN.pdf：24页正式报告。
- CAVE_Data_Report_CN.html：带目录的离线版。
- Methods_and_Data_Dictionary_CN.md：完整方法、参数、公式与口径。
- figures/：全部报告页面的SVG和PNG；paper_figures/：核心统计图的独立PDF/SVG/300dpi PNG。
- CSV：会话、通道分布、周期、逐日分布、空间验证、采集参数与字段表。
- audit_summary.json / report_manifest.json：统计、来源哈希、验证记录。
- analyze.py / build_report.py / export_appendix.py：只读分析脚本。

## 重现

在项目根目录依次运行：

    .\\research\\.venv\\Scripts\\python.exe reports\\data_report_20261027\\analyze.py
    .\\research\\.venv\\Scripts\\python.exe reports\\data_report_20261027\\build_report.py
    .\\research\\.venv\\Scripts\\python.exe reports\\data_report_20261027\\export_appendix.py

使用既有NumPy/SciPy/Matplotlib及Microsoft YaHei。运行只写报告目录，输入在data/与cave_monitor/data/Dataset0，报告包不重复打包完整原始观测。

实测精度、逐会话场景/安装和SGF物理单位的证据缺口已明确标注；规则风险及合成标签不解释为坍塌概率。
