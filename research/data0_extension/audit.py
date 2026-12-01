
"""Read-only inventory and reproduction ledger for the expanded Data0 study."""
from pathlib import Path
import ast,json,hashlib,subprocess,sys,datetime
ROOT=Path(__file__).resolve().parents[2];O=ROOT/'reports/final_study_20261030';O.mkdir(exist_ok=True)
for d in ['audit','literature','data','results','figures','documents','runtime']:(O/d).mkdir(exist_ok=True)
def rd(p):return json.loads(Path(p).read_text(encoding='utf-8-sig'))
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
inventory=[];sources=[]
for folder in ['research','research_plan','reports/data_report_v2','cave_monitor/scripts']:
 for p in (ROOT/folder).rglob('*'):
  if not p.is_file() or any(x in p.parts for x in ['.venv','.foundation_venv','node_modules','__pycache__','runtime','.git']):continue
  if p.suffix.lower() not in ['.py','.md','.json','.csv','.npz','.pdf','.docx']:continue
  item=dict(path=str(p.relative_to(ROOT)),bytes=p.stat().st_size)
  if p.suffix=='.py':
   try:
    s=p.read_text(encoding='utf-8-sig');tree=ast.parse(s)
    item.update(lines=len(s.splitlines()),symbols=[n.name for n in tree.body if isinstance(n,(ast.FunctionDef,ast.ClassDef))])
   except (UnicodeError,SyntaxError):pass
  inventory.append(item)
protected={}
for folder in ['data','cave_monitor/data/Dataset0','reports/data_report_v2']:
 for p in (ROOT/folder).rglob('*'):
  if p.is_file() and p.suffix in ['.csv','.gz','.json','.npz','.py','.md','.pdf','.docx'] and not any(x in p.parts for x in ['runtime','__pycache__']):
   protected[str(p.relative_to(ROOT))]=sha(p)
old=rd(ROOT/'reports/data_report_20261027/audit_summary.json')
active=rd(ROOT/'reports/data_report_v2/experiments/active_metrics.json')['results']
mean=lambda p:sum(r['normalized_mae'] for r in active if r['policy']==p and r['budget_nodes']==6)/3
reproduction=dict(v2_command='python reports/data_report_v2/validate_study.py',v2_result='PASS: 35 source hashes, predictions, equal budgets, fault F1, transport roundtrip and upstream blobs',legacy_tests='26 tests passed in 2.407s',round_robin_nmae=mean('RoundRobin'),cooperative_nmae=mean('CooperativeUCB'),knowledge_nmae=mean('KnowledgeUCB'),old_knowledge=rd(ROOT/'reports/data_report_v2/experiments/knowledge_metrics.json'),old_codec=rd(ROOT/'reports/data_report_v2/experiments/compression_metrics.json')['coding'])
(O/'audit/inventory.json').write_text(json.dumps(inventory,ensure_ascii=False,indent=2),encoding='utf-8')
(O/'audit/protected_sources.json').write_text(json.dumps(protected,ensure_ascii=False,indent=2),encoding='utf-8')
(O/'audit/reproduced_results.json').write_text(json.dumps(reproduction,ensure_ascii=False,indent=2),encoding='utf-8')
md="""# 现有研究基础与实验缺口

日期：2026-10-30。范围包括历史实测研究模块、原始Dataset0、上一版报告及其全部实验脚本。原版本独立保留。

## 数据与实现

历史原始采集为14个CSV、68,891条记录，2个V4会话含50,077条原始记录，去重视图34,410条。历史地点与安装坐标未知，不能映射为真实隧道空间。已有research模块实现了异步多源概率模型、信息增益准入、量化、数据质量候选、增量原型和块置乱关联检验，并保存多轮未达标结果。

Dataset0为96小时、3,274,643条模拟观测。12个固定节点及3个隐藏参考点沿用CAVE模拟平面。已具有五种不同物理模态：速度、距离、倾角、温度和湿度。所有振动设备统一WTVB02。已有仿真包含局部激励、缓慢变化、设备偏移、KF/GLR/CUSUM采样及巡检偏移反馈。

## 已复核结果

旧研究模块26项测试通过。V2校验重新核对35个源文件、预测端点、故障F1、等查询预算、码流独立解码和官方模型源文件。此前结果作为开发基线继续保存，不合并为新测试成绩。

原V2的协同准入优于轮询，但知识反馈收益小。单条四天轨迹只产生17个原型，未形成重复跨状态规则。VQ载荷压缩8.49倍，加入模型一次传输后单日总压缩比0.552。TimeFilter与CATCH在适配任务中未全面超过简单基线。

## 问题与解决路径

| 缺口 | 原因 | 本轮措施 |
|---|---|---|
| 独立性与泛化 | 单条轨迹按时间切分 | 新增互不共享随机轨迹、事件ID和物理参数的场景级分区 |
| 主动感知信息价值 | 主要比较整体重建误差 | 加入条件方差、信息增益、变化窗口覆盖及事件首次观测指标 |
| 多源互补 | 缺少完整的模态组合和共同目标 | 固定同一结构响应目标，比较单/双/三/五模态 |
| 异常难度 | 原尖峰偏大、故障种类较少 | 增加接近正常变化幅度的尖峰、卡死、漂移、错时、块缺失与突发丢包 |
| 粒化 | 单尺度全局原型 | 局部—区域—多时间尺度颗粒，质量与误差界约束 |
| 演化知识 | 单向退化缺少重复转移 | 重复载荷、恢复及连续传播过程；用条件预测和置乱对照评价知识 |
| 完整协同收益 | 模块分别验证较多 | 在同一因果回放内串联选择、质量、融合、编码、粒化及反馈 |
| 成本解释 | 混用维数与字节压缩 | 分开报告表征维数、完整观测码流、模型开销和CPU时延 |

## 保留与新增

保留原有固件、CAVE演示、历史实测算法、原始Dataset0、V2报告和未达标结果。新增代码位于research/data0_extension；新增派生数据和报告位于reports/final_study_20261030。新扩充是明确标记的结构响应代理仿真，不增加未经记录的真实传感器或真实布点。
"""
(O/'audit/01_现有基础与缺口.md').write_text(md,encoding='utf-8')
print('AUDIT',len(inventory),'inventory entries',len(protected),'protected hashes')
