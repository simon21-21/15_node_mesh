# profile: fault_endpoint_metrics  (70 rows x 7 cols)

## columns
  scene_id                           identifier   uniq=10    
  seed                               continuous   uniq=4       range=[0, 37] med=0
  method                             categorical  uniq=5     
  precision                          continuous   uniq=67      range=[0, 0.7368] med=0.04904  tail=15x
  recall                             continuous   uniq=60      range=[0, 0.5467] med=0.2034
  f1                                 continuous   uniq=67      range=[0, 0.4762] med=0.06912
  average_precision                  continuous   uniq=70      range=[0.005716, 0.2609] med=0.04024

## candidate grouping columns (group sizes, no cutoff applied)
  method                             5 levels   n = 30, 10, 10, 10, 10
  -> no threshold is applied here on purpose. Pick one in Step 2
     against these counts and record it with its reason.

## long-tailed measures (max/median > 8)
  precision

## intents this table can express
  comparison         1 categorical column(s) x 5 measure(s)
  distribution       per-group distributions of any measure; check group sizes before choosing a form
  relationship       5 measures can be crossed

## open choices -- the user decides these.
## Phrase each in their language using these column names and
## numbers. Do not ask about anything not listed here.
  [split:method] method has 5 levels, group n runs 10-30 (median 10)
      opens: whether to split on it or pool over it, and -- if the group sizes above are uneven -- whether to drop the small ones, pool them, or keep them all. There is no default cutoff: any cutoff changes how many levels survive and therefore what number the figure states, so it is a decision to record, not one to inherit
  [marks] smallest method group has n = 10, largest n = 30
      opens: how each group is drawn. A fitted density needs enough points to be credible and the threshold is a judgement call, so decide it against these counts; showing the observations as well as the summary avoids the question entirely
  [scale:precision] precision spans 15x its median (0 to 0.7368)
      opens: log or linear axis; on linear most marks collapse together, on log the reader compares ratios instead of differences