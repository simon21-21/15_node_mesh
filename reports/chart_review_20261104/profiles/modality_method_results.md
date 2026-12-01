# profile: modality_method_results  (330 rows x 8 cols)

## columns
  scene_id                           identifier   uniq=10    
  method                             categorical  uniq=5     
  modalities                         categorical  uniq=8     
  channels                           continuous   uniq=8       range=[2, 29] med=14
  normalized_mae                     continuous   uniq=330     range=[0.0217, 0.3534] med=0.07201
  velocity_mae                       continuous   uniq=330     range=[0.002547, 0.07007] med=0.01029
  distance_mae                       continuous   uniq=330     range=[0.08233, 1.004] med=0.1782
  inclination_mae                    continuous   uniq=330     range=[0.0003844, 0.00319] med=0.001036

## candidate grouping columns (group sizes, no cutoff applied)
  method                             5 levels   n = 80, 80, 80, 80, 10
  modalities                         8 levels   n = 50, 40, 40, 40, 40, 40, 40, 40
  -> no threshold is applied here on purpose. Pick one in Step 2
     against these counts and record it with its reason.

## intents this table can express
  comparison         2 categorical column(s) x 5 measure(s)
  distribution       per-group distributions of any measure; check group sizes before choosing a form
  relationship       5 measures can be crossed

## open choices -- the user decides these.
## Phrase each in their language using these column names and
## numbers. Do not ask about anything not listed here.
  [split:method] method has 5 levels, group n runs 10-80 (median 80)
      opens: whether to split on it or pool over it, and -- if the group sizes above are uneven -- whether to drop the small ones, pool them, or keep them all. There is no default cutoff: any cutoff changes how many levels survive and therefore what number the figure states, so it is a decision to record, not one to inherit
  [split:modalities] modalities has 8 levels, group n runs 40-50 (median 40)
      opens: whether to split on it or pool over it, and -- if the group sizes above are uneven -- whether to drop the small ones, pool them, or keep them all. There is no default cutoff: any cutoff changes how many levels survive and therefore what number the figure states, so it is a decision to record, not one to inherit
  [marks] smallest method group has n = 10, largest n = 80
      opens: how each group is drawn. A fitted density needs enough points to be credible and the threshold is a judgement call, so decide it against these counts; showing the observations as well as the summary avoids the question entirely