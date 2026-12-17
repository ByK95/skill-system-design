# voxel-break-bake — diagrams

> Baked "Lego drop" death breaks for voxel characters - freeze a pose, rebuild it from equal cubes glued into bricks, simulate the hit, the hop, the smash and the settling offline, and play the recorded pieces back in game, one variant per kind of killing hit

Generated from [spec.md](spec.md) by `spec.py save` — do not edit by hand.

## Data model

```mermaid
erDiagram
    BreakConfig {
        string name "Character mesh name"
        string clip "Animation file whose pose is frozen (no…"
        int frame "Frame of the clip to freeze"
        float cube "Brick unit in source units: in-game tar…"
        list_string headBones_chestBones "Bones whose vertices locate the head an…"
        list_string weaponBones "Faces mostly weighted to these stay one…"
        bool hover "Fliers keep their height above the floo…"
        float gap "How far in front of head / chest the bl…"
        float forceScale "Multiplies both blasts (heavier charact…"
        float solidCover "A cell the surface only grazes becomes …"
        list_float mass "Random mass range per cube"
        float weaponMass "Mass of the whole weapon piece"
        int fps_end "Bake rate and length (2.5 s: long enoug…"
        int seed "Random seed (bricks, masses)"
    }
    LegoParams {
        map_int_float sizes "Cubes per brick and their weights"
        float sameColour "Preference for growing a brick into a n…"
        float sideways "Preference for growing sideways rather …"
        float brickGlue "Breaking impulse of bonds inside a bric…"
        float bondGlue "Breaking impulse of bonds between brick…"
        float restitution_friction_floorRestitution "Bounce and grip"
        float blast "Scales the head / chest blasts of the v…"
        float popUp "Upward push on the first 3 frames: the …"
        float popPush "Extra push away from the attacker"
    }
    Variant {
        enum_Head_Torso_HeadRight suffix "Which killing hit it answers"
        list_float skull "Head blast: strength, offset (x, y, z i…"
        list_float chest "Chest blast: strength, offset, reach"
        list_float push "Direction of the extra push (x, y)"
    }
    BakeStats {
        int pieces "Cubes plus the weapon"
        float popHeightM "Highest lift of the lowest piece in the…"
        float meanSpreadM_maxSpreadM "Distance pieces end up from where they …"
        float meanPushY "Mean travel away from the attacker"
        string settled "Pieces that moved < 1 cm over the last …"
        string bondsBroken "Bonds whose cubes ended > 0.3 cube furt…"
        float minZ "Lowest piece at the end (catches pieces…"
    }
    BreakCache {
        string mesh "Character mesh it belongs to"
        enum_Head_Torso_HeadRight variant
        int frames "Recorded frames"
        list_string materialSlots "Slot names, matched by name to the char…"
    }
```

## Components & state owner

```mermaid
classDiagram
    class PoseFreezer {
        <<interface>>
        +freeze(config: BreakConfig) json
    }
    class Quantizer {
        <<interface>>
        +quantize(body: json, cube: float, solidCover: fl…) list~json~
    }
    class BrickBuilder {
        <<interface>>
        +chunk(cells: list~json~, lego: LegoParams) json
        +glue(bonds: json, lego: LegoParams) json
    }
    class BreakSimulator {
        <<interface>>
        +rig(cubes: list~json~, config: BreakConfig) json
        +impact(variant: Variant, lego: LegoParams) json
        +bake() json
        +measure() BakeStats
        +record(variant: Variant) BreakCache
    }
    class BreakPlayer {
        <<interface>>
        +pick(nextBreak: string) BreakCache
        +play(cache: BreakCache)
    }
    class BreakLibrary {
        <<store>>
        -caches : map~string_list~json~~
        -characterSlots : map~string_json~
        +bakeBreak(config: BreakConfig, lego: LegoParams)
        +assignBreaks(character: string, mesh: string)
        +setNextBreak(character: string, variant: string)
        +bakeStats(mesh: string, variant: string) BakeStats
        +estimateCells(config: BreakConfig) int
    }
    PoseFreezer ..> Quantizer : uses
    Quantizer ..> BrickBuilder : uses
    BrickBuilder ..> BreakSimulator : uses
    BreakSimulator ..> BrickBuilder : uses
```

## Flow: Bake a character's breaks

```mermaid
sequenceDiagram
    autonumber
    participant Artist as Artist
    participant BreakLibrary as BreakLibrary
    participant PoseFreezer as PoseFreezer
    participant Quantizer as Quantizer
    participant BrickBuilder as BrickBuilder
    participant BreakSimulator as BreakSimulator
    Artist->>BreakLibrary: estimateCells(config) — refuse above the cell limit use a bigger cube for giants
    Artist->>PoseFreezer: freeze(config) — pose, weapon piece, head and chest centres
    PoseFreezer->>Quantizer: quantize(body, cube, solidCover) — coloured cubes
    Quantizer->>BrickBuilder: chunk(cells, lego) — bricks and bonds
    BrickBuilder->>BreakSimulator: rig(cubes, config) — bodies and floor
    BreakSimulator->>BrickBuilder: glue(bonds, lego) — breakable joints, in slices
    Artist->>BreakSimulator: impact(variant, lego) — once per variant
    BreakSimulator->>BreakSimulator: bake() — simulate
    BreakSimulator->>BreakSimulator: measure() — stats to check against the approved reference
    BreakSimulator->>BreakSimulator: record(variant) — one cache per variant
    Artist->>BreakLibrary: assignBreaks(character, mesh) — every character type using that mesh
```

## Flow: A character dies

```mermaid
sequenceDiagram
    autonumber
    participant Game as Game
    participant BreakLibrary as BreakLibrary
    participant BreakPlayer as BreakPlayer
    Game->>BreakLibrary: setNextBreak(character, variant) — from the attack about to land (combo step or special)
    Game->>BreakPlayer: pick(nextBreak) — variant or fallback
    BreakPlayer->>BreakPlayer: play(cache) — attached, coloured, once mesh hidden
```
