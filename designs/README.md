# Designs

Human-readable system designs (system-spec format). Each folder has `spec.md` (source, versioned by git) and `diagrams.md` (generated; GitHub renders the Mermaid).
Code samples implementing these designs live in the system-design database (`spec.py sample list`).

| Design | Summary | Tags | Views |
|---|---|---|---|
| [block-compiler](block-compiler/spec.md) | Data-driven content pipeline that compiles human-readable block files into target-native artifacts through deterministic black-box generators | content-pipeline, data-driven, codegen, tooling, agents | [diagrams](block-compiler/diagrams.md) |
| [impostor-cards](impostor-cards/spec.md) | Octahedral impostors - replace distant meshes with a few-triangle camera-facing card that plays back baked photos of the mesh, with cross-faded views, per-pixel depth, baked darkness, sun self-shadow and a ground-shadow card | rendering, lod, impostor, billboard, environment, gamedev, optimization | [diagrams](impostor-cards/diagrams.md) |
| [kv-store](kv-store/spec.md) | Embedded persistent key-value store with atomic, durable, serializable transactions on an append-only log | storage, kv, transactions, persistence, infra | [diagrams](kv-store/diagrams.md) |
