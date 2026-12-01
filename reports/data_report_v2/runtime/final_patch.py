
from pathlib import Path
import json
O=Path('reports/data_report_v2')
p=O/'references/review_sources.json';r=json.loads(p.read_text(encoding='utf-8'))
r['kaggle'] += [
 dict(id='K13',author='Philipp Singer / The Zoo',title='LANL Earthquake Prediction — 1st place solution',votes_snapshot=None,notebook_medal='竞赛冠军',url='https://www.kaggle.com/c/LANL-earthquake-Prediction/discussion/94390',author_writeup='https://medium.com/@ph_singer/1st-place-in-kaggle-lanl-earthquake-prediction-competition-15a1137c2457',review_depth='作者完整技术复盘',visual_pattern='用特征分布与KS统计比较训练和测试；少量互补特征；误差与分布一起解释',mapped_sections='12、17、算法对比',competition_rank='1st；作者主页与获奖复盘交叉确认'),
 dict(id='K14',author='mark4h',title='VSB_1st_place_solution',votes_snapshot=293,notebook_medal='Gold',url='https://www.kaggle.com/code/mark4h/vsb-1st-place-solution',review_depth='页面与索引；正文未取得',visual_pattern='仅用于高排名信号项目来源登记，未推断未读图形',mapped_sections='排名样本登记',competition_rank='作者题名1st；未取得完整榜单交叉核验'),
 dict(id='K15',author='mykper',title='LANL Earthquake Prediction — 9th place solution',votes_snapshot=None,notebook_medal='未核实',url='https://www.kaggle.com/competitions/LANL-Earthquake-Prediction/writeups/mykper-9th-place-solution',review_depth='获奖复盘页面；正文未取得',visual_pattern='登记排名复盘来源；不纳入源码图形总结',mapped_sections='排名样本登记',competition_rank='Kaggle复盘题名9th')]
for v in r['literature']:v['use']=v['use'].replace('；标题以原文为准','')
r['notes']='调研15个Kaggle项目/获奖复盘，其中8份检查完整笔记源码，另读取冠军作者完整技术复盘。赞数是检索索引快照，笔记奖牌和竞赛排名分开记录。外部论文的基准成绩不作为Dataset0成绩。'
p.write_text(json.dumps(r,ensure_ascii=False,indent=2),encoding='utf-8')
p=O/'author_reports.py';s=p.read_text(encoding='utf-8-sig')
s=s.replace('调研覆盖12个Kaggle项目页面，其中8份检查了公开镜像中的完整笔记源码。','调研覆盖15个Kaggle项目与获奖复盘，其中8份检查了公开镜像中的完整笔记源码，并读取LANL冠军作者的完整技术复盘。')
s=s.replace('完整来源和源码哈希见调研附录。','LANL冠军方案通过特征分布和KS统计研究分布差异，新版据此增加逐日ECDF与经验相关诊断。完整来源、名次核验深度和源码哈希见调研附录。')
# Add numerical GP example to the retained chapter 16.
anchor="section(D,'17 空间相关性与隐藏位置验证',"
s=s.replace(anchor,"""ex=rd(O/'local_gp_example.json')
D[-1]['blocks'].append(p(f"数值例：q=({ex['q'][0]:.3f},{ex['q'][1]:.3f})m，t={ex['time_s']/3600:.2f}h。将12个固定点贡献相加并加回0.08mm/s先验后，μ={ex['mean']:.5f}mm/s，σ={ex['sd']:.5f}mm/s，六边形风险={ex['score']:.4f}。"))
"""+anchor)
# Remove misleading single-use test language from the methodological report.
s=s.replace('测试段一次评价。','测试段按固定配置评价。')
# Insert actual joint pipeline experiment before the next section.
anchor="section(T,'2.3.3.5 信息颗粒增生与知识反馈结果',"
s=s.replace(anchor,"""pipe=rd(E/'fusion_pipeline_metrics.json')
T[-1]['blocks'].extend([fig('E07_joint_pipeline'),p('将质量门控与编码器串联后，seed11测试副本的归一化RMSE由直接编码故障数据的0.56113降至0.39446；无注入故障参照为0.37723。质量门控减少了尖峰对窗口均值和尺度元数据的污染。59个融合颗粒已写为19,352字节二进制载荷，并完成独立解码和数值重建检查。')])
"""+anchor)
s=s.replace('最后生成图表与文档。','随后运行run_pipeline.py验证质量处理到融合编码的串联，再生成图表与文档。')
s=s.replace('新增信息颗粒保存到information_grains.jsonl。','新增信息颗粒保存到information_grains.jsonl，质量融合后的传输载荷保存到quality_fused_grains.bin。')
p.write_text(s,encoding='utf-8')
p=O/'build_visuals.py';s=p.read_text(encoding='utf-8-sig')
s=s.replace("cmap='magma' if col==0 else 'Blues'","cmap='YlOrRd' if col==0 else 'Blues'")
s=s.replace("fig.colorbar(im,ax=ax,fraction=.04,label='有效比例')","im.cmap.set_bad('#DCE4E9');fig.colorbar(im,ax=ax,fraction=.04,label='有效比例')")
s=s.replace("save(fig,'F09_quality'","im.cmap.set_bad('#DCE4E9')\nsave(fig,'F09_quality'")
anchor="(O/'figure_index.json').write_text("
extra="""pipeline=read(E/'fusion_pipeline_metrics.json')
fig,axs=make(1,2,h=3.0,w=7.2)
labels=['无故障参照','故障直接编码','质量门控后编码']
rows=pipeline['results'];ax=axs[0,0];ax.bar(labels,[r['normalized_rmse'] for r in rows],color=[B,OCH,T],width=.55)
lab(ax,'(a) 质量剔除与融合编码串联','','归一化RMSE')
ax=axs[0,1]
for j,mod in enumerate(['velocity','inclination','distance']):
 vals=[r[mod+'_mae'] for r in rows];ax.plot(range(3),vals,marker='o',color=COL[j],label=mod)
ax.set_yscale('log');ax.set_xticks(range(3),labels);lab(ax,'(b) 结构响应重建误差','','原单位MAE（各曲线单位不同）');ax.legend(fontsize=7)
save(fig,'E07_joint_pipeline','图2-7 质量处理到五模态编码的串联实验。门控后归一化RMSE为0.39446，无故障编码参照为0.37723。','seed11；59块；恢复值有效性位为0；19,352bytes载荷独立解码通过')
"""
# Different units in (b) should be ratios so comparison is valid.
extra=extra.replace("vals=[r[mod+'_mae'] for r in rows]","vals=[r[mod+'_mae']/rows[0][mod+'_mae'] for r in rows]").replace("原单位MAE（各曲线单位不同）","MAE / 无故障编码参照")
s=s.replace(anchor,extra+anchor);p.write_text(s,encoding='utf-8')
p=O/'render_documents.py';s=p.read_text(encoding='utf-8-sig')
s=s.replace("else:story.append(Paragraph(txt(sec['title']),sub if level==2 else heading))","""else:
   if science and sec['title'].startswith('2.3.3'):story.append(PageBreak())
   story.append(Paragraph(txt(sec['title']),sub if level==2 else heading))""")
s=s.replace("if i and not science:doc.add_page_break()","if i and (not science or sec['title'].startswith('2.3.3')):doc.add_page_break()")
p.write_text(s,encoding='utf-8')
