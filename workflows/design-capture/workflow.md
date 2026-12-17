---
name: design-capture
summary: Turn an idea discussed in conversation into a reviewed, versioned, technology-neutral system design, with reference implementations kept as samples.
tags: [design, review, versioning]
sources: [claude-code:a4fc8cee 2026-12-16]
related: []
---

# Design capture

## Purpose

Ideas for systems come up in conversation and get lost, or get written down tied to one stack. This workflow turns an idea into a design that anyone can review, find again later and implement in any technology. Any working code made for it is kept beside the design as a reference sample, not as the design itself.

## When to use

- Use when someone describes a system they want, such as a store, a pipeline or a service, and expects to build it or reuse it later.
- Use when an existing implementation should be documented as a design that other implementations can follow.
- Don't use for one-off scripts or for questions that need no lasting record. Answer those directly.

## Inputs

| Name | Type | Required | Description |
|---|---|---|---|
| idea | text | yes | The requester's description of the system, in their words |
| existing-code | file | no | Code that already implements part of it |

## Outputs

| Name | Type | Description |
|---|---|---|
| design | document | The approved design: data, single state owner, changes, components, flows, rules |
| diagrams | document | Data, structure and flow views generated from the design |
| version | record | The recorded version of the approved design |
| sample | record | Reference implementation linked to the design version it follows |

## Roles

| Role | Responsibility |
|---|---|
| Requester | Owns the idea, answers questions, accepts or changes scope, approves versions |
| Agent | Searches, drafts, challenges, validates and publishes; never approves its own work |

## Capabilities

| Capability | Description | Contract |
|---|---|---|
| ask-requester | Put a question or a proposal to the requester and wait | question -> answer |
| searchable-catalog | Find earlier designs and implementations by words, tags and links | words -> matching entries |
| design-validator | Check a design against the design format: completeness, references, single owner | design -> errors, warnings |
| diagram-renderer | Produce views (tables, structure, flows) from the design text | design -> diagrams |
| versioned-store | Keep documents with history; a version is recorded only on request | document -> version |
| sample-store | Keep code linked to a design and flag it when the design moves on | files, design version -> sample |

## Steps

### S1 Look for existing work
- Actor: Agent
- Uses: searchable-catalog
- In: idea
- Out: prior-designs
- Do: Search for designs and implementations that overlap the idea. If one fits, propose extending it instead of starting a new one.
- Done when: Overlapping entries are listed, or the search found none.
- Next: S2

### S2 Draft the design
- Actor: Agent
- In: idea, prior-designs, existing-code, requester-feedback
- Out: draft
- Do: Write the design in the design format. Cover the data, the one owner of mutable state, every change as a named mutation, the reads, components as interfaces, the main flows, and numbered rules.
  Describe behaviour, not products: no storage engines, languages or file mechanisms. When there is existing code, describe what it does and list how it departs from the design format in Notes.
- Done when: Every part of the idea maps to a section of the draft.
- Next: S3

### S3 Challenge the draft
- Actor: Agent
- Uses: ask-requester
- In: draft
- Out: requester-feedback
- Do: Show the draft's limits and trade-offs plainly: failure cases, scale limits, what it leaves out. Ask only the questions whose answers change the design, such as who uses it (one person or a team) and what must survive a crash.
- Done when: The requester has agreed or disagreed with each point.
- On failure: ask
- Next: if the requester changes scope or disagrees -> S2; S4

### S4 Validate
- Actor: Agent
- Uses: design-validator
- In: draft
- Out: valid-draft
- Do: Run the validator. Fix every error, and every warning unless there is a stated reason to keep it.
- Done when: Zero errors.
- On failure: goto S2
- Next: S5

### S5 Publish for review
- Actor: Agent
- Uses: versioned-store, diagram-renderer, searchable-catalog
- In: valid-draft
- Out: design, diagrams
- Do: Put the design where the requester can read it. Generate the diagrams next to it and make sure a search finds it. Don't record a version yet.
- Done when: The requester can open both the design and its diagrams without extra setup.
- On failure: ask
- Next: S6

### S6 Record the version
- Actor: Requester
- Uses: versioned-store
- In: design, diagrams
- Out: version
- Do: The requester reviews the design and either asks for changes or asks for a version to be recorded. The Agent records it only on that explicit request, with one version per design change.
- Done when: The version exists and matches the reviewed text.
- On failure: ask
- Next: if changes are requested -> S2; if code exists for this design -> S7; end

### S7 Keep reference implementations
- Actor: Agent
- Uses: sample-store
- In: version, existing-code
- Out: sample
- Do: Store the implementation as a sample linked to the design version it follows. Leave out generated, binary and secret files.
- Done when: The sample is listed under the design and is not marked stale.
- Next: end

## Decisions

| Id | Question | Options | Default | Why |
|---|---|---|---|---|
| D1 | Where do designs live? | versioned-store / sample-store | versioned-store | Reviewers see them rendered, with history; code is only a sample of one way to build it |
| D2 | Versions and migrations for design changes? | migrate / regenerate-or-fail | regenerate-or-fail for single-person work | A single owner gains nothing from migrations; failing loudly is cheaper |
| D3 | When is a version recorded? | every save / on approval | on approval | Drafts churn; a version should mean someone reviewed it |

## Rules

- **R1**: Outside the Bindings section, the design names no product, language or file mechanism.
- **R2**: Every design has exactly one owner of mutable state, and every change goes through it as a named mutation.
- **R3**: The Agent never records a version without the requester's explicit request.
- **R4**: A change of mind from the requester changes the design text. It is not only discussed.
- **R5**: Secrets and personal data never enter a design, a diagram or a sample.

## Checks

- **C1**: The validator reports zero errors on the recorded version.
- **C2**: Each flow in the design shows up as a diagram.
- **C3**: A catalog search for a phrase from the Purpose finds the design.
- **C4**: The recorded version is byte-for-byte the text the requester reviewed.

## Pitfalls

| Seen | Cause | Avoid by |
|---|---|---|
| Requester could not open the review page | It depended on a relative link and an online script | S5 publishes where the requester already reads, with diagrams that render there |
| Design tied to one mechanism (links between files) | The idea was written in the words of one implementation | S2 describes behaviour; R1 is enforced at S4 |
| Proposed versioning and migrations that weren't wanted | The draft assumed a team setting | S3 asks who uses the system before adding lifecycle machinery |
| Recording the first version failed | No write access to the versioned store | Check access before S6; if it is missing, ask the requester |

## Example

1. Idea: "a persistent key-value store with transactional changes".
2. S1 finds nothing that overlaps.
3. S2 drafts the data, the single owner (Engine), the mutations Begin, Put, Commit and Rollback, the flows and the rules.
4. In S3 the requester adds "keep snapshots, and restore from the closest one after corruption". Back to S2, which adds the snapshot rules.
5. S4 finds zero errors. S5 publishes the design. In S6 the requester asks for a version.
6. No code exists yet, so the run ends.

## Bindings

### agent-with-git-repo

| Capability | Binding |
|---|---|
| ask-requester | chat question to the user |
| searchable-catalog | system-design skill: `sysdb.py search` (samples, skills, and designs in the repo) |
| design-validator | system-spec skill: `spec.py validate` |
| diagram-renderer | `spec.py save` writes Mermaid `diagrams.md`, rendered by GitHub |
| versioned-store | `designs/<name>/` in a git repo; version = commit + push |
| sample-store | `sysdb.py sample add --design <name>` into the shared database |

### team-wiki

| Capability | Binding |
|---|---|
| ask-requester | comment thread on the page |
| searchable-catalog | wiki search with page labels |
| design-validator | reviewer checklist on the page template |
| diagram-renderer | whiteboard embedded in the page |
| versioned-store | wiki page history; version = published page |
| sample-store | code archive folder linked from the page |

## Provenance

Harvested from one Claude Code session (a4fc8cee, 2026-12-16) that designed a key-value store and a block compiler.

## Notes

- S7 is optional. Most runs end at S6, before any code exists.
- The design format is the system-spec format. Any format with the same sections works.
