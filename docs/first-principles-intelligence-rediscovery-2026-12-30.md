# Chomp-Chomp intelligence: first-principles rediscovery (2026-12-30)

## Mandate and boundary

Start as a learner: for every intelligence unit ask (1) what problem it solves, (2) whether it is necessary, (3) what the current code actually does, (4) what evidence shows that it works, (5) what credible alternatives exist, and (6) what falsifiable experiment decides. Search primary research, official implementations, relevant adjacent domains and public practitioner accounts even when we think we know the answer. Practitioner reports are hypotheses, not validation.

Preserve the existing implementation, receipts, models, and regressions. Do not assume it is correct or discard it. This audit covers intelligence only, not portrait layout, subtitles, CTA, rendering presentation or social publishing. No training or model downloads merely because a new model exists. No paid API calls in this phase; the $5 cumulative authorized ceiling is not a target.

## What are we building from first principles?

Input: long, heterogeneous source recording and an optional user goal. Output: up to N distinct, self-contained, worthwhile source intervals (including zero if appropriate), with traceable evidence and uncertainty. Time and compute are constraints. A moment is a time-localized meaningful change or experience; a highlight is one worth a specified viewer's attention; a complete cut contains enough evidence to understand that highlight. Actionness, loudness, visual change, novelty, relevance, completeness and confidence are different things.

**The system is not necessarily an LLM that picks timestamps.** It is a sequence of observations, hypotheses, decisions and verification. A model is appropriate only where simpler measurements cannot solve the particular decision. Never force each step to use a model.

## Measured baseline (not a claim of human-gold accuracy)

- R12: five fixed 6-minute windows (30 min total), 10/10 technically playable exports, 5 provisionally shortlist-worthy, one coherent standalone story, zero polished finals. Sampled actual rendered/source frames plus local ASR (not continuous audio/video perception). 50/50 sampled audio windows aligned to source at 0ms, worst correlation 0.99561. Framing intentionally out of scope for present work.
- 37m53s processing; 2,006.933/2,273.073s (~88.3%) batch stage; 48 calls, 20 scenes; 4/5 windows promoted 4B→9B and partial with invalid_cut warnings. This is not a full-VOD latency extrapolation.
- Actual final review evidence had zero visual frame refs in six inspected selected packets. Some model reasons asserted that a dish was skipped when taken, named the wrong recipient, confused a burger with a nugget, or relied on material outside the interval.
- R12's sealed diagnostic replay is **EVOLUTION/UP_TO segment_and_discover**, not the actual strict STORY front-end. Its 32 provisional families and oracle reach (11 raw strict, 2 strict selected groups, 0 strict menus; 15 raw essential, 2 essential menus) inform an alternative path, not strict STORY nomination recall. Avoid mixing those metrics.
- R13 shortest structural boundary graph reduced essential menu reach 2→0/32 on the provisional development data and increased duplicates; rejected. R14 only demonstrated bounded local visual continuity proxies (22/38 unknown pairs), not action recognition. R15 native-independent still insertion in two retrospective fixed 4B packets yielded no complete-boundary gain (9.65→22.91 seconds inference), despite one less specific identity error. Retain stock.
- Current production strict STORY runs pipeline.py batch → batch.plan(strict=True) → batch_director.direct → story.nominate/review → batch.schedule. EVOLUTION has separate nonbatch discovery/ranking, already supports semantic units, relation rules, required viewer groups and endpoint-pair search. STORY already requests setup/turn/payoff/end and checks known ordered evidence IDs. Re-implementing a graph or adding the same instruction is duplication, not innovation.
- Existing MiniLM/lexical temporal cache, RRF, clock/PTS validations, frame sampling, technical QA, and grounded title/caption constraints are useful controls. Do not rebuild them blindly. STORY receives frames and ASR; collected downstream audio/chat evidence does not mean it is actively used for discovery. Explicitly trace all data dependencies before claiming multimodal intelligence.

## Atomic audit map and experiment ordering

Each row is a decision to challenge; detailed source-backed matrices linked below.

| # | Question / unit | Current concern or existing work | Alternative / decisive experiment |
|---|---|---|---|
| 1 | What is the source and its timebase? | Source identity and PTS checks exist. | CFR/VFR/nonzero-start oracle; verify exact frame, audio and segment mapping. |
| 2 | What is the minimal useful decode? | Sheets reopen decode per packet; >15m scans may reduce to keyframes. | Contiguous streaming vs GOP-grouped seeks; count unique and repeated decodes, verify source clocks. |
| 3 | What evidence must never be skipped? | Uniform low-rate anchors miss brief action; exact keyframe-only scan may differ long vs short. | Same-frame-budget uniform vs bounded adaptive coverage, including silent hard positives. |
| 4 | What changed visually? | Grey-frame difference/R14 motion can confuse camera and action. | Compare camera/local residual, temporal embeddings and state observations on paired controls; mark unknown. |
| 5 | Did an object actually persist/change? | Still evidence or motion not semantic action. | Track anonymous subject/object, before/after state and local transition; same scene with distinct event identity. |
| 6 | Does model perceive actual order? | Separate images vs true temporal video unproven; R15 stills not sufficient. | Native video vs matched stills on forward/reversed synthetic sequence. No promotion on synthetic alone. |
| 7 | Is there speech? How reliable? | VAD and ASR timing are not event value. | Speech recall/false speech, multilingual CER/WER, source timestamp checks; preserve silence. |
| 8 | Who speaks and what did they say? | Speaker identity claims can be unsupported. | Anonymous diarization/overlap and source-time alignment on short ambiguous windows; do not infer names. |
| 9 | What did the recording sound like? | Loudness/YAMNet label alone failed. | Independent semantics+spectrotemporal dynamics, gain-shuffled/noisy/quiet controls; audio as evidence not score. |
| 10 | Was visual action synchronized to sound? | Existing final review can be transcript-only. | Matched AV and mismatched AV causal controls; unknown where off-screen, audible-only or silent. |
| 11 | What reusable representation is necessary? | Existing temporal, lexical and MiniLM memory is useful; visual/audio evidence provenance uneven. | Immutable timestamped observations and flat overlapping episodes with multiple keys, compared against current index. No ANN until scale requires. |
| 12 | Is this a meaningful event or just frequent/novel activity? | Candidate score not actual worthiness. | Independent source-wide labels and negative examples; cheap change/novelty for scouting only; conditional goal experiment. |
| 13 | How identify event family across nearby or repeated evidence? | Exact anchors remove duplicates, not semantic identity. | Same incident replay vs independent repeated event; false merge/split; no blanket IoU collapse. |
| 14 | How locate likely events across a long VOD? | Expensive per-scene reviews, fixed menus, missing essential evidence. | Compare cost-matched uniform, independent signal lanes, overlapping episodes, multi-key retrieval + bounded refinement. Distinguish retrieval from free-form QA. |
| 15 | Is there sufficient evidence to know what happened? | Valid T citations may be irrelevant or outside outcome. | Candidate-only evidence vs length-matched random and masked setup/payoff; atomic supported/contradicted/unknown. |
| 16 | Where should an event begin/end? | Graph and shortest closure harmed completion; sometimes source-window end inherently incomplete. | Required roles/state evidence and admissible boundaries with independent label; raw/free-boundary oracle vs fixed menus. |
| 17 | Which parts are required for understanding? | Generic narrative template isn't universal (spontaneous striking action can stand alone). | Setup/payoff deletion, swapped order, omitted reaction, absent event; blinded cut-only comprehension. |
| 18 | Is an event worth a viewer's time? | Significance subjective/domain-specific; not a global excitement score. | Multi-rater goal-specific ordinal and paired judgments, including naturally boring/zero-highlight windows. |
| 19 | Can a reason be trusted? | R12 factual errors despite structural citations; static review now labels notes unverified. | Decompose claims into in-cut evidence, distinguish observation vs inference; contradiction/unknown rates. |
| 20 | When is it correct to return nothing? | 4B unsuccessful scene can trigger 9B, even valid abstention. | Explicit categories absent, low-value, unresolved, missing, malformed, duplicate. Risk-coverage vs all-reject/all-accept. |
| 21 | When is a larger model useful? | Current promotion is sticky. | Same fixed evidence paired 4B/9B outputs; route only hard, high-potential, evidence-complete cases. No guessing from self-confidence. |
| 22 | How choose a distinct set? | Count budget vs true value; dedup doesn't improve missing events. | At most N; compare ranked, family-aware and diversity selection on verified candidates. |
| 23 | Can the system justify success? | R12 Evolution oracle not actual STORY ledger; selected records are not full candidate universe. | Parse full actual strict STORY evidence ledger and represent unreviewed as unknown; separate evidence→proposals→menu→accepted→complete. |
| 24 | Can we achieve latency without quality regression? | 88.3% batch dominates; GPU memory 4.4GB max, nominal 6GB. | Count full pipeline work, single resident model, overlap bounded CPU prep, cache parity; measure cold/warm separately. |
| 25 | How would training help? | Broad fine-tuning before identifying bottleneck risks learning edited Shorts appearance. | Later, rights-cleared paired raw VOD/Short intervals + same-source hard negatives, frozen features/head then targeted encoder LoRA only if evidence warrants. |

No one result can answer all questions. These are separate conditional decisions, not a demand to create 25 new modules. Prefer simpler experiments and eliminate redundant components if they add no measured value.

## Independent evidence sources (selected; full trail in linked reports)

- [TwelveLabs indexing](https://www.twelvelabs.io/blog/indexing-3-0-part-1) and [MERIT](https://arxiv.org/abs/2608.07663), [VideoTree](https://arxiv.org/abs/2405.19209) support studying reusable multi-key temporal evidence and bounded coarse-to-fine retrieval. These systems solve different tasks and use different models; not evidence of Chomp improvement or laptop compatibility.
- [PyAV timing](https://github.com/PyAV-Org/PyAV/blob/master/docs/api/time.rst), [FFmpeg](https://ffmpeg.org/ffmpeg.html) for source-clock correctness.
- [Qwen3-VL](https://github.com/QwenLM/Qwen3-VL) and [pinned llama.cpp video support](https://github.com/ggml-org/llama.cpp/blob/b13099/docs/multimodal.md) for temporal format hypothesis; model-specific sampling matters.
- [Ego4D Goal-Step](https://github.com/facebookresearch/ego4d-goalstep), [GEBD](https://github.com/StanLei52/GEBD), [VidSitu](https://github.com/TheShadow29/VidSitu) inform hierarchical boundaries and identity/state relationships; they do not define complete entertainment clips.
- [Sounding Highlights](https://github.com/seohyj/sounding-hd), [AVE](https://arxiv.org/abs/1803.08842), [Silero VAD](https://github.com/snakers4/silero-vad), [WhisperX](https://github.com/m-bain/whisperX) show distinct audio, speech, timing and multimodal problems. Review licenses and domain limitations.
- [QVHighlights](https://proceedings.neurips.cc/paper/2021/hash/62e0973455fd26eb03e91d5741a4a3bb-Abstract.html), [SSN](https://arxiv.org/abs/1704.06228), [Moment of Untruth](https://github.com/keflanagan/momentofuntruth), [FIVR](https://ndd.iti.gr/fivr/) and [selective prediction](https://proceedings.neurips.cc/paper/2017/hash/4a8423d5e91fda00bb7e46540e2b0cf1-Abstract.html) motivate goal, completeness, rejection and duplicate tests. These metrics are not interchangeable.
- [Twitch Auto Clips public announcement](https://blog.twitch.tv/en/2026/05/30/everything-we-announced-at-twitchcon-rotterdam-2026/), [Lightor](https://www.microsoft.com/en-us/research/publication/towards-extracting-highlights-from-recorded-live-videos-an-implicit-crowdsourcing-approach/) and real creator projects in detailed reports illustrate optional chat/crowd signals. Only authorized signals actually present in input; never substitute anecdotes for evidence.
- [Less Is More](https://arxiv.org/abs/1903.00859), [raw/edit pair ranking](https://pubmed.ncbi.nlm.nih.gov/27541871/), [TSP](https://arxiv.org/abs/2011.11479), [Mr. HiSum](https://github.com/MRHiSum/MR.HiSum) justify later learning hypotheses, not collecting protected media indiscriminately.

## Evidence-based next phase, ordered

1. **Measurement before redesign:** reconstruct actual STORY receipts with all available proposals, review states, menus, accepted/selected output mapping; don't treat unreviewed records as negatives. Establish which observations really reach the model and which stage loses events. Diagnose with five existing development videos only. Compare an independently annotated source-disjoint holdout before promotion; no user labeling while studying for exam.
2. **Observation sufficiency before selector optimization:** actual native Qwen 4B capability smoke on controlled exact temporal observations. First attempt accepted the video request but frame equivalence failed because b13099 prioritizes model FPS 2 over requested 4; wrong action answer, stopped after 1 call. Corrected 2fps preregistered experiment must prove exact observations; no claim of semantic gain without a valid paired comparison. Preserve both experiments.
3. **Free-boundary / evidence oracle:** use source-first annotations for worthwhile event family, essential evidence, allowed cut ranges, no-good windows, and uncertainty; first ask whether a complete ≤45s cut is possible. Distinguish reached observation, raw feasible interval, nominated group, presented menu, actual choice and complete cut. Compare flat role lists, overlapping episode index and current relation/boundary machinery only when observation sufficiency is established.
4. **Absolute worthiness and abstention before bigger ranker:** negative queries, routine loud moments, quiet positives, reversed order, unmatched audio, repeated scene vs separate incident. Grade both detection and standalone comprehension. No quota padding. Train nothing on five recycled sources as if gold.
5. **Latency and coverage:** evidence indexed once, scoped retrieval + small bounded additional observations. Compare same-source controls and held-out sources, equal calls/frame/token budgets. Current 88% batch means prioritizing model routing over micro-optimizing FFmpeg; a 75% batch reduction predicts ~12m48s for R12's 30m under unchanged non-batch costs (estimate only). Aim for ≥2× end-to-end reduction without quality regression; user's desired 12–14min for 54min is still a future target, not promised.
6. **Future learning path:** once bottleneck isolated, train a small temporal ranking/boundary head over frozen video representations from matched rights-cleared VOD/Short pairs, incomplete cuts and hard negatives. Avoid learning caption/crop/editing style as a shortcut. Separate source/creator/reupload groups in train/test. Use weak replay/shortness as auxiliary only; datasets and raw footage licenses separately verified. Fine-tune or distill a compact encoder only if representation tests show frozen features insufficient. No huge collection/download/train now.

## Decision rule

For each hypothesis: preregister control, fixed input, metric, compute cap, disconfirming result and expected limitations. First test cheaply and locally; only then test paired real development cases and independent holdout. Reject invalid or negative experiments without hiding them. Keep real source untouched. Report genuine changes, measured speed, quality and uncertainties separately. No extrapolation of five windows to all VODs.

## Detailed research dossiers (local project docs)

- [Ingestion, indexing and routing](first-principles-ingestion-index-routing-2026-12-30.md)
- [Multimodal evidence/grounding](first-principles-multimodal-grounding-2026-12-30.md)
- [Audio and speech](first-principles-audio-speech-2026-12-30.md)
- [Events and boundaries](first-principles-event-boundaries-2026-12-30.md)
- [Worthiness, selection, evaluation](first-principles-worthiness-selection-eval-2026-12-30.md)
- [Independent Astra High critique](first-principles-astra-supervisor-2026-12-30.md) (verified CLI ChatGPT subscription; no media; separately verified research, not falsely attributed to Astra)
- [Future visual-encoder training](first-principles-learning-future-2026-12-30.md)

## Status at initial synthesis

All six independent research tracks have returned findings. Dossiers and two controlled measurement/synthetic experiments are being finalized. No production selector change, paid API call, user footage upload or training in this phase.

## Validation addendum (actual receipts)

Native video test: all stopped runs preserved. The installed pinned Qwen4B server accepted native input, but the first comparison's requested 4fps was not honored (model-specific 2fps). Corrected 2fps native input at 320x320, four expected frames did not reach inference because FFmpeg failed under instrumented server launch. Third diagnostic confirmed the native decoder's configuration and successful ffprobe but reported zero RGB bytes; server returned HTTP success, 107 total text tokens = 107 text tokens, and a spurious classification. Thus native-frame effectiveness remains **unverified**; HTTP success is not visual proof. Require explicit decoded frame/PTS and visual-token trace, fail closed. No fair native-vs-stills result, no promotion, no further repeated attempts.

R16 actual strict STORY observability: 20 scenes, 24 attempt occurrences (includes four first attempts preserved), 48 calls, 70 post-filter nomination occurrences (60 T, 10 F), 44 structurally complete unique admitted intervals, 10 selected exports and 34 not scheduled. 285 advisory interval pairs in 70 reconstructed menus; 44/44 exact cut matches, all ten selected IDs matched actual manifest and ledger. All 24 archived speech evidence lists matched reconstructed stock timestamps. Ten synthetic/parity tests pass. This adapter lacks raw prefilter evidence, exact archived wire payloads, semantic family labels and source-wide independent human recall. It is not a raw-proposal-recall benchmark. See [R16 actual replay](r16-story-observability-20261230.md).

Routing audit: all four actual 4B-to-9B escalations followed successful valid visual scouting and explicit rejected visual story review with insufficient setup/payoff/continuity; NOT no nominations, malformed response or timeout. All 10 rejected F anchors were reobserved at identical PTS/timebase/image hash, with feasible duration options, but semantic sufficiency remains unproven. 9B re-nominated different speech-based events rather than verifying those same F observations. All 44 structurally admitted cuts and all ten selected exports were transcript-anchored. Of final clips three came from 4B and seven from 9B; six 9B exports came from later scenes never seen by 4B. Do not estimate quality-preserving savings from skipping those unpaired calls. Timings: 4B 20 calls 317.632s; 9B 28 calls 1528.349s, 67.24% total wall. Actual cost opportunity, not causal quality proof. See [routing receipts audit](first-principles-routing-actual-receipts.md).

Most important next test decision: fixed same event/evidence verification including visual-positive and hard-negative cases, only if frozen source-first labels and exact evidence can support it. Do not tune based on the known five-window outputs. A fair matched representation A/B and independent source-wide holdout precede selector promotion.

## Final checkpoint

Production observability only: additive trace schema `chomp-story-observability/1` in story.py and batch_director.py records mode/path, actual modality counts, model size where known, input response shape, prefilter nomination dispositions linked to event IDs, and exact advertised review menus. This is decision provenance, not a selection-policy change; no new raw prompt/media copy. Existing record behavior preserved; 62 focused tests passed, including stock/parity/adapter tests. No GPU/inference, commits or media edits for patch.

Planning gate for matched rejected-visual review: frozen source-first provisional labels support only one positive-core candidate (u303 F13 at 40s: fries tasting) and a repeated card/quest-game hard-negative packet (7J5 BN2, F16/17/22). The positive review has an 8.434s adjacent still gap near the essential payoff and its only fully covering candidate spills into neighboring events. Original request bytes not archived, so exact 4B/9B matched replay and adequate visual sufficiency cannot yet be proven. Defer actual inference rather than spending on an invalid comparison; add independent held-out annotations and verified evidence first. Existing selection remains baseline. No new API spend.

**Outcome:** the first-principles research, eight linked dossiers/overview plus routing and R16 receipts, three bounded native video diagnostics, and the decision-preserving observability patch are complete. This phase improved our measurement and understanding, not demonstrated editorial selection quality. Future priority: verified time-synchronized observations and source-first independent validation, then cost-matched evidence retrieval/boundary/routing experiments. Frozen-head/Shorts training remains the subsequent path, not a current solution.
