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

Backups: the store periodically writes `.bak` snapshots, each a verified, self-contained copy of every live key as of one commit seq. When recovery or a read finds an inconsistent commit or corrupted data, the store restores from the closest valid snapshot. It then rolls forward every complete, valid commit made after the snapshot, so only commits at or after the damage are lost. Damaged files are quarantined, never deleted.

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
| snapshotInterval | duration | yes | 1h | Take a snapshot this often (0 = only on demand or before compaction) |
| snapshotEveryCommits | int | no | 0 | Also snapshot after this many commits since the last one (0 = off) |
| keepSnapshots | int | yes | 3 | How many verified snapshots to retain, at least 2 (R21) |
| autoRestore | bool | yes | false | On Corruption at open, restore automatically instead of failing |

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
| kind | enum(log\|compacted) | yes | log | `log` holds commit batches. `compacted` holds only committed put frames copied by the Compactor (R13) |
| maxSeq | int | yes | 0 | Highest seq in the segment; drives the snapshot coverage rules (R16, R17) |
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

### Snapshot

A `.bak` file at `snapshots/<seq>.bak`. It has a header frame (magic `KVBAK1`, seq, createdAt, entryCount), then one put frame per live key in key order (the same frame format as a compacted segment), then a footer frame with the entry count and the SHA-256 of everything before it.

| Field | Type | Required | Default | Description |
|---|---|---|---|---|
| seq | int | yes | | Commit seq the snapshot reflects exactly (R14) |
| path | string | yes | | `snapshots/<seq>.bak` |
| createdAt | time | yes | | When it was written |
| entryCount | int | yes | | Live keys in the snapshot |
| sha256 | bytes | yes | | Footer checksum of the whole body |
| verified | bool | yes | false | Read back and checked after writing (R15). Only verified snapshots are used |

### RestoreReport

| Field | Type | Required | Default | Description |
|---|---|---|---|---|
| snapshotSeq | int | yes | | Seq of the snapshot used |
| restoredToSeq | int | yes | | Last commit replayed after the snapshot |
| lastKnownSeq | int | yes | | Highest commit seq seen anywhere, including damaged data |
| lostCommits | int | yes | | lastKnownSeq − restoredToSeq: commits that could not be recovered |
| skippedSnapshots | list<int> | yes | | Newer snapshots rejected because they failed verification |
| quarantinePath | string | yes | | Where the damaged files were moved |
| reason | string | yes | | What triggered the restore (file, offset, check that failed) |

## State

Owner: Engine

| Field | Type | Description |
|---|---|---|
| keyDir | map<bytes, Entry> | Ordered by key; latest committed version of every key, including tombstones |
| lastSeq | int | Highest committed seq |
| segments | list<Segment> | All segments, oldest first; the last is active |
| activeTxns | map<int, Txn> | Open transactions; their min startSeq is the compaction watermark |
| snapshots | list<Snapshot> | Retained verified snapshots, oldest first |
| archivedSegments | list<Segment> | Segments compacted out of the live set but kept in `archive/` so that every retained snapshot can roll forward (R17) |
| commitsSinceSnapshot | int | Counter for snapshotEveryCommits |
| mode | enum(open\|degraded\|closed) | `degraded` = corruption was seen at runtime; reads work, commits fail (R20) |

## Mutations

| Mutation | Input | Effect | Emits |
|---|---|---|---|
| registerTxn | | Creates a Txn with startSeq = lastSeq and adds it to activeTxns | |
| unregisterTxn | txnId: int | Removes it from activeTxns (on commit, rollback or close) | |
| commitTxn | txn: Txn | Validates (R3, R11). If there are writes: assigns seq = lastSeq + 1, appends one frame per write plus a commit frame, syncs (R2), updates keyDir and segment deadBytes, sets lastSeq (R1, R5). Rotates the segment if it is full | TxnCommitted |
| rotateSegment | | Seals the active segment and opens a new one | SegmentSealed |
| installCompaction | oldSegments: list<int>, newSegment: Segment, moved: map<bytes, Entry> | Atomically swaps compacted segments in. Repoints only entries whose seq is unchanged since the compaction read them (R8). Old log segments move to archivedSegments instead of being deleted (R17) | SegmentsCompacted |
| registerSnapshot | snapshot: Snapshot | Adds a verified snapshot and resets commitsSinceSnapshot. Applies retention: drops snapshots beyond keepSnapshots, and releases archived segments that are now covered (R17). Returns the files that are safe to delete | SnapshotCreated |
| markDegraded | reason: string | mode → degraded; later commits fail with Degraded (R20) | StoreDegraded |
| loadRecovered | keyDir: map<bytes, Entry>, lastSeq: int, segments: list<Segment>, archivedSegments: list<Segment>, snapshots: list<Snapshot> | Initial state from Recovery or a restore; allowed only before the store opens | |

## Queries

| Query | Input | Output | Description |
|---|---|---|---|
| lookup | key: bytes | Entry? | Latest committed entry (a tombstone counts as absent for readers) |
| rangeEntries | range: KeyRange, limit: int | list<Entry> | Ordered live entries in range |
| changedSince | keys: set<bytes>, ranges: list<KeyRange>, seq: int | bool | True if any key or any entry in the ranges (including tombstones and new keys) has a seq greater than the given seq |
| watermark | | int | min(startSeq of activeTxns), or lastSeq if none |
| compactionCandidates | | list<Segment> | Sealed segments with deadBytes / sizeBytes ≥ compactDeadRatio and maxSeq ≤ the newest snapshot's seq (R16) |
| snapshotView | | int, list<Entry> | lastSeq plus a copy of every live entry, taken together under the read lock (R14). Values are read later, outside the lock |
| snapshotDue | | bool | True when snapshotInterval has elapsed, commitsSinceSnapshot ≥ snapshotEveryCommits, or a compaction candidate is waiting for coverage |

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
| backup | | Snapshot | Closed, IOError | Takes a snapshot now (Snapshotter.create) |
| verify | | list<string> | Closed, IOError | Checks every frame CRC, every commit batch, seq continuity and every snapshot checksum. Returns the problems found (empty means healthy) |
| restore | options: Options, snapshotSeq: int? | RestoreReport | AlreadyOpen, NoValidSnapshot, IOError | Offline only, while no process has the store open. Restores from the given snapshot, or the newest one that verifies |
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
| recover | dir: string | | Corruption, IOError | Deletes leftover `*.bak.tmp` files (R15). Replays segments; for each key, the frame with the highest seq wins (R13). Applies a log batch only when its commit frame is reached (R1). Checks that commit seqs are contiguous. Truncates a torn tail of the last segment (R6), then calls Engine.loadRecovered. On any other inconsistency: Corruption, or restore when autoRestore is set |
| restore | dir: string, snapshotSeq: int? | RestoreReport | NoValidSnapshot, IOError | Moves segments to `quarantine/<time>/` (R19). Picks the newest snapshot that verifies. Installs it as a compacted segment, rolls forward the complete valid batches after it (R18), syncs, writes the report next to the quarantine, then calls Engine.loadRecovered |

### Snapshotter

Writes, verifies and retires `.bak` snapshots.

| Operation | Input | Output | Errors | Description |
|---|---|---|---|---|
| create | | Snapshot | IOError | snapshotView under the read lock. Then, without the lock, reads each value, writes `<seq>.bak.tmp`, fsyncs, verifies, renames to `<seq>.bak`, fsyncs the directory (R15), calls Engine.registerSnapshot, and deletes the files it releases |
| verifySnapshot | seq: int | bool | IOError | Recomputes the frame CRCs and the footer SHA-256 |
| list | | list<Snapshot> | IOError | Snapshots on disk with their verification state |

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

### Create snapshot

1. Scheduler -> Engine.snapshotDue: interval, commit count, or compaction waiting
2. Scheduler -> Snapshotter.create: take a backup
3. Snapshotter -> Engine.snapshotView: seq S plus live entries, under the read lock (R14)
4. Snapshotter -> Log.read(segment, offset, size): copy each value into `<S>.bak.tmp`, outside the lock
5. Snapshotter -> Snapshotter.verifySnapshot(S): read back, then fsync and rename to `<S>.bak` (R15)
6. Snapshotter -> Engine.registerSnapshot(snapshot): retention; returns old snapshots and archived segments now safe to delete (R17)

### Restore after corruption at open

1. Client -> KVStore.open(options): open the store
2. KVStore -> Recovery.recover(dir): replay finds a bad frame in a sealed segment, or a seq gap
3. Recovery -> Recovery.restore(dir): autoRestore is on (otherwise open fails with Corruption)
4. Recovery -> Snapshotter.verifySnapshot(seq): newest first; skip any that fail
5. Recovery -> Log.iterate(segment): roll forward complete, valid batches with seq > S, stopping at the first gap or bad batch (R18)
6. Recovery -> Engine.loadRecovered(keyDir, lastSeq, segments, archivedSegments, snapshots): install restored state
7. KVStore -> Client: ready, plus a RestoreReport listing the lost commits

### Corruption at runtime

1. Client -> Transaction.get(key): read a key
2. Transaction -> Log.read(segment, offset, size): CRC mismatch
3. Transaction -> Engine.markDegraded(reason): stop accepting commits (R20)
4. Transaction -> Client: Corruption error
5. Client -> KVStore.close: operator closes the store
6. Client -> KVStore.restore(options): offline restore from the closest snapshot, then reopen

### Compaction

1. Scheduler -> Compactor.run: periodic, or after rotateSegment
2. Compactor -> Engine.compactionCandidates: pick segments already covered by the newest snapshot (R16)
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
- **R6**: Integrity. A CRC mismatch or truncated frame at the tail of the last segment is a torn write: truncate back to the end of the last valid commit frame. Any other inconsistency raises Corruption, or triggers a restore when autoRestore is set (R18). Other inconsistencies include a bad frame elsewhere, a commit frame whose batch has a bad frame, and a duplicate or missing commit seq. Never skip silently.
- **R7**: Compaction may drop a tombstone only if its seq ≤ watermark. It may drop a frame only if keyDir no longer points to it.
- **R8**: installCompaction repoints a key only if keyDir still holds the same seq the Compactor copied. Newer writes win.
- **R9**: A Transaction is single-use. After commit or rollback, every operation fails with TxnClosed.
- **R10**: One process per directory, enforced by an exclusive lock file. A second open fails with AlreadyOpen.
- **R11**: Read-only transactions are also validated at commit. A Conflict means the values they read were not mutually consistent.
- **R12**: Keys longer than maxKeyBytes or values longer than maxValueBytes fail with TooLarge at put, before commit.
- **R13**: Recovery resolves each key by the highest seq across all segments, whatever the file order. Compacted segments contain only frames that were committed, so they need no commit frames.
- **R14**: A snapshot at seq S contains exactly the live keys and values as of commit S. The seq and the entry list are captured together under the read lock. Values are immutable on disk, so reading them later is safe as long as segment handles are pinned.
- **R15**: A `.bak` counts as existing only once it is complete. It is written as `.tmp`, fsynced, read back and verified, renamed atomically, and the directory is fsynced. Recovery deletes leftover `.tmp` files.
- **R16**: The Compactor only rewrites segments with maxSeq ≤ the newest verified snapshot's seq, so every compacted byte is also in a snapshot.
- **R17**: A segment file is deleted only when its maxSeq ≤ the oldest retained snapshot's seq. Until then it stays in `archive/`. This means any retained snapshot, not just the newest, can be rolled forward without gaps.
- **R18**: Restore uses the newest snapshot that verifies, then applies commit batches with seq S+1, S+2, … in order. A batch is applied only if every frame in it and its commit frame are valid. Restore stops at the first missing seq or invalid batch, and never applies anything after a gap, because later commits may depend on the missing one.
- **R19**: Restore never deletes data. All segments present before the restore move to `quarantine/<time>/`, together with the RestoreReport.
- **R20**: A CRC failure on a runtime read puts the store in degraded mode. Reads that pass their checks still succeed, but every commit fails with Degraded until the store is restored and reopened.
- **R21**: keepSnapshots ≥ 2, so a snapshot that fails verification always has an older fallback.

## Concurrency

Any number of goroutines or threads may run transactions concurrently. Engine holds one read/write lock:
- Queries (lookup, rangeEntries, changedSince, watermark) take the read lock.
- Every mutation takes the write lock.
- commitTxn holds the write lock across validate → append → sync → keyDir update. This gives R5 and makes validation exact.
- With syncMode=batch, commits that arrive within batchInterval share one fsync (group commit). That keeps throughput up even though commits are serialized.
- Value reads (Log.read) happen outside the Engine lock. Segment files are immutable once written, and compaction deletes an old file only after no reader holds it (reference-counted segment handles).
- The Compactor copies data without the lock and takes the write lock only for installCompaction.
- The Snapshotter holds the read lock only for snapshotView, which copies entry pointers, not values. Commits continue while the `.bak` is written. At most one snapshot and one compaction run at a time.
- Restore is offline: it runs inside Recovery before the store opens, or through KVStore.restore while the directory lock is free.

## Errors

- AlreadyOpen: another process holds the directory lock (R10).
- Closed: the store was closed.
- TxnClosed: the transaction was already committed or rolled back (R9).
- Conflict: validation failed (R3, R11). Nothing was written; retry the whole transaction with backoff.
- TooLarge: the key or value exceeds its limit (R12).
- Corruption: an inconsistent commit or bad frame outside the recoverable tail (R6). The store refuses to open unless autoRestore is set; otherwise run KVStore.restore.
- Degraded: corruption was found at runtime and commits are blocked (R20). Close the store and restore.
- NoValidSnapshot: no snapshot passes verification. Nothing is changed; the quarantine is not touched. Recovery needs manual work, such as running verify and inspecting the files.
- IOError: a disk error. Commit outcome is unknown only if the error happened during sync; reopen to learn the truth from recovery.

## Notes

- **Why a log plus an in-memory index:** writes are sequential appends (fast, crash-safe), and reads take one seek. The cost is that the KeyDir needs RAM proportional to the number of keys. If keys outgrow memory, replace the KeyDir and segments with an LSM tree (memtable + SSTables) behind the same Engine mutations.
- **Why optimistic concurrency instead of locks:** no deadlocks, readers never block, and validation needs only the latest seq per key, so no multi-version storage is required. The trade-off: write-heavy contention on hot keys causes retries. Expose retry counts in metrics.
- **Snapshot reads are not provided:** a long scan sees values as of when each key is read, and is then validated at commit. If a consistent point-in-time read without the risk of a Conflict is needed later, add MVCC: keep prior versions until the watermark passes them.
- **Directory layout:** `LOCK`, `segments/<id>.seg`, `archive/<id>.seg`, `snapshots/<seq>.bak`, `quarantine/<time>/` (damaged segments + `restore-report.json`).
- **Why `.bak` uses the compacted-segment format:** restore installs it as-is, with no conversion step. It is also self-contained, so it can be copied off-machine; ship `snapshots/` with the system-design sync or any file backup.
- **Data loss bound:** after corruption, you lose at most the commits from the damaged point onward. You never lose commits from before the closest valid snapshot. Because of R17, the log needed to roll forward from any retained snapshot is still on disk.
- **Disk cost:** archived segments are kept until the oldest retained snapshot covers them. More frequent snapshots or a smaller keepSnapshots shrink `archive/`.
- **Hint files are a future optimisation:** after compaction, write a `<id>.hint` file (key → offset) so that recovery doesn't have to read values.
