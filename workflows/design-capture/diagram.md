# design-capture — diagram

> Turn an idea discussed in conversation into a reviewed, versioned, technology-neutral system design, with reference implementations kept as samples.

Generated from [workflow.md](workflow.md) by `harvest.py save`; do not edit by hand.

## Flow

Lanes are roles; dashed arrows are failure paths.

```mermaid
flowchart TD
  start((start))
  subgraph lane_Agent["Agent"]
    S1["S1 · Look for existing work"]
    S2["S2 · Draft the design"]
    S3["S3 · Challenge the draft"]
    S4["S4 · Validate"]
    S5["S5 · Publish for review"]
    S7["S7 · Keep reference implementations"]
  end
  subgraph lane_Requester["Requester"]
    S6["S6 · Record the version"]
  end
  done((end))
  start --> S1
  S1 --> S2
  S2 --> S3
  S3 -->|the requester changes scope or disagrees| S2
  S3 --> S4
  S4 --> S5
  S4 -.->|on failure| S2
  S5 --> S6
  S6 -->|changes are requested| S2
  S6 -->|code exists for this design| S7
  S6 --> done
  S7 --> done
```

## Data passed between steps

| Step | Actor | In | Out | Uses |
|---|---|---|---|---|
| S1 Look for existing work | Agent | idea | prior-designs | searchable-catalog |
| S2 Draft the design | Agent | idea, prior-designs, existing-code, requester-feedback | draft |  |
| S3 Challenge the draft | Agent | draft | requester-feedback | ask-requester |
| S4 Validate | Agent | draft | valid-draft | design-validator |
| S5 Publish for review | Agent | valid-draft | design, diagrams | versioned-store, diagram-renderer, searchable-catalog |
| S6 Record the version | Requester | design, diagrams | version | versioned-store |
| S7 Keep reference implementations | Agent | version, existing-code | sample | sample-store |

## Capabilities and bindings

| Capability | Steps | agent-with-git-repo | team-wiki |
|---|---|---|---|
| ask-requester | S3 | chat question to the user | comment thread on the page |
| searchable-catalog | S1, S5 | system-design skill: `sysdb.py search` (samples, skills, and designs in the repo) | wiki search with page labels |
| design-validator | S4 | system-spec skill: `spec.py validate` | reviewer checklist on the page template |
| diagram-renderer | S5 | `spec.py save` writes Mermaid `diagrams.md`, rendered by GitHub | whiteboard embedded in the page |
| versioned-store | S5, S6 | `designs/<name>/` in a git repo; version = commit + push | wiki page history; version = published page |
| sample-store | S7 | `sysdb.py sample add --design <name>` into the shared database | code archive folder linked from the page |
