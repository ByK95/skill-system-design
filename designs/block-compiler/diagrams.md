# block-compiler — diagrams

> Data-driven content pipeline that compiles human-readable block files into target-native artifacts through deterministic black-box generators

Generated from [spec.md](spec.md) by `spec.py save` — do not edit by hand.

## Data model

```mermaid
erDiagram
    BlockType {
        string id PK "e.g. `enemy`, `item`, `spawn-table`"
        list_FieldDef fields "Schema of a block's data"
        string schemaHash "Hash of fields and vocabulary any chang…"
        list_VocabularyTerm vocabulary "Behaviour terms the runtime implements,…"
        map_string_string generators "targetId → generator id able to produce…"
        string description "What the type represents and how the ru…"
    }
    FieldDef {
        string name "Field name, as authors write it"
        string type "Neutral type: `string, int, float, bool…"
        bool required "Missing required fields are errors"
        json default "Used when neither the block, its parent…"
        map_string_json constraints "e.g. min, max, pattern, unique"
        string description "Shown to authors and agents, and in dia…"
    }
    VocabularyTerm {
        string name "e.g. `Patrol`, `Chase`, `hpBelow`"
        enum_state_condition_action_node kind "Role inside a behaviour"
        list_FieldDef params "Typed parameters, e.g. `range: float`"
        string description "What the runtime does with it"
    }
    Block {
        string id PK "Stable global id written in the file, e…"
        ref_BlockType type FK "Which schema applies"
        ref_Block extends FK "Parent block to inherit from"
        list_ref_Group groups FK "Group memberships"
        map_string_json values "Field values as written"
        string notes "Free human text ignored by generators, …"
        string sourcePath "Where the text lives"
        string sourceHash "Hash of the file content"
        map_string_SourcePos positions "Field path → location, for diagnostics …"
    }
    SourcePos {
        string path "File"
        int line "1-based"
        int column "1-based"
    }
    Group {
        string id PK "e.g. `group/forest-biome`"
        list_ref_Block members FK "Explicit members (blocks may also join …"
        list_string selectors "Rules that select members, e.g. `type=e…"
        map_string_json defaults "Values applied to members below their o…"
        int priority "Breaks ties between groups setting the …"
        string notes "Human text"
    }
    ResolvedBlock {
        ref_Block block FK "Source block"
        map_string_json values "Final values"
        map_string_SourcePos provenance "For every final value: the file and lin…"
        list_ref_Block dependencies FK "Parents and referenced blocks whose con…"
        string resolvedHash "Hash of values, the type's schemaHash a…"
    }
    Artifact {
        ref_Block block FK "Producer"
        ref_Target target FK "Where it goes"
        string name "Logical output name, e.g. `data`, `vari…"
        string stableId "Deterministic from (block id, target, n…"
        string location "Target-relative place it is bound to"
        string contentHash "Hash of the produced bytes or object"
        string generatorVersion "Generator id and version that produced …"
    }
    Target {
        string id PK "e.g. `game-client`, `server`, `docs`"
        string binder "Binder adapter id"
        string root "Area the binder owns it never writes ou…"
        map_string_json config "Adapter-specific settings"
    }
    Diagnostic {
        enum_error_warning_info severity "Errors block that block's build"
        string code "Stable code, e.g. `unknown-field`, `ref…"
        string block "Block id"
        string fieldPath "e.g. `behaviour.states[2].when`"
        SourcePos at "Exact location (R6)"
        string message "Human sentence with the fix, e.g. did y…"
    }
    BuildRecord {
        string block "Block id"
        string sourceHash "Text it was built from"
        string resolvedHash "Resolved input it was built from"
        list_Artifact artifacts "What was bound"
        time builtAt "When"
    }
    BlockType ||--o{ FieldDef : fields
    BlockType ||--o{ VocabularyTerm : vocabulary
    VocabularyTerm ||--o{ FieldDef : params
    Block }o--|| BlockType : type
    Block }o--|| Block : extends
    Block ||--o{ Group : groups
    Block ||--o{ SourcePos : positions
    Group ||--o{ Block : members
    ResolvedBlock }o--|| Block : block
    ResolvedBlock ||--o{ SourcePos : provenance
    ResolvedBlock ||--o{ Block : dependencies
    Artifact }o--|| Block : block
    Artifact }o--|| Target : target
    Diagnostic ||--|| SourcePos : at
    BuildRecord ||--o{ Artifact : artifacts
```

## Components & state owner

```mermaid
classDiagram
    class Source {
        <<interface>>
        +list() list~string~
        +read(path: string) string
        +watch() list~string~
    }
    class Parser {
        <<interface>>
        +parseBlock(path: string, text: string) Block
        +parseGroup(path: string, text: string) Group
        +parseType(path: string, text: string) BlockType
    }
    class SchemaProvider {
        <<interface>>
        +types() list~BlockType~
    }
    class Resolver {
        <<interface>>
        +resolve(blockId: string) ResolvedBlock
    }
    class Validator {
        <<interface>>
        +validate(resolved: ResolvedBlock, type: BlockType) list~Diagnostic~
    }
    class Generator {
        <<interface>>
        +generate(resolved: ResolvedBlock, type: BlockTyp…) list~Artifact~
        +version() string
    }
    class Binder {
        <<interface>>
        +bind(artifacts: list~Artifact~)
        +unbind(artifacts: list~Artifact~)
        +inspect(artifact: Artifact) string
    }
    class Pipeline {
        <<interface>>
        +build(paths: list~string~) list~Diagnostic~
        +rebuildAll() list~Diagnostic~
        +checkDrift() list~Diagnostic~
    }
    class Query {
        <<interface>>
        +explain(blockId: string) ResolvedBlock
        +search(text: string, type: string?) list~Block~
        +impact(blockId: string) list~string~
        +schema(typeId: string) BlockType
    }
    class Registry {
        <<store>>
        -types : map~string_BlockType~
        -blocks : map~string_Block~
        -groups : map~string_Group~
        -resolved : map~string_ResolvedBlock~
        -dependents : map~string_set~string~~
        -records : map~string_BuildRecord~
        -diagnostics : map~string_list~Diagnostic~~
        +putType(type: BlockType)
        +putBlock(block: Block)
        +removeBlock(blockId: string)
        +putGroup(group: Group)
        +removeGroup(groupId: string)
        +setResolved(blockId: string, resolved: ResolvedBlock)
        +setDiagnostics(key: string, diagnostics: list~Diagnost…)
        +commitBuild(record: BuildRecord)
        +dropRecord(blockId: string)
        +getBlock(blockId: string) Block?
        +getResolved(blockId: string) ResolvedBlock?
        +find(type: string?, group: string?, tags: li…) list~Block~
        +dependentsOf(blockId: string) list~string~
        +dirtyBlocks() list~string~
        +recordOf(blockId: string) BuildRecord?
        +problems(severity: string?) list~Diagnostic~
    }
    Pipeline ..> Parser : uses
    Pipeline ..> Registry : uses
    Pipeline ..> Resolver : uses
    Pipeline ..> Validator : uses
    Pipeline ..> Generator : uses
    Pipeline ..> Binder : uses
```

## Flow: Edit a block

```mermaid
sequenceDiagram
    autonumber
    participant Author as Author
    participant Source as Source
    participant FileWatcher as FileWatcher
    participant Pipeline as Pipeline
    participant Parser as Parser
    participant Registry as Registry
    participant Resolver as Resolver
    participant Validator as Validator
    participant Generator as Generator
    participant Binder as Binder
    Author->>Source: read(path) — save goblin's text file
    FileWatcher->>Pipeline: build(paths) — debounced change event
    Pipeline->>Parser: parseBlock(path, text) — text to Block with positions
    Pipeline->>Registry: putBlock(block) — update graph, mark goblin and dependents dirty
    Pipeline->>Registry: dirtyBlocks() — goblin, goblin-archer (extends goblin)
    Pipeline->>Resolver: resolve(blockId) — inheritance, group defaults, references, provenance
    Pipeline->>Validator: validate(resolved, type) — schema, constraints, vocabulary, expressions
    Pipeline->>Registry: setDiagnostics(key, diagnostics) — clear or report problems
    Pipeline->>Generator: generate(resolved, type, target) — black box produces artifacts from the current schema
    Pipeline->>Binder: bind(artifacts) — atomic per block, stable identity
    Pipeline->>Registry: commitBuild(record) — new last-good state
```

## Flow: Edit with an error

```mermaid
sequenceDiagram
    autonumber
    participant Author as Author
    participant Source as Source
    participant FileWatcher as FileWatcher
    participant Pipeline as Pipeline
    participant Validator as Validator
    participant Registry as Registry
    Author->>Source: read(path) — types `moveSped: 4` in goblin
    FileWatcher->>Pipeline: build(paths) — change event
    Pipeline->>Validator: validate(resolved, type) — unknown-field at line 12, suggests `moveSpeed`
    Pipeline->>Registry: setDiagnostics(key, diagnostics) — error recorded
    Pipeline->>Author: diagnostic with file:line goblin and its dependents keep th…
```

## Flow: Agent changes a group of blocks

```mermaid
sequenceDiagram
    autonumber
    participant Agent as Agent
    participant Query as Query
    participant Source as Source
    participant FileWatcher as FileWatcher
    participant Pipeline as Pipeline
    Agent->>Query: schema(typeId) — learn the `enemy` fields and vocabulary
    Agent->>Query: search(text, type) — forest enemies → blocks in group/forest-biome
    Agent->>Query: explain(blockId) — see that speed comes from the group default at forest-biome…
    Agent->>Query: impact(blockId) — which blocks a change would rebuild
    Agent->>Source: read(path) — edit the one file that owns the value (the group, not each …
    FileWatcher->>Pipeline: build(paths) — incremental rebuild of the affected members
```

## Flow: Delete a block

```mermaid
sequenceDiagram
    autonumber
    participant Author as Author
    participant Source as Source
    participant FileWatcher as FileWatcher
    participant Pipeline as Pipeline
    participant Registry as Registry
    participant Binder as Binder
    Author->>Source: list() — goblin file removed
    FileWatcher->>Pipeline: build(paths) — change event
    Pipeline->>Registry: removeBlock(blockId) — dependents now report ref-missing
    Pipeline->>Registry: recordOf(blockId) — artifacts to remove
    Pipeline->>Binder: unbind(artifacts) — remove owned outputs (R12)
    Pipeline->>Registry: dropRecord(blockId) — forget it
```

## Flow: Drift check

```mermaid
sequenceDiagram
    autonumber
    participant FileWatcher as FileWatcher
    participant Pipeline as Pipeline
    participant Registry as Registry
    participant Binder as Binder
    FileWatcher->>Pipeline: checkDrift() — periodic, or before a build
    Pipeline->>Registry: recordOf(blockId) — expected content hash
    Pipeline->>Binder: inspect(artifact) — actual content hash
    Pipeline->>Registry: setDiagnostics(key, diagnostics) — `drift` warning naming the block file to edit instead
    Pipeline->>Binder: bind(artifacts) — restore from text after keeping a copy of the drifted outpu…
```

## Flow: Block type changes

```mermaid
sequenceDiagram
    autonumber
    participant Author as Author
    participant SchemaProvider as SchemaProvider
    participant Pipeline as Pipeline
    participant Registry as Registry
    participant Validator as Validator
    participant Generator as Generator
    Author->>SchemaProvider: types() — runtime renames `moveSpeed` to `speed` and adds `Flee(thres…
    Pipeline->>Registry: putType(type) — new schemaHash marks every enemy block dirty (R4)
    Pipeline->>Validator: validate(resolved, type) — blocks still writing `moveSpeed` fail with unknown-field, p…
    Pipeline->>Generator: generate(resolved, type, target) — valid blocks regenerate against the new schema a field the …
    Pipeline->>Author: list of failing blocks to fix in text nothing is migrated a…
```
