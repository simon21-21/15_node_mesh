# 共同因果记忆实验

这是独立的300秒记忆协议。原32秒窗口结果保留；所有方法使用相同的最大历史、原端点、三秒时距、目标及掩码。
在分区/会话边界及已观测重启时清空记忆；主动回放只保留所选节点真正揭示的观测。

七个神经对照及消融训练和核对：完成。经典对照包含持久值、稳健线性、Kalman及验证选择的Ridge。

| 迭代 | 达标指标 | 至少需要 | 整项通过 |
|---|---:|---:|---|
| candidate | 2/6 | 5 | 否 |
| distribution | 2/6 | 5 | 否 |
| online | 2/6 | 5 | 否 |
| riskguard | 3/6 | 5 | 否 |
| robust | 2/6 | 5 | 否 |
| local_ar | 1/6 | 5 | 否 |
| active | 0/6 | 5 | 否 |

各迭代分别验收，不能从不同迭代挑选测试集上最好的单项拼成一个达标模型。
部分迭代显式输出中位数和均值两个估计：MAE评价中位数，RMSE评价均值；单点版本保留原失败结果。

| 迭代/指标 | 相对改善 | 门槛 | 同代价可比 | 通过 |
|---|---:|---:|---|---|
| candidate/vibration.normalized_mae | 4.49% | 3% | 是 | 是 |
| candidate/vibration.normalized_rmse | -10.24% | 3% | 是 | 否 |
| candidate/distance.normalized_mae | 11.05% | 3% | 是 | 是 |
| candidate/distance.normalized_rmse | -7.78% | 3% | 是 | 否 |
| candidate/inclination.normalized_mae | -1.07% | 3% | 是 | 否 |
| candidate/inclination.normalized_rmse | -0.81% | 3% | 是 | 否 |
| distribution/vibration.normalized_mae | 3.97% | 3% | 是 | 是 |
| distribution/vibration.normalized_rmse | -17.33% | 3% | 是 | 否 |
| distribution/distance.normalized_mae | 12.63% | 3% | 是 | 是 |
| distribution/distance.normalized_rmse | -26315.04% | 3% | 是 | 否 |
| distribution/inclination.normalized_mae | -21.22% | 3% | 是 | 否 |
| distribution/inclination.normalized_rmse | -25.32% | 3% | 是 | 否 |
| online/vibration.normalized_mae | 6.88% | 3% | 是 | 是 |
| online/vibration.normalized_rmse | 1.07% | 3% | 是 | 否 |
| online/distance.normalized_mae | 6.67% | 3% | 是 | 是 |
| online/distance.normalized_rmse | -6366.62% | 3% | 是 | 否 |
| online/inclination.normalized_mae | 0.16% | 3% | 是 | 否 |
| online/inclination.normalized_rmse | -6.72% | 3% | 是 | 否 |
| riskguard/vibration.normalized_mae | 6.54% | 3% | 是 | 是 |
| riskguard/vibration.normalized_rmse | -13.99% | 3% | 是 | 否 |
| riskguard/distance.normalized_mae | 0.81% | 3% | 是 | 否 |
| riskguard/distance.normalized_rmse | 5.83% | 3% | 是 | 是 |
| riskguard/inclination.normalized_mae | 4.47% | 3% | 是 | 是 |
| riskguard/inclination.normalized_rmse | -12.36% | 3% | 是 | 否 |
| robust/vibration.normalized_mae | 4.71% | 3% | 是 | 是 |
| robust/vibration.normalized_rmse | -2.03% | 3% | 是 | 否 |
| robust/distance.normalized_mae | 0.00% | 3% | 是 | 否 |
| robust/distance.normalized_rmse | 3.38% | 3% | 是 | 是 |
| robust/inclination.normalized_mae | -0.99% | 3% | 是 | 否 |
| robust/inclination.normalized_rmse | -0.80% | 3% | 是 | 否 |
| local_ar/vibration.normalized_mae | -2.01% | 3% | 是 | 否 |
| local_ar/vibration.normalized_rmse | -5.75% | 3% | 是 | 否 |
| local_ar/distance.normalized_mae | -8.93% | 3% | 是 | 否 |
| local_ar/distance.normalized_rmse | 2.82% | 3% | 是 | 否 |
| local_ar/inclination.normalized_mae | 7.78% | 3% | 是 | 是 |
| local_ar/inclination.normalized_rmse | 0.55% | 3% | 是 | 否 |
| active/budget_0.5.vibration.normalized_mae | -3.33% | 3% | 是 | 否 |
| active/budget_0.5.distance.normalized_mae | 0.78% | 3% | 是 | 否 |
| active/budget_0.5.inclination.normalized_mae | 7.94% | 3% | 否 | 否 |
| active/budget_0.7.vibration.normalized_mae | -1.31% | 3% | 是 | 否 |
| active/budget_0.7.distance.normalized_mae | -4.48% | 3% | 是 | 否 |
| active/budget_0.7.inclination.normalized_mae | -0.19% | 3% | 否 | 否 |

主动选择同时核对查询次数与实际记录报文数。相对最强误差对照消耗更多报文的结果不计胜出，所有重复及拒收记录仍计入成本。
当前为反复开发评估，不是新盲测；场景全部为unknown，未增加物理标定或真实故障真值。
外部预训练的Chronos-2-Small另列对照，并记录公开预训练来源，不把其历史训练资源当作同预算本地训练。

产物位于 `artifacts/optimization/memory/`，外部模型与依赖位于 `artifacts/foundation/` 和 `.foundation_venv/`。
