---
name: impostor-cards
summary: Octahedral impostors - replace distant meshes with a few-triangle camera-facing card that plays back baked photos of the mesh, with cross-faded views, per-pixel depth, baked darkness, sun self-shadow and a ground-shadow card
tags: [rendering, lod, impostor, billboard, environment, gamedev, optimization]
actors: [Artist, Renderer]
language: python
---

# impostor-cards

> Octahedral impostors - replace distant meshes with a few-triangle camera-facing card that plays back baked photos of the mesh, with cross-faded views, per-pixel depth, baked darkness, sun self-shadow and a ground-shadow card

## Purpose

Distant scenery (tree lines, mountains, cloud banks, skylines, buildings, ruins, ships on the horizon) costs triangles, shadow-map draws and memory even when it covers a few hundred pixels. An impostor replaces such a mesh, far from the camera, with a flat card of about 12 triangles that always faces the camera and shows photos of the real mesh taken ahead of time from many directions. From far away it is hard to tell apart from the mesh, including from different angles and under a moving sun.

The system has two halves:
- **Bake (offline, once per mesh kind):** photograph the mesh from N × N directions on a dome, store colour, normal, depth and a baked darkness value per pixel in atlas textures, and build a card trimmed to the mesh's outline.
- **Render (every frame, per instance):** turn the card to the camera, pick and cross-fade the 3 nearest baked views, line them up per pixel with the baked depth, light them with the baked normals, darken them with baked occlusion and a sun self-shadow, and draw a separate ground-shadow card instead of a cast shadow.

Boundaries:
- It is for **distant objects only**. Up close a card reads as flat and its view blending shows, unless a flat, painted look is the intended style (see Notes, Limits).
- It does not decide distances by itself; the engine's level-of-detail switch or a distance band in placement does (R11).
- Static meshes only: animation and wind are frozen at bake time.
- The engine-specific implementation (capture actors, material graph, asset settings, editor menus) is kept in the reference implementation sample, not here.

## Data

### BakeSettings

| Field | Type | Required | Default | Description |
|---|---|---|---|---|
| frames | int | yes | 12 | Views per atlas side: N × N views (12 → 144 views about 13° apart; 8 → 64 views about 20° apart) |
| hemi | bool | yes | true | Upper half-sphere only (seen from the side and above); false = full sphere (seen from below too) |
| atlasPx | int | yes | 2048 | Atlas side in pixels; each view gets atlasPx / frames pixels (170 at 2048 with 12 frames) |
| filter | enum(smooth\|nearest) | yes | smooth | nearest for pixel / voxel art |
| compress | bool | yes | true | Block compression; false keeps 4 bytes per pixel (4× the memory, no block artefacts) |
| dilatePx | int | yes | 8 | Colour bled into empty pixels so filtering and mip levels don't fringe dark |
| strips | int | yes | 6 | Horizontal strips the card is trimmed into (0 = plain square card) |
| trimPadPx | int | yes | 2 | Pixels kept around the outline on each strip |
| boundsPad | float | yes | 1.02 | Capture size = bounding-sphere diameter × this |
| blendFrames | bool | yes | true | Cross-fade the 3 nearest views; false snaps to the nearest (the whole card jumps at every switch) |
| attachAsLod | bool | no | false | Also append the card as the mesh's last level of detail |
| lodScreenSize | float | no | 0.15 | Screen size at which the card takes over when attached as a level of detail |

Presets: **default**; **pixel/voxel art** (filter nearest, compress false); **full sphere** (frames 16, hemi false).

### ViewAtlas

One texture holding all N × N views side by side. Three per mesh kind.

| Field | Type | Required | Default | Description |
|---|---|---|---|---|
| kind | enum(colour\|normalDepth\|darkness) | yes | | colour: colour (sRGB) + coverage in alpha; normalDepth: object-space normal + depth (0 near, 1 far) in alpha; darkness: one grey value per pixel |
| sizePx | int | yes | | Same as BakeSettings.atlasPx |
| frames | int | yes | | N |
| hemi | bool | yes | | Octahedral layout used |

### CardMesh

| Field | Type | Required | Default | Description |
|---|---|---|---|---|
| strips | list<list<float>> | yes | | Pixel rectangles (x0, x1, y0, y1) that cover the outline of every view (the union mask) |
| width | float | yes | | Capture width (bounding-sphere diameter × boundsPad) |
| center | list<float> | yes | | Bounds centre in object space |
| objectSection | int | yes | 0 | Section drawn with the impostor material |
| shadowSection | int | no | 1 | Same strips, drawn with the ground-shadow material |
| boundsReach | float | yes | 2.0 | Bounds widened sideways by this × object height, so the ground shadow isn't culled with its object |

### BakeReport

| Field | Type | Required | Default | Description |
|---|---|---|---|---|
| sourceTriangles | int | yes | | Triangles of the real mesh |
| cardTriangles | int | yes | | Triangles of the card (2 per strip, doubled with the shadow section) |
| squareCardEmptyPct | float | yes | | Empty pixels on a plain square card |
| trimmedCardEmptyPct | float | yes | | Empty pixels after trimming |
| meanViewCoveragePct | float | yes | | Average share of a view the mesh covers |
| settings | BakeSettings | yes | | What was baked |

### SurfaceParams

Per-instance tuning of the impostor material.

| Field | Type | Required | Default | Description |
|---|---|---|---|---|
| occlusion | float | yes | 1.0 | How much baked darkness to apply |
| selfShadow | float | yes | 0.4 | How dark parts the sun can't reach get |
| selfShadowBias | float | yes | 15 | cm a pixel must sit behind the sun-facing surface before it darkens |
| selfShadowSoftness | float | yes | 30 | cm over which the self-shadow fades in |
| noiseCell | float | yes | 40 | cm cell size of the shade variation |
| noiseAmount | float | yes | 0.4 | Strength of the shade variation |
| reproject | bool | yes | true | Per-pixel depth correction of each view lookup (about 150 extra pixel instructions) |
| depthBias | float | yes | 20 | cm the object's depth is pulled towards the camera so its own ground shadow can't draw over its foot |
| sunFallback | list<float> | yes | (-0.5, -0.35, 0.8) | Direction towards the sun when the scene provides none |
| debugView | enum(off\|frames\|strips\|reprojection) | yes | off | frames: opaque card coloured by view; strips: empty area purple, strip edges yellow; reprojection: lookup offsets |

### ShadowParams

| Field | Type | Required | Default | Description |
|---|---|---|---|---|
| groundZ | float | yes | 3 | Height of the ground shadow above the pivot (cm); minus the sink depth if the object is sunk |
| tint | list<float> | yes | (0.3, 0.35, 0.5) | Colour the ground is multiplied by; measured per level as shaded / lit ground colour |
| strength | float | yes | 1 | 0 = no ground shadow |
| fadeNear, fadeFar | float | yes | 3000, 15000 | cm; the shadow lightens with distance between these |
| farStrength | float | yes | 0.35 | Shadow strength beyond fadeFar |

## State

Owner: ImpostorLibrary

| Field | Type | Description |
|---|---|---|
| impostors | map<string, json> | Per source mesh: its three ViewAtlases, CardMesh, SurfaceParams, ShadowParams and BakeReport |
| attachedLods | map<string, float> | Meshes that carry a card as their last level of detail, with the screen size |

## Mutations

| Mutation | Input | Effect | Emits |
|---|---|---|---|
| bakeImpostor | mesh: string, settings: BakeSettings | Captures all views, builds the three atlases, the darkness atlas, the trimmed card and its two materials; replaces any previous bake of that mesh (R1–R6) | ImpostorBaked |
| attachAsLod | mesh: string, screenSize: float | Appends (or replaces) the card as the mesh's last level of detail; screen sizes kept strictly decreasing (R11) | LodAttached |
| setShadowTint | mesh: string, tint: list<float> | Stores a measured shadow tint for a level (R10) | |
| setSurfaceParams | mesh: string, params: SurfaceParams | Tunes darkness, self-shadow, noise, reprojection, depth bias | |

## Queries

| Query | Input | Output | Description |
|---|---|---|---|
| getImpostor | mesh: string | json | The bake's assets and report |
| estimateCost | mesh: string, atlasPx: int, compress: bool | json | Texture memory, per-view pixels and break-even distance (see Notes, Cost model) |

## Components

### OctaMapping

Maps view directions to atlas cells and back. Mirrored exactly between the bake and the renderer.

| Operation | Input | Output | Errors | Description |
|---|---|---|---|---|
| encode | dir: list<float>, hemi: bool | list<float> | | Direction → grid uv. Hemi: gx = x + y, gy = x − y on the |x|+|y| ≤ 1 diamond |
| decode | uv: list<float>, hemi: bool | list<float> | | Grid uv → direction; hemi: x = (gx + gy)/2, y = (gx − gy)/2, z = 1 − |x| − |y| |
| basis | f: list<float> | list<list<float>> | | View axes: forward = −f, right = normalize(up × forward) (fixed axis at the pole), up = forward × right |
| nearestThree | uv: list<float> | list<json> | | The grid cell around uv split into two triangles; the 3 corners of the triangle holding uv, with barycentric weights that sum to 1 |

### ViewBaker

| Operation | Input | Output | Errors | Description |
|---|---|---|---|---|
| captureViews | mesh: string, settings: BakeSettings | list<json> | MeshMissing | Orthographic, unlit captures of colour, normal and depth per view, at the highest-detail level, animation off; coverage from depth |
| packAtlas | views: list<json> | ViewAtlas | | Places view (i, j) at cell (i, j); dilates colour into empty pixels |
| bakeDarkness | views: list<json> | ViewAtlas | | Every pixel becomes a 3D point from its depth; the other views act as depth maps from each sky direction; darkness = weighted share of directions blocked, weight max(0, n·d) × (0.3 + 0.7·d.z) |

### CardBuilder

| Operation | Input | Output | Errors | Description |
|---|---|---|---|---|
| unionMask | views: list<json> | json | | Pixels covered in any view |
| fitStrips | mask: json, strips: int, padPx: int | list<list<float>> | | Horizontal strips hugging the union outline |
| buildCard | strips: list<list<float>>, width: float, center: list<float> | CardMesh | | Two triangles per strip in the capture plane through the centre; one UV set; object and shadow sections; widened bounds |

### ImpostorShader

Runs per instance, in the instance's own space, so rotated, scaled and instanced copies work.

| Operation | Input | Output | Errors | Description |
|---|---|---|---|---|
| vertexStage | cameraPos: list<float> | json | | Turns the card to face the camera, moves it to the front of the bounds, picks the 3 nearest views and weights, and passes only 4 vectors to the pixel stage (views, weights, view ray, camera-to-centre) |
| pixelLookup | ray: list<float> | json | | For each of the 3 views: intersect the pixel's ray with that view's capture plane to get its own lookup; with reproject, walk the ray twice to where that view's baked depth puts the surface and read there |
| blend | samples: list<json> | json | | Colour, normal and darkness mixed by weight × coverage (an empty sample never fades the others); coverage = max(flat, corrected); depth becomes a per-pixel depth offset minus depthBias |
| shade | normal: list<float>, sun: list<float> | json | | Live lighting from the baked normal; × baked darkness; × sun self-shadow from the 3 views nearest the sun used as a small shadow map; × voxel-cell noise only where already shaded |

### GroundShadowCard

Replaces the cast shadow. The object casts no shadow-map shadow (its coverage is 0 in the shadow pass).

| Operation | Input | Output | Errors | Description |
|---|---|---|---|---|
| place | sun: list<float>, groundZ: float | list<float> | | The same strips, turned to face the sun (a virtual camera at centre + sun × 50 × width) and flattened along the sun's rays onto the plane at groundZ, rooted at the pivot |
| darken | coverage: float, tint: list<float> | list<float> | | Multiplies what is under it by lerp(1, tint, coverage × strength), lightened with distance |

### Placement

| Operation | Input | Output | Errors | Description |
|---|---|---|---|---|
| farBand | points: list<json>, distance: float | list<json> | | Scatter the card instead of the real mesh beyond a distance from where the camera lives (recommended) |
| asLastLod | mesh: string, screenSize: float | | NotAllowedOnClusteredMesh | The engine switches each instance by screen size; card components must not take part in distance-field lighting |

## Flows

### Bake a mesh

1. Artist -> ViewBaker.captureViews(mesh, settings): one capture per view direction from OctaMapping.decode
2. ViewBaker -> ViewBaker.packAtlas(views): colour and normal+depth atlases
3. ViewBaker -> ViewBaker.bakeDarkness(views): darkness atlas
4. ViewBaker -> CardBuilder.fitStrips(mask, strips, padPx): from the union of all view outlines
5. CardBuilder -> CardBuilder.buildCard(strips, width, center): object and shadow sections
6. ViewBaker -> ImpostorLibrary.bakeImpostor(mesh, settings): store assets, materials and report
7. Artist -> ImpostorLibrary.attachAsLod(mesh, screenSize): optional

### Draw one impostor

1. Renderer -> ImpostorShader.vertexStage(cameraPos): face the camera, choose 3 views and weights
2. ImpostorShader -> ImpostorShader.pixelLookup(ray): per-view plane hit, optional depth walk
3. ImpostorShader -> ImpostorShader.blend(samples): weighted by coverage; depth offset
4. ImpostorShader -> ImpostorShader.shade(normal, sun): lighting, baked darkness, self-shadow, noise
5. Renderer -> GroundShadowCard.place(sun, groundZ): sun-facing, flattened on the ground
6. GroundShadowCard -> GroundShadowCard.darken(coverage, tint): multiply the ground once per card

### Put impostors in a scene

1. Artist -> Placement.farBand(points, distance): real meshes inside the band, cards beyond
2. Artist -> ImpostorLibrary.setShadowTint(mesh, tint): measured from the level's real shadows
3. Artist -> ImpostorLibrary.estimateCost(mesh, atlasPx, compress): confirm the break-even before switching

## Rules

- **R1**: The bake and the renderer use the same OctaMapping; view (i, j) is at cell (i, j) and its direction is decode(i/(N−1), j/(N−1)).
- **R2**: The 3 blend weights are barycentric in the grid cell and sum to 1; with blendFrames off one weight is 1.
- **R3**: A sample that shows empty space at a pixel never fades the other samples (weights × coverage, renormalised).
- **R4**: The card's strips cover the outline of every view, not just the front one.
- **R5**: Depth is stored 0 near → 1 far along the view; background depth is exactly 1 and is never treated as a surface.
- **R6**: The object casts no shadow-map shadow; its shadow is only the ground-shadow card, so it can never darken itself (trunk or leaves).
- **R7**: The ground shadow starts at the object's foot (no fade near the ground); the object's depth is biased toward the camera by depthBias so the shadow card cannot draw over the foot.
- **R8**: The card's bounds include the ground shadow's reach, so a shadow on visible ground is not culled with a hidden object.
- **R9**: Measured on the reference tree, turning the camera in 4° steps: with 12 × 12 views, cross-fade and reprojection, the largest frame-to-frame change stays within the real mesh's own (≈14 vs ≈15), and the outline matches the real mesh at ≥ 0.85.
- **R10**: Each scene sets its own shadow tint, measured as shaded ground colour / lit ground colour in a linear screenshot.
- **R11**: Distance is never decided by a custom per-object manager: the engine's level-of-detail switch (screen size), texture streaming and far-cell merging already do it per instance.
- **R12**: Use only where the estimated break-even holds (Notes, Cost model): the object stays far enough that each view pixel covers at least one screen pixel, and the mesh is heavy enough that its triangles would be smaller than a few pixels there.

## Concurrency

Bakes run in the editor, one mesh at a time, in resumable steps (capture, darkness, import, assemble) so the editor stays responsive. Rendering has no shared state: every instance is independent and draws in one pass plus its ground shadow.

## Errors

- MeshMissing: the source mesh can't be loaded.
- NotAllowedOnClusteredMesh: meshes using the engine's clustered/virtualised geometry ignore levels of detail; use a far band instead.
- Over-large card: long thin objects (city walls, cliff lines) waste most of the card; split them into pieces first.

## Notes

### Cost model: when it makes sense

The trade is **triangles and shadow draws per instance** against **texture memory per mesh kind** and a **heavy pixel shader per covered pixel**. These figures are estimates from the design and the reference bake, not GPU benchmarks; confirm with a profile in the target scene before switching.

**Per instance**

| | Real mesh | Impostor |
|---|---|---|
| Triangles | the mesh's (e.g. 992 for the reference tree, thousands for buildings) | 12 (6 strips) + 12 for the ground shadow |
| Shadow cost | the mesh is drawn again into every shadow cascade that sees it | no shadow-map draw; one translucent ground card (~280 pixel instructions) |
| Pixel cost | the mesh's material (often cheap) | ~930 pixel instructions (~780 without reprojection), ~20 texture reads, masked |
| Memory | vertices only, roughly tens of KB per kind | shares the kind's atlases (below) |

**Texture memory per mesh kind** (three atlases: colour + coverage, normal + depth, darkness; +33% for mip levels; shared by every instance):

| Atlas | Per-view pixels (12 × 12) | Compressed | Uncompressed (pixel art) |
|---|---|---|---|
| 1024 | 85 | ~4 MiB | ~12 MiB |
| 2048 | 170 | ~16 MiB | ~48 MiB |
| 4096 | 341 | ~64 MiB | ~192 MiB |

Compressed = 1 byte per pixel per atlas; uncompressed = 4 + 4 + 1 bytes. 8 × 8 views use the same memory with more pixels per view (256 at 2048) but jump visibly between views. Ten tree kinds at 2048 uncompressed is about 480 MiB; compressed, about 160 MiB.

**Break-even distance** (sharpness): a view should have at least as many pixels as the object covers on screen. On-screen height ≈ H / d × 935 px (1080p, 60° vertical field of view). So the card holds up beyond d ≈ H × 935 / viewPx:

| Object height | 85 px views (1024) | 170 px views (2048) | 341 px views (4096) |
|---|---|---|---|
| 7 m tree | ~77 m | ~38 m | ~19 m |
| 20 m building | ~220 m | ~110 m | ~55 m |
| 300 m mountain | ~3.3 km | ~1.65 km | ~820 m |

The 40 m far band used in the trial matches the 7 m tree at 2048.

**Break-even triangles** (speed): GPUs shade in 2 × 2 pixel quads (pixels covered ≈ on-screen square × the view coverage, ~27% for the reference tree; about half the triangles face the camera), so triangles smaller than a few pixels waste most of their work, and every triangle is also drawn into the shadow cascades. A rough guide:

| Triangles of the real mesh at its on-screen size | Verdict |
|---|---|
| Triangles still larger than ~10 px (e.g. a 1k-triangle tree at 30 m: ~13,000 px covered by ~500 front-facing triangles, ~25 px each) | Keep the real mesh: the impostor saves triangles but its ~1,200 instructions per pixel likely cost more |
| Triangles around 2–10 px (the same tree at 60 m: ~3,200 px for ~500 triangles, ~6 px each) | Even; decide by instance count and shadow cost (many instances + shadows favour the impostor) |
| Triangles under ~2 px (e.g. a 20k-triangle building at 150 m: ~7,500 px for ~10k front-facing triangles, under 1 px each; dense foliage far away) | Impostor wins: fewer triangles, no shadow-map draws |

Rule of thumb: worth it for **meshes of several thousand triangles or more**, or **hundreds of distant copies of a mid-size mesh**, with **few distinct kinds** (memory is per kind). Not worth it for cheap meshes (under ~1–2k triangles) with few copies; a plain card or the real mesh is cheaper.

### Limits

- **Distant objects only.** Use it for the environment far from the camera: tree lines and forests, mountains and cliffs, cloud banks, skylines, buildings and ruins, ships or set pieces on the horizon. Up close the card reads as flat, the view cross-fade can show as faint ghosting, and per-view pixels run out. It looks the same up close only when a flat, painted, billboard look is the intended art style of the game.
- **Static.** Wind, animation, flags and windmills are frozen; emissive light (lit windows) is not baked.
- **Hemi bakes can't show the underside.** Use a full-sphere bake for bridges, arches, floating rocks and clouds seen from below.
- **Shadows are a flat card on one plane.** On slopes they sink or float; they can't fall on walls or other objects' sides; where several overlap they stack darker than real shadows (a combined shadow mask is the known fix, not yet built).
- **Approximate self-shadow** from the baked views; softer than the real mesh's.
- **Long, thin objects** waste the card; split them, or use the engine's far-cell mesh merging for architecture.
- **Each scene needs its own shadow tint.**

### Decisions from the source work

- Own baker rather than the engine's experimental one, so it can be tuned for pixel/voxel art.
- 12 × 12 views with cross-fade as the default after measuring 8 × 8 snapping (jumps of ~50 per 4° step vs ~15 for the real mesh) and 8 × 8 cross-fade (~23).
- Per-pixel depth reprojection kept on (≈13% better colour match) with an off switch for cost.
- No cast shadow; a sun-facing ground card instead, after cast-shadow attempts darkened the leaves and trunk.
- Baked darkness per pixel (the designer's "darkness number per part" idea at pixel granularity).

### Reference implementation

An Unreal Engine 5.9 editor plugin (Python + script-built materials) stored as a sample of this design in the catalog database, including its engine-specific notes and pitfalls. Origin: the ManAtArms prototype `Plugins/ImpostorKit`.
