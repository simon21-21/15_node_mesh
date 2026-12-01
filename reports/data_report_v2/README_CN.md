# CAVE 数据可视化与理论实验报告 V2

版本：2026-10-27。Data0和Dataset0指同一四天合成数据集。

## 文件

- CAVE_Data_Report_V2_CN.pdf / docx / html：保留原报告指定14节，重新绘制图形。
- CAVE_Theory_Experiments_CN.pdf / docx / html：按桌面科技报告PDF的章节和理论、实验写法编排。
- Research_and_Visualization_Review_CN.md：15个Kaggle项目/获奖复盘、15篇近期论文及图形决策。
- figures：18张独立图，每张提供矢量PDF、SVG与300dpi PNG。
- experiments：检查点、预测、故障副本、节点准入轨迹、阈值及指标。
- *_results.csv：便于重绘和核查的结果表。
- study_data.npz / study_protocol.json：五种物理模态、29通道、5760分钟派生视图和完整协议。
- information_grains.jsonl：1152个五分钟颗粒；不含目标标签。
- experiments/quality_fused_grains.bin：59个质量融合颗粒，328字节/块。
- validation_report.json / document_validation.json：源数据、模型输出与文档校验。

## 复现

压缩包保留项目相对目录。将其中reports目录放入现有项目根目录。完整原始采集数据和Dataset0沿用现有项目文件。可直接使用已打包的study_data.npz重训，prepare_study.py仅用于从原始Dataset0重新派生。

使用本项目research/.venv/Scripts/python.exe运行：

    python reports/data_report_v2/prepare_study.py
    python reports/data_report_v2/run_models.py
    python reports/data_report_v2/calibrate_forecasts.py
    python reports/data_report_v2/run_active_fusion.py
    python reports/data_report_v2/run_granules.py
    python -c "import sys;sys.path.insert(0,'reports/data_report_v2');import run_active_fusion as r;r.active_study(['KnowledgeUCB'])"
    python reports/data_report_v2/run_pipeline.py
    python reports/data_report_v2/build_visuals.py
    python reports/data_report_v2/author_reports.py
    python reports/data_report_v2/render_documents.py
    python reports/data_report_v2/validate_study.py

文档渲染另需python-docx、reportlab、Pillow。生成时使用主运行环境的Python，字体为宋体、黑体、微软雅黑和Times New Roman。研究环境精确版本见runtime_versions.json。实验使用CPU。

## 方法与控制

TimeFilter和CATCH使用官方模型核心的任务适配版本，来源和Git blob SHA见references/vendor_provenance.json。质量门控、多模态VQ和KnowledgeUCB是本项目实现。外部论文的公开成绩不替代本地结果。

新实验是60s节点准入，不替换CAVE原有0.5/1/3s设备采样。当前固件五个传感器分支统一调用WTVB02，CAVE在回放加载时更正设备型号并保留legacy_model。本次未烧录设备。原生C++单位测试因缺少主机编译器跳过，Dataset0全流校验通过。

35个源数据文件哈希一致。原始历史CSV、Dataset0观测、真值和特征文件未改写。早期故障探索保存在fault_metrics_exploratory_v1.json，最终故障使用新随机种子。原件科技报告.pdf未随包分发。
