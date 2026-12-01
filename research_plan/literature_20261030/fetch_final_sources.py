from harvest import *
URLS={
 'sgp_foundation':'https://www.itskalvik.com/publication/sgp-foundation/',
 'amr':'https://autonomousrobots.nl/publications/',
 'field_ucl':'https://frl-ucl.github.io/publications/',
 'mines':'https://people.mines.edu/djyang/complete-publications/',
 'tmc_evolution_pdf':'https://cis.temple.edu/~jiewu/research/publications/Publication_files/A_New_Data_Completion_Perspective_on_Sparse_CrowdSensing_Spatiotemporal_Evolutionary_Inference_Approach.pdf',
 'ton_pud_pdf':'https://bpb-us-e1.wpmucdn.com/blogs.gwu.edu/dist/4/4952/files/2026/02/2026-Peng-ToN-PuD.pdf',
}
if __name__=='__main__':
 for x in concurrent.futures.ThreadPoolExecutor(4).map(fetch,URLS.items()):print(json.dumps(x),flush=True)
