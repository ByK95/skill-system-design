# Spec format reference

A spec is a single Markdown file that a person can read top to bottom and that `spec.py` can parse into structure (tables → data, numbered steps → flows). Start from `spec.py template <Name>`. Saved designs live in the repo at `designs/<name>/spec.md`, and git versions them.

## Header

YAML-ish front matter (flat `key: value`, lists as `[a, b]`) and/or an H1 title + `> summary` line.

| Key | Required | Meaning |
|---|---|---|
| name | yes (or H1) | Design name; the folder is `designs/<slug>/`. Keep it stable: samples refer to it |
| summary | yes (or `>` line) | One line. Shown in search results |
| tags | no | Search tags. Reuse existing tags (`sysdb.py tags`) |
| actors | no | External callers used in flows (User, Scheduler, Admin…) |
| language | no | Language of the reference implementation, if any |

## Sections (H2, in this order; all optional except where noted)

| Section | Shape | Parsed as |
|---|---|---|
| Purpose | prose | text |
| Data | `### Entity` + table `Field \| Type \| Required \| Default \| Description` | entities → ER diagram |
| State | `Owner: StoreName` line + table `Field \| Type \| Description` | single mutable state, one owner |
| Mutations | table `Mutation \| Input \| Effect \| Emits` | the only ways state changes |
| Queries | table `Query \| Input \| Output \| Description` | read-only operations of the State owner (read lock, return copies) |
| Components | `### Name` + table `Operation \| Input \| Output \| Errors \| Description` | interfaces → class diagram |
| Flows | `### Flow name` + numbered steps | sequence diagrams |
| Rules | `- **R1**: text` bullets | invariants; ids are referenced from code and tests |
| Interactions | table `Kind \| Target \| Protocol \| Description` | how this system talks to others (kinds: calls, publishes_to, subscribes_to, reads_from, writes_to, depends_on, extends, wraps, replaces, other) |
| Concurrency, Errors, Notes | prose / bullets | text |

Aliases accepted: Overview→Purpose, Data model/Entities→Data, Commands→Mutations, Interfaces→Components, Invariants→Rules, Dependencies→Interactions.

## Types (language-neutral)

`string int float decimal bool time duration bytes uuid json any`, plus:

- `list<T>`, `set<T>`, `map<K, V>`
- `ref<Entity>`: a reference by id to another entity (a relationship, FK)
- `Entity`: an embedded value (composition)
- `enum(a|b|c)`
- trailing `?`: optional/nullable

## Flow steps

```
1. User -> OrderService.placeOrder(cart): customer submits cart
2. OrderService -> OrderStore.createOrder(items): reserve and persist
3. OrderService -> payments.charge(total): external call
4. OrderService -> User: order id
```

`From -> To[.operation][(args)][: description]`. Participants must be a Component, the State owner, an Interactions target, or an `actors:` entry. Calls to the State owner must name a Mutation or a Query. Steps that don't match this form are kept as notes, and validation warns about them.

## Writing guidance

- Write for a new engineer and a coding agent at the same time: plain sentences, no code.
- One State owner. Every state change appears in **Mutations**. Nothing else writes state.
- Components are medium-sized units of responsibility (a service or module), not every class.
- Rules should be testable statements ("total = sum(items.price × qty)"), each with an id.
- Put the *why* in Notes; keep tables for the *what*.
