# flow-field-steering — diagrams

> Path-free navigation for huge hordes - agents steer straight at their goal and add one map-wide per-cell nudge, built from authored doorway funnels (lateral pull to the gap's centre line) and per-building flow fields baked offline (Dijkstra from the doorways over the building's own colliders) that travel with the prefab onto generated maps

Generated from [spec.md](spec.md) by `spec.py save` — do not edit by hand.

## Data model

```mermaid
erDiagram
    Funnel {
        json middle "World position of the opening's centre …"
        json through "Axis through the opening: the object's …"
        float halfWidth "Half the real clear width in metres. Ag…"
        float reach "How far the pull reaches, along the axi…"
        float pull "Weight against other openings (a main g…"
    }
    BuildingFlow {
        float cellSize "Metres per baked cell. Need not match t…"
        int cellsX "Cells across, building-local X"
        int cellsZ "Cells deep, building-local Z"
        json origin "Local XZ of the grid's minimum corner, …"
        list_json flow "One unit 2D direction per cell, row-maj…"
        float margin "Open ground baked around the footprint …"
        float pull "Weight against funnels and other buildi…"
        list_Funnel funnels "Child funnels: the goals of the bake AN…"
    }
    BakeRules {
        float agentRadius "Probe radius: would a body centred here…"
        float minBlockingHeight "Colliders shorter than this are stepped…"
        float overheadAbove "Colliders whose bottom is this far abov…"
        float probeHeight "Probe height above the building's lowes…"
    }
    BakeReport {
        int cells "cellsX x cellsZ"
        int carrying "Cells with a direction"
        enum_sockets_colliders footprintSource "Where the bake area came from"
        int ignoredDoorColliders "Door-leaf colliders skipped"
        list_json strandedPockets "Unreachable free regions of 4+ cells: c…"
    }
    BuildingFlow ||--o{ Funnel : funnels
```

## Components & state owner

```mermaid
classDiagram
    class FlowBaker {
        <<interface>>
        +bake(building: BuildingFlow, rules: BakeRules) BakeReport
        +area(building: BuildingFlow) json
        +solids(building: BuildingFlow, rules: BakeRules) list~json~
        +probe(area: json, solids: list~json~, rules: …) list~bool~
        +carve(funnel: Funnel, blocked: list~bool~) list~bool~
        +flood(blocked: list~bool~, goals: list~int~) list~int~
        +strandedPockets(blocked: list~bool~, distance: list~int~) list~json~
        +downhill(distance: list~int~) list~json~
    }
    class FunnelStamper {
        <<interface>>
        +stamp(funnel: Funnel)
    }
    class BuildingStamper {
        <<interface>>
        +stamp(building: BuildingFlow)
        +sample(building: BuildingFlow, world: json) json
    }
    class SteeringConsumer {
        <<interface>>
        +heading(position: json, wanted: json, weight: f…) json
    }
    class SteeringField {
        <<store>>
        -flow : list~json~
        -cellsX : int
        -cellsZ : int
        -cellSize : float
        -origin : json
        -funnels : set~ref~Funnel~~
        -buildings : set~ref~BuildingFlow~~
        -strength : float
        -ready : bool
        -steeredCells : int
        +register(source: Funnel or BuildingFlow)
        +forget(source: Funnel or BuildingFlow)
        +rebuild()
        +clearAll()
        +at(world: json) json
    }
    SteeringField ..> FunnelStamper : uses
    SteeringField ..> BuildingStamper : uses
```

## Flow: Bake a building

```mermaid
sequenceDiagram
    autonumber
    participant Author as Author
    participant FlowBaker as FlowBaker
    Author->>FlowBaker: bake(building, rules) — on a scene instance, not a prefab asset or prefab-editing s…
    FlowBaker->>FlowBaker: area(building) — footprint from sockets plus margin
    FlowBaker->>FlowBaker: solids(building, rules) — own colliders, door leaves skipped
    FlowBaker->>FlowBaker: probe(area, solids, rules) — blocked grid
    FlowBaker->>FlowBaker: carve(funnel, blocked) — once per funnel
    FlowBaker->>FlowBaker: flood(blocked, goals) — distance from the doorways
    FlowBaker->>FlowBaker: strandedPockets(blocked, distance) — warn with world positions
    FlowBaker->>FlowBaker: downhill(distance) — directions
    FlowBaker->>Author: report the author applies the override to the prefab
```

## Flow: Map loads

```mermaid
sequenceDiagram
    autonumber
    participant Map as Map
    participant SteeringField as SteeringField
    participant FunnelStamper as FunnelStamper
    participant BuildingStamper as BuildingStamper
    Map->>SteeringField: clearAll() — stale sources dropped
    Map->>SteeringField: register(source) — every enabled funnel and baked building
    Map->>SteeringField: rebuild() — called by the obstacle grid right after it builds (explicit…
    SteeringField->>FunnelStamper: stamp(funnel) — every funnel
    SteeringField->>BuildingStamper: stamp(building) — every building
    BuildingStamper->>BuildingStamper: sample(building, world) — per covered map cell
```

## Flow: Building placed or removed mid-raid

```mermaid
sequenceDiagram
    autonumber
    participant Map as Map
    participant SteeringField as SteeringField
    Map->>SteeringField: register(source) — on enable
    SteeringField->>SteeringField: rebuild() — whole field, proportional to openings not map size
```

## Flow: Agent tick

```mermaid
sequenceDiagram
    autonumber
    participant Agent as Agent
    participant SteeringField as SteeringField
    participant SteeringConsumer as SteeringConsumer
    Agent->>SteeringField: at(world) — one lookup
    Agent->>SteeringConsumer: heading(position, wanted, weight) — add, re-normalise, then move and slide
```
