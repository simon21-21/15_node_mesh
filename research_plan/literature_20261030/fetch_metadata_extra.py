from harvest import *
from difflib import SequenceMatcher
JOBS={
 'scalable_edge':'Scalable Multi-task Edge Sensing via Task-oriented Joint Information Gathering and Broadcast',
 'reliable_neuro':'Online Reliable Anomaly Detection via Neuromorphic Sensing and Communications',
 'simac':'SIMAC: A Semantic-Driven Integrated Multimodal Sensing And Communication Framework',
 'all_sensys24':'Proceedings of the 22nd ACM Conference on Embedded Networked Sensor Systems',
}
def go(kv):
 k,t=kv
 try:
  r=requests.get('https://api.crossref.org/works',params={'query.title':t,'filter':'from-pub-date:2024-10-30,until-pub-date:2026-10-30','rows':5},timeout=45)
  (ROOT/'sources'/f'{k}_crossref.json').write_bytes(r.content)
  a=r.json()['message']['items'];return (k,[{'title':x.get('title'),'venue':x.get('container-title'),'doi':x['DOI'],'published':x.get('published')} for x in a[:3]])
 except Exception as e:return (k,str(e))
URLS={
 'selfreplay_project':'https://nmsl.kaist.ac.kr/projects/selfreplay/',
 'weigaopubs':'https://sites.pitt.edu/~weigao/publications.html',
 'twc25paper':'https://barzegaran.xyz/papers/TWC25.pdf',
 'sensors_ucsc':'https://sensors.soe.ucsc.edu/publications/',
 'tcmn':'https://tanrui.github.io/publications.html',
 'ylab':'https://yanzhenyu.com/',
}
if __name__=='__main__':
 for x in concurrent.futures.ThreadPoolExecutor(2).map(go,JOBS.items()):print(json.dumps(x),flush=True)
 for x in concurrent.futures.ThreadPoolExecutor(4).map(fetch,URLS.items()):print(json.dumps(x),flush=True)
