---
name: mechanical-animation
summary: Math-driven procedural animation for mechanical creatures (legged walkers, snakes, scorpion tails) computed every frame from body motion instead of keyframed clips
tags: [animation, procedural, locomotion, ik, gamedev, math]
actors: [Host, Designer]
language: python
---

# mechanical-animation

> Math-driven procedural animation for mechanical creatures (legged walkers, snakes, scorpion tails) computed every frame from body motion instead of keyframed clips

## Purpose

How to animate mechanical creatures (robot spiders, bipeds, tripods, snakes, scorpions) with math instead of animation clips. Every frame the **Host** (a game engine, Blender, a test harness) says where the creature's body is going on the ground plane: velocity and turn rate. The system answers with the full pose: body height and tilt, where every foot is, every joint angle, and every snake or tail link. Because the pose comes from the real motion, feet never slide, strides stretch with speed, the body follows uneven ground, and no clip can drift out of sync with movement.

Three locomotion models share one small vector-math core:
- **Legged walker** (any leg count: 2, 3, 4, 6, 8). Feet stay planted until the body has moved too far past them, then step in gait groups to where the body will be. Legs are solved with analytic 2-bone IK.
- **Snake**. The head steers along a serpenoid wave; every link follows the head's recorded track (follow-the-leader), so the body has almost no sideways slip.
- **Tail chain** (scorpion). A rigid curled chain whose shape comes from a formula and which rides on a walker's body.

Boundaries:
- The system is engine-free and deterministic. It needs only arithmetic, so it ports line by line to C++, Blueprint, C# or shaders.
- It does not decide where the creature goes (that is the Host's AI or input). It does not simulate physics or balance: the body goes where it is told and the legs keep up.
- Rendering, skinning and baking are the Host's job. The Host reads joint positions and orientations and drives bones, or bakes them to keyframes for preview.

## Data

### Ground

A function the Host provides, read many times per frame.

| Field | Type | Required | Default | Description |
|---|---|---|---|---|
| heightAt | float | yes | | Height of the ground at a world (x, y). Normals are taken by central differences of this function |

### LegConfig

Static description of one leg, in body-local space. Z is up, +X forward, +Y left.

| Field | Type | Required | Default | Description |
|---|---|---|---|---|
| name | string | yes | | Leg name, e.g. `L1`, `R3` |
| hip | list<float> | yes | | Hip servo position relative to the body origin (x, y, z) |
| home | list<float> | yes | | Rest foot position (x, y) relative to the body; its height always comes from the Ground |
| group | int | yes | | Gait group. Legs of one group step together; groups never overlap in the air (R3) |
| coxa | float | no | 0 | Hip-yaw segment length (0 for a biped) |
| upper | float | yes | | Femur length |
| lower | float | yes | | Tibia length |
| pole | list<float> | yes | (0,0,1) | Body-local direction the knee bends toward: up for spider knees, forward for biped knees |

### GaitParams

Tuning for a walker. Defaults suit a robot spider about 1 m wide.

| Field | Type | Required | Default | Description |
|---|---|---|---|---|
| rideHeight | float | yes | 0.35 | Body origin above the fitted foot plane (m) |
| stepThreshold | float | yes | 0.16 | How far a planted foot may drift from its predicted home before it steps, at rest (m) |
| strideSpeedGain | float | yes | 0.10 | Extra threshold per m/s; gives longer strides when faster |
| maxThreshold | float | yes | 0.32 | Cap on the speed-scaled threshold |
| settleThreshold | float | yes | 0.03 | Small threshold used when idle, so feet tidy back under the body |
| joinFraction | float | yes | 0.35 | Group mates past this × threshold lift with the group |
| swingTime | float | yes | 0.30 | Step duration at rest (s) |
| minSwingTime | float | yes | 0.14 | Fastest step (s) |
| swingSpeedGain | float | yes | 0.10 | Step gets this much shorter per m/s |
| liftHeight | float | yes | 0.09 | Peak foot lift (m), plus liftSpeedGain per m/s |
| leadTime | float | yes | 0.30 | Seconds of body motion added past touchdown when aiming a step |
| leadFraction | float | yes | 0.5 | Lead capped at this × threshold, so the stance stroke is centred on home |
| bobHeight | float | yes | 0.015 | Body rise while a leg passes under it (m) |
| tiltFollow | float | yes | 1.0 | 0..1, how much the body matches the foot plane slope |
| maxTilt | float | yes | 0.45 | rad |
| leanGain | float | yes | 0.035 | rad of lean per m/s² of acceleration (nose down when speeding up, roll into turns) |
| maxLean | float | yes | 0.2 | rad |
| heightRate | float | yes | 10 | 1/s exponential smoothing of body height |
| tiltRate | float | yes | 8 | 1/s smoothing of pitch and roll |
| accelRate | float | yes | 5 | 1/s smoothing of measured acceleration |
| maxSubstep | float | yes | 1/120 | Largest integration step (s) |

### Leg

Runtime state of one leg, in world space.

| Field | Type | Required | Default | Description |
|---|---|---|---|---|
| config | LegConfig | yes | | Its static description |
| foot | list<float> | yes | | Foot position. Never written while planted (R1) |
| phase | enum(planted\|swing) | yes | planted | |
| swingT | float | yes | 0 | 0..1 progress through the current step |
| swingStart | list<float> | no | | Where the step began |
| target | list<float> | no | | Landing target, re-aimed every substep while swinging |
| knee | list<float> | yes | | Solved knee position (output) |
| reachError | float | yes | 0 | How far the target was beyond full extension; > 0 means the leg is over-stretched |

### BodyPose

| Field | Type | Required | Default | Description |
|---|---|---|---|---|
| x, y | float | yes | | Ground-plane position, integrated from the Host's velocity |
| z | float | yes | | Height: fitted plane + rideHeight + bob, smoothed |
| yaw | float | yes | | Integrated from the Host's turn rate |
| pitch, roll | float | yes | | From the foot-plane slope plus lean, smoothed and clamped |

Rotation is `Rz(yaw)·Ry(pitch)·Rx(roll)`; positive pitch tips the nose down.

### SnakeParams

| Field | Type | Required | Default | Description |
|---|---|---|---|---|
| segments | int | yes | 16 | Links; joints = segments + 1 |
| linkLength | float | yes | 0.14 | Rigid distance between joints (m) |
| headRadius, tailRadius | float | yes | 0.075, 0.025 | Thickness taper; also the height above the ground |
| wavelength | float | yes | 1.1 | Metres per body wave at rest, plus wavelengthSpeedGain (0.3) per m/s |
| amplitude | float | yes | 0.35 | Heading swing (rad) at crawl speed, plus amplitudeSpeedGain (0.15) per m/s, capped at maxAmplitude (0.6) |
| maxJointAngle | float | yes | 0.6 | rad between neighbouring links; caps wave + steering (R8) |
| minTurnSpeed | float | yes | 0.25 | Crawl speed used to turn from standstill (m/s) |
| headLift | float | yes | 0.06 | Extra head height (m), fading over liftJoints (3) joints |
| headStabilise | float | yes | 0.7 | 0 = head follows its own link, 1 = looks along the mean heading |
| trailSpacing | float | yes | 0.02 | Metres between recorded trail points |

### ChainJoint

One joint of a snake body or tail chain (output).

| Field | Type | Required | Default | Description |
|---|---|---|---|---|
| pos | list<float> | yes | | World position |
| forward | list<float> | yes | | Direction of the link leaving this joint |
| up | list<float> | yes | | Ground normal (snake) or body up (tail), made perpendicular to forward |
| radius | float | yes | | Thickness at this joint |
| angle | float | no | | Relative angle to the previous link (snake) |

### TailParams

| Field | Type | Required | Default | Description |
|---|---|---|---|---|
| links | int | yes | 9 | Tail segments |
| linkLength | float | yes | 0.12 | m |
| curl | float | yes | 190° | Total bend from base to tip |
| curlBias | float | yes | 1.6 | 0 = even arc; > 1 = bend concentrated toward the tip (the hook) |
| basePitch | float | yes | 50° | How steeply the tail leaves the body |
| baseOffset | list<float> | yes | (-0.46, 0, 0.03) | Body-local mount point |
| baseRadius, tipRadius | float | yes | 0.065, 0.035 | Taper |

## State

Owner: CreatureState

| Field | Type | Description |
|---|---|---|
| body | BodyPose | Body pose of a walker (or the snake head pose) |
| legs | list<Leg> | Walker legs, in ring order around the body |
| lastGroup | int | Group that stepped last (tie-break for R5) |
| accel | list<float> | Smoothed body acceleration, for lean |
| snakeTrail | list<list<float>> | Snake head track, newest first, one point per trailSpacing |
| snakePhase | float | Serpenoid phase φ |
| snakeAmp | float | Smoothed wave amplitude |
| snakeWavelength | float | Smoothed wavelength |
| joints | list<ChainJoint> | Last solved snake or tail joints |

## Mutations

The only ways State changes. Each one is atomic and runs inside a frame update.

| Mutation | Input | Effect | Emits |
|---|---|---|---|
| reset | position: list<float>, yaw: float | Places the body, plants every foot at its home on the Ground, fills the snake trail as a straight line behind the head | |
| integrateBody | dt: float, velocity: list<float>, turnRate: float | Moves x, y, yaw; low-pass filters acceleration | |
| advanceSwings | dt: float | Re-aims each swinging foot at its landing target (R6), moves it along the swing arc (R7), plants it at swingT = 1 | FootPlanted |
| liftGroup | group: int | Starts a step for the group's legs that are past joinFraction × threshold (R2–R5) | StepStarted |
| updateBody | dt: float | Fits the foot plane, sets height, pitch, roll with bob and lean, smoothed (R9) | |
| solveLegs | | Hip yaw + analytic 2-bone IK for every leg; writes knee and reachError (R10) | |
| advanceSnake | dt: float, speed: float, turnRate: float | Advances the phase by distance, steers the head along the serpenoid, records trail points (R11, R12) | |
| placeChain | | Puts each snake joint on the trail one linkLength behind the one in front (R13), lifts and tilts to the ground | |
| solveTail | bodyPose: BodyPose, tail: TailParams | Rebuilds the tail joints from the curl formula and the body transform (R14) | |

## Queries

| Query | Input | Output | Description |
|---|---|---|---|
| getPose | | BodyPose | Body pose for the Host to place the root bone |
| getLegs | | list<Leg> | Hip, knee, foot per leg, to drive bones or IK effectors |
| getJoints | | list<ChainJoint> | Snake or tail joints, head or base first |
| predictedHome | leg: int, tAhead: float | list<float> | Where a leg's foot should be tAhead seconds from now (used for stepping and for debug drawing) |

## Components

### VectorCore

Plain 3-vector and 3×3 matrix helpers: add, scale, dot, cross, normalise, rotate, `smoothstep`, `damp` (frame-rate independent exponential smoothing: `x += (target - x) · (1 - e^(-rate·dt))`), clamp. No engine types.

| Operation | Input | Output | Errors | Description |
|---|---|---|---|---|
| damp | current: float, target: float, rate: float, dt: float | float | | Exponential approach, same result at any frame rate |
| bodyMatrix | yaw: float, pitch: float, roll: float | list<float> | | Rz·Ry·Rx |
| fitGroundPlane | points: list<list<float>>, weights: list<float> | list<float> | | Weighted least squares `z = a + b·x + c·y` (3×3 Cramer solve) with a small ridge term so feet in a line (biped) don't make it singular |

### Walker

Drives a legged body. Every update splits dt into substeps of at most maxSubstep, runs integrate → swings → schedule → body, then solves IK once.

| Operation | Input | Output | Errors | Description |
|---|---|---|---|---|
| update | dt: float, velocity: list<float>, turnRate: float, ground: Ground | BodyPose | | One frame |
| landingTarget | leg: int, tRemaining: float | list<float> | | Predicted home at touchdown time: body position + velocity × remaining swing time, yaw advanced the same way, plus the capped lead, on the Ground |

### GaitScheduler

Decides which legs step. A leg *wants* to step when its planted foot is farther than the threshold from its predicted home.

| Operation | Input | Output | Errors | Description |
|---|---|---|---|---|
| threshold | speed: float, idle: bool | float | | settleThreshold when idle, else min(stepThreshold + strideSpeedGain·speed, maxThreshold) |
| pickGroup | | int? | | The wanting group with the largest overshoot that may lift (R3, R4); tie → the group that didn't step last |
| swingTime | speed: float | float | | max(swingTime − swingSpeedGain·speed, minSwingTime) |

### LegIK

| Operation | Input | Output | Errors | Description |
|---|---|---|---|---|
| solveLeg | leg: LegConfig, body: BodyPose, foot: list<float> | list<float> | | Coxa yaws about the body up axis to face the foot; then solveTwoBone from the coxa end |
| solveTwoBone | root: list<float>, target: list<float>, upper: float, lower: float, pole: list<float> | list<float> | | Law of cosines `cos A = (a² + d² − b²) / (2ad)`; knee in the plane of root→target and pole; out-of-reach targets clamp to full extension and report reachError |

### BodyResponder

| Operation | Input | Output | Errors | Description |
|---|---|---|---|---|
| bodyTarget | legs: list<Leg> | BodyPose | | Plane through planted feet (weight 1) and swinging feet's landing spots (weight 0.5) in the body's yaw frame. Height = a + rideHeight + bob; pitch = −atan(b), roll = atan(c), × tiltFollow; plus lean = leanGain × local acceleration; bob = bobHeight × sin(π·t) of the leg furthest into its swing |

### Serpent

Snake locomotion: serpenoid steering of the head plus follow-the-leader for the body.

| Operation | Input | Output | Errors | Description |
|---|---|---|---|---|
| update | dt: float, speed: float, turnRate: float, ground: Ground | list<ChainJoint> | | One frame |
| heading | s: float | float | | `baseYaw(s) + A·sin(φ)`, with `φ += (2π / wavelength)·ds`; curvature `κ = A·ω·cos φ + turnRate / speed` |
| jointOnTrail | front: list<float>, linkLength: float | list<float> | | Bisection along the trail for the point exactly linkLength (straight 3D line) behind the joint in front |

### TailChain

A rigid curled chain carried by a body (scorpion tail, mechanical arm at rest, antenna).

| Operation | Input | Output | Errors | Description |
|---|---|---|---|---|
| solve | bodyPosition: list<float>, bodyRotation: list<float> | list<ChainJoint> | | `w_i = ((i+1)/n)^curlBias`, `δ_i = curl·w_i / Σw`, `θ_i = basePitch + δ_0 + … + δ_i`, `d_i = (−cos θ_i, 0, sin θ_i)`, `joint_{i+1} = joint_i + linkLength·d_i`; world = body position + R_body × local |

### HostBinding

What an engine or tool implements to use the system: read the Host's movement each tick, call the update, then drive bones (rotation from joint positions and hinge axes) or feed the positions as IK effector targets. For preview tools (Blender) the binding runs the update for every frame and bakes keyframes.

| Operation | Input | Output | Errors | Description |
|---|---|---|---|---|
| tick | dt: float | | | Read velocity and turn rate from the actor, call Walker/Serpent update, then TailChain.solve, then apply the pose |
| bake | frames: int, fps: float | | | Preview only: run tick per frame and store keyframes. The baked file is a recording; changing the motion means changing parameters and baking again |

## Flows

### Walker frame

1. Host -> Walker.update(dt, velocity, turnRate, ground): once per rendered frame
2. Walker -> CreatureState.integrateBody(dt, velocity, turnRate): per substep of at most maxSubstep
3. Walker -> CreatureState.advanceSwings(dt): swinging feet re-aim and move; finished ones plant
4. Walker -> GaitScheduler.pickGroup(): which group, if any, may lift now
5. Walker -> CreatureState.liftGroup(group): its legs past joinFraction × threshold start a step
6. Walker -> BodyResponder.bodyTarget(legs): plane fit, bob, lean
7. Walker -> CreatureState.updateBody(dt): smoothed height and tilt
8. Walker -> LegIK.solveLeg(leg, body, foot): after all substeps, once per leg
9. Walker -> CreatureState.solveLegs(): store knees and reach errors
10. Host -> CreatureState.getLegs(): drive the leg bones or IK targets

### Snake frame

1. Host -> Serpent.update(dt, speed, turnRate, ground): once per frame
2. Serpent -> CreatureState.advanceSnake(dt, speed, turnRate): phase by distance, head steering, trail recording
3. Serpent -> Serpent.jointOnTrail(front, linkLength): per joint, head to tail
4. Serpent -> CreatureState.placeChain(): positions, ground lift and tilt, relative angles
5. Host -> CreatureState.getJoints(): drive the segment bones

### Scorpion frame

1. Host -> Walker.update(dt, velocity, turnRate, ground): the eight legs, as in the walker frame
2. Host -> CreatureState.getPose(): body position and rotation after the update
3. Host -> TailChain.solve(bodyPosition, bodyRotation): curl placed on the body
4. TailChain -> CreatureState.solveTail(bodyPose, tail): store the tail joints
5. Host -> CreatureState.getJoints(): drive the tail bones; the last joint is the stinger mount

### Designing a new mechanical creature

1. Designer -> Walker.update(dt, velocity, turnRate, ground): pick the closest model (walker for legs, Serpent for a limbless body, TailChain for passive chains) and lay out the legs (hip, home, group, segment lengths, pole)
2. Designer -> HostBinding.bake(frames, fps): drive it along a test path (start, curve, stop, turn on the spot, sprint over bumps, side-step) in a preview tool
3. HostBinding -> Designer: stills and playback; check sliding, knee direction, crossing legs, sinking, jitter
4. Designer -> HostBinding.tick(dt): once it looks right, port the core to the engine and call it every tick with the actor's real movement

## Rules

- **R1**: A planted foot's world position is never written. Its slide between two frames is exactly 0.
- **R2**: A planted leg wants to step when |foot − predictedHome| > threshold, where threshold = settleThreshold when idle (speed < 0.03 m/s and turn < 0.05 rad/s), else min(stepThreshold + strideSpeedGain·speed, maxThreshold).
- **R3**: A group may lift only when no leg of another group is in the air.
- **R4**: A leg never lifts while a ring neighbour (adjacent by angle around the body) is in the air.
- **R5**: Among wanting groups, the largest overshoot steps first; on a tie, the group that did not step last.
- **R6**: The landing target is the predicted home at touchdown time (position + velocity × remaining swing, yaw + turnRate × remaining swing), plus a lead of leadTime of motion capped at leadFraction × threshold; it is re-aimed every substep.
- **R7**: Swing path: horizontal = lerp(start, target, smoothstep(t)); height = lerp + lift × sin(π·t); never below the Ground.
- **R8**: Snake curvature stays inside the joint budget: A·ω + |κturn| ≤ 0.9 × maxJointAngle / linkLength, with steering using at most 60 % of the budget; every |relative joint angle| ≤ maxJointAngle.
- **R9**: Body height and tilt are smoothed with damp(), so results at 24, 30, 60 and 144 fps agree (final positions within 0.15 m on the reference path); large dt is split into substeps ≤ maxSubstep.
- **R10**: IK reaches every reachable target within 1e-6 m, keeps segment lengths exact, and bends the knee toward the pole side; unreachable targets clamp to full extension with reachError > 0.
- **R11**: The serpenoid phase advances with distance crawled, not time, so the track shape is the same at any speed and the undulation frequency is speed / wavelength.
- **R12**: With speed 0 and a non-zero turn rate the snake crawls the tightest allowed circle at a speed of at least minTurnSpeed; with speed 0 and no turn it freezes.
- **R13**: Every snake link has length exactly linkLength (straight 3D distance), and body points move along their own tangent: mean sideways/forward slip ratio ≤ 0.06.
- **R14**: Tail link angles sum to curl and grow toward the tip when curlBias > 0; the tail base stays exactly on the body mount and every joint keeps its body-local position.
- **R15**: Same inputs give identical outputs (deterministic); no foot, snake joint or tail joint goes below the Ground.

## Concurrency

The Host (a game engine calling it every tick, or a preview tool such as Blender baking every frame) is the only caller; it supplies the movement and the Ground function and applies the returned pose. Each creature owns its own CreatureState and is updated from one thread, once per frame, in order: walker update, then tail solve. Creatures are independent, so many can be updated in parallel. Queries are only valid between updates.

## Errors

- Over-stretch: reachError > 0 means the body moved faster than the legs can step (scheduler blocked, threshold too small or swing too slow). Raise maxThreshold, shorten minSwingTime or slow the body.
- Degenerate plane: feet in a line (biped) make the plane fit singular; the ridge term keeps it stable.
- Unknown parameter: parameter overrides with an unknown name are rejected, so typos don't silently keep defaults.

## Notes

**Why math and not clips.** Clips have a fixed stride and speed; any mismatch with the actor's real movement shows as foot sliding, and turns, slopes and speed changes each need more clips and blending. Here the pose is a function of the actual motion, so it is right by construction for any speed, turn and terrain, and one parameter set replaces a family of clips.

**Recipe for a legged creature.**
1. Lay the legs out around the body and give each a home under the body and a gait group: 6 legs tripod (front and rear of one side + middle of the other), 4 legs diagonal pairs, 8 legs alternating tetrapods, 2 legs alternate, 3 legs one at a time.
2. Choose the knee pole: up for spider-like legs, forward for bipeds.
3. Tune stride (stepThreshold, strideSpeedGain, maxThreshold), cadence (swingTime and its speed gain), and body feel (rideHeight, bobHeight, tiltFollow, leanGain).
4. Drive it along the test path and check: zero planted slide, no reversed knees, no crossing legs, nothing below the ground, no jitter, reachError staying 0.

**Why follow-the-leader for the snake.** Chaining joint angles `θ_i = α·sin(ωt − iβ) + γ` from the head back is the textbook serpenoid, but without simulating anisotropic friction (scales, wheels) the body swings sideways. Putting each joint on the head's recorded track gives what real snakes get from friction: every body point moves along the path the head laid down. The joint angles still come out as the discrete serpenoid, θ_i ≈ κ·linkLength.

**Why a formula for the tail.** A scorpion tail held over the back is a pose, not locomotion. A curl distributed with a power-law weight (curlBias) gives the classic hook with three numbers. Sway or lag can be layered later by driving basePitch and curl from a damped spring on body acceleration, or by letting each joint chase its rigid target with damp(); a strike is animating curl and basePitch.

**Porting.** Vectors are 3-tuples and every helper is a few lines of arithmetic that map onto engine vector and math libraries. The only non-trivial pieces are the 3×3 plane fit and the 2-bone solve. Keep the substep loop: it is what makes low and high frame rates behave the same. In an engine, either rotate bones directly from the joint positions and hinge axes, or hand the foot and joint positions to the engine's IK/rig system as effector targets and keep the stepping logic here.

**Known limits.**
- No physics or balance; the legs follow a body that goes where it is told.
- A blocked gait group lets a foot trail past the threshold (about 0.4 m for a 3-leg bot at a sprint); much faster driving over-stretches the legs.
- The biped body shows a slight height bump at each touchdown (plane-fit weight 0.5 → 1); smoothing hides most of it.
- Feet don't avoid each other; tails and snakes have no self-collision.
- Snake: no sidewinding (needs a vertical wave and lift-off contacts, a different model); it starts straight and becomes fully wavy after one body length.

**Reference implementation.** Pure Python 3 (no dependencies), stored as samples of this design: the legged walker, the snake and the scorpion tail, each with its tests and a Blender preview/bake script. Origin: the ManAtArms prototype `Tools/procwalk/`.
