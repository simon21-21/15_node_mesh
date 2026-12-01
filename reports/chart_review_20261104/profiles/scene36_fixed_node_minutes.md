# profile: scene36_fixed_node_minutes  (69120 rows x 8 cols)

## columns
  minute                             continuous   uniq=5760    range=[0, 5759] med=2880
  node_id                            identifier   uniq=12    
  region                             continuous   uniq=3       range=[0, 2] med=0.5
  velocity                           continuous   uniq=2620    range=[0.05482, 0.416] med=0.0844  missing=2035
  distance                           continuous   uniq=3725    range=[-0.726, 8.483] med=0.081  tail=105x  signed  missing=41324
  inclination                        continuous   uniq=5220    range=[-0.1016, 0.0933] med=0.00097  tail=96x  signed  missing=57939
  temperature                        continuous   uniq=6058    range=[16.48, 23.08] med=19.75  missing=41012
  humidity                           continuous   uniq=9414    range=[58.44, 69.97] med=63.99  missing=41012

## measures taking both signs (zero may be a real threshold)
  distance, inclination

## intents this table can express
  relationship       7 measures can be crossed

## open choices -- the user decides these.
## Phrase each in their language using these column names and
## numbers. Do not ask about anything not listed here.
  [zero:distance] distance takes both signs (-0.726 to 8.483)
      opens: whether zero is a real threshold in this quantity -- if it is, it needs a reference line and a diverging ramp centred on it
  [zero:inclination] inclination takes both signs (-0.1016 to 0.0933)
      opens: whether zero is a real threshold in this quantity -- if it is, it needs a reference line and a diverging ramp centred on it