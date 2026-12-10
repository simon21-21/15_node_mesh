"""File-level single-type proposals from raw inspection; never fault ground truth."""
from pathlib import Path
import csv,hashlib,json,os
ROOT=Path(__file__).resolve().parent;PROJECT=Path(os.environ.get('MONITOR_PROJECT',str(ROOT.parents[1])))
PROPOSALS={
 'sensor_mesh_20261113_162647.csv':dict(proposed_type='distance_change',proposed_node=2,confidence='低',name='距离变化/测距质量异常',reason='有效距离在146–6383mm间变化，但1016行中705行是无效距离；振动同时有脉冲，无法仅凭CSV区分目标移动、操作扰动或测距失效。'),
 'sensor_mesh_20261123_152738.csv':dict(proposed_type=None,proposed_node=None,confidence='未能确定',name='待确认',reason='节点13水浸原始状态0/1切换，距离也有变化；节点11湿度约40–72.8%RH且温度下降，节点4短段有姿态变化。这些变化分布在不同时段，无法可靠确定哪一路是唯一的目标异常。'),
 'sensor_mesh_20261124_154616.csv':dict(proposed_type='inclination',proposed_node=4,confidence='较强',name='倾角/姿态变化',reason='Roll先较长时间维持约15.1°，随后形成约16.7°、25°、13°、7.5°等持续平台；最大振速约3.47mm/s且主要为短脉冲，更像姿态操作的伴随响应。'),
 'sensor_mesh_20261124_160655.csv':dict(proposed_type='vibration',proposed_node=4,confidence='中等',name='振动/机械扰动',reason='后段出现持续抬高和密集脉冲，最大轴振速约278.77mm/s；同时存在较大姿态变化和时钟回退段，不能排除装置被转动或重新放置，需核对实际操作。')}
def main():
    inventory=json.loads((ROOT/'recording_inventory.json').read_text(encoding='utf-8'))['records']
    previous={}
    path=ROOT/'file_anomaly_manifest.json'
    if path.exists():previous={r['file']:r for r in json.loads(path.read_text(encoding='utf-8'))['files']}
    records=[]
    for name,proposal in PROPOSALS.items():
        source=PROJECT/'data/1124'/name;digest=hashlib.sha256(source.read_bytes()).hexdigest()
        r=dict(file=name,sha256=digest,user_constraint_single_type=True,observed_nodes=sorted({i['node'] for i in inventory if i['file']==name}),
            **proposal,confirmed_type=None,confirmed_target_node=None,confirmed_intervals_pc=[],scoring_approved=False,label_source='raw_signal_review_proposal',
            note='Proposal only. One physical anomaly type may have multiple occurrences and affect auxiliary channels; unselected nodes are not automatically normal.')
        old=previous.get(name)
        if old and old['sha256']==digest:
            for key in ['confirmed_type','confirmed_target_node','confirmed_intervals_pc','scoring_approved']:r[key]=old.get(key,r[key])
        assert r['proposed_type'] is None or isinstance(r['proposed_type'],str)
        assert r['confirmed_type'] is None or isinstance(r['confirmed_type'],str)
        records.append(r)
    path.write_text(json.dumps(dict(user_constraint='one actual anomaly type per real CSV, not one label per fluctuating sensor',files=records,
        label_status='unconfirmed proposals; not used for P/R/F1 or neural training'),ensure_ascii=False,indent=2),encoding='utf-8')
    with (ROOT/'file_anomaly_candidates.csv').open('w',encoding='utf-8-sig',newline='') as f:
        fields=['file','proposed_type','proposed_node','confidence','confirmed_type','confirmed_target_node','scoring_approved','reason']
        w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows({k:r[k] for k in fields} for r in records)
    sensor_names={'vibration':'振动','distance':'距离','inclination':'倾角','temperature':'温度','humidity':'湿度','leak':'水浸'}
    lines=['# data/1124：实际节点与单一异常类型核查','',
        '依据你补充的实验设定：**每个真实文件只有一种实际异常类型，可能重复发生；一次操作可能同时影响多路传感器。** 下表按这个约束记录最多一个候选类型，不把每一路变化自动扩展成独立异常。候选来自原始信号观察，没有参照神经网络或固定阈值的输赢。','',
        '## 1. 文件里实际收到哪些节点','',
        '| 文件 | 节点 | 行数 | 实际传感器字段 | 注意事项 |','|---|---:|---:|---|---|']
    for r in inventory:
        notes=[]
        if r['node']==11:notes.append('温湿度复用字段不是倾角')
        if 'distance' in r['sensors']:
            s=r['sensors']['distance']['fields']['distance_mm'];notes.append(f"距离可用{s['valid_values']}行、无效{s['invalid_values']}行")
        if r['valid_masks'].get('0'):notes.append(f"{r['valid_masks']['0']}行无有效传感器标志")
        lines.append(f"| {r['file']} | {r['node']} | {r['rows']} | {'、'.join(sensor_names[k] for k in r['sensors'])} | {'；'.join(notes) or '按有效位解释'} |")
    lines+=['',
        '所以这批文件并不是15节点同时完整采集。没有该节点的记录，只能说文件中未收到，不能据此证明设备当时未上电。位标志有效也不保证数值物理可信，例如距离2147483648必须剔除。','',
        '节点4的kind=2表示振动＋倾角；节点11的kind=5表示振动＋温湿度；节点13的kind=6表示振动＋距离＋水浸。节点2是振动＋距离。振动为零可以是真实静止值，不能一概当作没启用。','',
        '## 2. 从数据排查得到的文件级候选','',
        '| 文件 | 候选单一类型 | 候选目标节点 | 判断把握 | 原始信号依据 |','|---|---|---:|---|---|']
    for r in records:lines.append(f"| {r['file']} | {r['name']} | {r['proposed_node'] if r['proposed_node'] is not None else '待确认'} | {r['confidence']} | {r['reason']} |")
    lines+=['',
        '“较强/中等/低”只是对原始曲线解释的把握，不是统计概率，也不是已确认的操作标签。11月23日文件暂不指定类型，以免把水浸、距离、湿度其中一个猜错后写成真值。','',
        '**目前最适合先核对的是11月24日15:46文件的倾角候选。** 若实际操作确实是倾斜，可将振动脉冲视作操作伴随响应；不能把同一文件再标一类独立的振动异常。16:06文件虽更像振动测试，但姿态变化也明显，仍保留未确认状态。','',
        '## 3. 原始曲线','',
        '下图按PC时间对齐实际收到的节点。无效距离用空值断开；超过10秒的空档、节点时间回退处分段绘制，没有跨缺测段画出虚假的连续变化。水浸0/1只表示记录状态，缺少极性确认时不直接命名“漏水/正常”。','']
    for r in records:lines+=['### '+r['file'],'',f"![{r['file']}](recording_figures/{Path(r['file']).stem}.png)",'']
    lines+=['## 4. 对后续训练和计分的约束','',
        '- 文件级异常类型、目标节点、逐段起止时间是三件事：只知道文件含某种异常，不能把全部行或全部节点都标异常。','- 当前登记表的`confirmed_type`和`confirmed_intervals_pc`留空，`scoring_approved=false`。候选不作为P/R/F1的故障真值。','- 11月24日15:46文件有86行valid_mask=0；直接把最早64行当正常有效帧会选错。时钟回退段和不同时刻的安装姿态也不能随意拼接。','- 11月23日节点4分成46、16、10条的短段，各自不足64条；不能跨回退段硬凑启动基准。','- 当前深网覆盖振动V/D六维、距离和Roll/Pitch的研究输入；温湿度、水浸没有在本次被伪装成已训练的深网输入。可靠振动频率和SR配置仍缺失。','',
        '`file_anomaly_manifest.json`保存每文件最多一个候选及待确认字段，CSV版本便于查看。重新运行汇总脚本会保留同哈希文件已有的确认字段。原始CSV不写入猜测标签。','',
        '返回[双方法教学图表](README.md)。','']
    (ROOT/'recording_review.md').write_text('\n'.join(lines),encoding='utf-8');print('Wrote 4 file-level proposals and real-node review; no fault truth assigned')
if __name__=='__main__':main()
