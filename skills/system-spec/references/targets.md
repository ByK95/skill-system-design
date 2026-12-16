# Translation targets

`spec.py profile <language>` picks the profile. Static: Go, Rust, Java, Kotlin, C#, C++, C, Swift, Scala, TypeScript, Dart, Zig, Haskell, OCaml, F#. Dynamic: Python, JavaScript/Node, Ruby, PHP, Lua, Perl, Elixir, Clojure, R, Julia. If the language is unknown, ask the user.

## Rules for every target

1. **Names are verbatim** from the spec: entities, fields, components, operations, mutations, events, errors. Only the casing changes, to fit the language's convention.
2. **Traceability.** Put a short comment on each mutation, operation and rule check: `// spec: M createOrder`, `// spec: R2`, `// spec: flow "Place order" step 2`.
3. **Rules become checks and tests.** Every `R<n>` is enforced in exactly one place, and each one gets a test named after its id.
4. **Flows become tests.** Each flow is an integration-style test that follows its steps.
5. **Interactions become ports.** Each external target is reached only through an interface (static) or an injected adapter in the handler table (dynamic). Nothing calls out directly from core logic.
6. **Errors** listed in the spec become typed errors (static) or error codes in data (dynamic).
7. Don't invent behaviour. If the spec is ambiguous, ask, or record an assumption in the spec's Notes and save a new version.

## static-profile

Use this for compiled and statically typed languages. The key ideas: **interfaces at the seams, one owner of mutable state, guarded by a lock.**

- **Components become interfaces.** Each `### Component` is an interface with exactly the listed operations. The concrete type is private or internal, and constructors take dependencies *as interfaces*, which is dependency injection. Callers depend on the interface, never the concrete type.
- **Data becomes plain mutable structs.** Entities are structs/classes with mutable fields. They carry no behaviour beyond trivial helpers.
- **State has a single owner.** The `Owner:` from the spec is the *only* type holding the State fields. It is also the only code that mutates them.
  - It exposes one method per spec **Mutation**, and nothing else writes state.
  - It exposes one method per spec **Query**, which takes the read lock.
  - It holds a **read/write mutex**. Every mutation takes the write lock for the whole mutation, which makes each mutation atomic. Every query takes the read lock.
  - It never hands out references to internal mutable data. Reads return copies or immutable snapshots, so callers can't mutate around the lock.
  - Don't call out to other components or do I/O while holding the lock. Compute outside it, then apply.
  - Emit events from the spec's `Emits` column *after* releasing the lock, for example through a returned slice or a channel.
- **Concurrency.** Follow the spec's Concurrency section. If it says single-threaded, still keep the store as the only writer. You may then drop the lock, but note that in code.

| Language | Interface | Store lock | Snapshot on read |
|---|---|---|---|
| Go | `type OrderService interface{...}` | `sync.RWMutex` field; `mu.Lock(); defer mu.Unlock()` | return struct values / `maps.Clone` |
| Rust | `trait OrderService` (+ `Send + Sync`) | `RwLock<State>` inside the store (`Arc<Store>` shared) | `.clone()` out of the guard |
| Java / Kotlin | `interface OrderService` | `ReentrantReadWriteLock` (Kotlin coroutines: `Mutex`) | `List.copyOf`, records |
| C# | `interface IOrderService` | `ReaderWriterLockSlim` or `lock(_gate)` | `ToList()`, `record` types |
| C++ | abstract class with pure virtuals | `std::shared_mutex` + `unique_lock`/`shared_lock` | return by value |
| Swift | `protocol OrderService` | `actor OrderStore` (or `NSLock`) | value types (`struct`) |
| TypeScript | `interface OrderService` | single store class; if workers/async interleave, an async mutex around each mutation | `structuredClone` / `Readonly<>` |

Go sketch:

```go
// spec: State owner OrderStore
type OrderStore struct {
    mu     sync.RWMutex
    orders map[uuid.UUID]Order
}

// spec: M createOrder (R1, R2)
func (s *OrderStore) CreateOrder(in CreateOrderInput) (Order, error) {
    o, err := buildOrder(in) // pure, outside the lock
    if err != nil { return Order{}, err }
    s.mu.Lock()
    defer s.mu.Unlock()
    s.orders[o.ID] = o
    return o, nil // value copy
}
```

## dynamic-profile

Use this for dynamic languages. The key ideas: **one data structure, behaviour driven by data tables, one dispatch point.**

- **Single state structure.** All State lives in *one* plain structure (dict or object), normalized like database tables: `state = {"orders": {id: {...}}, "items": {id: {...}}}`. Entities are plain dicts or objects that match the Data tables. No class hierarchies.
- **Schemas as data.** Turn the Data tables into a schema dict, such as `SCHEMA = {"Order": {"id": {"type": "uuid", "required": True}, ...}}`. One generic `validate(entity, record)` uses it.
- **Mutations as a table.** Build `MUTATIONS = {"createOrder": create_order, ...}`. Each handler is `(state, payload) -> events`. A single `dispatch(name, payload)` is the *only* entry that changes state. It validates the payload against the schema, runs the handler, and returns the emitted events. This is the single place mutations are controlled.
- **Rules as data where possible.** Use declarative tables for limits, transitions and pricing, for example `TRANSITIONS = {"pending": ["paid", "cancelled"], ...}`. Generic code interprets them, which beats branching code.
- **Flows as data.** You may express a flow as a list of steps run by a small runner, e.g. `FLOWS = {"place_order": [("OrderService", "placeOrder"), ...]}`, when that helps reuse. Otherwise use plain functions named after the flow.
- **Components** are modules or namespaces of functions over the shared state. External interactions are injected adapters in an `ADAPTERS` dict, which makes them easy to fake in tests.
- **Concurrency.** If there are threads or async tasks, guard `dispatch` with one lock (`threading.Lock` / `asyncio.Lock`). JavaScript's event loop needs no lock unless a mutation awaits mid-way. If one does, queue mutations.

Python sketch:

```python
state = {"orders": {}}                       # spec: State (owner: OrderStore)
_lock = threading.Lock()

def create_order(st, p):                     # spec: M createOrder (R1, R2)
    order = {"id": str(uuid4()), "items": p["items"], "status": "pending"}
    st["orders"][order["id"]] = order
    return [("OrderCreated", order["id"])]

MUTATIONS = {"createOrder": create_order}

def dispatch(name, payload):                 # the only writer
    validate_payload(name, payload)
    with _lock:
        return MUTATIONS[name](state, payload)
```

## Code → spec (reverse translation)

Read the code and map it like this:

| Look for | Becomes |
|---|---|
| structs, classes, DB tables, DTOs | Data entities (neutral types; references become `ref<X>`) |
| fields that change at runtime, caches, registries | State (and name the owner) |
| every function or method that writes state | Mutations (if many places write the same state, list them all and add a Note: "mutations are scattered; should be centralized") |
| interfaces, modules, services, handlers | Components and their operations |
| request handlers / entrypoints → call chains | Flows (one per main use case) |
| validations, guards, assertions, business ifs | Rules with ids |
| HTTP/gRPC clients, queues, DB access to other systems | Interactions |
| locks, goroutines, threads, async | Concurrency |

Record what the code *does*, not what it should do. Put deviations from the target profile, such as missing locks, scattered mutations or concrete dependencies, in **Notes**.
