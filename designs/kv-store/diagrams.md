# kv-store — diagrams

> Embedded persistent key-value store with atomic, durable, serializable transactions on an append-only log

Generated from [spec.md](spec.md) by `spec.py save` — do not edit by hand.

## Data model

```mermaid
erDiagram
    Options {
        string dir "Directory owned by this store"
        enum_always_batch_none syncMode "When commit fsyncs: every commit, every…"
        duration batchInterval "Group-commit window for syncMode=batch"
        int segmentMaxBytes "Rotate the active segment past this siz…"
        float compactDeadRatio "Compact a sealed segment when this shar…"
        int maxKeyBytes "Upper limit for key length"
        int maxValueBytes "Upper limit for value length (16 MiB)"
    }
    Record {
        int crc "CRC-32C of every following byte of the …"
        enum_put_delete_commit kind "`commit` closes a transaction's batch"
        int seq "Commit sequence number of the transacti…"
        int txnId "Transaction id, for diagnostics"
        bytes key "Empty for commit frames"
        bytes value "Present only for put"
    }
    Segment {
        int id PK "Monotonic the file is named `<id>.seg`"
        string path "File location"
        int sizeBytes "Bytes written"
        int deadBytes "Bytes superseded by newer writes or del…"
        bool sealed "Read-only once rotated"
    }
    Entry {
        bytes key "The key"
        ref_Segment segment FK "Segment holding the record"
        int offset "Byte offset of the frame"
        int size "Frame length"
        int seq "Commit seq that wrote it"
        bool deleted "Tombstone, kept for conflict checks unt…"
    }
    Txn {
        int id PK "Process-unique id"
        int startSeq "lastSeq at begin the transaction's read…"
        map_bytes_WriteOp writes "Buffered writes, last one per key wins"
        set_bytes readKeys "Keys read with get"
        list_KeyRange readRanges "Ranges read with scan"
        enum_active_committed_aborted status "Lifecycle"
    }
    WriteOp {
        bytes value "New value absent for delete"
        bool delete "True means delete the key"
    }
    KeyRange {
        bytes start "Inclusive"
        bytes end "Exclusive absent means to the end of th…"
    }
    Entry }o--|| Segment : segment
    Txn ||--o{ WriteOp : writes
    Txn ||--o{ KeyRange : readRanges
```

## Components & state owner

```mermaid
classDiagram
    class KVStore {
        <<interface>>
        +open(options: Options) KVStore
        +begin() Transaction
        +get(key: bytes) bytes?
        +put(key: bytes, value: bytes)
        +delete(key: bytes)
        +compact()
        +close()
    }
    class Transaction {
        <<interface>>
        +get(key: bytes) bytes?
        +scan(range: KeyRange, limit: int) list~bytes~
        +put(key: bytes, value: bytes)
        +delete(key: bytes)
        +commit() int
        +rollback()
    }
    class Log {
        <<interface>>
        +append(frames: list~Record~) list~Entry~
        +sync()
        +read(segment: int, offset: int, size: int) Record
        +iterate(segment: int) list~Record~
    }
    class Recovery {
        <<interface>>
        +recover(dir: string)
    }
    class Compactor {
        <<interface>>
        +run() int
    }
    class Engine {
        <<store>>
        -keyDir : map~bytes_Entry~
        -lastSeq : int
        -segments : list~Segment~
        -activeTxns : map~int_Txn~
        +registerTxn()
        +unregisterTxn(txnId: int)
        +commitTxn(txn: Txn)
        +rotateSegment()
        +installCompaction(oldSegments: list~int~, newSegment: Seg…)
        +loadRecovered(keyDir: map~bytes_Entry~, lastSeq: int,…)
        +lookup(key: bytes) Entry?
        +rangeEntries(range: KeyRange, limit: int) list~Entry~
        +changedSince(keys: set~bytes~, ranges: list~KeyRange…) bool
        +watermark() int
        +compactionCandidates() list~Segment~
    }
    KVStore ..> Recovery : uses
    Recovery ..> Log : uses
    Recovery ..> Engine : uses
    KVStore ..> Engine : uses
    Transaction ..> Engine : uses
    Transaction ..> Log : uses
    Engine ..> Log : uses
    Compactor ..> Engine : uses
    Compactor ..> Log : uses
```

## Flow: Open and recover

```mermaid
sequenceDiagram
    autonumber
    participant Client as Client
    participant KVStore as KVStore
    participant Recovery as Recovery
    participant Log as Log
    participant Engine as Engine
    Client->>KVStore: open(options) — open the store directory
    KVStore->>Recovery: recover(dir) — rebuild state from segments
    Recovery->>Log: iterate(segment) — read frames per segment, oldest first
    Recovery->>Engine: loadRecovered(keyDir, lastSeq, segments) — install recovered state
    KVStore->>Client: ready
```

## Flow: Transactional write

```mermaid
sequenceDiagram
    autonumber
    participant Client as Client
    participant KVStore as KVStore
    participant Engine as Engine
    participant Transaction as Transaction
    participant Log as Log
    Client->>KVStore: begin() — start a transaction
    KVStore->>Engine: registerTxn() — snapshot startSeq
    Client->>Transaction: get(key) — read current value
    Transaction->>Engine: lookup(key) — latest committed entry
    Transaction->>Log: read(segment, offset, size) — load the value bytes
    Client->>Transaction: put(key, value) — buffer the write
    Client->>Transaction: commit() — request commit
    Transaction->>Engine: commitTxn(txn) — validate, then append and sync under the write lock
    Engine->>Engine: changedSince(readKeys, readRanges, startSeq) — conflict check (R3)
    Engine->>Log: append(frames) — one frame per write plus a commit frame
    Engine->>Log: sync() — durability point (R2)
    Engine->>Engine: unregisterTxn(txnId) — leave activeTxns
    Transaction->>Client: commit seq
```

## Flow: Commit conflict

```mermaid
sequenceDiagram
    autonumber
    participant Client as Client
    participant Transaction as Transaction
    participant Engine as Engine
    Client->>Transaction: commit() — commit after a concurrent writer changed a key this transac…
    Transaction->>Engine: commitTxn(txn) — validate
    Engine->>Engine: changedSince(readKeys, readRanges, startSeq) — returns true
    Engine->>Engine: unregisterTxn(txnId) — abort, nothing written
    Transaction->>Client: Conflict error retry the whole transaction
```

## Flow: Compaction

```mermaid
sequenceDiagram
    autonumber
    participant Scheduler as Scheduler
    participant Compactor as Compactor
    participant Engine as Engine
    participant Log as Log
    Scheduler->>Compactor: run() — periodic, or after rotateSegment
    Compactor->>Engine: compactionCandidates() — pick segments
    Compactor->>Engine: watermark() — oldest active startSeq
    Compactor->>Log: iterate(segment) — copy frames that are still the current entry drop tombstone…
    Compactor->>Log: sync() — new segment is durable before the swap
    Compactor->>Engine: installCompaction(oldSegments, newSegment, moved) — atomic swap (R8)
```
