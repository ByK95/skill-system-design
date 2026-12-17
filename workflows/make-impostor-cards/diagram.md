# make-impostor-cards — diagram

> Replace distant scenery meshes with baked billboard impostor cards, checked against the real mesh and adopted only where the cost model says it pays off.

Generated from [workflow.md](workflow.md) by `harvest.py save`; do not edit by hand.

## Flow

Lanes are roles; dashed arrows are failure paths.

```mermaid
flowchart TD
  start((start))
  subgraph lane_Agent["Agent"]
    S1["S1 · Analyse the reference"]
    S3["S3 · Build the baker"]
    S4["S4 · Build the card material"]
    S5["S5 · Compare with the real mesh"]
    S6["S6 · Fix shading and shadow"]
    S7["S7 · Smooth view transitions"]
    S8["S8 · Estimate the cost"]
    S10["S10 · Document"]
  end
  subgraph lane_Requester["Requester"]
    S2["S2 · Agree the tool and answer assumptions"]
    S9["S9 · Apply to the scene"]
  end
  done((end))
  start --> S1
  S1 --> S2
  S2 --> S3
  S3 --> S4
  S3 -.->|on failure| S3
  S4 --> S5
  S4 -.->|on failure| S4
  S5 --> S6
  S6 --> S7
  S6 -.->|on failure| S5
  S7 --> S8
  S8 --> S9
  S9 --> S10
  S9 -.->|on failure| S6
  S10 --> done
```

## Data passed between steps

| Step | Actor | In | Out | Uses |
|---|---|---|---|---|
| S1 Analyse the reference | Agent | reference | analysis | media-inspector |
| S2 Agree the tool and answer assumptions | Requester | analysis | go-ahead | ask-requester |
| S3 Build the baker | Agent | go-ahead | baker | view-capture, asset-builder |
| S4 Build the card material | Agent | baker | impostor | asset-builder |
| S5 Compare with the real mesh | Agent | impostor | comparison | test-scene, screenshot-camera, image-metrics |
| S6 Fix shading and shadow | Agent | comparison | impostor | asset-builder, test-scene, screenshot-camera |
| S7 Smooth view transitions | Agent | impostor, comparison | impostor | image-metrics |
| S8 Estimate the cost | Agent | impostor, constraints | cost-estimate |  |
| S9 Apply to the scene | Requester | cost-estimate, comparison | scene-change | distance-switch, test-scene, ask-requester |
| S10 Document | Agent | impostor, comparison, cost-estimate, scene-change | docs | doc-store |

## Capabilities and bindings

| Capability | Steps |
|---|---|
| ask-requester | S2, S9 |
| media-inspector | S1 |
| view-capture | S3 |
| asset-builder | S3, S4, S6 |
| test-scene | S5, S6, S9 |
| screenshot-camera | S5, S6 |
| image-metrics | S5, S7 |
| distance-switch | S9 |
| doc-store | S10 |
