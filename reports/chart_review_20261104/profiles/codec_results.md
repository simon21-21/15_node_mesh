# profile: codec_results  (40 rows x 14 cols)

## columns
  scene_id                           identifier   uniq=10    
  delta                              continuous   uniq=4       range=[0.001, 0.05] med=0.0125
  raw_zlib_bytes                     continuous   uniq=10      range=[4.13e+05, 4.802e+05] med=4.496e+05
  complete_codec_bytes               identifier   uniq=40    
  state_codec_bytes                  identifier   uniq=40    
  decoder_bytes                      continuous   uniq=1       range=[2316, 2316] med=2316
  state_response_decoder_bytes       continuous   uniq=1       range=[3612, 3612] med=3612
  complete_ratio                     continuous   uniq=40      range=[1.552, 3.1] med=2.146
  payload_complete_ratio             continuous   uniq=40      range=[1.566, 3.15] med=2.17
  latent_dimension                   continuous   uniq=1       range=[8, 8] med=8
  observation_channels               continuous   uniq=1       range=[29, 29] med=29
  dimensional_reduction              continuous   uniq=1       range=[0.7241, 0.7241] med=0.7241
  latent_nmae                        continuous   uniq=40      range=[4.153e-05, 0.002107] med=0.0005202
  max_observation_bound_ratio        continuous   uniq=40      range=[0.5, 0.5] med=0.5

## intents this table can express
  relationship       11 measures can be crossed