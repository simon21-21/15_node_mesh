# profile: conditional_relations  (180 rows x 10 cols)

## columns
  source_region                      continuous   uniq=3       range=[0, 2] med=1
  target_region                      continuous   uniq=3       range=[0, 2] med=1
  lag_minutes                        continuous   uniq=3       range=[1, 30] med=5
  accepted                           continuous   uniq=2       range=[0, 1] med=0
  validation_gain                    continuous   uniq=18      range=[-3.174e-06, 5.339e-05] med=7.508e-06  signed
  validation_q                       continuous   uniq=6       range=[0.003462, 0.805] med=0.003462  tail=233x
  scene_id                           identifier   uniq=10    
  base_mse                           continuous   uniq=30      range=[0.00164, 0.02368] med=0.005318
  joint_mse                          continuous   uniq=180     range=[0.001625, 0.0237] med=0.005292
  gain                               continuous   uniq=180     range=[-0.0001971, 0.0003784] med=4.282e-06  tail=88x  signed

## composition sets (parts verified to sum to the total)
  base_mse = validation_gain + joint_mse + gain

## long-tailed measures (max/median > 8)
  validation_q

## measures taking both signs (zero may be a real threshold)
  validation_gain, gain

## intents this table can express
  relationship       9 measures can be crossed
  composition        3 parts sum to base_mse

## open choices -- the user decides these.
## Phrase each in their language using these column names and
## numbers. Do not ask about anything not listed here.
  [scale:validation_q] validation_q spans 233x its median (0.003462 to 0.805)
      opens: log or linear axis; on linear most marks collapse together, on log the reader compares ratios instead of differences
  [zero:validation_gain] validation_gain takes both signs (-3.174e-06 to 5.339e-05)
      opens: whether zero is a real threshold in this quantity -- if it is, it needs a reference line and a diverging ramp centred on it
  [zero:gain] gain takes both signs (-0.0001971 to 0.0003784)
      opens: whether zero is a real threshold in this quantity -- if it is, it needs a reference line and a diverging ramp centred on it
  [composition:base_mse] 3 columns verified to sum to base_mse
      opens: absolute amounts or shares; level and mix are different claims and one figure cannot carry both