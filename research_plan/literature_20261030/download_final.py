from download_pool import *
pool=json.loads((ROOT/'pool.json').read_text(encoding='utf8'))
urls={'Q209':'https://micxyb.github.io/papers/RECS.pdf','Q210':'https://micxyb.github.io/papers/AAAI2026_Time_DMF.pdf'}
out=[]
for q,u in urls.items():
 r=next(r for r in pool if r['pool_id']==q);r['pdf_url']=u;v=download(r);out.append(v);print(json.dumps(v,ensure_ascii=False),flush=True)
 (ROOT/'download_final_results.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf8')
(ROOT/'pool.json').write_text(json.dumps(pool,ensure_ascii=False,indent=2),encoding='utf8')
