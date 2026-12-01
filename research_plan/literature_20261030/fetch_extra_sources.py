from harvest import *
URLS={
 'sensys24':'https://sensys.acm.org/2024/program.html',
 'sensys25crossref':'https://api.crossref.org/works?query.container-title=Proceedings%20of%20the%2023rd%20ACM%20Conference%20on%20Embedded%20Networked%20Sensor%20Systems&filter=from-pub-date:2025-01-01,until-pub-date:2025-12-31,prefix:10.1145&rows=200',
 'yuanbo':'https://micxyb.github.io/',
 'wangen':'https://www.wangen.net/',
 'akella':'https://www.itskalvik.com/publications/',
 'uwaterloo':'https://uwspace.uwaterloo.ca/items/93384afa-a9ff-4986-b089-0aa744842f50',
 'dutta':'https://shamakdutta.github.io/',
 'arxivgs':'https://arxiv.org/abs/2604.09363',
}
if __name__=='__main__':
 for r in concurrent.futures.ThreadPoolExecutor(4).map(fetch,URLS.items()):print(json.dumps(r),flush=True)
