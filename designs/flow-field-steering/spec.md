---
name: flow-field-steering
summary: Path-free navigation for huge hordes - agents steer straight at their goal and add one map-wide per-cell nudge, built from authored doorway funnels (lateral pull to the gap's centre line) and per-building flow fields baked offline (Dijkstra from the doorways over the building's own colliders) that travel with the prefab onto generated maps
tags: [gamedev, navigation, flow-field, steering, crowd, ai, baking, optimization]
actors: [Author, Agent, Map]
language: csharp
---

# flow-field-steering

> Path-free navigation for huge hordes - agents steer straight at their goal and add one map-wide per-cell nudge, built from authored doorway funnels (lateral pull to the gap's centre line) and per-building flow fields baked offline (Dijkstra from the doorways over the building's own colliders) that travel with the prefab onto generated maps

## Purpose

Ten thousand zombies cannot each run a path search. They steer straight at what they want and slide along whatever they hit, using a boolean obstacle grid (one cell per 0.25-0.5 m). That is cheap, and it fails in exactly one way: an agent pressed against a long wall a metre from an open doorway cannot know the gap is there. It slides, catches the jamb and stops.

This system fixes that without paths and without per-agent state. The world declares where its openings are. A single map-wide array of 2D directions, zero almost everywhere, carries that information, and every agent ADDS what the array says at its position to the heading it already wanted. Nothing in an agent knows what a door is.

Two layers, two jobs:
- **Funnel - the last metre.** A lateral pull toward an opening's centre line, so an agent arriving beside the jamb is slid into the gap.
- **Building flow - the approach.** A per-building field baked offline that leads an agent that arrived at the wrong face around the building to a way in.

Building flows are baked PER PREFAB and carried with it, because raid maps are generated: nobody is there to draw arrows on them. A building that knows its own way in works wherever it is dropped, at any angle.

Boundaries:
- Not pathfinding: the field never leads across the map, it only corrects agents near buildings and openings.
- Flat: elevation is ignored (one probe height above the building's base). Slopes are the agreed next problem.
- The bake describes the building, not the moment: shut doors are ways through; the live obstacle grid still treats them as solid.

## Data

### Funnel

| Field | Type | Required | Default | Description |
|---|---|---|---|---|
| middle | json | yes | | World position of the opening's centre (the funnel object, or an optional mouth child) |
| through | json | yes | | Axis through the opening: the object's forward, so aiming is rotating it in the editor |
| halfWidth | float | yes | 1.0 | Half the real clear width in metres. Agents within halfWidth/2 of the centre line are left alone |
| reach | float | yes | 2.5 | How far the pull reaches, along the axis and past the jambs (m) |
| pull | float | yes | 1.0 | Weight against other openings (a main gate can outweigh a side door) |

### BuildingFlow

| Field | Type | Required | Default | Description |
|---|---|---|---|---|
| cellSize | float | yes | 0.5 | Metres per baked cell. Need not match the map grid: stamping samples by world position |
| cellsX | int | yes | | Cells across, building-local X |
| cellsZ | int | yes | | Cells deep, building-local Z |
| origin | json | yes | | Local XZ of the grid's minimum corner, in METRES relative to the pivot |
| flow | list<json> | yes | | One unit 2D direction per cell, row-major by Z; zero = no opinion |
| margin | float | yes | 3.0 | Open ground baked around the footprint for the approach (m). 2-3 is enough |
| pull | float | yes | 1.0 | Weight against funnels and other buildings; above 1 overrides an agent's own heading |
| funnels | list<Funnel> | yes | | Child funnels: the goals of the bake AND live funnels at runtime |

### BakeRules

Copied from the scene's live obstacle grid so the bake blocks exactly what agents collide against.

| Field | Type | Required | Default | Description |
|---|---|---|---|---|
| agentRadius | float | yes | 0.4 | Probe radius: would a body centred here touch the shape |
| minBlockingHeight | float | yes | 0.5 | Colliders shorter than this are stepped over |
| overheadAbove | float | yes | 1.4 | Colliders whose bottom is this far above the base are walked under |
| probeHeight | float | yes | 0.8 | Probe height above the building's lowest collider: above a kerb, below a lintel |

### BakeReport

| Field | Type | Required | Default | Description |
|---|---|---|---|---|
| cells | int | yes | | cellsX x cellsZ |
| carrying | int | yes | | Cells with a direction |
| footprintSource | enum(sockets\|colliders) | yes | | Where the bake area came from |
| ignoredDoorColliders | int | yes | | Door-leaf colliders skipped |
| strandedPockets | list<json> | yes | | Unreachable free regions of 4+ cells: cell count and world centre |

## State

Owner: SteeringField

| Field | Type | Description |
|---|---|---|
| flow | list<json> | One summed 2D vector per map cell, parallel to the obstacle grid (same origin, size, cell size) |
| cellsX | int | Borrowed from the obstacle grid |
| cellsZ | int | Borrowed from the obstacle grid |
| cellSize | float | Borrowed from the obstacle grid |
| origin | json | Borrowed from the obstacle grid |
| funnels | set<ref<Funnel>> | Live funnels on the map (registered on enable) |
| buildings | set<ref<BuildingFlow>> | Live baked buildings on the map |
| strength | float | Global weight agents apply to the nudge (0.45: drawn toward a gap; 1: abandon the goal and march through) |
| ready | bool | True once built against a ready obstacle grid |
| steeredCells | int | Cells carrying a direction (diagnostic) |

## Mutations

| Mutation | Input | Effect | Emits |
|---|---|---|---|
| register | source: Funnel or BuildingFlow | Adds the source to its set; if ready, rebuilds the field | |
| forget | source: Funnel or BuildingFlow | Removes the source; if ready, rebuilds the field | |
| rebuild | | Borrows the grid dimensions, clears flow, stamps every funnel then every building (both add), sets ready | FieldRebuilt |
| clearAll | | Empties both sets and the instance on scene/domain load, so a new map never inherits the last map's doorways | |

## Queries

| Query | Input | Output | Description |
|---|---|---|---|
| at | world: json | json | The summed vector at a world position: one clamped array lookup. Zero when not ready |

## Components

### FlowBaker

Editor tool, run by hand on a scene instance of the building (never from per-frame or validate hooks).

| Operation | Input | Output | Errors | Description |
|---|---|---|---|---|
| bake | building: BuildingFlow, rules: BakeRules | BakeReport | IsPrefabAsset, InPrefabMode, NoFunnels, TooManyCells, FunnelsOutside | Runs the bake flow and writes cellsX, cellsZ, origin, flow (undoable) |
| area | building: BuildingFlow | json | NoGeometry | Footprint rectangle from two Footprint sockets at opposite corners; else collider bounds (warns: includes roof overhangs) |
| solids | building: BuildingFlow, rules: BakeRules | list<json> | | The building's OWN colliders only, minus triggers, disabled, too-low, overhead, and door-leaf colliders |
| probe | area: json, solids: list<json>, rules: BakeRules | list<bool> | | Blocked per cell: sphere of agentRadius at baseY + probeHeight touching any solid |
| carve | funnel: Funnel, blocked: list<bool> | list<bool> | | Unblocks halfWidth across x max(reach, 4 cells) deep along the funnel axis - the only thing that opens a doorway |
| flood | blocked: list<bool>, goals: list<int> | list<int> | | 8-neighbour breadth-first distance from every goal cell; diagonals may not cut corners |
| strandedPockets | blocked: list<bool>, distance: list<int> | list<json> | | Free-but-unreached regions (4-neighbour flood each), 4+ cells, reported with world centres |
| downhill | distance: list<int> | list<json> | | Each reached non-goal cell points at its lowest-distance neighbour (unit vector) |

### FunnelStamper

| Operation | Input | Output | Errors | Description |
|---|---|---|---|---|
| stamp | funnel: Funnel | | | For map cells within reach along the axis and halfWidth+reach across, outside the lined-up band, adds near x edge x pull toward the centre line, where near = 1 - abs(along)/reach and edge = 1 - clamp01((abs(side) - halfWidth)/reach) |

### BuildingStamper

| Operation | Input | Output | Errors | Description |
|---|---|---|---|---|
| stamp | building: BuildingFlow | | | Iterates MAP cells inside the world bounds of the baked rectangle's four corners and adds sample(cellCentre) x pull |
| sample | building: BuildingFlow, world: json | json | | World in, world out: to local metres (scale put back), cell lookup, rotate by the building, re-normalise. Zero outside |

### SteeringConsumer

How an agent reads the field.

| Operation | Input | Output | Errors | Description |
|---|---|---|---|---|
| heading | position: json, wanted: json, weight: float | json | | normalize(wanted + at(position) x weight). Bosses skip it when close to the target or when the straight line is walkable |

## Flows

### Bake a building

1. Author -> FlowBaker.bake(building, rules): on a scene instance, not a prefab asset or prefab-editing stage
2. FlowBaker -> FlowBaker.area(building): footprint from sockets plus margin
3. FlowBaker -> FlowBaker.solids(building, rules): own colliders, door leaves skipped
4. FlowBaker -> FlowBaker.probe(area, solids, rules): blocked grid
5. FlowBaker -> FlowBaker.carve(funnel, blocked): once per funnel
6. FlowBaker -> FlowBaker.flood(blocked, goals): distance from the doorways
7. FlowBaker -> FlowBaker.strandedPockets(blocked, distance): warn with world positions
8. FlowBaker -> FlowBaker.downhill(distance): directions
9. FlowBaker -> Author: report; the author applies the override to the prefab

### Map loads

1. Map -> SteeringField.clearAll(): stale sources dropped
2. Map -> SteeringField.register(source): every enabled funnel and baked building
3. Map -> SteeringField.rebuild(): called by the obstacle grid right after it builds (explicitly, not left to start order)
4. SteeringField -> FunnelStamper.stamp(funnel): every funnel
5. SteeringField -> BuildingStamper.stamp(building): every building
6. BuildingStamper -> BuildingStamper.sample(building, world): per covered map cell

### Building placed or removed mid-raid

1. Map -> SteeringField.register(source): on enable
2. SteeringField -> SteeringField.rebuild(): whole field, proportional to openings not map size

### Agent tick

1. Agent -> SteeringField.at(world): one lookup
2. Agent -> SteeringConsumer.heading(position, wanted, weight): add, re-normalise, then move and slide

## Rules

- **R1**: Agents ADD the field to their own heading; they never obey it, and no agent stores field state.
- **R2**: A funnel's pull is lateral (toward the centre line), never through the opening, so passers-by are only nudged and no door sucks the horde in.
- **R3**: Agents within halfWidth/2 of a funnel's centre line receive no funnel pull.
- **R4**: Contributions add: field = sum of funnel stamps + sum of building samples x pull; two doorways each get a say and the nearer one wins by magnitude.
- **R5**: The map field has exactly the obstacle grid's origin, size and cell size; there is one cell-index formula.
- **R6**: The bake uses the live grid's blocking rules (agent radius, step height, overhead height, probe height), never a smaller probe.
- **R7**: The bake reads only the building's own colliders, so it stays true wherever the building is dropped.
- **R8**: Door leaves are excluded from the bake: a doorway is a way through whether shut or open.
- **R9**: Every doorway, interior ones included, needs its own funnel; carving is the only thing that opens a doorway in the inflated wall band.
- **R10**: A bake with an unreachable free region of 4+ cells warns with that region's world centre.
- **R11**: All bake geometry is in metres in the building's frame (scale put back after inverse transform); directions are rotated by the building and re-normalised, so scale never changes pull strength.
- **R12**: Goal cells and unreached cells store zero, handing the agent back to its own steering.
- **R13**: Any source enabled or disabled while the field is ready triggers a rebuild.
- **R14**: Registries are cleared on load; a new map never stamps the previous map's openings.
- **R15**: The bake refuses (does not guess) on a prefab asset and inside prefab-editing mode, where physics queries see no colliders.

## Concurrency

Single-threaded on the game thread. The rebuild cost is proportional to the number and size of sources (a few dozen cells per funnel, a few hundred per building), never to the map size or the agent count. Reads are lock-free array lookups by every agent every tick.

## Errors

- IsPrefabAsset: the bake needs colliders in a physics scene; drag an instance into a scene.
- InPrefabMode: the editing stage has its own physics scene; every probe would read empty and the field would walk agents through walls. Refuse.
- NoFunnels: nothing to walk toward.
- TooManyCells: more than 250,000 cells; raise cellSize or check the model scale.
- FunnelsOutside: every funnel is outside the baked area.
- Stranded pockets (warning, not error): a room with no funnel in its doorway.

## Notes

### Why a field and not paths
A path has two ends, so a building would need one per approach, and agents come from every direction. One flood from the doorways answers every approach at once; following the arrows is following the path. The read is one array lookup, the same bargain as the boolean obstacle grid.

### The trap that cost a session (Farmhouse)
At 0.5 m cells with walls inflated by a 0.4 m agent radius, a normal ~1.2 m doorway has no free cell centre at all. Only carving opens it, and carving runs once per funnel. The building had one funnel on one door: the bake "succeeded" and a whole room had no arrows. The first guess (a shut door leaf sealing it) was wrong - excluding door leaves gained one cell (43 to 44). The decisive artefact was an ASCII print of the blocked grid with goal and reached cells marked. The sealing piece was a plain doorway-wall model with no door component, so the warning reports pocket positions rather than door names.

### Authored, not inferred
Where an opening is cannot be read reliably from geometry - a doorway is an absence. Inferring it from a door's model means guessing its authored orientation, and a wrong guess carves a hole through a solid wall. A pointer from the author plus a loud warning beats a clever guess.

### Funnels are runtime objects
A funnel is both the bake's goal and a live source of the last-metre pull. A funnel added only in a scene (an unapplied override) is missing from every spawned copy of the building.

### Bindings (Unity 6, C#, project Patchwork)
- SteeringField, SteeringFunnel, BuildingFlow: `Assets/VoxelWorld/World/Runtime/`; FlowBaker: `Assets/VoxelWorld/World/Editor/BuildingFlowBaker.cs` (custom inspector button + menu Tools/Voxel World/World/Bake Building Flow, Ctrl+Shift+F).
- Obstacle grid: `ObstacleGrid` calls `SteeringField.Instance.Bake()` after its own bake.
- Consumers: `ZombieHorde` (strength 0.45), `BossMelee` (steeringWeight; skips near target or when `ObstacleGrid.Walkable`).
- Footprint: two `BuildSocket` of kind Footprint. Door leaves: `Door.leaf` (or the Door transform if unset).
- Registries cleared with `RuntimeInitializeOnLoadMethod(SubsystemRegistration)`.
- Baked data is serialized on the prefab: drag in, Bake, apply override.
