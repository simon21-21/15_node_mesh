# 实验协议与全配置

{
  "name": "Dataset0 multimodal study",
  "simulated": true,
  "aggregation_seconds": 60,
  "aggregation": "interval-weighted right-endpoint; window edge quadrature <=3s",
  "channels": [
    {
      "index": 0,
      "node_id": 1,
      "modality": "velocity",
      "unit": "mm/s",
      "sensor_model": "WTVB02"
    },
    {
      "index": 1,
      "node_id": 2,
      "modality": "velocity",
      "unit": "mm/s",
      "sensor_model": "WTVB02"
    },
    {
      "index": 2,
      "node_id": 3,
      "modality": "velocity",
      "unit": "mm/s",
      "sensor_model": "WTVB02"
    },
    {
      "index": 3,
      "node_id": 4,
      "modality": "velocity",
      "unit": "mm/s",
      "sensor_model": "WTVB02"
    },
    {
      "index": 4,
      "node_id": 5,
      "modality": "velocity",
      "unit": "mm/s",
      "sensor_model": "WTVB02"
    },
    {
      "index": 5,
      "node_id": 7,
      "modality": "velocity",
      "unit": "mm/s",
      "sensor_model": "WTVB02"
    },
    {
      "index": 6,
      "node_id": 8,
      "modality": "velocity",
      "unit": "mm/s",
      "sensor_model": "WTVB02"
    },
    {
      "index": 7,
      "node_id": 10,
      "modality": "velocity",
      "unit": "mm/s",
      "sensor_model": "WTVB02"
    },
    {
      "index": 8,
      "node_id": 11,
      "modality": "velocity",
      "unit": "mm/s",
      "sensor_model": "WTVB02"
    },
    {
      "index": 9,
      "node_id": 12,
      "modality": "velocity",
      "unit": "mm/s",
      "sensor_model": "WTVB02"
    },
    {
      "index": 10,
      "node_id": 13,
      "modality": "velocity",
      "unit": "mm/s",
      "sensor_model": "WTVB02"
    },
    {
      "index": 11,
      "node_id": 14,
      "modality": "velocity",
      "unit": "mm/s",
      "sensor_model": "WTVB02"
    },
    {
      "index": 12,
      "node_id": 1,
      "modality": "distance",
      "unit": "mm",
      "sensor_model": "SGF"
    },
    {
      "index": 13,
      "node_id": 2,
      "modality": "distance",
      "unit": "mm",
      "sensor_model": "SGF"
    },
    {
      "index": 14,
      "node_id": 3,
      "modality": "distance",
      "unit": "mm",
      "sensor_model": "SGF"
    },
    {
      "index": 15,
      "node_id": 4,
      "modality": "inclination",
      "unit": "deg",
      "sensor_model": "HWT901B-485"
    },
    {
      "index": 16,
      "node_id": 5,
      "modality": "inclination",
      "unit": "deg",
      "sensor_model": "HWT901B-485"
    },
    {
      "index": 17,
      "node_id": 13,
      "modality": "distance",
      "unit": "mm",
      "sensor_model": "SGF"
    },
    {
      "index": 18,
      "node_id": 14,
      "modality": "distance",
      "unit": "mm",
      "sensor_model": "SGF"
    },
    {
      "index": 19,
      "node_id": 7,
      "modality": "temperature",
      "unit": "degC",
      "sensor_model": "FST100-2001"
    },
    {
      "index": 20,
      "node_id": 8,
      "modality": "temperature",
      "unit": "degC",
      "sensor_model": "FST100-2001"
    },
    {
      "index": 21,
      "node_id": 10,
      "modality": "temperature",
      "unit": "degC",
      "sensor_model": "FST100-2001"
    },
    {
      "index": 22,
      "node_id": 11,
      "modality": "temperature",
      "unit": "degC",
      "sensor_model": "FST100-2001"
    },
    {
      "index": 23,
      "node_id": 12,
      "modality": "temperature",
      "unit": "degC",
      "sensor_model": "FST100-2001"
    },
    {
      "index": 24,
      "node_id": 7,
      "modality": "humidity",
      "unit": "%RH",
      "sensor_model": "FST100-2001"
    },
    {
      "index": 25,
      "node_id": 8,
      "modality": "humidity",
      "unit": "%RH",
      "sensor_model": "FST100-2001"
    },
    {
      "index": 26,
      "node_id": 10,
      "modality": "humidity",
      "unit": "%RH",
      "sensor_model": "FST100-2001"
    },
    {
      "index": 27,
      "node_id": 11,
      "modality": "humidity",
      "unit": "%RH",
      "sensor_model": "FST100-2001"
    },
    {
      "index": 28,
      "node_id": 12,
      "modality": "humidity",
      "unit": "%RH",
      "sensor_model": "FST100-2001"
    }
  ],
  "modalities": [
    "distance",
    "humidity",
    "inclination",
    "temperature",
    "velocity"
  ],
  "nodes": [
    1,
    2,
    3,
    4,
    5,
    7,
    8,
    10,
    11,
    12,
    13,
    14
  ],
  "train": [
    0,
    2875
  ],
  "validation": [
    2880,
    4315
  ],
  "test": [
    4320,
    5760
  ],
  "history": 24,
  "horizon": 1,
  "purge_seconds": 300,
  "source_hashes": {
    "observations.csv.gz": "286d730f4f6938ef4b06675690f39359504c1757dac12ea7c4cbd222b1f6875b",
    "ground_truth.csv.gz": "b8e001436b2342d49cd3f2aa5b9c161f7752b11638c94a307525ea50e317f66e",
    "features_60s.csv.gz": "05751dfdc13635ed185c419bb4f36708e57cef3a4094179642695f1a4a9f209b"
  },
  "source_rows": 3274643,
  "invalid_rows": 4948,
  "normalization": "train-only median/IQR with measurement-scale floors; no global normalization",
  "hardware_correction": "all 15 vibration devices WTVB02 per user confirmation; raw legacy model strings preserved",
  "active_sensing": "minute-level sensor admission experiment; does not replace 0.5/1/3s device sampling",
  "labels": "simulator latent state used for evaluation only; injected faults separate from physical state"
}

## timefilter_11
{
  "seed": 11,
  "parameters": 6427,
  "epochs": 12,
  "selected_epoch": 12,
  "seconds": 53.027128300003824,
  "history": [
    {
      "epoch": 1,
      "train_loss": 0.023029834032058716,
      "val_mae": 0.10883200913667679
    },
    {
      "epoch": 2,
      "train_loss": 0.019541597076588205,
      "val_mae": 0.09962061792612076
    },
    {
      "epoch": 3,
      "train_loss": 0.015866191188494364,
      "val_mae": 0.09571314603090286
    },
    {
      "epoch": 4,
      "train_loss": 0.014484941814508703,
      "val_mae": 0.094547800719738
    },
    {
      "epoch": 5,
      "train_loss": 0.01432759590033028,
      "val_mae": 0.10100249201059341
    },
    {
      "epoch": 6,
      "train_loss": 0.01423446616778771,
      "val_mae": 0.09410379827022552
    },
    {
      "epoch": 7,
      "train_loss": 0.01416468129803737,
      "val_mae": 0.09590944647789001
    },
    {
      "epoch": 8,
      "train_loss": 0.014113297106491195,
      "val_mae": 0.089535653591156
    },
    {
      "epoch": 9,
      "train_loss": 0.014058066945936944,
      "val_mae": 0.08428148925304413
    },
    {
      "epoch": 10,
      "train_loss": 0.014020178135898379,
      "val_mae": 0.08525744080543518
    },
    {
      "epoch": 11,
      "train_loss": 0.013981971186068323,
      "val_mae": 0.08519922941923141
    },
    {
      "epoch": 12,
      "train_loss": 0.013944181013438436,
      "val_mae": 0.08028154820203781
    }
  ],
  "config": {
    "task_name": "long_term_forecast",
    "seq_len": 24,
    "pred_len": 1,
    "c_out": 29,
    "enc_in": 29,
    "d_model": 32,
    "d_ff": 64,
    "patch_len": 8,
    "alpha": 0.1,
    "top_p": 0.5,
    "pos": true,
    "n_heads": 4,
    "e_layers": 1,
    "dropout": 0.05
  },
  "architecture": "official TimeFilter ICML2025",
  "adaptation": "Dataset0 29-channel minute series, 24-minute context, 1-minute response forecast; Huber loss; smaller width and one graph layer; all tuning validation only"
}

## catch_11
{
  "seed": 11,
  "parameters": 69640,
  "seconds": 5.548800199998368,
  "history": [
    {
      "epoch": 1,
      "loss": 0.03392149673567878,
      "validation_mse": 0.00607858660320441
    },
    {
      "epoch": 2,
      "loss": 0.030186366186373763,
      "validation_mse": 0.0056889743233720464
    },
    {
      "epoch": 3,
      "loss": 0.026574646950595908,
      "validation_mse": 0.005195648098985354
    },
    {
      "epoch": 4,
      "loss": 0.02320273324019379,
      "validation_mse": 0.004844372471173604
    },
    {
      "epoch": 5,
      "loss": 0.020486342513726816,
      "validation_mse": 0.00463919946923852
    }
  ],
  "config": {
    "c_in": 29,
    "affine": false,
    "subtract_last": false,
    "patch_size": 8,
    "patch_stride": 8,
    "seq_len": 24,
    "cf_dim": 16,
    "e_layers": 1,
    "n_heads": 2,
    "d_ff": 32,
    "head_dim": 8,
    "dropout": 0.05,
    "d_model": 16,
    "regular_lambda": 0.5,
    "temperature": 0.07,
    "individual": false,
    "head_dropout": 0.05
  },
  "architecture": "official CATCH ICLR2025",
  "adaptation": "24-minute windows of register features, reduced width; separate core/mask optimizers; endpoint per-channel temporal reconstruction score; no test percentile or point adjustment; D1-only fit; 80/20 within D1 validation"
}

## 验证集校准
{
  "ridge_residual_alpha": 10,
  "calibrations": [
    {
      "seed": 11,
      "alpha": [
        1.0,
        1.0,
        1.0,
        1.0,
        0.75,
        0.0,
        0.25,
        1.0,
        0.0,
        0.0,
        0.0,
        0.5,
        1.0,
        1.0,
        0.5,
        0.75,
        0.75,
        0.25,
        0.5,
        0.0,
        0.25,
        0.5,
        0.25,
        0.5,
        0.0,
        0.5,
        0.75,
        0.5,
        0.5
      ],
      "use_trend": [
        false,
        false,
        false,
        false,
        false,
        true,
        false,
        false,
        true,
        true,
        false,
        false,
        false,
        false,
        false,
        false,
        false,
        false,
        false,
        false,
        false,
        false,
        false,
        false,
        false,
        false,
        false,
        false,
        false
      ],
      "step_bound": [
        0.6266146302223206,
        0.9000006914138794,
        1.2587597370147705,
        0.9000007510185242,
        0.8249994516372681,
        0.2952691912651062,
        0.5130014419555664,
        0.8999996185302734,
        1.2000001668930054,
        0.8999996185302734,
        0.5249999761581421,
        0.9000003337860107,
        1.237302541732788,
        2.2291200160980225,
        2.198430061340332,
        0.38567233085632324,
        1.6019287109375,
        1.1773176193237305,
        2.111452579498291,
        0.04857192188501358,
        0.08470223098993301,
        0.08689547330141068,
        0.0845014899969101,
        0.08401553332805634,
        0.05708359181880951,
        0.09561215341091156,
        0.09735773503780365,
        0.10124504566192627,
        0.09406978636980057
      ],
      "normalized_mae": 0.06695030646644587
    },
    {
      "seed": 23,
      "alpha": [
        1.0,
        1.0,
        1.0,
        1.0,
        1.0,
        0.0,
        0.25,
        1.0,
        0.0,
        0.0,
        0.0,
        0.5,
        1.0,
        1.0,
        0.0,
        0.75,
        0.25,
        0.0,
        0.25,
        0.0,
        0.25,
        0.25,
        0.0,
        0.25,
        0.0,
        0.5,
        0.25,
        0.5,
        0.5
      ],
      "use_trend": [
        false,
        false,
        false,
        false,
        false,
        true,
        false,
        false,
        true,
        true,
        false,
        false,
        false,
        false,
        false,
        false,
        false,
        false,
        false,
        false,
        false,
        false,
        false,
        false,
        false,
        false,
        false,
        false,
        false
      ],
      "step_bound": [
        0.6266146302223206,
        0.9000006914138794,
        1.2587597370147705,
        0.9000007510185242,
        0.8249994516372681,
        0.2952691912651062,
        0.5130014419555664,
        0.8999996185302734,
        1.2000001668930054,
        0.8999996185302734,
        0.5249999761581421,
        0.9000003337860107,
        1.237302541732788,
        2.2291200160980225,
        2.198430061340332,
        0.38567233085632324,
        1.6019287109375,
        1.1773176193237305,
        2.111452579498291,
        0.04857192188501358,
        0.08470223098993301,
        0.08689547330141068,
        0.0845014899969101,
        0.08401553332805634,
        0.05708359181880951,
        0.09561215341091156,
        0.09735773503780365,
        0.10124504566192627,
        0.09406978636980057
      ],
      "normalized_mae": 0.06662741062067275
    },
    {
      "seed": 37,
      "alpha": [
        1.0,
        1.0,
        1.0,
        1.0,
        0.75,
        0.0,
        0.25,
        1.0,
        0.0,
        0.0,
        0.0,
        0.75,
        1.0,
        1.0,
        0.25,
        1.0,
        0.75,
        0.5,
        0.5,
        0.0,
        0.25,
        0.5,
        0.25,
        0.25,
        0.0,
        0.5,
        0.5,
        0.5,
        0.5
      ],
      "use_trend": [
        false,
        false,
        false,
        false,
        false,
        true,
        false,
        false,
        true,
        true,
        false,
        false,
        false,
        false,
        false,
        false,
        false,
        false,
        false,
        false,
        false,
        false,
        false,
        false,
        false,
        false,
        false,
        false,
        false
      ],
      "step_bound": [
        0.6266146302223206,
        0.9000006914138794,
        1.2587597370147705,
        0.9000007510185242,
        0.8249994516372681,
        0.2952691912651062,
        0.5130014419555664,
        0.8999996185302734,
        1.2000001668930054,
        0.8999996185302734,
        0.5249999761581421,
        0.9000003337860107,
        1.237302541732788,
        2.2291200160980225,
        2.198430061340332,
        0.38567233085632324,
        1.6019287109375,
        1.1773176193237305,
        2.111452579498291,
        0.04857192188501358,
        0.08470223098993301,
        0.08689547330141068,
        0.0845014899969101,
        0.08401553332805634,
        0.05708359181880951,
        0.09561215341091156,
        0.09735773503780365,
        0.10124504566192627,
        0.09406978636980057
      ],
      "normalized_mae": 0.06977795456746526
    }
  ],
  "selection": "validation only; forecast then frozen for test; no SOTA superiority claim"
}