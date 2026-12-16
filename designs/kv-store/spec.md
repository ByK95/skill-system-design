---
name: kv-store
summary: Embedded persistent key-value store with atomic, durable, serializable transactions on an append-only log
tags: [storage, kv, transactions, persistence, infra]
actors: [Client, Scheduler]
---

# kv-store

> Embedded persistent key-value store with atomic, durable, serializable transactions on an append-only log

## Purpose

A library that a single process embeds to keep byte keys → byte values on local disk. Clients group reads and writes into transactions that commit atomically (all or nothing), survive crashes once committed, and behave as if run one at a time (serializable). Keys are kept ordered, so prefix and range scans are supported.

Design: a log-structured store (Bitcask-style). Every committed write is appended to segment files, which serve as both the write-ahead log and the data. An in-memory ordered index (KeyDir) points each key at its latest value on disk. Transactions are optimistic: they buffer writes, record what they read, and are validated at commit.

Out of scope: replication, multi-process access to the same directory, secondary indexes, and TTLs. Build those as separate components on top of this one.

## Data

### Options

| Field | Type | Required | Default | Description |
|---|---|---|---|---|
| dir | string | yes | | Directory owned by this store |
| syncMode | enum(always\|batch\|none) | yes | always | When commit fsyncs: every commit, every batchInterval, or leave it to the OS |
| batchInterval | duration | no | 5ms | Group-commit window for syncMode=batch |
| segmentMaxBytes | int | yes | 268435456 | Rotate the active segment past this size (256 MiB) |
| compactDeadRatio | float | yes | 0.5 | Compact a sealed segment when this share of its bytes is dead |
| maxKeyBytes | int | yes | 65536 | Upper limit for key length |
| maxValueBytes | int | yes | 16777216 | Upper limit for value length (16 MiB) |

### Record

On-disk frame, appended to segments. Layout: `crc | kind | seq | txnId | keyLen | valueLen | key | value`.

| Field | Type | Required | Default | Description |
|---|---|---|---|---|
| crc | int | yes | | CRC-32C of every following byte of the frame |
| kind | enum(put\|delete\|commit) | yes | | `commit` closes a transaction's batch |
| seq | int | yes | | Commit sequence number of the transaction |
| txnId | int | yes | | Transaction id, for diagnostics |
| key | bytes | yes | | Empty for commit frames |
| value | bytes | no | | Present only for put |

### Segment

| Field | Type | Required | Default | Description |
|---|---|---|---|---|
| id | int | yes | | Monotonic; the file is named `<id>.seg` |
| path | string | yes | | File location |
| sizeBytes | int | yes | 0 | Bytes written |
| deadBytes | int | yes | 0 | Bytes superseded by newer writes or deletes |
| sealed | bool | yes | false | Read-only once rotated |

### Entry

KeyDir value: where the latest committed version of a key lives.

| Field | Type | Required | Default | Description |
|---|---|---|---|---|
| key | bytes | yes | | The key |
| segment | ref<Segment> | yes | | Segment holding the record |
| offset | int | yes | | Byte offset of the frame |
| size | int | yes | | Frame length |
| seq | int | yes | | Commit seq that wrote it |
| deleted | bool | yes | false | Tombstone, kept for conflict checks until compaction may drop it (R7) |

### Txn

| Field | Type | Required | Default | Description |
|---|---|---|---|---|
| id | int | yes | | Process-unique id |
| startSeq | int | yes | | lastSeq at begin; the transaction's read point for validation |
| writes | map<bytes, WriteOp> | yes | | Buffered writes, last one per key wins |
| readKeys | set<bytes> | yes | | Keys read with get |
| readRanges | list<KeyRange> | yes | | Ranges read with scan |
| status | enum(active\|committed\|aborted) | yes | active | Lifecycle |

### WriteOp

| Field | Type | Required | Default | Description |
|---|---|---|---|---|
| value | bytes? | no | | New value; absent for delete |
| delete | bool | yes | false | True means delete the key |

### KeyRange

| Field | Type | Required | Default | Description |
|---|---|---|---|---|
| start | bytes | yes | | Inclusive |
| end | bytes? | no | | Exclusive; absent means to the end of the keyspace |

## State

Owner: Engine

| Field | Type | Description |
|---|---|---|
| keyDir | map<bytes, Entry> | Ordered by key; latest committed version of every key, including tombstones |
| lastSeq | int | Highest committed seq |
| segments | list<Segment> | All segments, oldest first; the last is active |
| activeTxns | map<int, Txn> | Open transactions; their min startSeq is the compaction watermark |

## Mutations

| Mutation | Input | Effect | Emits |
|---|---|---|---|
| registerTxn | | Creates a Txn with startSeq = lastSeq and adds it to activeTxns | |
| unregisterTxn | txnId: int | Removes it from activeTxns (on commit, rollback or close) | |
| commitTxn | txn: Txn | Validates (R3, R11). If there are writes: assigns seq = lastSeq + 1, appends one frame per write plus a commit frame, syncs (R2), updates keyDir and segment deadBytes, sets lastSeq (R1, R5). Rotates the segment if it is full | TxnCommitted |
| rotateSegment | | Seals the active segment and opens a new one | SegmentSealed |
| installCompaction | oldSegments: list<int>, newSegment: Segment, moved: map<bytes, Entry> | Atomically swaps compacted segments in. Repoints only entries whose seq is unchanged since the compaction read them (R8) | SegmentsCompacted |
| loadRecovered | keyDir: map<bytes, Entry>, lastSeq: int, segments: list<Segment> | Initial state from Recovery; allowed only before the store opens | |

## Queries

| Query | Input | Output | Description |
|---|---|---|---|
| lookup | key: bytes | Entry? | Latest committed entry (a tombstone counts as absent for readers) |
| rangeEntries | range: KeyRange, limit: int | list<Entry> | Ordered live entries in range |
| changedSince | keys: set<bytes>, ranges: list<KeyRange>, seq: int | bool | True if any key or any entry in the ranges (including tombstones and new keys) has a seq greater than the given seq |
| watermark | | int | min(startSeq of activeTxns), or lastSeq if none |
| compactionCandidates | | list<Segment> | Sealed segments with deadBytes / sizeBytes ≥ compactDeadRatio |

## Components

### KVStore

Public entry point. Owns the directory lock and wires the other components together.

| Operation | Input | Output | Errors | Description |
|---|---|---|---|---|
| open | options: Options | KVStore | AlreadyOpen, Corruption, IOError | Takes the directory lock and runs Recovery |
| begin | | Transaction | Closed | Starts a transaction |
| get | key: bytes | bytes? | Closed, Conflict | Convenience: a one-shot read-only transaction |
| put | key: bytes, value: bytes | | Closed, Conflict, TooLarge, IOError | Convenience: a one-shot write transaction |
| delete | key: bytes | | Closed, Conflict, IOError | Convenience: a one-shot delete transaction |
| compact | | | Closed, IOError | Runs Compactor now |
| close | | | IOError | Waits for in-flight commits, syncs, then releases the lock. Open transactions become aborted |

### Transaction

A unit of work. Buffers writes in memory and touches disk only at commit.

| Operation | Input | Output | Errors | Description |
|---|---|---|---|---|
| get | key: bytes | bytes? | TxnClosed, IOError | Own buffered write first (R4), else the committed value. Records the key in readKeys |
| scan | range: KeyRange, limit: int | list<bytes> | TxnClosed, IOError | Ordered keys merging committed entries and own writes. Records the range in readRanges |
| put | key: bytes, value: bytes | | TxnClosed, TooLarge | Buffers a put |
| delete | key: bytes | | TxnClosed | Buffers a delete |
| commit | | int | TxnClosed, Conflict, IOError | Hands off to Engine.commitTxn and returns the commit seq. On Conflict the caller retries the whole transaction |
| rollback | | | TxnClosed | Drops buffered writes |

### Log

Append-only segment files. Has no knowledge of transactions.

| Operation | Input | Output | Errors | Description |
|---|---|---|---|---|
| append | frames: list<Record> | list<Entry> | IOError | Writes the frames contiguously to the active segment and returns their locations |
| sync | | | IOError | fsyncs the active segment (and the directory after rotation) |
| read | segment: int, offset: int, size: int | Record | Corruption, IOError | Reads and checks the CRC of a single frame |
| iterate | segment: int | list<Record> | Corruption, IOError | Sequential frame reader used by Recovery and Compactor |

### Recovery

Rebuilds state from disk on open.

| Operation | Input | Output | Errors | Description |
|---|---|---|---|---|
| recover | dir: string | | Corruption, IOError | Replays segments in id order. Applies a transaction's frames only when its commit frame is reached (R1). Truncates a torn tail of the last segment (R6), then calls Engine.loadRecovered |

### Compactor

Background garbage collection of dead bytes.

| Operation | Input | Output | Errors | Description |
|---|---|---|---|---|
| run | | int | IOError | Copies live frames of candidate segments into a new segment, syncs it, installs it, then deletes the old files. Returns the bytes reclaimed |

## Flows

### Open and recover

1. Client -> KVStore.open(options): open the store directory
2. KVStore -> Recovery.recover(dir): rebuild state from segments
3. Recovery -> Log.iterate(segment): read frames per segment, oldest first
4. Recovery -> Engine.loadRecovered(keyDir, lastSeq, segments): install recovered state
5. KVStore -> Client: ready

### Transactional write

1. Client -> KVStore.begin: start a transaction
2. KVStore -> Engine.registerTxn: snapshot startSeq
3. Client -> Transaction.get(key): read current value
4. Transaction -> Engine.lookup(key): latest committed entry
5. Transaction -> Log.read(segment, offset, size): load the value bytes
6. Client -> Transaction.put(key, value): buffer the write
7. Client -> Transaction.commit: request commit
8. Transaction -> Engine.commitTxn(txn): validate, then append and sync under the write lock
9. Engine -> Engine.changedSince(readKeys, readRanges, startSeq): conflict check (R3)
10. Engine -> Log.append(frames): one frame per write plus a commit frame
11. Engine -> Log.sync: durability point (R2)
12. Engine -> Engine.unregisterTxn(txnId): leave activeTxns
13. Transaction -> Client: commit seq

### Commit conflict

1. Client -> Transaction.commit: commit after a concurrent writer changed a key this transaction read
2. Transaction -> Engine.commitTxn(txn): validate
3. Engine -> Engine.changedSince(readKeys, readRanges, startSeq): returns true
4. Engine -> Engine.unregisterTxn(txnId): abort, nothing written
5. Transaction -> Client: Conflict error; retry the whole transaction

### Compaction

1. Scheduler -> Compactor.run: periodic, or after rotateSegment
2. Compactor -> Engine.compactionCandidates: pick segments
3. Compactor -> Engine.watermark: oldest active startSeq
4. Compactor -> Log.iterate(segment): copy frames that are still the current entry; drop tombstones with seq ≤ watermark (R7)
5. Compactor -> Log.sync: new segment is durable before the swap
6. Compactor -> Engine.installCompaction(oldSegments, newSegment, moved): atomic swap (R8)

## Rules

- **R1**: Atomicity. A transaction's writes become visible all together at commit, or not at all. Recovery applies a batch only if its commit frame is present and valid.
- **R2**: Durability. With syncMode=always, commit returns only after the frames are fsynced. With batch, it returns after the group fsync that covers it. With none, durability is not guaranteed.
- **R3**: Serializability (optimistic). A commit fails with Conflict if any key in readKeys, or any entry inside readRanges, has seq > startSeq. Entries inside readRanges include tombstones and keys inserted since startSeq.
- **R4**: Read-your-writes. Inside a transaction, get and scan reflect its own buffered puts and deletes.
- **R5**: Ordering. Commit seq values are strictly increasing, and the log's commit frames appear in seq order. Validation, append and keyDir update happen under one write lock.
- **R6**: Integrity. A CRC mismatch or truncated frame at the tail of the last segment is a torn write: truncate back to the end of the last valid commit frame. Any CRC mismatch elsewhere raises Corruption. Never skip silently.
- **R7**: Compaction may drop a tombstone only if its seq ≤ watermark. It may drop a frame only if keyDir no longer points to it.
- **R8**: installCompaction repoints a key only if keyDir still holds the same seq the Compactor copied. Newer writes win.
- **R9**: A Transaction is single-use. After commit or rollback, every operation fails with TxnClosed.
- **R10**: One process per directory, enforced by an exclusive lock file. A second open fails with AlreadyOpen.
- **R11**: Read-only transactions are also validated at commit. A Conflict means the values they read were not mutually consistent.
- **R12**: Keys longer than maxKeyBytes or values longer than maxValueBytes fail with TooLarge at put, before commit.

## Concurrency

Any number of goroutines or threads may run transactions concurrently. Engine holds one read/write lock:
- Queries (lookup, rangeEntries, changedSince, watermark) take the read lock.
- Every mutation takes the write lock.
- commitTxn holds the write lock across validate → append → sync → keyDir update. This gives R5 and makes validation exact.
- With syncMode=batch, commits that arrive within batchInterval share one fsync (group commit). That keeps throughput up even though commits are serialized.
- Value reads (Log.read) happen outside the Engine lock. Segment files are immutable once written, and compaction deletes an old file only after no reader holds it (reference-counted segment handles).
- The Compactor copies data without the lock and takes the write lock only for installCompaction.

## Errors

- AlreadyOpen: another process holds the directory lock (R10).
- Closed: the store was closed.
- TxnClosed: the transaction was already committed or rolled back (R9).
- Conflict: validation failed (R3, R11). Nothing was written; retry the whole transaction with backoff.
- TooLarge: the key or value exceeds its limit (R12).
- Corruption: a bad frame outside the recoverable tail (R6). The store refuses to open; restore from backup.
- IOError: a disk error. Commit outcome is unknown only if the error happened during sync; reopen to learn the truth from recovery.

## Notes

- **Why a log plus an in-memory index:** writes are sequential appends (fast, crash-safe), and reads take one seek. The cost is that the KeyDir needs RAM proportional to the number of keys. If keys outgrow memory, replace the KeyDir and segments with an LSM tree (memtable + SSTables) behind the same Engine mutations.
- **Why optimistic concurrency instead of locks:** no deadlocks, readers never block, and validation needs only the latest seq per key, so no multi-version storage is required. The trade-off: write-heavy contention on hot keys causes retries. Expose retry counts in metrics.
- **Snapshot reads are not provided:** a long scan sees values as of when each key is read, and is then validated at commit. If a consistent point-in-time read without the risk of a Conflict is needed later, add MVCC: keep prior versions until the watermark passes them.
- **Hint files are a future optimisation:** after compaction, write a `<id>.hint` file (key → offset) so that recovery doesn't have to read values.
