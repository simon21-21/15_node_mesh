# Data0扩充、算法与结题实验交付

主要文档位于documents。CAVE_结题报告_合并稿保留旧报告的数据、参数、分布、预处理、风险、空间推断与巡检章节，并加入本轮理论与实验。CAVE_结题报告_理论与实验修订稿可直接合并进结题材料。两者提供Word、PDF、Markdown和离线HTML。

数据说明、文献设计、结题指标与修改记录分别独立交付。figures含16组中文图的SVG、PDF、320dpi PNG、绘图数据及来源索引。results保存全部开发、失败、最终留出、基线、消融、编码及统计输出。audit含原文件保护哈希、逐轨迹统计与可执行检查记录。

## 复现环境

主环境为项目research/.venv，依赖见research/data0_extension/requirements.txt。文档渲染另需python-docx、reportlab、Pillow、pypdf。字体使用Windows宋体、黑体、微软雅黑、Times New Roman与Cambria Math。官方基线由research/data0_extension/official_cores.py载入reports/data_report_v2/vendor，不依赖旧版study_data。

以下命令从项目根执行，已存在结果按运行器断点续算。原始历史数据和原Data0不重新生成。

```powershell
python research/data0_extension/generate.py
python research/data0_extension/fit.py
python research/data0_extension/run_suite.py tune
python research/data0_extension/run_suite.py test
python research/data0_extension/refine_fusion.py
python research/data0_extension/fusion_refinement.py
python research/data0_extension/module_studies.py fusion
python research/data0_extension/module_studies.py quality
python research/data0_extension/module_studies.py codec
python research/data0_extension/advanced_baselines.py
python research/data0_extension/quality_comparison.py
python research/data0_extension/robustness.py
python research/data0_extension/confirmatory.py
python research/data0_extension/module_studies.py --confirmatory fusion
python research/data0_extension/fusion_refinement.py --confirmatory
python research/data0_extension/module_studies.py --confirmatory quality
python research/data0_extension/advanced_holdout.py
python research/data0_extension/quality_comparison.py --confirmatory
python research/data0_extension/knowledge_study.py --confirmatory
python research/data0_extension/statistics.py
python research/data0_extension/validate.py
python research/data0_extension/figures.py
python research/data0_extension/author_report.py
python research/data0_extension/auxiliary_documents.py
python research/data0_extension/render_report.py
python research/data0_extension/validate_documents.py
```

audit.py用于首次建立原文件保护基线，交付后不要覆盖该基线。validate.py执行既有基线比较。若希望从空目录重建，请保留audit和literature的原始审查依据。正式结果以documents报告和results/statistics.json为准，勿将早期inspect输出或pilot_validation当作最终结果。

完整新数据约130MiB，可用生成配置重建。交付包将研究证据与完整数据分别打包，避免把潜在通道数、有效标量数与历史CSV行数混用。
