from download_pool import *
if __name__=='__main__':
 pool=json.loads((ROOT/'pool.json').read_text(encoding='utf8'))
 original=json.loads((ROOT/'pool_resolved.json').read_text(encoding='utf8'))
 original_ids={r['pool_id'] for r in original if r.get('pdf_url') and 'dl.acm.org' not in r['pdf_url'] and not r.get('arxiv_id')}
 jobs=[r for r in pool if r['pool_id'] not in original_ids and r.get('pdf_url') and 'dl.acm.org' not in r['pdf_url']]
 results=[]
 with concurrent.futures.ThreadPoolExecutor(5) as ex:
  for f in concurrent.futures.as_completed([ex.submit(download,r) for r in jobs]):
   v=f.result();results.append(v);print(json.dumps(v,ensure_ascii=False),flush=True)
   (ROOT/'download_supplement_results.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf8')
