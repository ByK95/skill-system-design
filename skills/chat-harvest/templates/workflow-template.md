---
name: my-workflow
summary: One sentence: what this workflow produces, from what.
tags: [tag-a, tag-b]
sources: []
related: []
---

# My workflow

## Purpose

Why this workflow exists and what result it reliably produces. Two or three sentences, no tool names.

## When to use

- Use when …
- Don't use when … (point to the better option)

## Inputs

| Name | Type | Required | Description |
|---|---|---|---|
| request | text | yes | What the requester wants, in their words |

## Outputs

| Name | Type | Description |
|---|---|---|
| result | document | What is handed back at the end |

## Roles

| Role | Responsibility |
|---|---|
| Requester | States the goal, answers questions, approves the result |
| Agent | Does the work in the steps assigned to it |

## Capabilities

Abstract abilities the steps need. Name what is needed, never which product provides it.

| Capability | Description | Contract |
|---|---|---|
| ask-requester | Put a question to the requester and wait for the answer | question -> answer |

## Steps

### S1 Clarify the goal
- Actor: Agent
- Uses: ask-requester
- In: request
- Out: goal
- Do: Restate the request as a goal with a clear finish line. Ask only what changes the result.
- Done when: The requester confirms the goal, or nothing is left to ask.
- On failure: ask
- Next: S2

### S2 Produce the result
- Actor: Agent
- In: goal
- Out: result
- Do: …
- Done when: Every check below passes.
- On failure: retry S2
- Next: end

## Decisions

| Id | Question | Options | Default | Why |
|---|---|---|---|---|
| D1 | … | a / b | a | … |

## Rules

- **R1**: An invariant every run must keep.

## Checks

- **C1**: An observable fact that proves the result is right.

## Pitfalls

| Seen | Cause | Avoid by |
|---|---|---|
| What went wrong in the source history | Why | What the steps now do instead |

## Example

A short run with made-up values, step by step.

## Bindings

Optional. One H3 per environment: how each capability is provided there. Only this section may name tools.

### example-environment

| Capability | Binding |
|---|---|
| ask-requester | chat message |

## Provenance

Where this was harvested from (history ids and dates; no personal data).

## Notes

Open questions and assumptions.
