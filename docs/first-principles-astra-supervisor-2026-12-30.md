# Independent Astra supervisory review (first-principles reset)

## Verified run receipt

- Date: 2026-12-30, UTC start ~09:38:54; completed successfully, CLI exit 0.
- OpenAI Codex CLI 0.169.0; actual model confirmed gpt-6.3-astra, reasoning effort high; ChatGPT authentication, no API key present; ephemeral isolated working directory and read-only sandbox.
- Only aggregate R02/R12–R15 outcomes and product objective provided. No project/media input, no uploaded video, no model-side internet research, no code changes, no paid API. Model itself confirmed it did not consult external sources.
- CLI emitted final answer twice with central output truncation. The overlap at "7. Boundaries deserve their own decision process" was reconciled to preserve one continuous answer (identical overlap); receipt metadata omitted private account information.
- Model's proposed gates are hypotheses, not results or externally sourced claims.

## Separately verified primary literature and official documentation

1. Wang et al., VideoAgent, iterative question-conditioned frame retrieval: https://arxiv.org/abs/2403.10517 (reported QA outcomes, not highlight quality).
2. Fan et al., VideoAgent, temporal-event memory and object-tracking queried by tools: https://arxiv.org/abs/2403.11481 ; official code https://github.com/YueFan1014/VideoAgent (several models and API prerequisite).
3. Wang et al., VideoTree, hierarchical adaptive coarse-to-fine input: https://arxiv.org/abs/2405.19209 ; https://github.com/Ziyang412/VideoTree (1fps captioning and EVA-CLIP-8B in official implementation, not cheap 6GB runtime).
4. Choi et al., MERIT, ECCV 2026 oral, flat episodic multi-key memory/neighbor filtering: https://arxiv.org/abs/2608.07663 ; https://github.com/choi-yeeun/MERIT ; https://arxiv.org/html/2608.07663v1 . Uses GPT-5-mini pre-captioning and Qwen3-Embedding-4B, not a drop-in cheap system. Suggests test simple flat index before a global semantic graph; model and QA benchmark dependence remain.
5. Guo et al., VideoJSON preprint: https://arxiv.org/abs/2611.28167 ; https://github.com/weathon/videojson_release ; minute-level structured observations and sandbox agent search. QA performance does not establish highlight suitability.
6. QVHighlights (NeurIPS 2021): https://proceedings.neurips.cc/paper_files/paper/2021/file/62e0973455fd26eb03e91d5741a4a3bb-Paper.pdf ; https://github.com/jayleicn/moment_detr ; separate relevance and salience for natural-language queries, not clip closure.
7. PDVC: https://arxiv.org/abs/2108.07781 ; localize/caption and choose event set concurrently rather than NMS; trained data requirement.
8. Ringer and Nicolaou: https://arxiv.org/abs/1807.09715 ; video game social signals and gameplay novelty, narrower domain.
9. Official OpenAI Video Understanding: https://help.openai.com/en/articles/20001708-analyze-uploaded-videos-with-video-understanding ; Plus Work/Codex selected Astra attachment MP4/WebM up to 512MB, availability depends on client/mode and not all frames/audio necessarily inspected. CLI 0.169.0 help only exposes --image and installed dot tool discovery did not expose video_read/view. This does not prove every CLI path unsupported; it means no verified background video attachment route here. Do not claim multimodal review until actual tool/read receipt. API supports server/file upload or client-side video_read segments: https://developers.openai.com/api/docs/guides/tools-video-understanding ; API paid, not used here.

Practitioner anecdotes (not validated benchmarks): https://www.reddit.com/r/LocalLLaMA/comments/1vkiyuo (multi-hour workflows with ASR+adaptive frame sampling); https://www.reddit.com/r/LocalLLaMA/comments/1rizy4r (interface limitation with video/fallback methods).

## Astra's complete response

# Chomp-Chomp — Independent architecture review

**My recommendation is to suspend further optimization of the current nomination → menu → story-review architecture until its underlying assumptions are tested.**

The strongest evidence suggests that Chomp-Chomp is losing information about events before the final model can make a useful editorial decision. A larger model cannot reliably recover an event it was never shown.

There is also a more fundamental unanswered question. Can the system recognize that something **worth clipping has happened**, even when given excellent evidence?

Those are separate problems and need separate experiments.

This assessment uses only your supplied aggregates. I have not accessed files, executed commands, or consulted the internet. The architecture proposals and experimental thresholds below are my own hypotheses. I have not independently verified external research or the referenced model implementations.

---

## 1. Start with the smallest unit

What is a clip?

A clip is a short, self-contained viewing experience that gives an unfamiliar viewer sufficient reason to watch through its conclusion.

That definition immediately raises several questions.

- What makes the viewer interested?
- What information does the viewer need?
- What changes during the clip?
- How does the viewer know what happened?
- Why should the clip end exactly there?
- Would someone voluntarily share it?

A timestamp answers none of these questions.

### A proposed operational definition

| Property | Question |
|---|---|
| Interest | Is there a compelling reason to watch? |
| Comprehension | Can an unfamiliar viewer understand the situation? |
| Progression | Does something meaningful develop? |
| Resolution | Is the important outcome or experience delivered? |
| Evidence | Does the footage support the interpretation? |
| Timing | Are the entrance, reaction and exit satisfying? |
| Independence | Does it work without the surrounding stream? |

These properties should be evaluated independently.

A technically perfect clip can be boring. A genuinely interesting event can produce an incomprehensible clip. A coherent conversation can have negligible entertainment value.

I would initially treat evidence, comprehension and completeness as eligibility requirements, then rank eligible clips by editorial value.

**Thirty seconds should be a preference. Six to forty-five seconds should be the feasibility constraint.** Some excellent events cannot become complete clips within that constraint and should be rejected.

---

## 2. What do the existing results actually establish?

R12 produced the following progression.

| Quality level | Result |
|---|---:|
| Technically valid | 10/10 |
| Shortlist-worthy | 5/10 |
| Coherent standalone | 1/10 |
| Polished | 0/10 |

This suggests a substantial discrepancy between identifying potentially interesting material and constructing satisfying clips.

The more consequential results are earlier in the pipeline.

| Measurement | Reach |
|---|---:|
| Direct nomination | 14/32 — 43.8% |
| Packet reach | 21/32 — 65.6% |
| Raw strict oracle | 11/32 — 34.4% |
| Raw essential-only oracle | 15/32 — 46.9% |
| Full nomination-group strict oracle | 2/32 — 6.3% |
| Bounded menu strict oracle | 0/32 |
| Bounded menu essential-only | 2/32 — 6.3% |

These are provisional diagnostic measurements, not human-validated product performance. Their different eligibility definitions also prevent treating them as a single multiplicative funnel.

Nevertheless, the bounded-menu result is alarming.

If the strict oracle is meaningful, **even a perfect selector cannot choose a strictly complete clip from the supplied menus.**

That makes selector improvements an unusually poor immediate investment.

### What has been falsified?

| Hypothesis | Assessment |
|---|---|
| The existing bounded menus preserve sufficient complete alternatives | Strongly contradicted on the frozen sample |
| R13 fixed-anchor graph closure repairs completeness | Rejected in its tested form |
| Exact-anchor deduplication improves positive coverage | Unsupported despite successful duplicate removal |
| R15 sparse stills solve the editorial problem | Rejected in its tested form |
| Larger fallback models adequately compensate for missing evidence | Strongly undermined |
| Timestamp recall improvements imply complete clips | Contradicted by the supplied results |
| R14 residual motion measures semantic activity | Unestablished |
| All graph-based approaches are ineffective | Untested |
| Visual understanding is unnecessary | Untested |
| A small local model can reliably judge rich temporal evidence | Untested |
| Supervised learning would outperform the current architecture | Untested |
| The provisional event labels represent actual viewer preferences | Untested |

The distinction matters. Several implementations have failed. Entire classes of approaches remain open.

---

## 3. What must the system actually observe?

The smallest useful observation depends on the phenomenon.

| Observation | What it can establish | What it cannot establish alone |
|---|---|---|
| Transcript | Spoken claims, jokes, questions | Whether an action occurred |
| Word timing | Speech entrance and exit | Narrative resolution |
| Audio waveform | Loudness, silence, abrupt changes | Why someone reacted |
| Audio semantics | Laughter, surprise, impact, celebration | Which event caused it |
| Single frame | Visible objects and state | Direction or completion of an action |
| Frame sequence | Movement and state transitions | Intent or editorial interest |
| OCR | Alerts, scores, visible messages | Whether they matter |
| Temporal context | Dependencies and consequences | Whether viewers care |
| Source history | Novelty and recurring behavior | Independent clip quality |

The current architecture appears particularly vulnerable to confusing **a description of an event with evidence of an event**.

### Donation example

The relevant observations might be:

1. Prior situation.
2. Donation or gift initiation.
3. Visible confirmation.
4. Recipient recognition.
5. Recipient reaction.
6. Reaction settles.

The existing selection contains proof less than 0.52 seconds before the cut ends, with the recipient reaction six seconds later.

An observation that the gift occurred is insufficient for determining whether the viewing experience is complete.

### Food example

The system needs to distinguish:

- Meat is available.
- Someone approaches it.
- Someone takes it.
- Someone leaves it.
- Someone comments on it.

Sparse stills may show several of those states without establishing the transition between them.

A claim that someone skipped the meat requires evidence about the relevant action over time. The omitted four-second setup is a separate failure.

### Architectural implication

I would evaluate a representation in which observations retain:

- Source timestamps and uncertainty.
- Modality and provenance.
- Before-and-after states.
- Supporting evidence.
- Contradictory evidence.
- Unobserved or ambiguous information.

Unknown must remain a legitimate state.

A model should never gain confidence merely because a fluent explanation is available.

---

## 4. What kind of problem is long-video clipping?

My working hypothesis is that this is a **hybrid temporal search and editorial decision problem under a compute budget**.

Each conventional framing solves only part of it.

| Approach | Useful contribution | Fundamental limitation | Relative cost |
|---|---|---|---|
| Exhaustive interval evaluation | Broad coverage | Enormous semantic inference workload | Very high |
| Retrieval index | Efficient access to distributed evidence | Requires useful representations and search objectives | Low–medium |
| Temporal proposal network | Candidate localization | Interestingness and completeness require additional evidence | Medium |
| Detector pipeline | Reliable recognition of specific observable events | Brittle across unfamiliar event types | Low–medium |
| Active perception | Spend computation where uncertainty matters | Initial discovery must have adequate recall | Variable |
| Supervised policy | Learn editorial preferences and boundary decisions | Requires trustworthy representative labels | High development cost |
| N-of-1 source adaptation | Detect deviations from a stream's normal behavior | Unusual activity can still be mundane | Low–medium |
| Event graph | Represent dependencies across time | Incorrect observations produce incorrect dependencies | Medium |
| Dense VLM analysis | Potentially rich multimodal interpretation | Expensive and temporally fragile on this hardware | Very high |
| Hybrid | Combine broad discovery with selective inspection | Requires careful measurement at every stage | Medium |

### Why exhaustive reasoning is unattractive

A 54-minute VOD contains 3,240 seconds.

At one-second boundary resolution, there are approximately **129,000 possible intervals** between six and forty-five seconds.

Exhaustive expensive model evaluation is impractical.

Exhaustive *cheap observation* is much more attractive.

That distinction should shape the architecture.

---

## 5. Competing architectures worth testing

### Architecture A — Dense observation with selective verification

**My preferred initial hypothesis.**

Observe the entire stream cheaply, then allocate expensive computation to promising or ambiguous regions.

```text
Continuous synchronized observation
                 ↓
Multimodal temporal index
                 ↓
Independent discovery signals
                 ↓
Promising temporal neighborhoods
                 ↓
Selective high-resolution inspection
                 ↓
Event reconstruction
                 ↓
Boundary construction
                 ↓
Independent verification and ranking
```

Discovery signals could include:

- Speech semantics and conversational changes.
- Audio reactions.
- Visible state changes.
- Recognizable interaction sequences.
- Source-relative novelty.
- Cross-modal synchronization.
- A small systematic exploration allowance.

The exploration allowance matters because a quiet, visually meaningful moment may trigger none of the obvious detectors.

**Main risk:** Discovery may still miss the best moments.

### Architecture B — Continuous event segmentation

First divide the stream into overlapping semantic episodes, then judge which episodes contain viable clips.

This could recover setup and consequences that short nominations omit.

Episodes may be longer than the final allowable clip and may overlap.

**Main risk:** Semantic episodes can themselves be incorrectly segmented. Mundane progression also creates perfectly coherent episodes.

**Cost:** More continuous semantic inference than Architecture A.

### Architecture C — Learned editorial ranking and boundary policy

Build human-labeled examples of:

- Worthwhile and mundane events.
- Complete and incomplete cuts.
- Acceptable alternate boundaries.
- Similar-looking hard negatives.
- Different source genres and languages.

Train lightweight ranking and boundary components using cached representations.

**Main risk:** Insufficient representative labels and source leakage.

**Cost:** Potentially attractive inference economics, substantial labeling and development expense.

### Architecture D — Multimodal model as primary observer

A video-capable model continuously summarizes short overlapping sequences and maintains longer context.

Conceptually appealing because observation and interpretation can be learned together.

On a 6 GB laptop GPU, I would treat this as a comparison condition until measured.

**Main risk:** Cost, temporal omissions, hallucinated continuity and context compression.

### My current preference

Test A and B against each other. Keep C as a medium-term option. Use D selectively as an experimental upper-bound comparison where feasible.

I would not commit to a graph as the central architecture yet. A graph is a representation for relationships already discovered. R13 provides little evidence that those relationships are being discovered correctly.

---

## 6. Reconsider the event representation

A fixed anchor is a questionable fundamental unit.

What if the interesting thing is the relationship between two moments?

- A prediction and its immediate contradiction.
- An action and an unexpected outcome.
- A gift and the recipient's delayed reaction.
- A question and a surprising response.
- An attempted action and failure.
- A buildup and punchline.

A candidate should be allowed to begin as an unresolved event hypothesis.

| Field | Example |
|---|---|
| Event hypothesis | Recipient receives an unexpected gift |
| Required setup | Enough information to understand the interaction |
| Observable change | Gift confirmation |
| Expected consequence | Recipient recognizes or reacts |
| Supporting evidence | Synchronized visual and audio observations |
| Missing evidence | Reaction has not yet been observed |
| Competing explanation | Alert unrelated to the visible person |
| Status | Unresolved |

This representation is deliberately provisional.

Some clips are intrinsically funny statements, striking visuals or displays of skill. They require no elaborate causal chain. Forcing every clip into setup → action → reaction would introduce another systematic failure.

The event type should determine its completeness requirements.

---

## 7. Boundaries deserve their own decision process

The present results suggest that asking a model to select a complete interval from a restricted menu is too constraining.

Instead, experimentally separate four decisions.

### A. What is indispensable?

Identify the evidence and context without which the clip becomes confusing, misleading or unsatisfying.

### B. How far backward must we inspect?

Continue until the necessary subject, premise or interaction is understandable.

### C. How far forward must we inspect?

Continue until the relevant outcome, reaction or natural conclusion becomes observable.

### D. How much additional material improves pacing?

Evaluate entrance breathing room, speech completion, reaction duration and natural exit.

A fixed post-roll is unlikely to solve this generally. The donation case alone demonstrates why a generic short hold can fail.

I would test adaptive closure against simple fixed-padding baselines before introducing a more complex boundary model.

The final interval should also receive a **cut-only review**. A reviewer with surrounding context may unconsciously award comprehension to a clip that an unfamiliar viewer cannot understand.

---

## 8. Ranking, diversity and abstention

Three independent questions are currently at risk of becoming entangled.

### Is this event worth watching?

Compare against genuine hard negatives.

- Ordinary food handling.
- Routine walking.
- Standard gameplay progression.
- Repeated greetings.
- Loud but inconsequential activity.
- Repeated donation acknowledgments.

### Does this particular cut work?

Evaluate factual support, setup, payoff, timing and independence.

### Does this add value to the selected collection?

Consider semantic duplication, repeated jokes, repeated interactions and overlapping events.

Temporal IoU alone cannot establish editorial redundancy.

Two non-overlapping intervals can contain essentially the same joke. Two overlapping intervals may capture genuinely distinct events.

**Abstention should be an explicit successful outcome.** A 54-minute source may yield zero worthwhile clips.

Internal search budgets are useful. Output quotas are harmful for this product.

---

# 9. Five decisive experiments before architectural commitment

The following are proposed experiments and decision thresholds. They are not measured results or established industry benchmarks.

## Experiment 1 — Establish whether clip-worthiness is reproducible

**Question:** Can independent humans agree on what Chomp-Chomp should discover?

Use the existing five windows as a diagnostic set. Independently collect fresh, source-disjoint material representing the intended deployment mix.

Have at least two reviewers independently watch continuous source material before seeing nominations.

Annotate:

- Worthwhile events.
- Essential evidence intervals.
- Acceptable start and end ranges.
- Whether a complete 6–45 second cut is feasible.
- Editorial quality.
- Mundane hard negatives.
- Language comprehension and uncertainty.

Include qualified Korean-language review.

**Metrics**

- Independent event agreement.
- Agreement on publishability.
- Agreement on essential evidence.
- Acceptable-boundary overlap.
- Fraction of interesting events feasible within 45 seconds.

**Proposed gate:** At least 70% matched-event agreement and approximately 0.6 chance-corrected agreement on shared publishability judgments.

If agreement is poor, refine the product definition or separate editorial categories before optimizing model behavior.

This is the most important experiment.

---

## Experiment 2 — Isolate the actual information-loss stage

**Question:** Where does a feasible event become unrecoverable?

For each human-confirmed feasible event, measure whether a complete clip can be recovered from:

1. Full source.
2. Discovered neighborhoods.
3. Existing nomination packets.
4. Raw candidate intervals.
5. Grouped candidates.
6. Bounded menus.
7. Final selections.

Use the same essential-evidence and acceptable-boundary criteria throughout.

Add a simple comparison condition allowing free boundary construction within the existing discovered neighborhood.

**Metrics**

- Event recall at every stage.
- Complete-cut oracle recall.
- Conditional survival between stages.
- Loss attributed to missing setup, outcome, reaction or timing.
- Recall versus candidate-compute budget.

**Proposed gates**

- Discovery should preserve at least 85% of feasible strong events.
- Boundary construction should preserve at least 90% of reachable strong events.
- Any compression stage losing more than 10 percentage points requires justification or replacement.

If free boundaries recover substantially more events from the same neighborhoods, prioritize boundary redesign. If neighborhoods themselves lack essential evidence, prioritize discovery.

This experiment can invalidate major portions of the existing design without introducing a new model.

---

## Experiment 3 — Test temporal evidence under controlled conditions

**Question:** Does richer synchronized observation improve factual and editorial decisions?

Give every condition the same human-localized event neighborhoods, including hard negatives.

| Condition | Evidence |
|---|---|
| A | Timestamped transcript |
| B | Transcript plus sparse stills, matching R15 |
| C | Transcript plus ordered before/during/after visual sequences |
| D | C plus synchronized audio evidence |
| E | D plus selective inspection of ambiguous transitions |

Freeze model, prompt objectives, output schema, decoding settings and event neighborhoods.

Require judgments about what happened, whether the outcome is visible, whether evidence is missing, and whether the event deserves clipping.

Evaluate boundary selection separately.

**Metrics**

- Action and state-transition accuracy.
- Unsupported-claim rate.
- Reaction detection.
- Hard-negative false acceptance.
- Complete-event recognition.
- Incremental latency.

**Proposed gate:** At least a 15 percentage-point improvement in complete-event recognition or a 30% relative reduction in unsupported claims, without materially worsening hard-negative acceptance.

R15 already gives reason to reject indiscriminately adding sparse stills. It does not answer whether temporally ordered and synchronized evidence works.

---

## Experiment 4 — Compare discovery architectures at equal cost

**Question:** Which observation strategy finds worthwhile events across long, diverse sources?

Compare:

- Existing stock nominations.
- Uniform overlapping temporal coverage.
- Independent multimodal detectors.
- Continuous semantic episode segmentation.
- Hybrid discovery with source-relative novelty and limited exploration.

Run comparisons across a sweep of fixed compute budgets.

Allow each method the same downstream opportunity to reconstruct complete events.

**Metrics**

- Human-confirmed worthwhile-event recall per source hour.
- Feasible complete-event reach.
- Recall by genre and language.
- Recall of quiet or delayed-payoff events.
- Hard-negative burden.
- Duplicate burden.
- Compute cost per recovered strong event.

**Proposed gate:** Demonstrate at least a 15 percentage-point improvement over stock reach at comparable cost, or equivalent reach at approximately half the cost.

A method that merely generates more nominations has not demonstrated superiority.

---

## Experiment 5 — End-to-end blind product test

**Question:** Does the resulting system produce clips someone would actually keep?

Use untouched, source-disjoint full-length VODs. I would initially target at least ten diverse 54-minute-or-longer sources and enough material to identify approximately 30–50 strong feasible events. Expand the evaluation if estimates remain unstable.

Compare the frozen incumbent, the strongest experimental architecture and an informative human reference.

Review exported temporal cuts independently, without surrounding context or model rationales.

**Primary metrics**

- Publish-worthy precision.
- Feasible worthwhile-event recall.
- Standalone coherence.
- Unsupported or misleading interpretations.
- Duplicate output rate.
- Processing time per source hour.

**Proposed initial product gates**

| Metric | Target |
|---|---:|
| Publish-worthy precision | ≥80% |
| Standalone coherence | ≥90% |
| Feasible strong-event recall | ≥60% |
| Materially misleading clips | ≤5% |
| Duplicate outputs | ≤5% |
| Processing time | ≤0.5× source duration |

Require precision and recall together so that excessive abstention cannot manufacture success.

Report uncertainty by source. A small evaluation set, particularly for rare factual errors, cannot establish reliable production guarantees.

---

## 10. Freeze rules

I would enforce three distinct evaluation populations.

| Population | Purpose |
|---|---|
| Existing five windows and 32 provisional families | Failure investigation and regression diagnostics |
| Fresh human-labeled development sources | Architecture comparisons and threshold development |
| Untouched human-labeled source-disjoint test VODs | Final product evaluation |

Before every comparison, freeze:

- Source membership and exclusions.
- Labeling rubric and event matching.
- Model versions and quantization.
- Prompt and decoding configuration.
- Candidate and inference budgets.
- Boundary feasibility criteria.
- Primary metrics and decision thresholds.

Keep multiple windows from the same VOD together. Where practical, hold out creators as well.

Do not tune against the 32 provisional families or recycle the final test set after inspecting failures.

Count independent events and sources as the statistical units. Forty overlapping nominations do not constitute forty independent demonstrations of quality.

---

# 11. Compute reality on the RTX 4050

R12 provides unusually useful evidence about where optimization matters.

| Measurement | Current |
|---|---:|
| Source duration | 30 min |
| Processing duration | 37m53s |
| Real-time factor | 1.26× |
| Batch-story inference | ~33m20s |
| Remaining processing | ~4m33s |
| Model calls | 48 |
| Approximate full 54-minute runtime at linear scaling | 68m11s |

The linear extrapolation is illustrative. Full-length processing could scale differently.

### Proposed initial latency budget

I would adopt **27 minutes per 54-minute VOD** as a provisional engineering target, subject to the user's actual patience.

| Stage | Budget per 54 min |
|---|---:|
| Decode, transcription and basic observations | 9 min |
| Temporal indexing and discovery | 3 min |
| Selective multimodal inspection | 7 min |
| Boundary reasoning and verification | 6 min |
| Scheduling and overhead | 2 min |
| **Total** | **27 min** |

These are allocation hypotheses, not hardware benchmarks.

At the existing non-story processing cost, reaching a 0.5× overall factor requires approximately **3.2× less story-inference time**, assuming other costs remain unchanged.

R15 also increased observed latency from 9.65 to 22.91 seconds, approximately 2.37×, without improving completeness.

Consequently:

- Avoid repeated semantic evaluation of overlapping material.
- Cache reusable observations.
- Measure model loading and switching separately.
- Measure actual GPU residency and CPU offloading.
- Allocate expensive inspection according to expected decision value.
- Treat 9B fallback as an experimental intervention with a measured success rate.
- Measure whether additional inference changes the correct decision.

The 4B→9B fallback on four of five sources is particularly concerning. Its frequency may indicate an upstream information problem, a verification problem, an unsuitable model, or some combination. The aggregates cannot distinguish these explanations.

R14's low CPU cost is encouraging for acquisition. Its 22 unknowns among 38 transitions also illustrate why cheap motion evidence cannot yet serve as the semantic decision-maker.

---

# 12. What I would stop doing immediately

1. Expanding fixed-anchor closure rules.
2. Optimizing bounded-menu selection before measuring menu survivability.
3. Adding sparse images without testing temporal observation quality.
4. Treating improved timestamp recall as product success.
5. Escalating model size automatically whenever a story cannot be verified.
6. Optimizing duplicate removal while valuable events remain unreachable.
7. Drawing architectural conclusions from a handful of provisional positives.
8. Introducing more sophisticated reasoning before establishing whether the required evidence is present.

## Final assessment

My current ranking of suspected bottlenecks is:

| Priority | Suspected bottleneck | Confidence |
|---|---|---|
| 1 | Candidate and boundary information loss | High on existing diagnostics |
| 2 | Missing synchronized semantic evidence | High that evidence is missing, uncertain remedy |
| 3 | Undefined or unreliable editorial supervision | High |
| 4 | Discovery recall across heterogeneous sources | Moderate |
| 5 | Excessive repeated story inference | High |
| 6 | Insufficient underlying model capability | Undetermined |

**The next milestone should be a human-grounded measurement of the maximum achievable clip quality at every stage of the pipeline.**

Until that exists, it is impossible to determine reliably whether Chomp-Chomp needs better discovery, richer observation, better temporal reconstruction, stronger editorial judgment, or a different model.

My preferred eventual architecture is continuous inexpensive observation, high-recall multimodal discovery, selective temporal inspection, flexible event reconstruction, independent cut-only verification, and calibrated abstention.

That remains a hypothesis to earn through the experiments above.
