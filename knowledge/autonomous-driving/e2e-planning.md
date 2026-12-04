# End-to-end planning model(e2e-planning)

> `local_reference`:Objective technical background loaded on demand,Can't be used to prove the personal contribution of the candidate.

## Core architecture and engineering focus

- **Enter and Output Expression**:Clear Coordinate System(Coordinate System/Global Coordinate System),History frame,Static Maps/Dynamic barriers/Navigation route code,And the long trajectories of the future.(Like 5s@10Hz)and state dimensions(x, y, heading, v).
- **Multi-state trajectory modelling**:City game scene(Unprotected Left,Round,Gase.)It's natural.,Common methods include anchor trajectories+The cripple returns.,Mixed Goss(GMM),Diffusion Policy Spread out the noise and candidate trajectory Scorer Head.
- **Confusion and inertia take a shortcut.(Causal Confusion / Copycat Problem)**:Model over-reliance on auto history speed or acceleration,It leads to delay in starting or tailing the car..Common mitigation means including historical self-carrying Dropout,Increased disturbance.,Subsistence prediction missions and close-ring fine-tuning.
- **Proliferation model real-time trade-offs**:Sample steps,Precheck and solver depends on specific models and tasks.DiffusionDrive The paper suggests a break-up spread with a multi-mode anchor.,and report on its programme use 2 Step to Noise;This is not a general mechanism or performance assurance for all proliferation planners..DDIM,DPM-Solver Nor is the sampling method directly related to the realization of a specific planning model Same.
- **The neural network is bound to the safety fence.**:Quantities systems are commonly used"End to Master Planning + Rule/Optimizer security verification or reprocessing"Double Layer,The core difficulty is to determine the difference between the threshold and the high-frequency (HF) protection"Draw dragons.".

## Common fuzzy/Exaggeration

- Report only"End-to-end collision rate down. X%",I didn't tell you to open the security fence.,What's the baseline?(The rule system or the previous generation to the end).
- Just mention"Less proliferation reasoning reaches a certain delay",No specific model and sampler specified,anchor/Pretest,Batch Size,And whether it contains a sense.,Time-consuming for front handling and security fences.

## High Distinction Orientation

1. How the condensation of anchor points is formed in a cluster?How to cover the target's trajectory in the extreme scenario when it's not near the anchor.?
2. Scorer Head and collisions/Comfortable monitoring labels?How to prevent the dichotomy of the choreographer.?
3. There's a clear disagreement between the end-to-end trajectory and the security fence.(It's urgent. vs Radical bypass)Time,How smooth transition and downgrading triggers are designed?
