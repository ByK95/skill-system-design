---
name: block-compiler
summary: Data-driven content pipeline that compiles human-readable block files into target-native artifacts through deterministic black-box generators
tags: [content-pipeline, data-driven, codegen, tooling, agents]
actors: [Author, Agent, FileWatcher]
---

# block-compiler

> Data-driven content pipeline that compiles human-readable block files into target-native artifacts through deterministic black-box generators

## Purpose

Functionality is split into small **blocks**. A block is one human-readable text file holding the data of one thing: an enemy's stats and behaviour, an item, a spawn table, a UI theme. Blocks are the source of truth. For each block type, a **generator** is a black box that turns a block into the files or objects the target environment uses natively. A **binder** places those artifacts into the target and keeps them in step with the text.

People and agents get the same benefits:
- Changing a thing means opening one small file plus its type's schema. There's no need to scan code and rediscover edge cases.
- Blocks group into larger units (faction, level, feature), which are themselves data.
- Iteration is fast, because only what changed is rebuilt.

Boundaries:
- The pipeline is technology-agnostic. Text format, generators and binders are pluggable adapters.
- The **runtime** that consumes the artifacts (the code that makes an enemy move) is not part of this system. It is built separately and exposes a **vocabulary** that blocks can combine.
- The pipeline never generates runtime logic. It only generates data in the shape the runtime expects.

## Data

### BlockType

A kind of block: the contract between text authors and the runtime.

| Field | Type | Required | Default | Description |
|---|---|---|---|---|
| id | string | yes | | e.g. `enemy`, `item`, `spawn-table` |
| fields | list<FieldDef> | yes | | Schema of a block's data |
| schemaHash | string | yes | | Hash of fields and vocabulary; any change marks every block of this type dirty (R4, R11) |
| vocabulary | list<VocabularyTerm> | no | | Behaviour terms the runtime implements, which blocks may compose (R9) |
| generators | map<string, string> | yes | | targetId → generator id able to produce artifacts for this type |
| description | string | yes | | What the type represents and how the runtime uses it |

### FieldDef

| Field | Type | Required | Default | Description |
|---|---|---|---|---|
| name | string | yes | | Field name, as authors write it |
| type | string | yes | | Neutral type: `string, int, float, bool, enum(a\|b), ref<Type>, list<T>, map<K,V>, expr, behaviour` |
| required | bool | yes | false | Missing required fields are errors |
| default | json? | no | | Used when neither the block, its parents nor its groups set it (R14) |
| constraints | map<string, json> | no | | e.g. min, max, pattern, unique |
| description | string | yes | | Shown to authors and agents, and in diagnostics |

### VocabularyTerm

A brick the runtime provides. Blocks reference terms by name; new terms require runtime code.

| Field | Type | Required | Default | Description |
|---|---|---|---|---|
| name | string | yes | | e.g. `Patrol`, `Chase`, `hpBelow` |
| kind | enum(state\|condition\|action\|node) | yes | | Role inside a behaviour |
| params | list<FieldDef> | no | | Typed parameters, e.g. `range: float` |
| description | string | yes | | What the runtime does with it |

### Block

The parsed text file.

| Field | Type | Required | Default | Description |
|---|---|---|---|---|
| id | string | yes | | Stable global id written in the file, e.g. `enemy/goblin`; independent of file path (R3) |
| type | ref<BlockType> | yes | | Which schema applies |
| extends | ref<Block>? | no | | Parent block to inherit from |
| groups | list<ref<Group>> | no | | Group memberships |
| values | map<string, json> | yes | | Field values as written |
| notes | string | no | | Free human text; ignored by generators, indexed for search |
| sourcePath | string | yes | | Where the text lives |
| sourceHash | string | yes | | Hash of the file content |
| positions | map<string, SourcePos> | yes | | Field path → location, for diagnostics (R6) |

### SourcePos

| Field | Type | Required | Default | Description |
|---|---|---|---|---|
| path | string | yes | | File |
| line | int | yes | | 1-based |
| column | int | yes | | 1-based |

### Group

A named set of blocks: a faction, a level, a feature. Groups are data too, written as text files.

| Field | Type | Required | Default | Description |
|---|---|---|---|---|
| id | string | yes | | e.g. `group/forest-biome` |
| members | list<ref<Block>> | no | | Explicit members (blocks may also join by listing the group) |
| selectors | list<string> | no | | Rules that select members, e.g. `type=enemy tag=forest` |
| defaults | map<string, json> | no | | Values applied to members below their own values (R14) |
| priority | int | yes | 0 | Breaks ties between groups setting the same field |
| notes | string | no | | Human text |

### ResolvedBlock

A block after inheritance, group defaults, type defaults and reference resolution. This is the only input a generator sees.

| Field | Type | Required | Default | Description |
|---|---|---|---|---|
| block | ref<Block> | yes | | Source block |
| values | map<string, json> | yes | | Final values |
| provenance | map<string, SourcePos> | yes | | For every final value: the file and line it came from (own, parent, group or type default) |
| dependencies | list<ref<Block>> | yes | | Parents and referenced blocks whose content affected the result |
| resolvedHash | string | yes | | Hash of values, the type's schemaHash and the dependencies' resolvedHash (R4) |

### Artifact

One output produced by a generator.

| Field | Type | Required | Default | Description |
|---|---|---|---|---|
| block | ref<Block> | yes | | Producer |
| target | ref<Target> | yes | | Where it goes |
| name | string | yes | | Logical output name, e.g. `data`, `variant` |
| stableId | string | yes | | Deterministic from (block id, target, name); targets use it as their persistent identity (R3) |
| location | string | yes | | Target-relative place it is bound to |
| contentHash | string | yes | | Hash of the produced bytes or object |
| generatorVersion | string | yes | | Generator id and version that produced it |

### Target

| Field | Type | Required | Default | Description |
|---|---|---|---|---|
| id | string | yes | | e.g. `game-client`, `server`, `docs` |
| binder | string | yes | | Binder adapter id |
| root | string | yes | | Area the binder owns; it never writes outside it (R12) |
| config | map<string, json> | no | | Adapter-specific settings |

### Diagnostic

| Field | Type | Required | Default | Description |
|---|---|---|---|---|
| severity | enum(error\|warning\|info) | yes | | Errors block that block's build |
| code | string | yes | | Stable code, e.g. `unknown-field`, `ref-missing`, `cycle`, `drift` |
| block | string? | no | | Block id |
| fieldPath | string? | no | | e.g. `behaviour.states[2].when` |
| at | SourcePos? | no | | Exact location (R6) |
| message | string | yes | | Human sentence with the fix, e.g. "did you mean `moveSpeed`?" |

### BuildRecord

The pipeline's lockfile: what was built from what. It is stored by the pipeline and survives restarts.

| Field | Type | Required | Default | Description |
|---|---|---|---|---|
| block | string | yes | | Block id |
| sourceHash | string | yes | | Text it was built from |
| resolvedHash | string | yes | | Resolved input it was built from |
| artifacts | list<Artifact> | yes | | What was bound |
| builtAt | time | yes | | When |

## State

Owner: Registry

| Field | Type | Description |
|---|---|---|
| types | map<string, BlockType> | Loaded block types |
| blocks | map<string, Block> | Parsed blocks by id |
| groups | map<string, Group> | Parsed groups by id |
| resolved | map<string, ResolvedBlock> | Last successful resolution per block |
| dependents | map<string, set<string>> | Reverse dependency graph: block id → blocks that depend on it |
| records | map<string, BuildRecord> | Last good build per block |
| diagnostics | map<string, list<Diagnostic>> | Current problems per block (or file, for parse errors) |

## Mutations

| Mutation | Input | Effect | Emits |
|---|---|---|---|
| putType | type: BlockType | Adds or replaces a type, marks all its blocks dirty | TypeChanged |
| putBlock | block: Block | Adds or replaces a block, updates the dependency graph, marks it and its dependents dirty | BlockChanged |
| removeBlock | blockId: string | Removes a block; dependents get `ref-missing` errors; its artifacts are scheduled for unbinding (R12) | BlockRemoved |
| putGroup | group: Group | Adds or replaces a group, marks affected members dirty | GroupChanged |
| removeGroup | groupId: string | Removes a group, marks former members dirty | GroupChanged |
| setResolved | blockId: string, resolved: ResolvedBlock | Stores a successful resolution | |
| setDiagnostics | key: string, diagnostics: list<Diagnostic> | Replaces the diagnostics for a block or file | DiagnosticsChanged |
| commitBuild | record: BuildRecord | Stores the new last-good record after the binder confirmed every artifact (R5) | BlockBuilt |
| dropRecord | blockId: string | Forgets a record after its artifacts were unbound | |

## Queries

| Query | Input | Output | Description |
|---|---|---|---|
| getBlock | blockId: string | Block? | Parsed block as written |
| getResolved | blockId: string | ResolvedBlock? | Final values with provenance |
| find | type: string?, group: string?, tags: list<string>, where: string? | list<Block> | Search by type, group, tags or field predicate (e.g. `hp > 100`) |
| dependentsOf | blockId: string | list<string> | Transitive dependents (what a change affects) |
| dirtyBlocks | | list<string> | Blocks whose resolvedHash or generator version differs from their record (R4) |
| recordOf | blockId: string | BuildRecord? | What is currently bound |
| problems | severity: string? | list<Diagnostic> | All current diagnostics |

## Components

### Source

Port: where block, group and type files live.

| Operation | Input | Output | Errors | Description |
|---|---|---|---|---|
| list | | list<string> | SourceError | All block, group and type files |
| read | path: string | string | SourceError | File content |
| watch | | list<string> | SourceError | Stream of changed paths, debounced and coalesced |

### Parser

Port: one adapter per text format. The format must be human-readable and report positions.

| Operation | Input | Output | Errors | Description |
|---|---|---|---|---|
| parseBlock | path: string, text: string | Block | ParseError | Text → Block with positions. Unknown structure is a ParseError with a location |
| parseGroup | path: string, text: string | Group | ParseError | Text → Group |
| parseType | path: string, text: string | BlockType | ParseError | Text → BlockType (types may also come from SchemaProvider) |

### SchemaProvider

Port: optional source of BlockTypes extracted from the runtime itself, so the schema cannot drift from the code that consumes it (R11).

| Operation | Input | Output | Errors | Description |
|---|---|---|---|---|
| types | | list<BlockType> | SchemaError | Types with fields and vocabulary as the runtime defines them |

### Resolver

Turns blocks into resolved blocks.

| Operation | Input | Output | Errors | Description |
|---|---|---|---|---|
| resolve | blockId: string | ResolvedBlock | ResolveError | Applies the inheritance chain, group defaults and type defaults in precedence order (R14). Resolves references (R7) and records provenance |

### Validator

Checks resolved blocks against their type.

| Operation | Input | Output | Errors | Description |
|---|---|---|---|---|
| validate | resolved: ResolvedBlock, type: BlockType | list<Diagnostic> | | Required fields, types, constraints, enum values, vocabulary terms and their params (R9), expression syntax and types (R10) |

### Generator

Port: the black box. One adapter per (block type, target). Pure (R2).

| Operation | Input | Output | Errors | Description |
|---|---|---|---|---|
| generate | resolved: ResolvedBlock, type: BlockType, target: Target | list<Artifact> | GenerateError | Schema-driven: reads the *current* type alongside the block and produces artifacts deterministically (R1). Fails on anything in the schema it cannot map (R11). It may read only these inputs and the resolved blocks listed in its dependencies |
| version | | string | | Changes whenever the generator's output could change; a change marks its blocks dirty |

### Binder

Port: one adapter per target environment, e.g. write files, register in an engine's asset database, link, or publish to a runtime registry.

| Operation | Input | Output | Errors | Description |
|---|---|---|---|---|
| bind | artifacts: list<Artifact> | | BindError | Places artifacts atomically (all of a block's artifacts or none), keyed by stableId so identity survives rebuilds (R3, R5) |
| unbind | artifacts: list<Artifact> | | BindError | Removes artifacts it owns |
| inspect | artifact: Artifact | string | BindError | Current contentHash at the bound location, for drift detection (R13) |

### Pipeline

Orchestrates incremental builds; the only caller of Registry mutations during a build.

| Operation | Input | Output | Errors | Description |
|---|---|---|---|---|
| build | paths: list<string> | list<Diagnostic> | | Incremental: parse the changed files, resolve and validate the dirty blocks and their dependents, generate, bind, commit. Blocks with errors keep their last good artifacts (R5) |
| rebuildAll | | list<Diagnostic> | | Ignores records; used after generator or type changes |
| checkDrift | | list<Diagnostic> | | Compares bound artifacts with the records (R13) |

### Query

Read API for authors and agents, so nobody has to scan code.

| Operation | Input | Output | Errors | Description |
|---|---|---|---|---|
| explain | blockId: string | ResolvedBlock | NotFound | Every final value with where it came from (own, parent, group or default, as file:line) |
| search | text: string, type: string? | list<Block> | | Full-text over ids, values and notes |
| impact | blockId: string | list<string> | NotFound | What a change to this block would rebuild |
| schema | typeId: string | BlockType | NotFound | Fields, constraints and vocabulary with descriptions: the agent's manual for writing a block |

## Flows

### Edit a block

1. Author -> Source.read(path): save goblin's text file
2. FileWatcher -> Pipeline.build(paths): debounced change event
3. Pipeline -> Parser.parseBlock(path, text): text to Block with positions
4. Pipeline -> Registry.putBlock(block): update graph, mark goblin and dependents dirty
5. Pipeline -> Registry.dirtyBlocks: goblin, goblin-archer (extends goblin)
6. Pipeline -> Resolver.resolve(blockId): inheritance, group defaults, references, provenance
7. Pipeline -> Validator.validate(resolved, type): schema, constraints, vocabulary, expressions
8. Pipeline -> Registry.setDiagnostics(key, diagnostics): clear or report problems
9. Pipeline -> Generator.generate(resolved, type, target): black box produces artifacts from the current schema
10. Pipeline -> Binder.bind(artifacts): atomic per block, stable identity
11. Pipeline -> Registry.commitBuild(record): new last-good state

### Edit with an error

1. Author -> Source.read(path): types `moveSped: 4` in goblin
2. FileWatcher -> Pipeline.build(paths): change event
3. Pipeline -> Validator.validate(resolved, type): unknown-field at line 12, suggests `moveSpeed`
4. Pipeline -> Registry.setDiagnostics(key, diagnostics): error recorded
5. Pipeline -> Author: diagnostic with file:line; goblin and its dependents keep their last good artifacts (R5)

### Agent changes a group of blocks

1. Agent -> Query.schema(typeId): learn the `enemy` fields and vocabulary
2. Agent -> Query.search(text, type): "forest enemies" → blocks in group/forest-biome
3. Agent -> Query.explain(blockId): see that speed comes from the group default at forest-biome:7
4. Agent -> Query.impact(blockId): which blocks a change would rebuild
5. Agent -> Source.read(path): edit the one file that owns the value (the group, not each enemy)
6. FileWatcher -> Pipeline.build(paths): incremental rebuild of the affected members

### Delete a block

1. Author -> Source.list: goblin file removed
2. FileWatcher -> Pipeline.build(paths): change event
3. Pipeline -> Registry.removeBlock(blockId): dependents now report ref-missing
4. Pipeline -> Registry.recordOf(blockId): artifacts to remove
5. Pipeline -> Binder.unbind(artifacts): remove owned outputs (R12)
6. Pipeline -> Registry.dropRecord(blockId): forget it

### Drift check

1. FileWatcher -> Pipeline.checkDrift: periodic, or before a build
2. Pipeline -> Registry.recordOf(blockId): expected content hash
3. Pipeline -> Binder.inspect(artifact): actual content hash
4. Pipeline -> Registry.setDiagnostics(key, diagnostics): `drift` warning naming the block file to edit instead
5. Pipeline -> Binder.bind(artifacts): restore from text after keeping a copy of the drifted output (R13)

### Block type changes

1. Author -> SchemaProvider.types: runtime renames `moveSpeed` to `speed` and adds `Flee(threshold)`
2. Pipeline -> Registry.putType(type): new schemaHash marks every enemy block dirty (R4)
3. Pipeline -> Validator.validate(resolved, type): blocks still writing `moveSpeed` fail with unknown-field, pointing to the line
4. Pipeline -> Generator.generate(resolved, type, target): valid blocks regenerate against the new schema; a field the generator cannot map fails with GenerateError (R11)
5. Pipeline -> Author: list of failing blocks to fix in text; nothing is migrated automatically

## Rules

- **R1**: Determinism. The same ResolvedBlock and generator version always produce byte-identical artifacts. A rebuild with nothing changed binds nothing.
- **R2**: Generators are pure. No clock, randomness, network or ambient file reads. Their inputs are the resolved block, its declared dependencies and the target config.
- **R3**: Stable identity. A block's id is written in its text and does not depend on its path, so moving or renaming the file changes nothing downstream. Artifact stableId = hash(block id, target id, artifact name). Binders use it as the persistent identity, so references inside the target survive rebuilds.
- **R4**: Incremental. A block is rebuilt only if its resolvedHash or its generator version differs from its BuildRecord. resolvedHash includes its type's schemaHash and its dependencies' resolvedHash, so type changes and block changes propagate exactly to the blocks they affect.
- **R5**: Last-good isolation. A block with errors, or whose dependency has errors, is not generated or bound; its last good artifacts stay in place. Binding a block's artifacts is all-or-nothing. Other blocks continue to build.
- **R6**: Every diagnostic about authored content carries a file, line, column and field path, plus a message that names the fix.
- **R7**: References (`ref<Type>`, `extends`, group members) must point to an existing block of the declared type. Cycles in `extends` are errors. Reference cycles are allowed only where the field type says so.
- **R8**: Inheritance. A child's values override its parent's field by field. Lists and maps replace entirely, unless the author marks them as an explicit merge. Every final value records its provenance.
- **R9**: Behaviour is composed only from vocabulary terms declared by the block's type, with typed parameters. An unknown term is an error. A new kind of behaviour means new runtime code plus a new vocabulary term, never logic written in text.
- **R10**: `expr` fields use a minimal expression language: arithmetic, comparison, boolean logic, and references to the block's own fields and term params. Expressions are side-effect-free and type-checked during validation.
- **R11**: No versions, no migrations; this is a single-person workflow. A block type has one current schema. When it changes, every block of that type is re-validated and regenerated against it. Generators are schema-driven: they receive the current type and must either produce the expected artifacts or fail with GenerateError. A field, type or vocabulary term they cannot map is never silently dropped or defaulted. Blocks that no longer fit the schema fail validation, and the author fixes their text. When a SchemaProvider exists, it is authoritative over text-declared types.
- **R12**: Ownership. A binder writes only inside its target root, and only artifacts listed in BuildRecords. Removing a block removes exactly its artifacts.
- **R13**: Drift. An artifact changed outside the pipeline is reported, and a copy of it is kept. It is then restored from the text, which remains the only source of truth. Generated outputs are read-only by contract.
- **R14**: Value precedence, highest first: the block's own value, then its parent chain (nearest first), then group defaults (higher priority first), then type defaults. Two groups of equal priority setting the same field differently is an error on the block.
- **R15**: Single writer. Only Registry mutates state, and only one build runs at a time. Changes arriving during a build are queued for the next one.

## Concurrency

- Registry serializes mutations behind one write lock, and queries take the read lock.
- One build runs at a time. Watch events are debounced and coalesced into the next build.
- Within a build, resolution follows the dependency order. Generation runs in parallel across independent blocks (generators are pure, R2). Binding is applied per block, atomically.
- Query is read-only and may be used during a build. It sees the last committed state.

## Errors

- ParseError: the text isn't valid in its format. Reported with a location; the file's previous blocks stay active.
- ResolveError: a missing parent or reference, or a cycle (R7). Reported on the block.
- GenerateError: the generator cannot produce artifacts for a valid block, usually because the type changed in a way the generator does not handle yet (R11). Update the generator; the block keeps its last good artifacts until then.
- BindError: the target refused or failed. Nothing is committed for that block, and the next build retries.
- SchemaError: SchemaProvider is unavailable. The last known types stay in use, with a warning.
- SourceError: the source is unreadable. The build stops without changing anything.
- NotFound: an unknown block or type in Query.

## Notes

- **Why it scales for agents:** every question an agent asks maps to a query, not a code scan:
  - *What can an enemy have?* → `schema`
  - *Where does this value come from?* → `explain`
  - *What breaks if I change it?* → `impact`
  - *Which file do I edit?* → the provenance.

  Edits are small text diffs, which are easy to review and merge.
- **Adapters are the technology boundary.** For example, a Binder can write files, register assets in a game engine's database, update a runtime registry for hot reload, or publish to a CDN. A Parser can read a structured data format, or Markdown with tables. A Generator can emit engine data assets, JSON, or code-free config.
- **Limitation, behaviour vocabulary:** text can only combine bricks the runtime implements. Expect the vocabulary to grow with the game. Keep terms small and orthogonal, or blocks end up re-encoding code.
- **Limitation, generator quality:** generators are hand-written once per (type, target) and must be tested like compilers. Use golden tests: block text → expected artifacts.
- **Limitation, references into target assets** (meshes, sounds): blocks reference them by a stable target identity that the Binder resolves. A missing asset is a diagnostic, not a crash.
- **Alternative binding, runtime loading:** a target may skip baking and have the runtime load resolved blocks directly, for live tuning and modding. That is just another Binder: it publishes resolved values instead of generated files.
- **Example block, illustrative only** (the format is chosen by the Parser adapter):

```
id: enemy/goblin-archer
type: enemy
extends: enemy/goblin
groups: [group/forest-biome]
hp: 40
attack: { kind: ranged, range: 12, damage: "base * 1.1 ^ level" }
behaviour:
  start: Patrol
  states:
    - Patrol: { radius: 6 }
    - Chase:  { when: "distanceToPlayer < 10" }
    - Flee:   { when: "hpPercent < 20" }
notes: Keeps distance; designers want it annoying, not deadly.
```
