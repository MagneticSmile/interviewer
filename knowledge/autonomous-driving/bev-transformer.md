# BEV with Transformer(bev-transformer)

> `local_reference`:Objective technical background loaded on demand,Can't be used to prove the personal contribution of the candidate.

## Core architecture and engineering focus

- **View Conversion Paradigm Contrast**:
  - **Visible Depth Up(LSS Category)**:Reliance on depth distribution projections,It's fine, but it's sensitive to exposure and depth estimates.,Organisation LiDAR In-depth monitoring.
  - **BEVFormer**:Maintain density BEV Grid queries;Space Cross-Cutting Basis 3D Reference points sampled from multiple camera features,Time-series attention to history BEV.Projection and time-series alignment relies on camera marking and position.
  - **PETR**:Will 3D Coordinate Location Encoding Injecting Perspective Image Features,Again DETR Pattern object queries Percept location characteristics and perform 3D Test;Nope. BEVFormer The denseness BEV Query and its time series aggregation mechanism.
  - **Rare 4D Query(Sparse4D Category)**:Discard denseness BEV Feature Chart,Maintain Frame Instance Bank,Visibility and delayed advantage,But relying on high-quality target initialization and life-cycle management.
- **Time-series integration and self-movement compensation**:Methods for the use of historical characteristics,Time information needs to be aligned with position by specific structure;Positioning Float,Time stamp failure to synchronize or attitude error may cause space error.Don't put BEVFormer History BEV Integration,PETR Position Encoding and Sparse4D Yes. Instance Bank Consider it the same time-series mechanism.
- **Long tail cover and cut**:The two-wheeler and the pedestrians in the dense junction are completely blocked for a short time.,Instance Bank Special decay weight,Trust threshold and ID Linking policy directly determines ID Switch The trade-off with the shadows..

## Common fuzzy/Exaggeration

- Proclaim."mAP Raise 2 Point,ID Switch Down 30%",Not stated as an open data set(nuScenes)Or an internal set?,And whether synchronisation causes error rates(FP)Increase or delay.
- Default mechanism to open-source framework(Like BEVFormer Time-series attention.)It's called personal innovation.,Lack of specification of specific change points.

## High Distinction Orientation

1. When a vehicle passes through a speed belt or a ramp leading to a concussion of an angle,3D How the slide of reference points affects remote detection?What compensation mechanisms are in place??
2. Sparse4D Medium Instance Bank How many historical frames are left?The target is completely hidden. N How does the frame work?"For the moment."with"Out of Vision"To avoid shadows.?
3. Under the limited visible budget,How to weigh it? BEV Grid Resolution,Enter image resolution versus Query Number?
