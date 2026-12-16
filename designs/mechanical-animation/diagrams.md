# mechanical-animation — diagrams

> Math-driven procedural animation for mechanical creatures (legged walkers, snakes, scorpion tails) computed every frame from body motion instead of keyframed clips

Generated from [spec.md](spec.md) by `spec.py save` — do not edit by hand.

## Data model

```mermaid
erDiagram
    Ground {
        float heightAt "Height of the ground at a world (x, y).…"
    }
    LegConfig {
        string name "Leg name, e.g. `L1`, `R3`"
        list_float hip "Hip servo position relative to the body…"
        list_float home "Rest foot position (x, y) relative to t…"
        int group "Gait group. Legs of one group step toge…"
        float coxa "Hip-yaw segment length (0 for a biped)"
        float upper "Femur length"
        float lower "Tibia length"
        list_float pole "Body-local direction the knee bends tow…"
    }
    GaitParams {
        float rideHeight "Body origin above the fitted foot plane…"
        float stepThreshold "How far a planted foot may drift from i…"
        float strideSpeedGain "Extra threshold per m/s gives longer st…"
        float maxThreshold "Cap on the speed-scaled threshold"
        float settleThreshold "Small threshold used when idle, so feet…"
        float joinFraction "Group mates past this Ã— threshold lift…"
        float swingTime "Step duration at rest (s)"
        float minSwingTime "Fastest step (s)"
        float swingSpeedGain "Step gets this much shorter per m/s"
        float liftHeight "Peak foot lift (m), plus liftSpeedGain …"
        float leadTime "Seconds of body motion added past touch…"
        float leadFraction "Lead capped at this Ã— threshold, so th…"
        float bobHeight "Body rise while a leg passes under it (…"
        float tiltFollow "0..1, how much the body matches the foo…"
        float maxTilt "rad"
        float leanGain "rad of lean per m/sÂ² of acceleration (…"
        float maxLean "rad"
        float heightRate "1/s exponential smoothing of body height"
        float tiltRate "1/s smoothing of pitch and roll"
        float accelRate "1/s smoothing of measured acceleration"
        float maxSubstep "Largest integration step (s)"
    }
    Leg {
        LegConfig config "Its static description"
        list_float foot "Foot position. Never written while plan…"
        enum_planted_swing phase
        float swingT "0..1 progress through the current step"
        list_float swingStart "Where the step began"
        list_float target "Landing target, re-aimed every substep …"
        list_float knee "Solved knee position (output)"
        float reachError "How far the target was beyond full exte…"
    }
    BodyPose {
        float x_y "Ground-plane position, integrated from …"
        float z "Height: fitted plane + rideHeight + bob…"
        float yaw "Integrated from the Host's turn rate"
        float pitch_roll "From the foot-plane slope plus lean, sm…"
    }
    SnakeParams {
        int segments "Links joints = segments + 1"
        float linkLength "Rigid distance between joints (m)"
        float headRadius_tailRadius "Thickness taper also the height above t…"
        float wavelength "Metres per body wave at rest, plus wave…"
        float amplitude "Heading swing (rad) at crawl speed, plu…"
        float maxJointAngle "rad between neighbouring links caps wav…"
        float minTurnSpeed "Crawl speed used to turn from standstil…"
        float headLift "Extra head height (m), fading over lift…"
        float headStabilise "0 = head follows its own link, 1 = look…"
        float trailSpacing "Metres between recorded trail points"
    }
    ChainJoint {
        list_float pos "World position"
        list_float forward "Direction of the link leaving this joint"
        list_float up "Ground normal (snake) or body up (tail)…"
        float radius "Thickness at this joint"
        float angle "Relative angle to the previous link (sn…"
    }
    TailParams {
        int links "Tail segments"
        float linkLength "m"
        float curl "Total bend from base to tip"
        float curlBias "0 = even arc > 1 = bend concentrated to…"
        float basePitch "How steeply the tail leaves the body"
        list_float baseOffset "Body-local mount point"
        float baseRadius_tipRadius "Taper"
    }
    Leg ||--|| LegConfig : config
```

## Components & state owner

```mermaid
classDiagram
    class VectorCore {
        <<interface>>
        +damp(current: float, target: float, rate: fl…) float
        +bodyMatrix(yaw: float, pitch: float, roll: float) list~float~
        +fitGroundPlane(points: list~list~float~~, weights: lis…) list~float~
    }
    class Walker {
        <<interface>>
        +update(dt: float, velocity: list~float~, turnR…) BodyPose
        +landingTarget(leg: int, tRemaining: float) list~float~
    }
    class GaitScheduler {
        <<interface>>
        +threshold(speed: float, idle: bool) float
        +pickGroup() int?
        +swingTime(speed: float) float
    }
    class LegIK {
        <<interface>>
        +solveLeg(leg: LegConfig, body: BodyPose, foot: l…) list~float~
        +solveTwoBone(root: list~float~, target: list~float~,…) list~float~
    }
    class BodyResponder {
        <<interface>>
        +bodyTarget(legs: list~Leg~) BodyPose
    }
    class Serpent {
        <<interface>>
        +update(dt: float, speed: float, turnRate: floa…) list~ChainJoint~
        +heading(s: float) float
        +jointOnTrail(front: list~float~, linkLength: float) list~float~
    }
    class TailChain {
        <<interface>>
        +solve(bodyPosition: list~float~, bodyRotation…) list~ChainJoint~
    }
    class HostBinding {
        <<interface>>
        +tick(dt: float)
        +bake(frames: int, fps: float)
    }
    class CreatureState {
        <<store>>
        -body : BodyPose
        -legs : list~Leg~
        -lastGroup : int
        -accel : list~float~
        -snakeTrail : list~list~float~~
        -snakePhase : float
        -snakeAmp : float
        -snakeWavelength : float
        -joints : list~ChainJoint~
        +reset(position: list~float~, yaw: float)
        +integrateBody(dt: float, velocity: list~float~, turnR…)
        +advanceSwings(dt: float)
        +liftGroup(group: int)
        +updateBody(dt: float)
        +solveLegs()
        +advanceSnake(dt: float, speed: float, turnRate: float)
        +placeChain()
        +solveTail(bodyPose: BodyPose, tail: TailParams)
        +getPose() BodyPose
        +getLegs() list~Leg~
        +getJoints() list~ChainJoint~
        +predictedHome(leg: int, tAhead: float) list~float~
    }
    Walker ..> CreatureState : uses
    Walker ..> GaitScheduler : uses
    Walker ..> BodyResponder : uses
    Walker ..> LegIK : uses
    Serpent ..> CreatureState : uses
    TailChain ..> CreatureState : uses
```

## Flow: Walker frame

```mermaid
sequenceDiagram
    autonumber
    participant Host as Host
    participant Walker as Walker
    participant CreatureState as CreatureState
    participant GaitScheduler as GaitScheduler
    participant BodyResponder as BodyResponder
    participant LegIK as LegIK
    Host->>Walker: update(dt, velocity, turnRate, ground) — once per rendered frame
    Walker->>CreatureState: integrateBody(dt, velocity, turnRate) — per substep of at most maxSubstep
    Walker->>CreatureState: advanceSwings(dt) — swinging feet re-aim and move finished ones plant
    Walker->>GaitScheduler: pickGroup() — which group, if any, may lift now
    Walker->>CreatureState: liftGroup(group) — its legs past joinFraction Ã— threshold start a step
    Walker->>BodyResponder: bodyTarget(legs) — plane fit, bob, lean
    Walker->>CreatureState: updateBody(dt) — smoothed height and tilt
    Walker->>LegIK: solveLeg(leg, body, foot) — after all substeps, once per leg
    Walker->>CreatureState: solveLegs() — store knees and reach errors
    Host->>CreatureState: getLegs() — drive the leg bones or IK targets
```

## Flow: Snake frame

```mermaid
sequenceDiagram
    autonumber
    participant Host as Host
    participant Serpent as Serpent
    participant CreatureState as CreatureState
    Host->>Serpent: update(dt, speed, turnRate, ground) — once per frame
    Serpent->>CreatureState: advanceSnake(dt, speed, turnRate) — phase by distance, head steering, trail recording
    Serpent->>Serpent: jointOnTrail(front, linkLength) — per joint, head to tail
    Serpent->>CreatureState: placeChain() — positions, ground lift and tilt, relative angles
    Host->>CreatureState: getJoints() — drive the segment bones
```

## Flow: Scorpion frame

```mermaid
sequenceDiagram
    autonumber
    participant Host as Host
    participant Walker as Walker
    participant CreatureState as CreatureState
    participant TailChain as TailChain
    Host->>Walker: update(dt, velocity, turnRate, ground) — the eight legs, as in the walker frame
    Host->>CreatureState: getPose() — body position and rotation after the update
    Host->>TailChain: solve(bodyPosition, bodyRotation) — curl placed on the body
    TailChain->>CreatureState: solveTail(bodyPose, tail) — store the tail joints
    Host->>CreatureState: getJoints() — drive the tail bones the last joint is the stinger mount
```

## Flow: Designing a new mechanical creature

```mermaid
sequenceDiagram
    autonumber
    participant Designer as Designer
    participant Walker as Walker
    participant HostBinding as HostBinding
    Designer->>Walker: update(dt, velocity, turnRate, ground) — pick the closest model (walker for legs, Serpent for a limb…
    Designer->>HostBinding: bake(frames, fps) — drive it along a test path (start, curve, stop, turn on the…
    HostBinding->>Designer: stills and playback check sliding, knee direction, crossing…
    Designer->>HostBinding: tick(dt) — once it looks right, port the core to the engine and call i…
```
