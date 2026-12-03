# PETR 模型卡片（model_petr）

> `local_reference`：只提供公开方法背景，不证明候选人实现或结果。

- 参考：`src_petr`，PETR: Position Embedding Transformation for Multi-View 3D Object Detection。
- PETR 通过 3D 位置编码构造位置感知图像特征；严禁将 PETR 与 BEVFormer 混为一谈。
- 核验坐标编码、相机标定依赖、训练监督和具体任务/版本，避免把检测结果直接推断为规划能力。
