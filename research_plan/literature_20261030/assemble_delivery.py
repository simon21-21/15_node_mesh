from harvest import *
from paper_notes import NOTES
from collections import Counter
import csv, os, hashlib, subprocess, concurrent.futures
OUT=ROOT/'deliverables';(OUT/'papers').mkdir(exist_ok=True)
CAT={'A_systems':'网络与多源感知系统','B_mobile':'移动机器人与主动信息获取','C_methods':'时序、异常与可信推断方法'}
SHORT={'IEEE Transactions on Mobile Computing':'TMC','IEEE Transactions on Robotics':'TRO','IEEE Transactions on Wireless Communications':'TWC','IEEE Journal on Selected Areas in Communications':'JSAC','IEEE Transactions on Networking':'ToN','IEEE Robotics and Automation Letters':'RAL','2025 IEEE International Conference on Robotics and Automation (ICRA)':'ICRA'}
def slug(s):return re.sub(r'[^a-zA-Z0-9]+','-',s).strip('-')[:66]
def escaped(s):return html.escape(str(s),quote=True)
def materialize():
 records=json.loads((ROOT/'selected_records.json').read_text(encoding='utf8'))
 fixes={'Q083':'Runxi Huang and Mingxuan Yu and Mingyu Tsoi and Xiaomin Ouyang','Q173':'Seungjae Baek and Brady Moon and Seungchan Kim and Muqing Cao and Cherie Ho and Sebastian Scherer and Jeonghwan Jeon'}
 for r in records:
  q=r['pool_id']
  if q in fixes:r['authors_text']=fixes[q];r['authors_verification']='manuscript_first_page_and_author_publication_list'
  assert r.get('authors_text'),q
  venue=SHORT.get(r['venue'],r['venue']);r['venue_short']=venue
  fn=f'{r["id"]}_{r["year"]}_{slug(venue)}_{slug(r["title"])}.pdf'
  r['local_pdf']='papers/'+fn;target=OUT/r['local_pdf'];source=ROOT/'pdf_pool'/f'{q}.pdf'
  if not target.exists():
   try:os.link(source,target)
   except OSError:
    import shutil;shutil.copy2(source,target)
  r['tags'],r['research_note']=NOTES[q];r['category_cn']=CAT[r['category']]
 # Verify every original PDF with a second, native parser.
 info=r'C:\Users\13308\.cache\codex-runtimes\codex-primary-runtime\dependencies\native\poppler\Library\bin\pdfinfo.exe'
 def verify(r):
  p=OUT/r['local_pdf'];b=p.read_bytes();x=subprocess.run([info,str(p)],capture_output=True,timeout=25)
  stdout=x.stdout.decode('utf8',errors='replace');m=re.search(r'^Pages:\s*(\d+)',stdout,re.M)
  return dict(id=r['id'],pool_id=r['pool_id'],pdfinfo_exit=x.returncode,pages_native=int(m[1]) if m else None,sha256=hashlib.sha256(b).hexdigest(),bytes=len(b),eof_present=b'%%EOF' in b[-4096:],error=x.stderr.decode('utf8',errors='replace')[:1000])
 checks=list(concurrent.futures.ThreadPoolExecutor(8).map(verify,records))
 for r,c in zip(records,checks):
  assert c['pdfinfo_exit']==0 and c['pages_native']==r['pages'] and c['sha256']==r['sha256'] and c['eof_present'],c
 assert len(records)==100 and len(list((OUT/'papers').glob('*.pdf')))==100
 assert len({r['sha256'] for r in records})==100
 assert len({re.sub(r'[^a-z0-9]','',r['title'].lower()) for r in records})==100
 # Do not duplicate paper abstracts/full text in the exported metadata.
 exportkeys=['id','title','authors_text','year','venue','venue_short','doi','landing_url','pdf_url','local_pdf','download_version','category_cn','tags','research_note','pages','bytes','sha256','title_validation','publication_date_basis','registered_date','retrieved_on']
 exported=[{k:r.get(k,'') for k in exportkeys} for r in records]
 (OUT/'literature_manifest.json').write_text(json.dumps(exported,ensure_ascii=False,indent=2),encoding='utf8')
 with (OUT/'100篇文献目录.csv').open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,fieldnames=exportkeys);w.writeheader();w.writerows(exported)
 bib=[]
 for r in records:
  article=r['venue'] not in ['NeurIPS','ICML','RSS','SenSys','MobiSys','MobiCom','IROS','AAAI'] and 'ICRA' not in r['venue']
  def safe(s):return str(s).replace('&','\\&').replace('%','\\%').replace('_','\\_')
  fields={'title':'{'+r['title']+'}','author':r['authors_text'],'year':r['year'],'journal' if article else 'booktitle':r['venue'],'url':r['landing_url'],'file':r['local_pdf']}
  if r.get('doi'):fields['doi']=r['doi']
  bib.append('@'+('article' if article else 'inproceedings')+'{'+r['id']+',\n'+',\n'.join('  '+k+' = {'+safe(v)+'}' for k,v in fields.items())+'\n}')
 (OUT/'references.bib').write_text('\n\n'.join(bib)+'\n',encoding='utf8')
 # Replace source IDs in authored reports with portable local and official links.
 lookup={r['pool_id']:r for r in records}
 for p in OUT.glob('0[123]_*.md'):
  s=p.read_text(encoding='utf8')
  def cite(m):
   r=lookup[m[1]];return f'[{r["id"]}]({r["landing_url"]})'
  s=re.sub(r'\{\{(Q\d+)\}\}',cite,s);assert not re.search(r'\{\{Q\d+',s)
  p.write_text(s,encoding='utf8')
 index=['# 100 篇文献：筛读简注与重点阅读索引','', '每篇均有本地原始 PDF。简注用于说明研究关联与使用边界，不代替完整复现。P001–P100 为本次核心库编号；年份为正式会议／期刊归属，文件版本另列。','']
 for cat in CAT:
  index+=['## '+CAT[cat],'']
  for r in records:
   if r['category']!=cat:continue
   index += [f'### {r["id"]} · {r["title"]}', '',f'**{r["venue_short"]} {r["year"]}** · {r["pages"]} 页 · {r["tags"]}', '',r['research_note'],'',f'[本地全文]({r["local_pdf"]}) · [正式出处／作者记录]({r["landing_url"]})'+(f' · DOI: `{r["doi"]}`' if r.get('doi') else ' · 官方论文集页面作为永久入口'),'', '作者：'+r['authors_text'],'']
 (OUT/'100篇文献筛读与重点阅读索引.md').write_text('\n'.join(index),encoding='utf8')
 audit=dict(core_papers=100,unique_sha256=100,pdf_native_validation_passed=100,window_start='2024-10-30',window_end='2026-10-30',by_year=dict(Counter(r['year'] for r in records)),by_venue=dict(Counter(r['venue_short'] for r in records)),by_category=dict(Counter(r['category_cn'] for r in records)),total_bytes=sum(r['bytes'] for r in records),all_authors_present=True,doi_present=sum(bool(r.get('doi')) for r in records),doi_note='部分PMLR或作者稿未提供可核验DOI，以官方论文集URL引用；未补造DOI。',selection_excluded_pool_ids=sorted({'Q012','Q026','Q052','Q054','Q218','Q219','Q224'}),limitations=['公开全文可得性偏差','方法论文与直接无线传感系统论文分开标注','摘要筛读与关键章节定向核查，未声称逐字精读100篇','核心库不包含未经核验正式发表的纯预印本'],pdf_checks=checks)
 (OUT/'library_audit.json').write_text(json.dumps(audit,ensure_ascii=False,indent=2),encoding='utf8')
 (ROOT/'selected_records.json').write_text(json.dumps(records,ensure_ascii=False,indent=2),encoding='utf8')
 return records,audit
def html_catalog(records,audit):
 rows=[]
 for r in records:
  rows.append(f'<tr data-year="{r["year"]}" data-cat="{escaped(r["category_cn"])}"><td class="id">{r["id"]}</td><td><a class="paper" href="{escaped(r["local_pdf"])}">{escaped(r["title"])}</a><p>{escaped(r["research_note"])}</p><small>{escaped(r["tags"])}</small></td><td>{escaped(r["venue_short"])}<br><small>{r["year"]} · {r["pages"]}页</small></td><td><a href="{escaped(r["local_pdf"])}">本地 PDF</a><br><a href="{escaped(r["landing_url"])}">出处</a></td></tr>')
 cats=''.join(f'<option>{escaped(c)}</option>' for c in CAT.values())
 counts=' · '.join(f'{escaped(k)} {v} 篇' for k,v in audit['by_category'].items())
 page='''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>无线传感网络与移动监测 · 100篇论文与两个课题</title><style>
 :root{color-scheme:light}*{box-sizing:border-box}body{margin:0;background:#f4f6f4;color:#1d302b;font:16px/1.7 "Segoe UI","Microsoft YaHei",sans-serif}main{max-width:1250px;margin:auto;padding:48px 30px}header{border-bottom:1px solid #cad6d0;padding-bottom:30px}.eyebrow{font-size:13px;color:#587267;letter-spacing:2px}h1{font-size:35px;line-height:1.4;margin:14px 0}h2{font-size:21px}a{color:#16705b;text-decoration:none}a:hover{text-decoration:underline}.intro{max-width:900px;color:#52645d}.cards{display:grid;grid-template-columns:repeat(3,1fr);gap:18px;margin:28px 0}.card{background:white;padding:23px;border:1px solid #d9e1dc;border-radius:12px}.card h2{margin:0 0 12px}.card p{color:#566961;font-size:14px}.pill{display:inline-block;padding:5px 12px;border-radius:20px;background:#e3eee8;font-size:13px;margin:4px 8px 4px 0}.filters{display:flex;gap:12px;margin:26px 0 15px;flex-wrap:wrap}input,select{font:inherit;border:1px solid #bccdc3;background:#fff;border-radius:7px;padding:10px 12px}input{flex:1;min-width:240px}.tablewrap{overflow-x:auto;background:white;border:1px solid #d5e0d9;border-radius:12px}table{border-collapse:collapse;width:100%;font-size:14px}th,td{text-align:left;vertical-align:top;padding:18px 16px;border-bottom:1px solid #e6ece8}th{background:#edf3ee;font-weight:600;white-space:nowrap}.paper{font-size:16px;font-weight:600}td p{margin:6px 0;color:#52645d}small{color:#657d70}.id{font-family:Consolas,monospace}#n{color:#587267;font-size:14px}footer{font-size:13px;color:#65776f;padding-top:30px}details{margin:20px 0}summary{cursor:pointer;font-weight:600}@media(max-width:850px){main{padding:25px 16px}h1{font-size:28px}.cards{grid-template-columns:1fr}th:nth-child(3){min-width:100px}}@media print{.filters{display:none}.cards{display:block}main{max-width:none;padding:10px}a{color:#000}tr{break-inside:avoid}}
 </style><main><header><div class="eyebrow">RESEARCH LIBRARY · 2026.10.30</div><h1>无线传感网络与移动协同监测</h1><p class="intro">近两年研究进展、100 篇可追溯全文，以及两个可独立立项的研究方案。窗口为 2024-10-30 至 2026-10-30。下方链接直接打开本地文件，无需联网加载目录。</p><span class="pill">100 篇独立论文</span><span class="pill">100 份原始 PDF 已校验</span><span class="pill">SIZE MB</span></header>
 <section class="cards"><article class="card"><h2>研究趋势与选题依据</h2><p>检索范围、七条进展、六个研究切口的比较、最近邻与立项边界。</p><a href="01_研究进展与选题论证.md">阅读调研报告 →</a></article><article class="card"><h2>课题一 · 移动复测辨真</h2><p>让独立移动测量区分真实环境事件与传感器故障，研究可辨识性与证据不足时的决策。</p><a href="02_课题一_移动复测与可辨识主动感知.md">阅读完整方案 →</a></article><article class="card"><h2>课题二 · 风险约束粒化</h2><p>按监测任务选择多细的数据表示，保留稀有事件，并用移动补测修复信息不足。</p><a href="03_课题二_任务风险约束与自适应时空粒化.md">阅读完整方案 →</a></article></section>
 <p class="intro">COUNTS。方法论文单独标注为技术依据，具体版本、DOI、字节数和 SHA-256 见清单。</p><p><a href="100篇文献目录.csv">CSV 目录</a> · <a href="references.bib">BibTeX</a> · <a href="100篇文献筛读与重点阅读索引.md">逐篇简注</a> · <a href="library_audit.json">校验记录</a></p><div class="filters"><input id="search" placeholder="搜索题目、关键词、简注或会议"><select id="year"><option value="">全部年份</option><option>2026</option><option>2025</option><option>2024</option></select><select id="cat"><option value="">全部主题</option>CATS</select></div><p id="n">显示 100 / 100 篇</p><div class="tablewrap"><table><thead><tr><th>编号</th><th>论文与研究关联</th><th>出处</th><th>文件</th></tr></thead><tbody>ROWS</tbody></table></div><footer>校验覆盖：原始文件 SHA-256、独立 PDF 解析器页数、题目、出处与年份。作者公开稿和出版社版本分开记录。报告中的改进比例为待验证研究目标。</footer></main><script>const rows=[...document.querySelectorAll('tbody tr')],s=document.getElementById('search'),y=document.getElementById('year'),c=document.getElementById('cat');function filter(){let n=0;for(const r of rows){const ok=(!y.value||r.dataset.year===y.value)&&(!c.value||r.dataset.cat===c.value)&&r.textContent.toLowerCase().includes(s.value.toLowerCase().trim());r.hidden=!ok;n+=ok}document.getElementById('n').textContent=`显示 ${n} / 100 篇`}for(const e of [s,y,c])e.addEventListener('input',filter);</script></html>'''
 page=page.replace('SIZE',str(round(audit['total_bytes']/1e6))).replace('COUNTS',counts).replace('CATS',cats).replace('ROWS',''.join(rows))
 (OUT/'00_阅读导航.html').write_text(page,encoding='utf8')
if __name__=='__main__':
 records,audit=materialize();html_catalog(records,audit)
 print(json.dumps({k:v for k,v in audit.items() if k!='pdf_checks'},ensure_ascii=False,indent=2))
