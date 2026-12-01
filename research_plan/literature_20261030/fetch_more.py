from harvest import *
URLS={
 'dblpsensys25':'https://dblp.org/search/publ/api?q=venue%3ASenSys%3A%20year%3A2025%3A&format=json&h=250',
 'mobisys26papers':'https://www.sigmobile.org/mobisys/2026/accepted_papers/',
 'mobicom25program':'https://www.sigmobile.org/mobicom/2025/program.html',
 'cao':'https://cse.msu.edu/~caozc/',
 'xiong':'https://jiexiong1.github.io/',
 'jlab':'https://jlab-sensing.github.io/ENTS/',
 'lu':'https://www.lulab.io/publications/',
 'airlab':'https://theairlab.org/publications/',
 'ral':'https://arxiv.org/search/?query=informative+path+planning&searchtype=all&abstracts=show&order=-announced_date_first&size=50',
 'arxivapi':'https://export.arxiv.org/api/query?search_query=ti:%22Fully%20Differentiable%20Adaptive%22&max_results=3',
}
if __name__=='__main__':
 for r in concurrent.futures.ThreadPoolExecutor(5).map(fetch,URLS.items()):print(json.dumps(r),flush=True)
