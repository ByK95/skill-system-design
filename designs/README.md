# Designs

Human-readable system designs (system-spec format). Each folder has `spec.md` (source, versioned by git) and `diagrams.md` (generated; GitHub renders the Mermaid).
Code samples implementing these designs live in the system-design database (`spec.py sample list`).

| Design | Summary | Tags | Views |
|---|---|---|---|
| [block-compiler](block-compiler/spec.md) | Data-driven content pipeline that compiles human-readable block files into target-native artifacts through deterministic black-box generators | content-pipeline, data-driven, codegen, tooling, agents | [diagrams](block-compiler/diagrams.md) |
| [kv-store](kv-store/spec.md) | Embedded persistent key-value store with atomic, durable, serializable transactions on an append-only log | storage, kv, transactions, persistence, infra | [diagrams](kv-store/diagrams.md) |
| [mechanical-animation](mechanical-animation/spec.md) | Math-driven procedural animation for mechanical creatures (legged walkers, snakes, scorpion tails) computed every frame from body motion instead of keyframed clips | animation, procedural, locomotion, ik, gamedev, math | [diagrams](mechanical-animation/diagrams.md) |
