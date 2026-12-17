# impostor-cards — diagrams

> Octahedral impostors - replace distant meshes with a few-triangle camera-facing card that plays back baked photos of the mesh, with cross-faded views, per-pixel depth, baked darkness, sun self-shadow and a ground-shadow card

Generated from [spec.md](spec.md) by `spec.py save` — do not edit by hand.

## Data model

```mermaid
erDiagram
    BakeSettings {
        int frames "Views per atlas side: N Ã— N views (12 …"
        bool hemi "Upper half-sphere only (seen from the s…"
        int atlasPx "Atlas side in pixels each view gets atl…"
        enum_smooth_nearest filter "nearest for pixel / voxel art"
        bool compress "Block compression false keeps 4 bytes p…"
        int dilatePx "Colour bled into empty pixels so filter…"
        int strips "Horizontal strips the card is trimmed i…"
        int trimPadPx "Pixels kept around the outline on each …"
        float boundsPad "Capture size = bounding-sphere diameter…"
        bool blendFrames "Cross-fade the 3 nearest views false sn…"
        bool attachAsLod "Also append the card as the mesh's last…"
        float lodScreenSize "Screen size at which the card takes ove…"
    }
    ViewAtlas {
        enum_colour_normalDepth_darkness kind "colour: colour (sRGB) + coverage in alp…"
        int sizePx "Same as BakeSettings.atlasPx"
        int frames "N"
        bool hemi "Octahedral layout used"
    }
    CardMesh {
        list_list_float strips "Pixel rectangles (x0, x1, y0, y1) that …"
        float width "Capture width (bounding-sphere diameter…"
        list_float center "Bounds centre in object space"
        int objectSection "Section drawn with the impostor material"
        int shadowSection "Same strips, drawn with the ground-shad…"
        float boundsReach "Bounds widened sideways by this Ã— obje…"
    }
    BakeReport {
        int sourceTriangles "Triangles of the real mesh"
        int cardTriangles "Triangles of the card (2 per strip, dou…"
        float squareCardEmptyPct "Empty pixels on a plain square card"
        float trimmedCardEmptyPct "Empty pixels after trimming"
        float meanViewCoveragePct "Average share of a view the mesh covers"
        BakeSettings settings "What was baked"
    }
    SurfaceParams {
        float occlusion "How much baked darkness to apply"
        float selfShadow "How dark parts the sun can't reach get"
        float selfShadowBias "cm a pixel must sit behind the sun-faci…"
        float selfShadowSoftness "cm over which the self-shadow fades in"
        float noiseCell "cm cell size of the shade variation"
        float noiseAmount "Strength of the shade variation"
        bool reproject "Per-pixel depth correction of each view…"
        float depthBias "cm the object's depth is pulled towards…"
        list_float sunFallback "Direction towards the sun when the scen…"
        enum_off_frames_strips_reprojection debugView "frames: opaque card coloured by view st…"
    }
    ShadowParams {
        float groundZ "Height of the ground shadow above the p…"
        list_float tint "Colour the ground is multiplied by meas…"
        float strength "0 = no ground shadow"
        float fadeNear_fadeFar "cm the shadow lightens with distance be…"
        float farStrength "Shadow strength beyond fadeFar"
    }
    BakeReport ||--|| BakeSettings : settings
```

## Components & state owner

```mermaid
classDiagram
    class OctaMapping {
        <<interface>>
        +encode(dir: list~float~, hemi: bool) list~float~
        +decode(uv: list~float~, hemi: bool) list~float~
        +basis(f: list~float~) list~list~float~~
        +nearestThree(uv: list~float~) list~json~
    }
    class ViewBaker {
        <<interface>>
        +captureViews(mesh: string, settings: BakeSettings) list~json~
        +packAtlas(views: list~json~) ViewAtlas
        +bakeDarkness(views: list~json~) ViewAtlas
    }
    class CardBuilder {
        <<interface>>
        +unionMask(views: list~json~) json
        +fitStrips(mask: json, strips: int, padPx: int) list~list~float~~
        +buildCard(strips: list~list~float~~, width: float…) CardMesh
    }
    class ImpostorShader {
        <<interface>>
        +vertexStage(cameraPos: list~float~) json
        +pixelLookup(ray: list~float~) json
        +blend(samples: list~json~) json
        +shade(normal: list~float~, sun: list~float~) json
    }
    class GroundShadowCard {
        <<interface>>
        +place(sun: list~float~, groundZ: float) list~float~
        +darken(coverage: float, tint: list~float~) list~float~
    }
    class Placement {
        <<interface>>
        +farBand(points: list~json~, distance: float) list~json~
        +asLastLod(mesh: string, screenSize: float)
    }
    class ImpostorLibrary {
        <<store>>
        -impostors : map~string_json~
        -attachedLods : map~string_float~
        +bakeImpostor(mesh: string, settings: BakeSettings)
        +attachAsLod(mesh: string, screenSize: float)
        +setShadowTint(mesh: string, tint: list~float~)
        +setSurfaceParams(mesh: string, params: SurfaceParams)
        +getImpostor(mesh: string) json
        +estimateCost(mesh: string, atlasPx: int, compress: b…) json
    }
    ViewBaker ..> CardBuilder : uses
    ViewBaker ..> ImpostorLibrary : uses
```

## Flow: Bake a mesh

```mermaid
sequenceDiagram
    autonumber
    participant Artist as Artist
    participant ViewBaker as ViewBaker
    participant CardBuilder as CardBuilder
    participant ImpostorLibrary as ImpostorLibrary
    Artist->>ViewBaker: captureViews(mesh, settings) — one capture per view direction from OctaMapping.decode
    ViewBaker->>ViewBaker: packAtlas(views) — colour and normal+depth atlases
    ViewBaker->>ViewBaker: bakeDarkness(views) — darkness atlas
    ViewBaker->>CardBuilder: fitStrips(mask, strips, padPx) — from the union of all view outlines
    CardBuilder->>CardBuilder: buildCard(strips, width, center) — object and shadow sections
    ViewBaker->>ImpostorLibrary: bakeImpostor(mesh, settings) — store assets, materials and report
    Artist->>ImpostorLibrary: attachAsLod(mesh, screenSize) — optional
```

## Flow: Draw one impostor

```mermaid
sequenceDiagram
    autonumber
    participant Renderer as Renderer
    participant ImpostorShader as ImpostorShader
    participant GroundShadowCard as GroundShadowCard
    Renderer->>ImpostorShader: vertexStage(cameraPos) — face the camera, choose 3 views and weights
    ImpostorShader->>ImpostorShader: pixelLookup(ray) — per-view plane hit, optional depth walk
    ImpostorShader->>ImpostorShader: blend(samples) — weighted by coverage depth offset
    ImpostorShader->>ImpostorShader: shade(normal, sun) — lighting, baked darkness, self-shadow, noise
    Renderer->>GroundShadowCard: place(sun, groundZ) — sun-facing, flattened on the ground
    GroundShadowCard->>GroundShadowCard: darken(coverage, tint) — multiply the ground once per card
```

## Flow: Put impostors in a scene

```mermaid
sequenceDiagram
    autonumber
    participant Artist as Artist
    participant Placement as Placement
    participant ImpostorLibrary as ImpostorLibrary
    Artist->>Placement: farBand(points, distance) — real meshes inside the band, cards beyond
    Artist->>ImpostorLibrary: setShadowTint(mesh, tint) — measured from the level's real shadows
    Artist->>ImpostorLibrary: estimateCost(mesh, atlasPx, compress) — confirm the break-even before switching
```
