# DiffusionDrive 模型卡片（model_diffusiondrive）

> `local_reference`：模型卡片不是候选人经历证据；方法结论须核对具体来源版本。

- 参考：`src_diffusiondrive`；通用采样背景另见 `src_ddim` 与 `src_dpm_solver`。
- 该工作研究截断扩散在端到端驾驶中的设计；禁止将其截断采样步骤泛化为所有扩散规划器的结论。
- 核验条件输入、训练目标、推理步数、候选筛选、速度/质量对照及失败案例。
