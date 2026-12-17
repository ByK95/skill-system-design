# Designs

Human-readable system designs (system-spec format). Each folder has `spec.md` (source, versioned by git) and `diagrams.md` (generated; GitHub renders the Mermaid).
Code samples implementing these designs live in the system-design database (`spec.py sample list`).

| Design | Summary | Tags | Views |
|---|---|---|---|
| [block-compiler](block-compiler/spec.md) | Data-driven content pipeline that compiles human-readable block files into target-native artifacts through deterministic black-box generators | content-pipeline, data-driven, codegen, tooling, agents | [diagrams](block-compiler/diagrams.md) |
| [flow-field-steering](flow-field-steering/spec.md) | Path-free navigation for huge hordes - agents steer straight at their goal and add one map-wide per-cell nudge, built from authored doorway funnels (lateral pull to the gap's centre line) and per-building flow fields baked offline (Dijkstra from the doorways over the building's own colliders) that travel with the prefab onto generated maps | gamedev, navigation, flow-field, steering, crowd, ai, baking, optimization | [diagrams](flow-field-steering/diagrams.md) |
| [impostor-cards](impostor-cards/spec.md) | Octahedral impostors - replace distant meshes with a few-triangle camera-facing card that plays back baked photos of the mesh, with cross-faded views, per-pixel depth, baked darkness, sun self-shadow and a ground-shadow card | rendering, lod, impostor, billboard, environment, gamedev, optimization | [diagrams](impostor-cards/diagrams.md) |
| [kv-store](kv-store/spec.md) | Embedded persistent key-value store with atomic, durable, serializable transactions on an append-only log | storage, kv, transactions, persistence, infra | [diagrams](kv-store/diagrams.md) |
| [voxel-break-bake](voxel-break-bake/spec.md) | Baked "Lego drop" death breaks for voxel characters - freeze a pose, rebuild it from equal cubes glued into bricks, simulate the hit, the hop, the smash and the settling offline, and play the recorded pieces back in game, one variant per kind of killing hit | voxel, vfx, physics, rigid-body, baking, animation, death, gamedev | [diagrams](voxel-break-bake/diagrams.md) |
| [voxelize-mesh](voxelize-mesh/spec.md) | Turn any mesh (or a collection of meshes) into blocky voxel geometry - a volume grid, one cube per filled cell, each cube coloured from the nearest source surface, hidden faces dropped - as a live, non-destructive node graph | voxel, geometry-nodes, procedural, mesh, art-pipeline, gamedev, stylisation | [diagrams](voxelize-mesh/diagrams.md) |
