---
name: make-impostor-cards
summary: Replace distant scenery meshes with baked billboard impostor cards, checked against the real mesh and adopted only where the cost model says it pays off.
tags: [rendering, lod, impostor, billboard, environment, gamedev, optimization]
sources: [claude-code:064c9ecb 2026-12-13..2026-12-14]
related: [impostor-cards]
---

# Make impostor cards

## Purpose

Far-away scenery (forests, mountains, cloud banks, skylines, buildings) can cost as much to draw as what the player is looking at. This workflow turns such a mesh into an impostor: a card of a few triangles that shows photos of the mesh baked from many directions. It ends with the card in the scene, proven against the real mesh by eye and by numbers, and only where the cost model says it is worth it. The system itself is described in the `impostor-cards` design.

## When to use

- Use for objects that stay far from the camera: tree lines, forests, mountains, cliffs, cloud banks, skylines, buildings and ruins, set pieces on the horizon, and many distant copies of a detailed prop.
- Use when the mesh is heavy (thousands of triangles) or repeated hundreds of times, and only a few distinct kinds are needed.
- Don't use for anything the player walks up to or around: up close the card reads as flat and its view blending shows, unless a flat billboard look is the game's intended style.
- Don't use for cheap meshes with few copies, animated or glowing objects, or long thin structures (split those, or merge far geometry instead).

## Inputs

| Name | Type | Required | Description |
|---|---|---|---|
| reference | text | no | What the requester saw or wants (a video, a game, a description) |
| source-mesh | file | yes | The detailed mesh to replace at distance |
| scene | file | yes | Where the impostors will be used, with its camera positions and sun |
| constraints | text | no | Art style (smooth or pixel/voxel), memory budget, camera range |

## Outputs

| Name | Type | Description |
|---|---|---|
| analysis | document | What the reference technique is, what is real, and how it maps to the project |
| impostor | file | Atlases, trimmed card and materials for the mesh, plus a bake report |
| comparison | document | Side-by-side shots, an orbit video and measured differences against the real mesh |
| cost-estimate | table | Texture memory, per-view pixels, break-even distance and triangle verdict |
| scene-change | record | Where the impostors replaced real meshes, and the measured shadow tint |
| docs | document | How-to, parameters, limits and a design note |

## Roles

| Role | Responsibility |
|---|---|
| Requester | Gives the reference and goal, judges the look, decides trade-offs, approves adoption |
| Agent | Analyses, builds the tool, bakes, measures and documents |

## Capabilities

| Capability | Description | Contract |
|---|---|---|
| ask-requester | Put a question to the requester and wait | question -> answer |
| media-inspector | Extract frames from a video for analysis | video -> frames |
| view-capture | Render unlit orthographic captures of a mesh (colour, normal, depth) from given directions | mesh, directions -> images |
| asset-builder | Create textures, a card mesh and materials in the project | data -> assets |
| test-scene | A copy of a scene or an open test pad where changes can't touch real content | scene -> copy |
| screenshot-camera | Shoot fixed cameras for A/B images and frame sequences | camera list -> images |
| image-metrics | Compare images: outline overlap, colour error, frame-to-frame change | images -> numbers |
| distance-switch | The engine's per-instance level-of-detail or distance-band placement | mesh, distance -> placement |
| doc-store | Versioned documentation and design notes | text -> record |

## Steps

### S1 Analyse the reference
- Actor: Agent
- Uses: media-inspector
- In: reference
- Out: analysis
- Do: Extract key frames and identify the technique (camera-facing card with baked views; outline-trimmed card). Separate what is real and achievable from what is staged or generated. Map it to the project: where far objects are, the camera range, the art style, and whether the current meshes are heavy enough to matter.
- Done when: The analysis names the technique, its limits and where it would apply.
- Next: S2

### S2 Agree the tool and answer assumptions
- Actor: Requester
- Uses: ask-requester
- In: analysis
- Out: go-ahead
- Do: Agree the form (a reusable, exportable tool plus written guidance) and the choices in D1–D3. Answer the requester's assumptions directly; in particular, no custom distance manager is needed because the engine switches detail per instance by screen size and streams texture detail by distance.
- Done when: The requester approves building.
- On failure: ask
- Next: S3

### S3 Build the baker
- Actor: Agent
- Uses: view-capture, asset-builder
- In: go-ahead
- Out: baker
- Do: Capture the mesh from N × N directions on a dome (octahedral layout), store colour with coverage, normal with depth, and pack them into atlases with colour bled into empty pixels. Fit horizontal strips around the union of every view's outline and build the card. Keep the view maths in one place shared by the bake and the renderer.
- Done when: An atlas shows every view upright with the top view in the centre, and the card covers every view's outline.
- On failure: retry S3
- Next: S4

### S4 Build the card material
- Actor: Agent
- Uses: asset-builder
- In: baker
- Out: impostor
- Do: Face the camera, pick the 3 nearest views with barycentric weights, intersect each pixel's ray with each view's capture plane, cross-fade by weight × coverage, and write the baked depth as a depth offset. Do the view maths per vertex and pass only a few vectors to the pixel stage.
- Done when: Cards render with the right view from every angle in a test scene.
- On failure: retry S4
- Next: S5

### S5 Compare with the real mesh
- Actor: Agent
- Uses: test-scene, screenshot-camera, image-metrics
- In: impostor
- Out: comparison
- Do: In a copy of the scene or an open test pad, place real and impostor side by side at several distances and rotations, shoot from the game camera's pose, render a 360° orbit and a rise over the top, and measure outline overlap, colour error and frame-to-frame change per few degrees of turn against the real mesh.
- Done when: The requester has seen the shots and the numbers.
- Next: S6

### S6 Fix shading and shadow
- Actor: Agent
- Uses: asset-builder, test-scene, screenshot-camera
- In: comparison
- Out: impostor
- Do: Bake a darkness value per pixel (how much sky the mesh's own parts hide); add a sun self-shadow using the views nearest the sun; turn off the card's cast shadow and add a ground-shadow card facing the sun, flattened on the ground and rooted at the base; bias the object's depth toward the camera so its own shadow can't draw over its foot; measure the scene's shadow tint as shaded / lit ground.
- Done when: No shadow on the object itself, no gap between foot and shadow, and the shadow matches the real one from above.
- On failure: goto S5
- Next: S7

### S7 Smooth view transitions
- Actor: Agent
- Uses: image-metrics
- In: impostor, comparison
- Out: impostor
- Do: If the card visibly pops while the camera turns, raise the view count (12 × 12 at the same atlas size), cross-fade instead of snapping, and correct each view's lookup with the baked depth. Measure again.
- Done when: The largest frame-to-frame change is within the real mesh's own.
- Next: S8

### S8 Estimate the cost
- Actor: Agent
- In: impostor, constraints
- Out: cost-estimate
- Do: Work out texture memory per mesh kind, per-view pixels, the distance beyond which a view pixel covers at least one screen pixel, and how large the real mesh's triangles are on screen there. Profile a dense field in the target scene when the verdict is close.
- Done when: Each candidate mesh has a verdict: keep the real mesh, either, or impostor.
- Next: S9

### S9 Apply to the scene
- Actor: Requester
- Uses: distance-switch, test-scene, ask-requester
- In: cost-estimate, comparison
- Out: scene-change
- Do: Bake the chosen kinds and swap instances beyond the break-even distance in a scene copy first (far band, or the mesh's last level of detail). Keep near and hero objects real. Check from the game camera and wide views, then approve for the real scene.
- Done when: The requester approves the look and the cost.
- On failure: goto S6
- Next: S10

### S10 Document
- Actor: Agent
- Uses: doc-store
- In: impostor, comparison, cost-estimate, scene-change
- Out: docs
- Do: Write the how-to, parameters, limits and the cost model; record the design and keep the implementation as a reference sample.
- Done when: Someone else could bake and place an impostor from the docs alone.
- Next: end

## Decisions

| Id | Question | Options | Default | Why |
|---|---|---|---|---|
| D1 | Which baker? | own script / engine's built-in experimental one | own script | Tunable for the art style (pixel/voxel needs nearest sampling, no compression) |
| D2 | How is distance handled? | far band in placement / mesh's last level of detail | far band | Doesn't edit shared meshes; works with clustered geometry that ignores levels of detail |
| D3 | Views per side? | 8 / 12 / 16 | 12 | 8 × 8 pops visibly near the horizon; 12 × 12 at the same atlas size matched the real mesh's smoothness |
| D4 | Cross-fade views? | cross-fade / nearest only | cross-fade | Nearest-only jumped about 3–4× more than the real mesh per step of turn |
| D5 | Depth-corrected lookup? | on / off | on | About 13% better colour match for about 150 more pixel instructions |
| D6 | How does the impostor cast shadow? | normal cast shadow / ground-shadow card / none | ground-shadow card | The cast shadow followed the player camera and darkened leaves and trunk |
| D7 | Atlas size and compression? | 1024 / 2048 / 4096; compressed / not | 2048, compressed (uncompressed for pixel art) | Balances per-view pixels against memory per kind; see the design's cost model |

## Rules

- **R1**: Test only on copies of scenes and assets; never on hand-tuned placed content.
- **R2**: Impostors are for distant objects; near and hero objects stay real unless a flat billboard look is the intended style.
- **R3**: Adopt a mesh only after its cost estimate says it pays off.
- **R4**: The bake and the renderer share one definition of the view layout.
- **R5**: The impostor never shadows itself; its shadow is the ground card only, starting at its foot.
- **R6**: Each scene uses its own measured shadow tint.

## Checks

- **C1**: The atlas has every view upright with the top view at the centre.
- **C2**: Side-by-side shots at game-camera distances are hard to tell apart; outline overlap ≥ 0.85.
- **C3**: Turning the camera in small steps, the impostor's largest frame-to-frame change is within the real mesh's own.
- **C4**: Seen from above, the ground shadow matches the real shadow's shape and colour, with no gap at the foot and no shade on the object.
- **C5**: Every adopted mesh has a cost verdict of "impostor" at its distance.

## Pitfalls

| Seen | Cause | Avoid by |
|---|---|---|
| Cards invisible | The camera position transformed per pixel gave invalid values | S4: do the view maths per vertex, pass a few vectors |
| Shader failed in one render pass | Too many vertex-to-pixel values | S4: pack into 4 vectors; rebuild axes per pixel |
| Shadow changed shape as the camera moved | The shadow pass still uses the player camera | S6: no cast shadow; sun-facing ground card |
| Dark band on the trunk | Shadow lifted above ground to beat shadow bias | S6: ground card plus depth bias toward the camera |
| Object looked like it was floating | Shadow faded out near the ground | S6: no fade at the root (R5) |
| Card popped when the view changed | Too few views, nearest-only | S7: 12 × 12, cross-fade, depth correction |
| Editor crashed during bake | A second texture-coordinate set written to a fresh card mesh | S3: one coordinate set only |
| Dark blotches in dense forests | Overlapping ground shadows multiply | Open: combined shadow mask, or lighter tint |
| Hidden objects lost their shadow | Card bounds didn't include the shadow's reach | S3: widen the card bounds |
| Little speed gain on the test trees | The trees were only ~1k triangles | S8: estimate before adopting (R3) |

## Example

A 7 m pine of 4,000 triangles, scattered 2,000 times around a valley. Bake at 2048 compressed (~16 MiB for the kind, 170 px per view). Break-even distance ≈ 7 × 935 / 170 ≈ 38 m; at 60 m each front-facing triangle covers well under 2 px, so the verdict is impostor. Swap every instance beyond 40 m in a scene copy, measure the shadow tint (0.2, 0.22, 0.45), compare from the game camera, then approve.

## Provenance

- claude-code session 064c9ecb, 2026-12-13 to 2026-12-14 (analysis, plugin, shading and shadow redesign, castle-scene trial, view-transition work).

## Notes

- The engine-specific implementation (capture setup, material graph, asset settings, menus, engine pitfalls) is kept with the reference implementation in the catalog database as a sample of the `impostor-cards` design, not in this workflow.
- Unresolved in the source work: the stacked shadows in dense forests (combined mask vs lighter tint) and using the card as a last level of detail now that it has a shadow section.
- The triangle break-even figures are estimates, not GPU measurements.
