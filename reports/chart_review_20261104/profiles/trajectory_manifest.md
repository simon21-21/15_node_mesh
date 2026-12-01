# profile: trajectory_manifest  (46 rows x 7 cols)

## columns
  scene_id                           identifier   uniq=46    
  split                              categorical  uniq=4     
  domain                             categorical  uniq=5     
  seed                               identifier   uniq=46    
  minutes                            continuous   uniq=1       range=[5760, 5760] med=5760
  valid_values                       continuous   uniq=45      range=[1.69e+05, 2.015e+05] med=2.009e+05
  fault_values                       identifier   uniq=46    

## candidate grouping columns (group sizes, no cutoff applied)
  split                              4 levels   n = 20, 10, 10, 6
  domain                             5 levels   n = 32, 4, 4, 4, 2
  -> no threshold is applied here on purpose. Pick one in Step 2
     against these counts and record it with its reason.

## intents this table can express
  comparison         2 categorical column(s) x 2 measure(s)
  distribution       per-group distributions of any measure; check group sizes before choosing a form
  relationship       2 measures can be crossed

## open choices -- the user decides these.
## Phrase each in their language using these column names and
## numbers. Do not ask about anything not listed here.
  [split:split] split has 4 levels, group n runs 6-20 (median 10)
      opens: whether to split on it or pool over it, and -- if the group sizes above are uneven -- whether to drop the small ones, pool them, or keep them all. There is no default cutoff: any cutoff changes how many levels survive and therefore what number the figure states, so it is a decision to record, not one to inherit
  [split:domain] domain has 5 levels, group n runs 2-32 (median 4)
      opens: whether to split on it or pool over it, and -- if the group sizes above are uneven -- whether to drop the small ones, pool them, or keep them all. There is no default cutoff: any cutoff changes how many levels survive and therefore what number the figure states, so it is a decision to record, not one to inherit
  [marks] smallest domain group has n = 2, largest n = 32
      opens: how each group is drawn. A fitted density needs enough points to be credible and the threshold is a judgement call, so decide it against these counts; showing the observations as well as the summary avoids the question entirely