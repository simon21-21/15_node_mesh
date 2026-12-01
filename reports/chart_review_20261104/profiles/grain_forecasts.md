# profile: grain_forecasts  (40 rows x 4 cols)

## columns
  method                             categorical  uniq=4     
  scene_id                           identifier   uniq=10    
  rmse                               continuous   uniq=40      range=[0.149, 0.2911] med=0.2341
  persistence_rmse                   continuous   uniq=10      range=[0.1683, 0.3304] med=0.2593

## candidate grouping columns (group sizes, no cutoff applied)
  method                             4 levels   n = 10, 10, 10, 10
  -> no threshold is applied here on purpose. Pick one in Step 2
     against these counts and record it with its reason.

## intents this table can express
  comparison         1 categorical column(s) x 2 measure(s)
  distribution       per-group distributions of any measure; check group sizes before choosing a form
  relationship       2 measures can be crossed

## open choices -- the user decides these.
## Phrase each in their language using these column names and
## numbers. Do not ask about anything not listed here.
  [split:method] method has 4 levels, group n runs 10-10 (median 10)
      opens: whether to split on it or pool over it, and -- if the group sizes above are uneven -- whether to drop the small ones, pool them, or keep them all. There is no default cutoff: any cutoff changes how many levels survive and therefore what number the figure states, so it is a decision to record, not one to inherit
  [marks] smallest method group has n = 10, largest n = 10
      opens: how each group is drawn. A fitted density needs enough points to be credible and the threshold is a judgement call, so decide it against these counts; showing the observations as well as the summary avoids the question entirely