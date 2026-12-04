# Data processing and training(data-training)

> `local_reference`:Objective technical background loaded on demand,Can't be used to prove the personal contribution of the candidate.

## Core architecture and engineering focus

- **Hard sample mining versus data matching**:Through Shadow Mode,Takeover Log,TTC Threshold or trajectory after long tails filtering,Direct oversampling is highly likely to cause data distribution deviation(Like normal straight./The cruise scene became too conservative.,It's not gonna happen.).Usually, it is necessary to control the mix of difficult samples with conventional driving data and to match the whole scene re-entry. Out.
- **Extreme category imbalances and noise labels**:The proportion of long-end events depends on the data source,Site definition and filter calibration,Fixed ratio should not be assumed.Overlay Focal Loss with OHEM Time,Border blurry or automatic mislabelling samples may be overemphasised;The quality of labels needs to be reviewed by specific data,Sample strategy and barrel indicators.
- **imitation of learning association variable deviation(Covariate Shift)**:Expert demonstration only covered"It's normal."Status Distribution,Once there's a slight deviation from the closed circle,,The model doesn't see how the correction sample can cause an avalanche error..Common policy responses include increased minor disturbance at the end of the trajectory.,Close ring replicas create a correction trajectory(Similar DAgger Think.)and strengthening/Prefer to fine tune.
- **Automark & TrueQuality**:Auto/The real value of his car is often based on offline rules or an automatic return of the window.,There are delays and errors in manual rules.

## Common fuzzy/Exaggeration

- Proclaim."It's a very significant increase in the performance of the reflow line.",But I don't know if I'm going back.,Filter accuracy rate,Re-strategize and influence the return of normal scenes..
- List only"Use Focal Loss + OHEM",No indication of training instability or noise sensitivity caused by the overlap.

## High Distinction Orientation

1. After a hard sample of Bira,How do you monitor normal cruises?/The experience with the car scene has deteriorated.(Like a brake.,Access efficiency is down.)?
2. Co-use Focal Loss and OHEM Time,How to avoid embedding noise or blurring edge frames"The hardest sample."Magnify Gradient repeatedly?
3. The ability to correct a deviation from a closed circle,What specific disturbance or closed circulation reflow design do you have for training data construction??
