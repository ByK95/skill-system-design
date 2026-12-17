# Workflow format

A workflow is a Markdown file that someone with no access to the original chat, tools or stack can follow, whether that is a person, another agent, or a script. It describes what happens and who does it. How the work is done somewhere specific goes only in `## Bindings`.

Start from `harvest.py template <name>`. Sections are H2, in any order, matched by name without regard to case (aliases are in brackets).

| Section | Required | Content |
|---|---|---|
| front matter | yes | `name`, `summary`; optional `tags: [..]`, `sources: [..]` (history ids), `related: [..]` (designs or workflows it builds on; `save` checks they exist) |
| Purpose [Goal, Overview] | yes | Why it exists and what it reliably produces |
| When to use [Trigger] | | When to use it and when not to |
| Inputs | yes | Table: Name, Type, Required, Description |
| Outputs [Deliverables] | yes | Table: Name, Type, Description. Each output must be some step's `Out` |
| Roles [Actors] | | Table: Role, Responsibility. Use roles, not people or products: Requester, Agent, Reviewer, Operator… |
| Capabilities | | Table: Capability, Description, Contract. Abstract abilities such as `versioned-store`, `full-text-index` or `ask-requester` |
| Steps [Procedure] | yes | One H3 per step, `### S1 Name`, written as the bullets below |
| Decisions | | Table: Id, Question, Options, Default, Why. The choices a runner must make, with the default the history settled on |
| Rules [Invariants, Constraints] | | `- **R1**: …`. Must hold in every run |
| Checks [Acceptance] | | `- **C1**: …`. Observable facts that prove the output is right |
| Pitfalls [Lessons] | | Table: Seen, Cause, Avoid by. Failures in the source history and the step that now prevents each one |
| Example | | A short run with made-up values |
| Bindings | | One H3 per environment, each a table: Capability, Binding. This is the only place for tools, products, languages, commands and paths |
| Provenance [Sources] | | Session ids, dates, export names. No personal data |
| Notes | | Assumptions and open questions |

## Steps

```markdown
### S3 Review the draft
- Actor: Reviewer                 # must be a Role (when Roles exists)
- Uses: ask-requester, diff-view  # must be Capabilities (when Capabilities exists)
- In: draft                       # workflow Inputs or some step's Out
- Out: review-notes, approval
- Do: What to do, in imperative prose. More lines may follow,
  indented as part of Do.
- Done when: The finish condition for this step.
- On failure: ask | stop | retry S3 | goto S1
- Next: if approval is given -> S4; if changes are asked -> S2; end
```

- **Next.** If it is omitted, the step falls through to the next one; the last step ends the workflow. Items are separated by `;`. Each item is `S4`, `end`, `if <condition> -> S4`, or `S4 when <condition>`.
- **Diagram.** It draws each role as a lane. `Next` edges are solid; `On failure` targets are dashed.

## Staying technology-neutral

`validate` reports a `leak` when the neutral sections contain any of these:

- product, language or platform names, such as git, Python, Slack, Docker, an LLM vendor, a game engine or an OS;
- file names with code extensions;
- code spans that look like commands or paths.

Rewrite a leak as a capability or a plain verb:

| Leak | Neutral form |
|---|---|
| "commit and push to GitHub" | "record a new version in the `versioned-store`" |
| "run `pytest`" | "run the automated checks (`check-runner`)" |
| "store it in SQLite with FTS5" | "add it to the `searchable-catalog`" |
| "post in #team Slack" | "notify the team (`team-channel`)" |
| "ask Claude to …" | "the Agent …" |

Then put the concrete tool under `## Bindings` → `### <environment>`. A new environment only adds a Bindings table; the steps don't change.

Types in Inputs and Outputs are plain words: text, document, list, table, decision, file, record, approval, or a name defined elsewhere in the workflow.

## Workflow or system design?

Harvest into a **workflow** when the history shows a process that people or agents follow: ordered steps, hand-offs, decisions and checks.

Harvest into a **system design** (the system-spec format) when the history built or described a running system: data, state, mutations, components. The history may hold both. Then write both, and list the design in the workflow's `related`.
