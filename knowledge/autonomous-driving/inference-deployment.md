# Inference Deployment(inference-deployment)

> `local_reference`:Objective technical background loaded on demand,Can't be used to prove the personal contribution of the candidate.

## Core architecture and engineering focus

- **End-to-end full time calibre**:Need to be clear"18ms / 14.5ms"Pure. TensorRT Engine GPU Time-consuming reasoning.(`trtexec` Single Module),Or does it contain image preprocessing?,Coordinate Change,CPU-GPU Copy,Multisensor Syncing and Reprocessing(Like NMS / iLQR)Delayed whole-chain end to end.
- **FP16 / INT8 Quantified Sensitive Layer**:Autopilot. Transformer / Planning Network,Softmax Attention weights,Deformable Sampling Offset,3D Coordinates/Head back to the corner. LayerNorm Yeah. INT8 Quantified highly sensitive.Frequent sensitivity-level analysis + Critical Layer FP16 Fallback(Mixed Precision)or QAT(Quantified perception training)Restore precision.
- **Calculator Integration and Custom Plugin**:GridSample,Multi-Scale Deformable Attention,Dynamic Shape and non-standard Gather/Scatter Often. TensorRT Performance bottlenecks,We need to change the equivalent. ONNX Chart structure or customisation Plugin.
- **Carside resources and multitasking**:Orin-X Waiting for the end chip to run the senses.,Planning,Multiple tasks such as positioning and visualization,Need to focus on peaks,DLA/GPU Share,Competing and P99 End delay(Not just average delay.).

## Common fuzzy/Exaggeration

- Report"TensorRT The reasoning is just... 15ms",But the facts are... `batch=1` Isolation. GPU Average `trtexec` Time-consuming,Not taken into account in pre- and post-treatment and full-load competition P99 Delay.
- Claims"Completed INT8 Quantified acceleration",No calibration set construction specified,Precision loss tolerance threshold and retreat to FP16 % of levels.

## High Distinction Orientation

1. Whether the reasoning mentioned in the curriculum vitae is time-consuming to include pre-processing,Host-Device Copy & Reprocessing?Carside multitasking and dispatch. P99 What's the delay??
2. INT8 Quantification specifies which layers are the most accurate to retreat.?Final adoption PTQ Calibration + Mixed precision return is QAT,How much has changed between precision and delay??
3. ONNX Export and TensorRT Unsupported or inefficient algorithms encountered in the compilation(Like Deformable Attention / GridSample),How to rewrite it??
