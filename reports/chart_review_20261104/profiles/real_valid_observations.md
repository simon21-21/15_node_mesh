# profile: real_valid_observations  (34410 rows x 8 cols)

## columns
  node_id                            identifier   uniq=10    
  elapsed_seconds                    continuous   uniq=34410   range=[0, 1.824e+04] med=1.504e+04
  vel_x_mm_s                         continuous   uniq=470     range=[0, 648] med=0  missing=898
  disp_x_um                          continuous   uniq=235     range=[0, 2.458e+04] med=0  missing=898
  roll_deg                           continuous   uniq=643     range=[-180, 180] med=-2.455  signed  missing=25919
  distance_mm                        continuous   uniq=481     range=[-4470, 1.385e+04] med=174  tail=80x  signed  missing=22815
  ambient_temp_c                     continuous   uniq=152     range=[1.5, 89.3] med=23  missing=20867
  relative_humidity_pct              continuous   uniq=280     range=[11.7, 93.3] med=44.9  missing=20867

## measures taking both signs (zero may be a real threshold)
  roll_deg, distance_mm

## intents this table can express
  relationship       7 measures can be crossed

## open choices -- the user decides these.
## Phrase each in their language using these column names and
## numbers. Do not ask about anything not listed here.
  [zero:roll_deg] roll_deg takes both signs (-180 to 180)
      opens: whether zero is a real threshold in this quantity -- if it is, it needs a reference line and a diverging ramp centred on it
  [zero:distance_mm] distance_mm takes both signs (-4470 to 1.385e+04)
      opens: whether zero is a real threshold in this quantity -- if it is, it needs a reference line and a diverging ramp centred on it