# voxelize-mesh — diagrams

> Turn any mesh (or a collection of meshes) into blocky voxel geometry - a volume grid, one cube per filled cell, each cube coloured from the nearest source surface, hidden faces dropped - as a live, non-destructive node graph

Generated from [spec.md](spec.md) by `spec.py save` — do not edit by hand.

## Data model

```mermaid
erDiagram
    VoxelizeParams {
        float voxelSize "Cube edge length (m) 0.001â€“10"
        float gap "Share of the edge left empty between cu…"
        bool solid "Fill the whole inside false keeps a she…"
        float wallThickness "Shell thickness in voxels when solid is…"
        float threshold "Volume density above which a grid point…"
        bool keepColors "Copy each cube's texture coordinate fro…"
        bool hideInterior "Delete cube faces covered by a neighbou…"
        bool weld "Merge coincident corners of touching cu…"
        string material "Material for every cube (normally the p…"
        bool sitOnOrigin "Move the result so its lowest cube rest…"
    }
    CollectionParams {
        string source "Collection of pieces to voxelize togeth…"
        list_float center "Point moved to the origin before scaling"
        float scale "Uniform scale applied before voxelizing…"
        float voxelSize "Passed to Voxelize (gap forced to 0, in…"
        string material "Palette material"
        bool sitOnOrigin "As in VoxelizeParams"
        bool solid "As in VoxelizeParams"
        float stoneHeight "Faces of the stone swatch below this he…"
    }
    StonePattern {
        list_float swatchU "Palette u range that marks stone faces"
        list_float swatchV "Palette v range that marks stone faces"
        int courseHeight "Voxels per stone course"
        int stoneLength "Voxels per stone along the wall"
        float stagger "Offset of every other course, in voxels"
        int shades "Stone shades in the palette row"
        float shadeRowV "Palette v of the shade row"
        string shadeU "Palette u of shade k (texel centres of …"
    }
```

## Components & state owner

```mermaid
classDiagram
    class Voxelize {
        <<interface>>
        +toVolume(mesh: json, voxelSize: float, solid: bo…) json
        +gridPoints(volume: json, voxelSize: float, thresho…) list~json~
        +captureUV(points: list~json~, mesh: json) list~json~
        +instanceCubes(points: list~json~, voxelSize: float, g…) json
        +hideCovered(cubes: json, points: list~json~, voxelS…) json
        +weld(cubes: json, voxelSize: float) json
        +finish(cubes: json, material: string, sitOnOri…) json
    }
    class VoxelizeCollection {
        <<interface>>
        +gather(source: string, center: list~float~, sc…) json
        +voxelize(mesh: json, voxelSize: float) json
        +faceColours(cubes: json, mesh: json, voxelSize: flo…) json
        +stoneCourses(cubes: json, pattern: StonePattern, sto…) json
    }
    class SourceObject {
        <<store>>
        -sourceMesh : json
        -params : json
        -result : json
        +setParams(params: VoxelizeParams)
        +apply()
        +evaluate() json
        +cubeCount() int
    }
    SourceObject ..> Voxelize : uses
```

## Flow: Voxelize one mesh

```mermaid
sequenceDiagram
    autonumber
    participant Artist as Artist
    participant SourceObject as SourceObject
    participant Voxelize as Voxelize
    Artist->>SourceObject: setParams(params) — attach the graph as a modifier
    SourceObject->>Voxelize: toVolume(mesh, voxelSize, solid, wallT…) — shell or solid volume
    Voxelize->>Voxelize: gridPoints(volume, voxelSize, threshold) — one point per filled cell
    Voxelize->>Voxelize: captureUV(points, mesh) — colour key per point
    Voxelize->>Voxelize: instanceCubes(points, voxelSize, gap) — cubes
    Voxelize->>Voxelize: hideCovered(cubes, points, voxelSize, gap) — drop hidden faces
    Voxelize->>Voxelize: weld(cubes, voxelSize) — only when gap is 0
    Voxelize->>Voxelize: finish(cubes, material, sitOnOrigin) — flat shading, material, rest on z 0
```

## Flow: Voxelize a building from kit pieces

```mermaid
sequenceDiagram
    autonumber
    participant Artist as Artist
    participant VoxelizeCollection as VoxelizeCollection
    Artist->>VoxelizeCollection: gather(source, center, scale) — one mesh at game size
    VoxelizeCollection->>VoxelizeCollection: voxelize(mesh, voxelSize) — the core graph, gap 0
    VoxelizeCollection->>VoxelizeCollection: faceColours(cubes, mesh, voxelSize) — colour per face
    VoxelizeCollection->>VoxelizeCollection: stoneCourses(cubes, pattern, stoneHeight) — stone pattern low on the walls
```
