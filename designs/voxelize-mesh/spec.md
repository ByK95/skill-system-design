---
name: voxelize-mesh
summary: Turn any mesh (or a collection of meshes) into blocky voxel geometry - a volume grid, one cube per filled cell, each cube coloured from the nearest source surface, hidden faces dropped - as a live, non-destructive node graph
tags: [voxel, geometry-nodes, procedural, mesh, art-pipeline, gamedev, stylisation]
actors: [Artist, NodeGraph]
language: python
---

# voxelize-mesh

> Turn any mesh (or a collection of meshes) into blocky voxel geometry - a volume grid, one cube per filled cell, each cube coloured from the nearest source surface, hidden faces dropped - as a live, non-destructive node graph

## Purpose

A voxel art style needs every model made of equal cubes on one grid, coloured like the original. Modelling that by hand is slow, and a destructive remesh loses the colours and can't be re-tuned. This system is a node graph attached to a source mesh as a live modifier: change the voxel size and the cubes rebuild, the source stays untouched, and each cube keeps the colour of the surface it came from by copying that surface's palette texture coordinate.

It has two parts:
- **Voxelize** (core): one mesh in, cubes out.
- **VoxelizeCollection** (wrapper): a whole collection of kit pieces (a building) gathered, centred and scaled, voxelized as one, then given per-face colours and an optional patterned material (staggered stone courses) on the lower part.

Boundaries:
- Static geometry only. Rigged characters are voxelized here, then rigged or skinned afterwards by a separate step (rigid weights per cube).
- Flat colours only: one texture coordinate per cube (or per face) means one palette texel, so gradients and detailed textures are reduced to their nearest flat colour.
- Output is ordinary geometry; exporting, checking for flicker and importing into an engine are separate steps.

## Data

### VoxelizeParams

| Field | Type | Required | Default | Description |
|---|---|---|---|---|
| voxelSize | float | yes | 0.08 | Cube edge length (m); 0.001–10 |
| gap | float | yes | 0.08 | Share of the edge left empty between cubes (0 = cubes touch; 0.9 max). Cube edge = voxelSize × (1 − gap) |
| solid | bool | yes | false | Fill the whole inside; false keeps a shell |
| wallThickness | float | yes | 1.2 | Shell thickness in voxels when solid is false |
| threshold | float | yes | 0.1 | Volume density above which a grid point becomes a cube (0–1); lower = fatter |
| keepColors | bool | yes | true | Copy each cube's texture coordinate from the nearest source face |
| hideInterior | bool | yes | true | Delete cube faces covered by a neighbouring cube; buried cubes vanish entirely |
| weld | bool | yes | true | Merge coincident corners of touching cubes (only has an effect when gap is 0) |
| material | string | no | | Material for every cube (normally the palette material of the source) |
| sitOnOrigin | bool | yes | true | Move the result so its lowest cube rests on z = 0 |

### CollectionParams

| Field | Type | Required | Default | Description |
|---|---|---|---|---|
| source | string | yes | | Collection of pieces to voxelize together |
| center | list<float> | yes | (0, 0, 0) | Point moved to the origin before scaling |
| scale | float | yes | 3.0 | Uniform scale applied before voxelizing (kit units to game size) |
| voxelSize | float | yes | 0.16 | Passed to Voxelize (gap forced to 0, interior hidden, welded, colours kept) |
| material | string | no | | Palette material |
| sitOnOrigin | bool | yes | true | As in VoxelizeParams |
| solid | bool | yes | false | As in VoxelizeParams |
| stoneHeight | float | yes | 3.0 | Faces of the stone swatch below this height get the stone-course pattern |

### StonePattern

| Field | Type | Required | Default | Description |
|---|---|---|---|---|
| swatchU | list<float> | yes | (0.1875, 0.25) | Palette u range that marks "stone" faces |
| swatchV | list<float> | yes | (0.3125, 0.4375) | Palette v range that marks "stone" faces |
| courseHeight | int | yes | 2 | Voxels per stone course |
| stoneLength | int | yes | 3 | Voxels per stone along the wall |
| stagger | float | yes | 1.5 | Offset of every other course, in voxels |
| shades | int | yes | 5 | Stone shades in the palette row |
| shadeRowV | float | yes | 0.9688 | Palette v of the shade row |
| shadeU | string | yes | (k × 32 + 16) / 512 | Palette u of shade k (texel centres of a 512 px palette) |

## State

Owner: SourceObject

| Field | Type | Description |
|---|---|---|
| sourceMesh | json | The original mesh, never modified |
| params | json | VoxelizeParams or CollectionParams on the live modifier |
| result | json | Cubes regenerated on every change (evaluated geometry) |

## Mutations

| Mutation | Input | Effect | Emits |
|---|---|---|---|
| setParams | params: VoxelizeParams | Stores parameters; the result is recomputed (R1) | ResultChanged |
| apply | | Bakes the current result into real geometry for export or rigging | Applied |

## Queries

| Query | Input | Output | Description |
|---|---|---|---|
| evaluate | | json | The cubes for the current parameters |
| cubeCount | | int | Cubes in the result (cost grows with (size / voxelSize)³ for solid, ² for shells) |

## Components

### Voxelize

| Operation | Input | Output | Errors | Description |
|---|---|---|---|---|
| toVolume | mesh: json, voxelSize: float, solid: bool, wallThickness: float | json | OpenSurfaceDropped | Signed-distance volume of the mesh at voxelSize; interior band = 10000 when solid, else wallThickness × voxelSize |
| gridPoints | volume: json, voxelSize: float, threshold: float | list<json> | | One point per grid cell (spacing voxelSize on all axes) whose density exceeds threshold |
| captureUV | points: list<json>, mesh: json | list<json> | | Each point stores the texture coordinate of the source face nearest to it (looked up by face index) |
| instanceCubes | points: list<json>, voxelSize: float, gap: float | json | | A cube of edge voxelSize × (1 − gap) on every point, made real; every corner of a cube gets its point's texture coordinate |
| hideCovered | cubes: json, points: list<json>, voxelSize: float, gap: float | json | | For every face: step from its centre along its normal by voxelSize × (0.5 + gap/2), i.e. to the neighbouring cell's centre. If a point lies within voxelSize/4 of there, the face is covered and deleted |
| weld | cubes: json, voxelSize: float | json | | Merge vertices closer than voxelSize / 100 |
| finish | cubes: json, material: string, sitOnOrigin: bool | json | | Flat shading, the material, then move down by the lowest z of the bounds when sitOnOrigin |

### VoxelizeCollection

| Operation | Input | Output | Errors | Description |
|---|---|---|---|---|
| gather | source: string, center: list<float>, scale: float | json | | Realise the collection's pieces as one mesh, translate by −center, scale |
| voxelize | mesh: json, voxelSize: float | json | | Voxelize with gap 0, interior hidden, weld on, colours kept, sitOnOrigin off |
| faceColours | cubes: json, mesh: json, voxelSize: float | json | | Per face: sample the source surface's texture coordinate nearest to (face centre + normal × 0.3 voxelSize), so one cube can show a wall colour on one side and a roof colour on another |
| stoneCourses | cubes: json, pattern: StonePattern, stoneHeight: float | json | | Faces in the stone swatch whose cell centre (face centre − normal × voxelSize/2) is below stoneHeight: course = floor(z / voxelSize / 2), stone = floor((x/voxelSize + y/voxelSize + course × 1.5) / 3); a white-noise hash of (stone, course) picks one of 5 shades |

## Flows

### Voxelize one mesh

1. Artist -> SourceObject.setParams(params): attach the graph as a modifier
2. SourceObject -> Voxelize.toVolume(mesh, voxelSize, solid, wallThickness): shell or solid volume
3. Voxelize -> Voxelize.gridPoints(volume, voxelSize, threshold): one point per filled cell
4. Voxelize -> Voxelize.captureUV(points, mesh): colour key per point
5. Voxelize -> Voxelize.instanceCubes(points, voxelSize, gap): cubes
6. Voxelize -> Voxelize.hideCovered(cubes, points, voxelSize, gap): drop hidden faces
7. Voxelize -> Voxelize.weld(cubes, voxelSize): only when gap is 0
8. Voxelize -> Voxelize.finish(cubes, material, sitOnOrigin): flat shading, material, rest on z 0

### Voxelize a building from kit pieces

1. Artist -> VoxelizeCollection.gather(source, center, scale): one mesh at game size
2. VoxelizeCollection -> VoxelizeCollection.voxelize(mesh, voxelSize): the core graph, gap 0
3. VoxelizeCollection -> VoxelizeCollection.faceColours(cubes, mesh, voxelSize): colour per face
4. VoxelizeCollection -> VoxelizeCollection.stoneCourses(cubes, pattern, stoneHeight): stone pattern low on the walls

## Rules

- **R1**: The source mesh is never modified; every result is recomputed from it and the parameters.
- **R2**: All cubes share one grid of spacing voxelSize, so neighbouring cubes line up exactly.
- **R3**: Each cube (core) or each face (collection) samples exactly one texture coordinate, so its whole surface shows one palette texel.
- **R4**: A face is deleted only when the neighbouring cell in its normal direction holds a cube; faces on the outside are always kept.
- **R5**: Weld distance is voxelSize / 100, far below the cube size, so it merges only shared corners.
- **R6**: With sitOnOrigin the lowest cube's bottom is at z = 0 for every voxel size (the grid otherwise leaves a gap of up to half a voxel that changes with the size).
- **R7**: Palette texture coordinates must land on texel centres before shipping, or faces can shimmer when filtered (see Notes).

## Concurrency

The graph is evaluated on every parameter or source change, single-threaded per object in the modeller; several objects evaluate independently. Applying is a separate, explicit step.

## Errors

- OpenSurfaceDropped: open, zero-thickness sheets make no volume and vanish (a wall that is a single plane comes out as a bare frame). Give such sheets thickness first.
- Very small voxelSize on a large solid object explodes the cube count (cubic growth) and stalls the modeller.

## Notes

### Limits and costs

- Cube count ≈ (object size / voxelSize)² for shells, ³ for solid fills. Hidden-face removal keeps only the outer faces, so the drawn faces grow with the surface, not the volume.
- Colour is a nearest-face lookup: thin parts of two colours (an eye on a face, a stripe) can take the neighbour's colour; small details below one voxel disappear.
- Rigged characters: voxelize the rest pose here, then assign each cube rigidly to one bone in a separate step; emit faces between cubes of different bones too, so joints don't open when they bend.
- Flicker: cubes whose texture coordinate sits on a texel edge shimmer; snap coordinates to texel centres and use full-precision coordinates in the engine.
- The collection wrapper's stone pattern assumes a specific palette layout (one stone swatch, a row of five shades); change StonePattern for another palette.

### Reference implementation

Blender 5.3 Geometry Nodes groups `GN_Voxelize` (42 nodes) and `GN_VoxelizeCollection` (64 nodes), stored as a sample with a script that saves a node group to JSON and rebuilds it in any file; the rebuilt groups were checked to give identical geometry to the originals. Origin: the ManAtArms voxel pipeline (spider, wolf, ghost, town buildings).
