# profile: all_holdout_runs  (420 rows x 16 cols)

## columns
  scene_id                           identifier   uniq=10    
  seed                               continuous   uniq=3       range=[11, 37] med=23
  k                                  continuous   uniq=4       range=[3, 12] med=6
  policy                             categorical  uniq=4     
  ablation                           categorical  uniq=8     
  domain                             categorical  uniq=5     
  normalized_mae                     continuous   uniq=390     range=[0.01979, 0.06346] med=0.02585
  velocity_mae                       continuous   uniq=390     range=[0.002113, 0.006556] med=0.002928
  distance_mae                       continuous   uniq=390     range=[0.08703, 0.2209] med=0.1034
  inclination_mae                    continuous   uniq=390     range=[0.0003711, 0.003141] med=0.0005501
  received_scalar_values             continuous   uniq=273     range=[3.244e+04, 1.617e+05] med=7.792e+04
  ms_per_step                        continuous   uniq=420     range=[0.245, 1.069] med=0.6817
  physical_retention                 continuous   uniq=294     range=[0.987, 1] med=0.9989
  fault_f1                           continuous   uniq=310     range=[0, 0.6018] med=0.2031
  new_prototypes                     continuous   uniq=2       range=[0, 1] med=0
  knowledge_forecast_rmse            continuous   uniq=420     range=[0.05549, 0.09542] med=0.0786

## candidate grouping columns (group sizes, no cutoff applied)
  policy                             4 levels   n = 260, 80, 50, 30
  ablation                           8 levels   n = 210, 30, 30, 30, 30, 30, 30, 30
  domain                             5 levels   n = 126, 84, 84, 84, 42
  -> no threshold is applied here on purpose. Pick one in Step 2
     against these counts and record it with its reason.

## intents this table can express
  comparison         3 categorical column(s) x 12 measure(s)
  distribution       per-group distributions of any measure; check group sizes before choosing a form
  relationship       12 measures can be crossed

## open choices -- the user decides these.
## Phrase each in their language using these column names and
## numbers. Do not ask about anything not listed here.
  [split:policy] policy has 4 levels, group n runs 30-260 (median 80)
      opens: whether to split on it or pool over it, and -- if the group sizes above are uneven -- whether to drop the small ones, pool them, or keep them all. There is no default cutoff: any cutoff changes how many levels survive and therefore what number the figure states, so it is a decision to record, not one to inherit
  [split:ablation] ablation has 8 levels, group n runs 30-210 (median 30)
      opens: whether to split on it or pool over it, and -- if the group sizes above are uneven -- whether to drop the small ones, pool them, or keep them all. There is no default cutoff: any cutoff changes how many levels survive and therefore what number the figure states, so it is a decision to record, not one to inherit
  [split:domain] domain has 5 levels, group n runs 42-126 (median 84)
      opens: whether to split on it or pool over it, and -- if the group sizes above are uneven -- whether to drop the small ones, pool them, or keep them all. There is no default cutoff: any cutoff changes how many levels survive and therefore what number the figure states, so it is a decision to record, not one to inherit
  [marks] smallest policy group has n = 30, largest n = 260
      opens: how each group is drawn. A fitted density needs enough points to be credible and the threshold is a judgement call, so decide it against these counts; showing the observations as well as the summary avoids the question entirely