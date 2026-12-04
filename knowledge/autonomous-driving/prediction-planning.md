# Track prediction and planning(prediction-planning)

> `local_reference`:Objective technical background loaded on demand,Can't be used to prove the personal contribution of the candidate.

## Core architecture and engineering focus

- **Joint modelling of intent and interactive risk**:Home-car vertical/Horizontal intent with his car. Cut-in Risk is a two-way karma game.(It's probably gonna get him into a car jam.,Speed-up from the car could inhibit access.).Need to distinguish between marginal predictions(Marginal)Joint scene projections(Joint).
- **Numerical Optimization Planner(iLQR / ALM / QP)**:
  - State and control modelling(Like a bike model. $[x, y, v, \theta]$ & Control $[a, \delta]$ or curve rate).
  - It's a non-committal constraint.,It's often based on distance.(SDF)Or a swollen soft field that adds up to the LaGrands.(ALM)Solve.
  - Warm Start Quality is critical to the number and intensity of it.;If the initial neural network is in an unfeasible area,,Projection correction or alternative start value to be designed.
- **Comfortable and safety trade-offs**:Punitive weight(Jerk,Horizontal acceleration,Reference Offset,The obstacles.)It's very easy to use a conservative brake or to solve a concussion in a dense interactive scene..

## Common fuzzy/Exaggeration

- Only"Cut-in Early warning 0.65 sec",Undefined Early Warning Trigger Time and Real Pressure/The calibration of the hour of intrusion into this lane.,I haven't given up any false reports.(Trigger per 100 km).
- Just mention"Introduction ALM-iLQR Zero collisions",Unspecified upper limit,The bottom-down strategy and the real-car curvature dithering inhibition scheme when it's not contained.

## High Distinction Orientation

1. How to precisely define the business calibre of early warning and misreporting rates?Upstream to the angle of the frame. 3~5 How to protect against error while dithering.?
2. ALM The medium LaGrands' multiplier and penalty coefficient are growing too fast to cause disease. State Hessian ♪ Or when the shock ♪,How do you set normality and termination conditions on the project??
3. When? iLQR In a single frame budget(Like 5~10ms)When the interior is incomplete,How does the trajectory of the downgraded output ensure that power works and does not trigger a directional mutation??
