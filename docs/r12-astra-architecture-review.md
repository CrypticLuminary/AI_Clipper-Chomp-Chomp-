# R12 independent architecture review

## Verified CLI receipt

- model: gpt-6.3-astra
- provider: openai
- approval: never
- sandbox: read-only
- reasoning effort: high
- tokens used: 21,735 (20,322 input, 1,413 output)
- Auth mode: ChatGPT subscription (verified by local CLI receipt).
- Settings: ephemeral, ignore-user-config, isolated read-only empty working directory, no tools or private inputs requested.
- Source: aggregates furnished by project supervisor; AI provisional labels, not gold.

## Astra response

# Chomp-Chomp R12 architecture review

**Recommendation:** Test a bounded, multimodal event graph that constructs complete candidate intervals before nomination. Keep the existing ranker frozen and make no additional VLM calls.

## What the results establish

R11 and R12 both show that exact-anchor grouping can reduce duplication without improving measured selection. In R12, duplicate IoU pairs fell from six to zero, while Korean hard negatives increased from one to two and overall negatives fell from six to five. That is insufficient evidence of a general precision improvement.

R12 exposes four distinct constraints.

| Constraint | Measured evidence | Interpretation |
|---|---|---|
| Evidence retrieval | Direct reach 14/32, packet reach 21/32 | Some reference events have nearby evidence without direct temporal coverage. |
| Proposal allocation | Full-group strict oracle 2/32, unrestricted raw oracle 11/32 | Much of the available strict coverage lies outside nominated groups. |
| Boundary tolerance | Raw strict 11/32, essential-only 15/32 | Relaxing the boundary requirement recovers four families. |
| Editorial completeness | Strict preferred/menu 0/32, essential-only 2/32 | Presented candidates rarely satisfy the provisional reference requirements. |

These measurements **do not establish a single causal bottleneck**. The oracle gap implicates allocation as a hypothesis, but oracle access also changes the candidate universe. Strict matching may penalize editorially acceptable alternatives. Packet reach does not establish that sufficient evidence exists to reconstruct a coherent clip.

Five sources and AI-provisional references cannot establish generalization. The 32 families are clustered observations, and the 35 variants are not independent samples. TRINITY provides no persuasive evidence for learned ranking superiority, given the overlapping uncertainty and proxy task.

The prior runtime makes additional inference particularly unattractive. The 9B model consumed 70.8% of wall time, with limited downstream editorial yield.

## One intervention — bounded multimodal event graph

Represent each event as a **core with alternative contextual boundaries**, replacing the assumption that an exact anchor identifies the editorial unit.

1. **Build a temporal index.** Merge timestamped ASR utterances, pauses, audio activity changes, and visual transitions into ordered atomic intervals. Preserve modality, confidence, timestamps, and observation IDs. Missing observations remain unknown.
2. **Construct event cores.** Seed cores from existing proposal anchors. Connect neighboring intervals supported by speech continuation, sustained visual activity, or uninterrupted audio activity. Retain parallel hypotheses where modalities disagree. Avoid unrestricted transitive merging.
3. **Recover boundaries.** Search backward for a plausible beginning and forward for closure. Consider utterance completion, preceding setup, activity onset, silence, and visual stabilization. Retain up to three plausible starts and ends within a preregistered horizon, yielding at most nine interval combinations per core.
4. **Nominate events.** Collapse equivalent cores using shared evidence and temporal containment. Inherit the strongest existing proposal rank. Choose the shortest interval satisfying structural continuity and closure requirements, retaining alternatives within the existing menu budget. Abstain when no defensible interval exists.

With \(N\) observations, \(P\) proposals, and a fixed neighborhood cap \(K\), construction costs approximately \(O(N\log N+P\log N+PK)\), with linear storage under fixed caps. Use indexed sweeps for overlap handling.

**Invariants:** Every boundary has traceable evidence. Every candidate contains its core, respects source and duration limits, and carries unresolved-context flags. No fabricated context, forced completion, or quota padding.

Expected failure cases include long callbacks, overlapping conversations, continuous music, rapid montage, unreliable ASR, and events whose significance depends on distant context. Structural closure cannot guarantee editorial value.

An alternative is a learned temporal proposal network with explicit onset, payoff, and closure predictions. I would defer it until independently annotated data can support training and evaluation across domains. The graph is cheaper and exposes which assumptions fail.

## Bounded, label-blind evaluation

Use the five R12 sources exclusively for development. Reserve **10 fresh, source-disjoint windows totaling approximately 60 minutes**, covering varied languages, speech density, and visual activity. Include Korean material. Treat this as a pilot.

Before accessing test labels, freeze graph rules, duration limits, neighborhood caps, matching tolerances, ranker, menu size, duplicate definition, negative categories, and acceptance gates. Run stock and graph pipelines on identical cached observations. Include a fixed-anchor replay to distinguish boundary reconstruction gains from changed allocation.

Two independent human editors should annotate worthwhile event families, indispensable content, acceptable boundary ranges, and exclusion reasons before seeing outputs. Adjudicate disagreements, retain uncertainty, and report agreement. Separately blind-review randomized outputs for completeness, standalone intelligibility, and shortlist worthiness.

### Proposed acceptance gates

- **Coverage:** Improve human-reference strict raw reach by at least five percentage points and strict menu reach by at least five points, without reducing essential-only reach.
- **Quality:** Increase complete, shortlist-worthy selections at matched source budgets. Report playable drafts and campaign readiness separately.
- **Safety and diversity:** No increase in overall or Korean hard-negative counts, duplicate pairs, or negative rates. Report actual nomination counts and abstentions.
- **Compute:** At most eight nominations per source, unchanged menu capacity, zero additional VLM calls, and at most 5% additional end-to-end wall time.

Report direct, packet, raw-oracle, nominated-group-oracle, menu, preferred, and actual editorial outcomes separately. Use paired source-level differences and uncertainty intervals. Eight nominations are opportunities for review, never a final-clip quota.

## Falsification

Reject the boundary-reconstruction hypothesis if fixed-anchor replay fails to improve human-judged completeness despite adequate local evidence. If raw reach improves while menu reach remains flat, prioritize allocation next. If strict matching improves without blinded editorial improvement, reconsider the metric.

Abstain from a deployment recommendation if human disagreement, sparse positive events, or source-level uncertainty prevents distinguishing useful gains from regression.

