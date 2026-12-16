# Designs

Human-readable system designs (system-spec format). Each folder has `spec.md` (source, versioned by git) and `diagrams.md` (generated; GitHub renders the Mermaid).
Code samples implementing these designs live in the system-design database (`spec.py sample list`).

| Design | Summary | Tags | Views |
|---|---|---|---|
| [kv-store](kv-store/spec.md) | Embedded persistent key-value store with atomic, durable, serializable transactions on an append-only log | storage, kv, transactions, persistence, infra | [diagrams](kv-store/diagrams.md) |
