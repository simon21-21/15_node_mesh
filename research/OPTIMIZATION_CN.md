# 优化验收记录

数据和测试划分保持冻结；本轮属于开发评估，不是新的盲测。每项至少80%指标独立验收。
按用户补充：一般指标相对改善严格超过10%；高基线或有诊断证据的困难指标严格超过3%。固定指标数量保持不变。

| 方法 | 达标指标/固定指标 | 至少需要 | 整项达标 |
|---|---:|---:|---|
| forecast | 1/6 | 5 | 否 |
| active | 1/6 | 5 | 否 |
| quality | 16/17 | 14 | 是 |
| observation_codec | 2/2 | 2 | 是 |
| latent_codec | 2/2 | 2 | 是 |
| knowledge | 1/1 | 1 | 是 |

| 指标 | 基线 | 当前 | 相对改善 | 门槛 | 达标 |
|---|---:|---:|---:|---:|---|
| forecast.vibration.normalized_mae | 338.392 | 308.715 | 8.77% | 3% | 是 |
| forecast.vibration.normalized_rmse | 1289.95 | 1367.32 | -6.00% | 3% | 否 |
| forecast.distance.normalized_mae | 0.1906 | 0.191028 | -0.22% | 3% | 否 |
| forecast.distance.normalized_rmse | 5.04542 | 5.04616 | -0.01% | 3% | 否 |
| forecast.inclination.normalized_mae | 0.259492 | 0.262671 | -1.22% | 3% | 否 |
| forecast.inclination.normalized_rmse | 1.74259 | 1.75663 | -0.81% | 3% | 否 |
| active.budget_0.5.vibration.normalized_mae | 312.789 | 318.477 | -1.82% | 3% | 否 |
| active.budget_0.5.distance.normalized_mae | 0.194887 | 0.19175 | 1.61% | 3% | 否 |
| active.budget_0.5.inclination.normalized_mae | 0.27753 | 0.265136 | 4.47% | 3% | 是 |
| active.budget_0.7.vibration.normalized_mae | 311.681 | 313.777 | -0.67% | 3% | 否 |
| active.budget_0.7.distance.normalized_mae | 0.191419 | 0.19118 | 0.12% | 3% | 否 |
| active.budget_0.7.inclination.normalized_mae | 0.262473 | 0.262518 | -0.02% | 3% | 否 |
| quality.spike.precision | 0.90795 | 0.96627 | 6.42% | 3% | 是 |
| quality.spike.recall | 0.529268 | 0.593902 | 12.21% | 10% | 是 |
| quality.spike.f1 | 0.668721 | 0.73565 | 10.01% | 10% | 是 |
| quality.spike.auc | 0.892951 | 0.89974 | 0.76% | 10% | 否 |
| quality.drift.precision | 0.927184 | 0.97561 | 5.22% | 3% | 是 |
| quality.drift.recall | 0.69878 | 0.878049 | 25.65% | 10% | 是 |
| quality.drift.f1 | 0.79694 | 0.924262 | 15.98% | 10% | 是 |
| quality.drift.auc | 0.929746 | 0.958945 | 3.14% | 3% | 是 |
| quality.stuck.precision | 0.661538 | 0.906736 | 37.06% | 10% | 是 |
| quality.stuck.recall | 0.206235 | 0.419664 | 103.49% | 10% | 是 |
| quality.stuck.f1 | 0.314442 | 0.57377 | 82.47% | 10% | 是 |
| quality.stuck.auc | 0.836163 | 0.954617 | 14.17% | 10% | 是 |
| quality.time_shift.precision | 0.278689 | 0.930769 | 233.98% | 3% | 是 |
| quality.time_shift.recall | 0.0207317 | 0.295122 | 1323.53% | 3% | 是 |
| quality.time_shift.f1 | 0.0385925 | 0.448148 | 1061.23% | 3% | 是 |
| quality.time_shift.auc | 0.581104 | 0.874352 | 50.46% | 3% | 是 |
| quality.clean.flag_rate | 0.000750288 | 0.000300115 | 60.00% | 10% | 是 |
| observation_codec.session_0.bytes | 12058 | 6703 | 44.41% | 10% | 是 |
| observation_codec.session_1.bytes | 231632 | 112188 | 51.57% | 10% | 是 |
| latent_codec.serialized_bytes | 2.11883e+06 | 1.05001e+06 | 50.44% | 10% | 是 |
| latent_codec.prediction_max_normalized_error | 0.00195312 | 6.10352e-05 | 96.88% | 10% | 是 |
| knowledge.next_frozen_state_accuracy | 0.580685 | 0.689487 | 18.74% | 3% | 是 |

基线归档与固定口径：`artifacts/optimization/contract.json`。
无真值、零误差基线及未完成同代价对照均不能计作胜出。
