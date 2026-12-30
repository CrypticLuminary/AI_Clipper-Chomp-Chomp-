# Chomp-Chomp architecture review: Astra high and independent public research

**Decision: prototype event-first dialogue nomination and closure evidence before
another larger judge or new dense visual model.** Keep stock production behavior
until controlled evidence justifies a change. This is a research proposal, not a
new architecture already implemented or a claimed performance gain.

## Verified research execution

Two actual Codex CLI 0.169.0 sessions completed successfully using
`gpt-6.3-astra`, **high reasoning effort**, OpenAI provider, read-only sandbox,
approval never, ephemeral fresh directories. Xhigh support for this specific
model was not verified and was not attempted. Pass 1 received only the approved
aggregate measurements and supplied public-source descriptions (no web/shell
activity markers). Pass 2 enabled native public web search, independently
challenged the assumptions, reported six queries/eight primary pages, and
the CLI receipt recorded 26 web activity markers and zero shell markers.
No raw media, transcripts, credentials, project-directory files, external
paid API calls or local model session were used in these Astra turns.

Reviewed original final answers and sanitized receipts (not raw CLI logs) are
retained locally in ignored `outputs/astra-architecture-2026-12-29`:
`astra-high-aggregate.md` SHA-256
`05ddc6b0748d4c58dde6a922eccf4413d3058a3cbe206fbef44f5ffb5da9732a`,
`astra-high-public-search.md` SHA-256
`badd416d1084ffe80096e399841bb89a24f40221962f8952f417c2d14c1aa4fa`.
The following consolidates their recommendations, independent source checks,
and supervisor caveats.

## Why current performance is slow and editorial quality is weak

The ordinary 54-minute 4K ~17 GiB run required 47m12s (2,832s). ASR consumed
125.788s, visual scan 192s, render 92.6s: **410.388 seconds** before the
remaining reasoning/overhead. The reasoning deadline was 2,400s, not a
separately established exact elapsed time; the remaining ~2,422s and only
17/37 judged scenes strongly suggest orchestration is the large bottleneck.
After two legitimate 4B rejects, Auto stayed with partially offloaded 9B,
which completed 34 requests and timed out once. A reasonable rejection was
being treated as a signal to use more compute.

Ten playable technical drafts are not ten good stories: the review found
one rough shortlist candidate and **zero confirmed campaign-ready**.
Frozen gaming/IRL tests show speech evidence absent from admitted packets
despite available source observations, brief visual impact missed by sampling,
and incomplete boundaries even when a useful story is observable.
R05 gained a confrontation still but lost closure alternatives and increased
duplicate pressure; R06 cached scout did not rescue the missing event despite
8 calls/118s; R07 one recovered reply did not produce a complete cut; R08
global motion scouting added no positive and ~17s per six minutes.
R09 YAMNet, despite 4.13 MB weights and just 2.048s full small-fixture replay,
did not improve complete cuts (0/5) or direct reach (2/5, changed event),
raised negative anchors 4→6 and prioritized barking twice. Meta Ember and
9B did not fix the reachable-positive quality failure. These are separate
failure modes; faster observation alone or higher parameter count does not
establish significance, story closure or readiness.

## New primary research worth investigating (not copying blindly)

| Approach | What the research actually supports | Local limitation |
|---|---|---|
| **RHAPSODY speech highlight classification** | [COLM paper, Table 2](https://arxiv.org/html/2505.19429), [official code](https://github.com/younghanstark/rhapsody). About 13,000 podcasts, labels derived from replay behavior over equal-length segments. Fine-tuned 1B Llama text F1 0.163, text+HuBERT F1 0.197, zero-shot GPT-4o text F1 0.057; best precision only 0.266. Task-trained, smaller significance models can beat an unfocused larger model in that domain. | Podcast replay labels do not certify cuts or transfer to gaming. Code Apache-2.0, dataset permission required; weight availability/permissions unverified. Do not download or train until lawful data, purpose and held-out test defined. |
| **TemporalMaxer reusable temporal proposals** | [Paper](https://arxiv.org/abs/2303.09055), [official implementation](https://github.com/TuanTNG/TemporalMaxer), [independent efficiency study](https://arxiv.org/abs/2308.13082). Parameter-free local max pooling on existing features; complete detector is trained. Author-reported backbone 2.5ms vs ActionFormer 20.1ms on documented A6000 environment. Independent THUMOS14 comparison ~66.79 vs 66.57 ActionFormer /68.07 TriDet average mAP; efficiency analysis uses pre-extracted-feature-like tensors. | These are temporal action localization metrics, not editing quality. Feature extraction excluded from that timing comparison; no RTX4050 speed claim or verified ready checkpoint/license. Pooling cannot restore a missing impact frame. |
| **ESTimator adaptive event boundary prediction** | [ICCV 2025 paper](https://arxiv.org/abs/2510.06855). Predict the incoming representation from historical context, use rolling error distribution to detect local unexpected transitions; ResNet-50 features and trained temporal model. [Compressed-video boundary research](https://github.com/GX77/LCVSL) suggests motion/residual approaches. | Boundaries are not importance. Camera/HUD/encoding changes may dominate and R08 global motion failed. Test a local existing-feature approximation only; exact deployable weights/license/hardware requirements unverified. |
| **Lighthouse (optional query-conditioned comparison)** | [Official project](https://github.com/line/lighthouse): reusable encode then query API, Apache-2.0 code, CPU inference and advertised pretrained weights. Explicit 150-second video limit and costly SlowFast/PANN combinations. | A 54-minute recording needs windowing; query relevance is not a complete clip, individual weight license unverified. Do not integrate as the core pipeline. |
| **FIVR same-event vs duplicate separation** | [Original research](https://arxiv.org/abs/1809.04094) distinguishes duplicate video and same-incident video associations. | Supports taxonomy, not a ready-made stream-event classifier. Keep exact source identity separate from semantic grouping. |

Both Astra passes converge on a **domain-neutral evidence ledger plus small
event proposals**, not a wholesale learned video backbone. The aggregate
pass also drew on known public [TALNet](https://research.google/blog/capturing-special-video-moments-with-google-photos/)
(multiscale temporal context/late fusion), [TURN TAP](https://research.google/pubs/turn-tap-temporal-unit-regression-networks-for-temporal-action-proposals/)
(shared temporal units), [UnLoc](https://research.google/pubs/unloc-a-unified-framework-for-video-localization-tasks/)
and [QVHighlights](https://github.com/jayleicn/moment_detr) (localization,
not editorial completeness). [YAMNet](https://github.com/tensorflow/models/tree/master/research/audioset/yamnet)
and [MobileCLIP](https://machinelearning.apple.com/research/mobileclip)
are observation providers, not event importance judges.
[YouTube Content ID](https://support.google.com/youtube/answer/2797370),
[public moderation overview](https://blog.youtube/inside-youtube/policy-development-at-youtube/),
[Meta TMK/vPDQ](https://github.com/meta/ThreatExchange), and
[Google dynamic video retrieval](https://blog.google/innovation-and-ai/models-and-research/gemini-models/introducing-agentic-video-in-gemini/)
offer useful public analogies for indexing, reference matching and dynamic
retrieval. None disclose an equivalent proprietary narrative clipper or
promise local hardware speed.

## Proposed modular architecture (research, not adoption)

```
Verified source → reused source-clock observations → temporal evidence index
                       ↓
Independent dialogue + visual + audio proposals → event groups
                       ↓
Actual decisive evidence retrieval → fixed-size boundary/closure menu
                       ↓
Bounded 4B judgment → selective uncertainty escalation → diversity selector
                       ↓
Verified render → technical draft → editorial shortlist → campaign/human gate
```

**Data and failure observability.** Build immutable observation IDs tied to
source digest, track, original PTS/timebase, normalized interval, model/
extractor version, payload hash, confidence/uncertainty and coverage gaps.
Reuse existing decoded audio/features where timing and integrity allow;
preserve source hashes. Maintain 1/4/16-second reusable summaries as a
hypothesis, with raw IDs beneath them. Record event proposals with anchors
and significance factors independent of closure. Group same occurrence by
shared utterances, evidence and temporal extent, not merely matching visual
setting. Keep competing start/end alternatives under one event identity,
with required setup/action/reaction/closure IDs and missing roles.

An observed negative, unobserved event, contradictory evidence, incomplete
edit, low significance, timeout and render failure are distinct states.
Record first failing stage; never turn absence of pixels into certainty.
Reserve/reallocate investigation capacity only after a controlled equal-slot
comparison (previous pre-cap diversity failed). No padding or duplicate
filler to achieve a requested count.

**Model and hardware routing.** Default fully CUDA-resident 4B (37/37;
6GB RTX4050); 9B tested 16/33 layers. A normal negative verdict terminates,
not escalates. Escalate only an unresolved interpretive ambiguity with actual
decisive evidence, per nomination under hard allowance; missing observation
returns to bounded retrieval or abstention. Keep existing 12,288-token
context and idle ASR release (5,064→4,424 MiB paired peak). Cache decisions
by exact ordered packet/evidence and prompt, model/backend/weights/context/
config and campaign rubric hash, not just model name. Serialize GPU work and
measure actual peak, proposed ceiling ~5.4 GiB subject to available VRAM.
Perceptual similarity is a weak evidence signal for same-event grouping,
never a substitute for source/artifact integrity. Track exact duplicates,
probable same event and possible visual similarity separately.

**Campaign/user gate.** Technical preview, genuine editorial shortlist and
campaign-ready are separate counters. Verify creator identity from available
grounded evidence (not invented face identity), required creator-first title,
captions/CTA, aspect and playback. No publishing without approval. Explain
shortfalls and missing context rather than inflate delivered counts.

## 10–15 minute target arithmetic (hypothesis)

Astra's second-pass eight-investigation planning example:

| Stage | Seconds |
|---|---:|
| ASR (measured) | 125.788 |
| Visual scan (measured) | 192 |
| Proposal construction/grouping (target) | 25 |
| Eight evidence investigations ×8s (target) | 64 |
| Eight 4B calls ×30s (hard target) | 240 |
| Validation/load/overhead (target) | 35 |
| Render (measured for actual ten drafts) | 92.6 |
| **Illustrative total** | **774.388 (~12m54s)** |

This is an eight-slot pilot resource envelope, **not a promise of ten good
clips**. Eight unique investigations cannot alone guarantee ten independent
events. Twelve investigations at the same costs give 926.388s; to fit 900s
with those other assumptions, average 4B judgment must be <=27.8s. Ten
minutes leaves only 189.6s beyond the measured 410.388s base costs, thus
requires substantially better retrieval/caching/compute scheduling or
proved reductions in decoding/encoding cost. The deadline must not excuse
missing scenes; report unfinished coverage and actual generated outputs.
Do not claim linear speedup from short cached synthetic smoke.

## Next two falsifiable experiments (ordered)

Freeze stock controls and automatic choices before evaluating labels. Use the
known R02/R03 negatives diagnostically and independent creator-disjoint
gaming and IRL holdouts, at least two of each. Same source, model, transcript
allowance, **eight investigation and 32 still budgets**, reasoning cap and
render policy across arms. Score unique labeled events, actual decisive
observation reach, source-start/end tolerance, setup/payoff/closure, false
positive/hard-negative and duplicate pressure, p50 latency, full wall time,
peak VRAM and actual provider/backend execution. Report small-sample
uncertainty. No paid API requirement.

1. **Dialogue event construction (try first).** Compare existing stock
   nominations to automatic utterance/reply chain event units preserving
   decisive transcript IDs and bounded setup/payoff links. Keep stock frame
   sampling, final judge and slot budget fixed. Isolate nomination versus
   closure: inspect raw event availability, admitted IDs, and boundary menu
   separately before final verdict. If needed, test reserved-slot policy
   underneath as a subsequent independent comparison, not stacked with first
   intervention. Pass only if at least one formerly lost speech event reaches
   the packet plus at least two additional distinct complete held-out cuts,
   neither domain regresses, and hard-negative/duplicate occupancy does not
   rise. Reject mere improved text recall, duplicate alternative cuts, or
   gains confined to familiar labels. Indicative resource: one small review
   suite, up to 96 calls for six fixtures ×2 arms ×8, roughly 24–96 minutes
   if actual calls average 15–60s (hypothesis, not measured); stop early on
   evidence-reach or duplicate failure.
2. **Protected short-event retrieval.** On fixed nominations, compare sparse
   stock sampling with a locally adaptive short sequence around a
   source-derived change while protecting setup and closure within the same
   still count; do not repeat R05's replacement-only failure. If nomination
   context itself is missing, investigate a separate reserve-lane multiscale
   proposal comparison, not both at once. Pass only for newly verified
   held-out short visual action and at least one additional distinct complete
   cut without loss of prior positives/closure or increase in negative/
   duplicate occupancy. Report any added decode work. Reject if broad motion
   or background clutter dominates, or if no decisive frame/complete cut
   improves. Same bounded resource cap; do not train a new dense backbone.

Only successful held-out screening followed by ordinary Studio acceptance
on the actual hardware can justify promotion. A successful eventual
15-minute run must meet both the 900s wall-time target and genuine quality
and memory gates, not just produce playable files. The immediate next
action is the first dialogue event-construction comparison. Another generic
larger judge, unrestricted acoustic priority, global motion scout, or
blanket dense video encoding is not supported by current evidence.
