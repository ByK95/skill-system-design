---
name: voxel-break-bake
summary: Baked "Lego drop" death breaks for voxel characters - freeze a pose, rebuild it from equal cubes glued into bricks, simulate the hit, the hop, the smash and the settling offline, and play the recorded pieces back in game, one variant per kind of killing hit
tags: [voxel, vfx, physics, rigid-body, baking, animation, death, gamedev]
actors: [Artist, Game]
language: python
---

# voxel-break-bake

> Baked "Lego drop" death breaks for voxel characters - freeze a pose, rebuild it from equal cubes glued into bricks, simulate the hit, the hop, the smash and the settling offline, and play the recorded pieces back in game, one variant per kind of killing hit

## Purpose

When a voxel character dies it should fall apart into its own blocks: popped up and away by the killing blow, holding together in the air, smashing on landing into bricks of 1–4 blocks that bounce, skid and settle. Real-time rigid bodies for hundreds of cubes per death cost frame time, vary from run to run and are hard to art-direct. This system simulates the break offline at high quality, records every piece's motion, and plays the recording back in the game as a cheap animated mesh, attached to the dead character so it lines up with where it stood.

Boundaries:
- One bake per character mesh; recoloured variants sharing that mesh reuse it with their own material.
- A small fixed set of directions (variants), picked by the killing hit; not a fully dynamic reaction.
- No interaction with the level after baking: the bricks land on a flat floor at the character's feet.
- The runtime alternative (live physics cubes) is out of scope except as a fallback.

## Data

### BreakConfig

| Field | Type | Required | Default | Description |
|---|---|---|---|---|
| name | string | yes | | Character mesh name |
| clip | string | yes | | Animation file whose pose is frozen (normally the idle) |
| frame | int | yes | 1 | Frame of the clip to freeze |
| cube | float | yes | 0.2 | Brick unit in source units: in-game target size / the character's in-game scale (0.14 m / scale) |
| headBones, chestBones | list<string> | yes | | Bones whose vertices locate the head and chest centres (where the blasts sit) |
| weaponBones | list<string> | no | [] | Faces mostly weighted to these stay one whole piece |
| hover | bool | no | false | Fliers keep their height above the floor instead of standing on it |
| gap | float | yes | 0.45 | How far in front of head / chest the blasts sit (m) |
| forceScale | float | yes | 1.0 | Multiplies both blasts (heavier characters need more) |
| solidCover | float | yes | 0.2 | A cell the surface only grazes becomes a cube when this share of a cube face is covered |
| mass | list<float> | yes | (0.25, 0.45) | Random mass range per cube |
| weaponMass | float | yes | 2.0 | Mass of the whole weapon piece |
| fps, end | int | yes | 30, 75 | Bake rate and length (2.5 s: long enough to settle) |
| seed | int | yes | 5 | Random seed (bricks, masses) |

### LegoParams

| Field | Type | Required | Default | Description |
|---|---|---|---|---|
| sizes | map<int, float> | yes | {1: 0.2, 2: 0.35, 3: 0.3, 4: 0.15} | Cubes per brick and their weights |
| sameColour | float | yes | 3.0 | Preference for growing a brick into a neighbour of the same colour |
| sideways | float | yes | 2.0 | Preference for growing sideways rather than up or down |
| brickGlue | float | yes | 5.0 | Breaking impulse of bonds inside a brick (cracks only on a hard landing) |
| bondGlue | float | yes | 0.15 | Breaking impulse of bonds between bricks (the body smashes on impact) |
| restitution, friction, floorRestitution | float | yes | 0.45, 0.5, 0.4 | Bounce and grip |
| blast | float | yes | 1.0 | Scales the head / chest blasts of the variant (0.3 for thin bodies) |
| popUp | float | yes | 400 | Upward push on the first 3 frames: the hop |
| popPush | float | yes | 0 | Extra push away from the attacker |

### Variant

| Field | Type | Required | Default | Description |
|---|---|---|---|---|
| suffix | enum(Head\|Torso\|HeadRight) | yes | | Which killing hit it answers |
| skull | list<float> | yes | | Head blast: strength, offset (x, y, z in gap units, −y = in front of the face), reach |
| chest | list<float> | yes | | Chest blast: strength, offset, reach |
| push | list<float> | yes | | Direction of the extra push (x, y) |

Default variants: **Head** (skull 900, chest 450, push straight away), **Torso** (skull 250, chest 900), **HeadRight** (blasts on the side the attacker's right hook lands, skull 900 at (1, −0.22, 0.1); push (−0.8, 0.8)).

### BakeStats

| Field | Type | Required | Default | Description |
|---|---|---|---|---|
| pieces | int | yes | | Cubes plus the weapon |
| popHeightM | float | yes | | Highest lift of the lowest piece in the first 20 frames |
| meanSpreadM, maxSpreadM | float | yes | | Distance pieces end up from where they started |
| meanPushY | float | yes | | Mean travel away from the attacker |
| settled | string | yes | | Pieces that moved < 1 cm over the last 5 frames, of all |
| bondsBroken | string | yes | | Bonds whose cubes ended > 0.3 cube further apart, of all |
| minZ | float | yes | | Lowest piece at the end (catches pieces falling through the floor) |

### BreakCache

| Field | Type | Required | Default | Description |
|---|---|---|---|---|
| mesh | string | yes | | Character mesh it belongs to |
| variant | enum(Head\|Torso\|HeadRight) | yes | | |
| frames | int | yes | | Recorded frames |
| materialSlots | list<string> | yes | | Slot names, matched by name to the character mesh's slots |

## State

Owner: BreakLibrary

| Field | Type | Description |
|---|---|---|
| caches | map<string, list<json>> | Per character mesh: its BreakCache variants |
| characterSlots | map<string, json> | Per character type: the caches set on it (Head, Torso, HeadRight) and the next variant to play |

## Mutations

| Mutation | Input | Effect | Emits |
|---|---|---|---|
| bakeBreak | config: BreakConfig, lego: LegoParams | Runs the bake flow for every variant and stores the caches (replaces earlier ones) | BreakBaked |
| assignBreaks | character: string, mesh: string | Sets the mesh's caches on a character type; flags its materials as usable on recorded geometry | BreaksAssigned |
| setNextBreak | character: string, variant: string | Set by the combat system just before a hit lands, from the attack that delivers it | |

## Queries

| Query | Input | Output | Description |
|---|---|---|---|
| bakeStats | mesh: string, variant: string | BakeStats | Measured numbers of a bake, for tuning without watching it |
| estimateCells | config: BreakConfig | int | Grid cells the quantize step will test: product of ceil(size / cube) per axis |

## Components

### PoseFreezer

| Operation | Input | Output | Errors | Description |
|---|---|---|---|---|
| freeze | config: BreakConfig | json | ClipMissing | Evaluates the clip at frame in world space; moves the feet to z 0 (fliers keep their height); splits off the weapon by dominant bone; finds head and chest centres from their bones' vertices |

### Quantizer

| Operation | Input | Output | Errors | Description |
|---|---|---|---|---|
| quantize | body: json, cube: float, solidCover: float | list<json> | TooManyCells | Grid of cube-sized cells over the bounds, centred in x/y, floor at z 0. Every face is sampled on a fine grid (cube/4) and votes, area-weighted, for the cells it passes through with its (material, mean texture coordinate). A cell is solid when its centre is inside the surface (nearest-surface normal test) or the votes cover solidCover × cube²; it takes the winning material and texture coordinate, so the cube keeps the character's colours |

### BrickBuilder

| Operation | Input | Output | Errors | Description |
|---|---|---|---|---|
| chunk | cells: list<json>, lego: LegoParams | json | | Visit cells in random order; each unassigned cell starts a brick of a size drawn from sizes and grows into free neighbours, weighted sameColour × sideways. Every pair of touching cubes becomes a bond, marked inside-brick or between-bricks |
| glue | bonds: json, lego: LegoParams | json | | One breakable fixed joint per bond: brickGlue inside a brick, bondGlue between bricks; glued cubes don't collide with each other. Built in slices (a few hundred per call) |

### BreakSimulator

| Operation | Input | Output | Errors | Description |
|---|---|---|---|---|
| rig | cubes: list<json>, config: BreakConfig | json | | Box bodies per cube (random mass), a convex body for the weapon, a passive floor; 10 substeps, 12 solver iterations |
| impact | variant: Variant, lego: LegoParams | json | | Two radial blasts in front of head and chest (strength × forceScale × blast, limited reach), the hop (popUp, straight up), the push (popPush along the variant's direction); all keyed on frames 1–3 and off from frame 4 |
| bake | | json | | Simulate frames 1..end and cache every piece's transform |
| measure | | BakeStats | | Pop height, spread, push, settled pieces, broken bonds, lowest piece |
| record | variant: Variant | BreakCache | | Export the pieces' animated geometry with texture coordinates, normals and material slots |

### BreakPlayer

Runs in the game when the character dies.

| Operation | Input | Output | Errors | Description |
|---|---|---|---|---|
| pick | nextBreak: string | BreakCache | | The variant the killing hit asked for; a variant the character lacks falls back to Head; characters without the hit choice pick one at random |
| play | cache: BreakCache | | | Adds a recorded-geometry player attached to the character's mesh (same place, same facing), with the character's current materials, plays it once from the start, then hides the mesh (and sinks the held weapon) |

## Flows

### Bake a character's breaks

1. Artist -> BreakLibrary.estimateCells(config): refuse above the cell limit; use a bigger cube for giants
2. Artist -> PoseFreezer.freeze(config): pose, weapon piece, head and chest centres
3. PoseFreezer -> Quantizer.quantize(body, cube, solidCover): coloured cubes
4. Quantizer -> BrickBuilder.chunk(cells, lego): bricks and bonds
5. BrickBuilder -> BreakSimulator.rig(cubes, config): bodies and floor
6. BreakSimulator -> BrickBuilder.glue(bonds, lego): breakable joints, in slices
7. Artist -> BreakSimulator.impact(variant, lego): once per variant
8. BreakSimulator -> BreakSimulator.bake(): simulate
9. BreakSimulator -> BreakSimulator.measure(): stats to check against the approved reference
10. BreakSimulator -> BreakSimulator.record(variant): one cache per variant
11. Artist -> BreakLibrary.assignBreaks(character, mesh): every character type using that mesh

### A character dies

1. Game -> BreakLibrary.setNextBreak(character, variant): from the attack about to land (combo step or special)
2. Game -> BreakPlayer.pick(nextBreak): variant or fallback
3. BreakPlayer -> BreakPlayer.play(cache): attached, coloured, once; mesh hidden

## Rules

- **R1**: One brick unit means one size in game for every character: cube = target size / the character's in-game scale (except giants, which get bigger bricks to stay under the cell limit).
- **R2**: Each cube shows one material and one texture coordinate, taken from the surface that covers most of it, so the break has the character's colours.
- **R3**: A weapon stays one piece with its own mass; a heavy weapon drops rather than flying at the attacker.
- **R4**: Bonds inside a brick are much stronger than bonds between bricks (≈ 30×), so the body smashes into bricks, and bricks crack only on hard landings.
- **R5**: All forces act only on frames 1–3; everything after is free fall, collision and settling.
- **R6**: The bake is played attached to the character's mesh, in the character's own materials, so recoloured variants keep their colours and the break starts exactly where the body was.
- **R7**: A variant a character lacks falls back to the default (Head) variant; no character is ever left without a death.
- **R8**: Tuning is checked by numbers (pop height, spread, settled count, broken bonds, lowest piece) against an approved reference bake, not only by eye.
- **R9**: The bake runs as separate steps (freeze + quantize, chunk, rig in slices, one bake per variant); one long step froze the modeller.

## Concurrency

Baking is offline, one character at a time, in resumable steps. Playback is per dying character: an independent recorded-geometry player with no shared state; several can play at once.

## Errors

- ClipMissing: the pose clip can't be loaded.
- TooManyCells: estimateCells is above the limit (40,000 cells); pick a bigger cube. A 14 cm brick on a 19 m-wide giant stalled the modeller.
- Pieces below the floor (minZ < 0): too few substeps or too strong a blast; raise substeps or lower the blast.

## Notes

### Costs (17 baked meshes, 3 variants each)

| | Value |
|---|---|
| Recording per variant | 1.6 MB (thin skeleton, ~125 bricks) to 18 MB (bear, ice golem); most 3–10 MB |
| Bricks in game | ~14 cm everywhere; giants 24–35 cm |
| Runtime | playback of a recorded mesh, no physics; cheaper and identical every time |
| Bake time | minutes per character (cubes × constraints); constraints made in slices |

Compared with live physics cubes: the bake looks better (glued bricks, substeps, many cubes), costs nothing to simulate and is art-directed; but it can't react to the real hit direction beyond the variants, can't land on uneven ground, and costs disk space per mesh and variant.

### Limits

- Frozen from one pose (the idle): a character killed mid-attack breaks from its idle shape.
- Only as many directions as variants (3); the hero's own break always falls away from where it faces.
- Flat floor at the feet: on slopes or ledges bricks float or sink.
- Giants are still tumbling at the end of a 2.5 s bake; a longer bake costs more disk.
- Thin bodies need a weaker blast (0.3) or they are thrown 9–10 m.
- A fight-ending kill that freezes the game shows only the first crack.

### Earlier approaches kept as fallbacks

- A particle burst of cubes (cheap, not shaped like the character).
- Live physics cubes (welded 1–4-cube chunks that bounce): reacts to the real hit direction, costs simulation every death.

### Reference implementation

Blender 5.3 rigid-body scripts (pose freeze, quantize, bricks, glue, bake, measure, Alembic export) and Unreal Engine 5.9 editor scripts and Blueprint graphs (Geometry Cache import, material-slot matching, variant pick and playback), stored as a sample with engine-specific notes. Origin: the ManAtArms voxel enemies and hero.
