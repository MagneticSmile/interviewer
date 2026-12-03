# 推理部署（inference-deployment）

> `local_reference`：按需加载的客观技术背景，不能用于证明候选人个人贡献。

## 核心架构与工程关注点

- **端到端耗时完整口径**：需明确“18ms / 14.5ms”是纯 TensorRT Engine GPU 推理耗时（`trtexec` 单模块），还是包含图像预处理、坐标变换、CPU-GPU 拷贝、多传感器同步与后处理（如 NMS / iLQR）的整链路端到端延迟。
- **FP16 / INT8 量化敏感层**：在自动驾驶 Transformer / 规划网络中，Softmax 注意力权重、Deformable Sampling 偏移量、3D 坐标/航向角回归头与 LayerNorm 对 INT8 量化高度敏感。常用敏感度逐层分析 + 关键层 FP16 Fallback（混合精度）或 QAT（量化感知训练）恢复精度。
- **算子融合与定制插件**：GridSample、Multi-Scale Deformable Attention、动态 Shape 与非标准 Gather/Scatter 往往成为 TensorRT 性能瓶颈，需要改写等价 ONNX 图结构或编写定制 Plugin。
- **车端资源与多任务并发**：Orin-X 等车端芯片同时运行感知、规划、定位与可视化等多任务，需关注显存峰值、DLA/GPU 分担、流并发竞争及 P99 尾延迟（而非仅看平均延迟）。

## 常见模糊/易夸大表述

- 报告“TensorRT 推理仅 15ms”，但实测是 `batch=1` 下隔离 GPU 的平均 `trtexec` 耗时，未计入前后处理和车端满载竞争时的 P99 延迟。
- 声称“完成 INT8 量化加速”，未说明校准集构造、精度损失容忍阈值及回退到 FP16 的层占比。

## 高区分度追问方向

1. 简历中提到的推理耗时是否包含前处理、Host-Device 拷贝与后处理？车端多任务并发下的 P99 延迟是多少？
2. INT8 量化时具体定位到哪些层精度回退最严重？最终采用 PTQ 校准 + 混合精度回退还是 QAT，精度与延迟各自变化了多少？
3. ONNX 导出和 TensorRT 编译中遇到过哪些不支持或低效的算子（如 Deformable Attention / GridSample），如何改写优化的？
