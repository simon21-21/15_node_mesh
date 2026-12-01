# profile: holdout_scene_policy_means  (40 rows x 13 cols)

## columns
  scene_id                           identifier   uniq=10    
  policy                             categorical  uniq=4     
  domain                             categorical  uniq=5     
  normalized_mae                     continuous   uniq=40      range=[0.02148, 0.04196] med=0.02451
  velocity_mae                       continuous   uniq=40      range=[0.002508, 0.005732] med=0.002899
  distance_mae                       continuous   uniq=40      range=[0.08966, 0.1588] med=0.101
  inclination_mae                    continuous   uniq=40      range=[0.0003764, 0.001027] med=0.0005258
  received_scalar_values             continuous   uniq=40      range=[6.534e+04, 8.082e+04] med=7.796e+04
  ms_per_step                        temporal     uniq=40      range=[0.3273, 0.8009] med=0.5431
  physical_retention                 continuous   uniq=39      range=[0.9914, 1] med=0.9989
  fault_f1                           continuous   uniq=40      range=[0.07285, 0.5446] med=0.2551
  new_prototypes                     continuous   uniq=2       range=[0, 1] med=0
  knowledge_forecast_rmse            continuous   uniq=40      range=[0.05721, 0.08772] med=0.07836

## candidate grouping columns (group sizes, no cutoff applied)
  policy                             4 levels   n = 10, 10, 10, 10
  domain                             5 levels   n = 12, 8, 8, 8, 4
  -> no threshold is applied here on purpose. Pick one in Step 2
     against these counts and record it with its reason.

## intents this table can express
  comparison         2 categorical column(s) x 9 measure(s)
  distribution       per-group distributions of any measure; check group sizes before choosing a form
  relationship       9 measures can be crossed
  trend              temporal column(s): ms_per_step

## open choices -- the user decides these.
## Phrase each in their language using these column names and
## numbers. Do not ask about anything not listed here.
  [split:policy] policy has 4 levels, group n runs 10-10 (median 10)
      opens: whether to split on it or pool over it, and -- if the group sizes above are uneven -- whether to drop the small ones, pool them, or keep them all. There is no default cutoff: any cutoff changes how many levels survive and therefore what number the figure states, so it is a decision to record, not one to inherit
  [split:domain] domain has 5 levels, group n runs 4-12 (median 8)
      opens: whether to split on it or pool over it, and -- if the group sizes above are uneven -- whether to drop the small ones, pool them, or keep them all. There is no default cutoff: any cutoff changes how many levels survive and therefore what number the figure states, so it is a decision to record, not one to inherit
  [marks] smallest domain group has n = 4, largest n = 12
      opens: how each group is drawn. A fitted density needs enough points to be credible and the threshold is a judgement call, so decide it against these counts; showing the observations as well as the summary avoids the question entirely
  [time:ms_per_step] temporal column ms_per_step
      opens: the resolution to plot it at; the native resolution is rarely the right one and aggregating is a decision, not a default