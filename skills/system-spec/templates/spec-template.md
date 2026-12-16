---
name: <Name>
summary: <one line: what it does and for whom>
tags: [domain, capability]
actors: [User]
---

# <Name>

> <same one-line summary>

## Purpose

<2–5 sentences: the problem, the boundaries (what it does NOT do), who uses it.>

## Data

### <Entity>

<Optional sentence about the entity.>

| Field | Type | Required | Default | Description |
|---|---|---|---|---|
| id | uuid | yes | | Identifier |
| <field> | <type> | <yes/no> | <default> | <meaning> |

## State

Owner: <StoreName>

| Field | Type | Description |
|---|---|---|
| <collection> | map<uuid, <Entity>> | <what it holds> |

## Mutations

The only ways State changes. Each one is atomic.

| Mutation | Input | Effect | Emits |
|---|---|---|---|
| <verbNoun> | <field: type, ...> | <what changes, which rules apply> | <EventName> |

## Queries

Read-only operations of the State owner.

| Query | Input | Output | Description |
|---|---|---|---|
| <getX> | <id: uuid> | <Entity?> | <what it returns> |

## Components

### <ComponentName>

<Responsibility in one or two sentences.>

| Operation | Input | Output | Errors | Description |
|---|---|---|---|---|
| <op> | <field: type> | <type> | <ErrorName> | <behaviour> |

## Flows

### <Flow name>

1. User -> <ComponentName>.<op>(<args>): <what is requested>
2. <ComponentName> -> <StoreName>.<verbNoun>(<args>): <state change>
3. <ComponentName> -> User: <what is returned>

## Rules

- **R1**: <invariant or core business rule, testable>

## Interactions

| Kind | Target | Protocol | Description |
|---|---|---|---|
| calls | <other-system> | http | <contract: what flows, sync/async, guarantees> |

## Concurrency

<Who may call concurrently; what must be serialized; ordering guarantees.>

## Errors

- <ErrorName>: <when it happens, what the caller should do>

## Notes

<Design decisions, trade-offs, open questions.>
