# Chomp-Chomp — HOW to build an evidence-first intelligence system
**Independent architecture planning and deeper implementation research | 30 Dec 2026**

**Status: design only.** The user explicitly requested research, including possible component replacement and Astra architecture review. No tests, video inference, code changes, software installation, model downloads, or training were performed. Previous experiments remain frozen.

## 1. Architecture decision and why it matters

Use the existing system only as a comparison/rollback, not as a design requirement. The goal is **distinct, truthful, engaging standalone clips**, normally 6–45 seconds, not a fixed quota or the entire long event.

The measured evidence gives us a direction, but not a proven new selector:
- Five-minute benchmark R42: CPU 615s, two of four scenes before budget cap; GPU 102s, four scenes. Matched scouts prefill 9.67–12.40× faster. Different workloads and clips: no clean end-to-end speed or quality parity.
- R38 stronger frontier reference yielded 4/6 standalone versus Studio 0/6. R41 direct+continuation yielded 3/4 versus event ledger 0/2. R45 observation inventory 2/3 complete but repeated prior direct winners. More structure did not establish a quality win.
- R43 shadow validation recovered 3→8/16 eligible event hypotheses by quarantining optional relationships, without weakening mandatory checks; not a quality result.
- R44 hard-change-point compression lost essential coverage. R40 targeted OCR recovered exact checkout digits at higher cost. Neither is a reliable selection policy alone.
- Review of public pinned sources exposed a more fundamental question: does the model receive precisely the evidence we think it receives? The local configuration must still be verified before any change.

### Recommended minimum dataflow (Astra and technical research)

```text
Original media
  → independent source-clock + media identity
  → inexpensive visual / speech / acoustic / optional state observations
  → exact source-scoped observation index, plus explicit coverage and gaps
  → bounded union of independent candidate anchors
  → legal interval construction with necessary setup + outcome
  → narrowly acquire evidence for material unanswered questions
  → editorial selection (replaceable; not always a large model)
  → hard integrity / timing / evidence-reference gates + semantic review
  → distinct, nonoverlapping review candidates; zero is allowed
  → render using existing or independently qualified output path
```

These are responsibility boundaries, **not a requirement for separate expensive services or one model call per step**. Start with flat records and deterministic functions. A model proposes claims or judgments, not arbitrary timestamps, facts, permissions, or new evidence.

## 2. HOW to create reliable source-clock and visual evidence

### Mechanism and minimal records
1. Read source metadata and create source/stream identity from actual file content and stream. Keep native PTS/timebase, timeline origin/epoch, edit-list/discontinuity handling, duration, rotation/display transform and mapping uncertainty. Audio and video share a documented canonical source timeline; don't independently zero stream clocks.
2. Decode sequentially in presentation order. For exact narrow reacquisition, seek predecessor keyframe and decode forward. Store the requested sample time and actual presented frame PTS separately, plus bracketing and signed error when relevant.
3. Emit a FrameObservation with immutable ID, source/stream, actual PTS and rational timebase, canonical interval/point, native and processed dimensions, transform, provenance/selection reason, and coverage availability. Count decoded frames, selected targets, unique native frames, duplicate/padding, processed chunks, and delivered tokens separately.
4. Broad pass: configurable periodic coverage plus cheap region-specific activity/text changes. Use motion only as a nomination signal. Keep quiet/source-spread exploration; never infer an event didn't occur from an unsampled gap.
5. A candidate may request a targeted ROI or before/during/after temporal sequence to resolve a specific material unknown. Keep previous observations and contradictions, do not replace them. Initially one bounded enrichment round; if still unknown, mark conditional or abstain. This is proposed, not calibrated.
6. For model input, record ordered observation IDs, native vs static route, actual effective image geometry/grouping/token counts, context and output headroom, model/projector/backend identity, and terminal finish status. An external frame ledger without a corresponding model delivery receipt does not prove the model saw those frames.

### Why not simply increase FPS?
Public llama.cpp b13099 code recommends native 2 FPS in Qwen3VL/LFM3VL-family paths; native model-specific frame clamps and temporal pairing can supersede a requested 4 FPS. The default FFmpeg decoder reads raw RGB output without a per-frame timestamp payload, and helper timestamps can be estimated from frame indices/FPS. It does not offer a per-frame PTS callback in its public custom decoder interface. Multi-stream selection and VFR/sync behavior need explicit confirmation. These are **public implementation facts and possible edge cases**, not verification that our deployed calls experienced every one.

Native video pairs and static still sequences have different encodings. Do not call an independent still batch native temporal fusion. Nor assume a larger nominal image yields more detail after dynamic resolution caps. If context cannot fit, reduce justified evidence scope or mark missing, not silently truncate required proof.

### Replacement options
- **PyAV**: simple PTS-first authority, integer/rational time base, explicit stream, seek/decode; CPU-first. Best initial comparator for offline VOD.
- **FFmpeg**: mature subprocess tools, explicit stream mapping and synchronized frame/PTS receipts. A raw RGB/JPEG pipe alone loses timing. Efficient but careful metadata sidecars and partial-pipe handling are necessary.
- **TorchCodec**: tensor-oriented batch frame extraction, frame timestamp/duration APIs; exact vs approximate seek, platform/PyTorch/FFmpeg compatibility and precision mapping need confirmation.
- **GStreamer**: buffer PTS/DTS, segments/running time and appsink queue control; useful for live/discontinuous streams, heavier dependency/operational burden for simple offline VOD.
- **Native multimodal runtime patch or custom decoder**: consider only if we need native AV and can't certify frame/sample mapping externally. A custom decoder without PTS channel alone is insufficient. Maintenance and regression cost are real.
- Avoid using OpenCV frame number/POS_MSEC or an arbitrary decoder timestamp as sole source clock without backend-specific proof.

Sources: [PyAV timing](https://pyav.org/docs/stable/api/time.html), [PyAV container](https://pyav.org/docs/stable/api/container.html), [FFmpeg](https://ffmpeg.org/ffmpeg.html), [TorchCodec](https://meta-pytorch.org/torchcodec/stable/generated_examples/decoding/basic_example.html), [GStreamer timing](https://gstreamer.freedesktop.org/documentation/additional/design/synchronisation.html), [b13099 FFmpeg decoder](https://github.com/ggml-org/llama.cpp/blob/b13099/tools/mtmd/mtmd-helper-video-ffmpeg.cpp), [pinned helper](https://github.com/ggml-org/llama.cpp/blob/b13099/tools/mtmd/mtmd-helper.cpp), [official LFM3-Omni](https://huggingface.co/LiquidAI/LFM3-Omni-2B).

## 3. HOW to align audio, ASR and non-speech evidence

A speech recognizer's output timestamp is an estimate on some input timeline, not direct proof about an original container.

- Decode the selected audio stream on a rational source clock. Preserve independent stream start and canonical mapping, sample rate, layout, discontinuities and uncertainty; resample to the engine-required PCM while preserving piecewise sample ranges and resampler delay/flush handling. Do not flatten known gaps into apparently continuous source time.
- Acoustic event observation runs independently from speech VAD. Retain brief audible reactions, relative changes, and possible nonverbal events even if speech VAD discards them. A sound class cannot prove event significance or actor identity.
- Speech lane feeds contiguous source-PCM chunks with explicit offsets, bounded padding/overlap, and deterministic ownership of duplicated boundary words. Map source-time intervals via integer samples and rational PTS; only valid, same-epoch mappings carry exact provenance. Mark cross-gap words, weak alignment, overlapping speakers and unknown streams appropriately.
- Store each ASR segment/word as attributed speech, with model/preprocessing version and timing uncertainty. Optional diarization speaker ID is not a named identity; audio reaction attribution needs actual evidence. No requirement that silent visual events contain speech.
- Missing audio is unknown, not a negative vote. Mix of game/music/creator/alerts never implies a single person's reaction.

**Pinned implementation finding:** faster-whisper v1.2.1 default file decode selects first audio stream then clears decoded frame PTS before concatenating PCM. Its VAD restoration to PCM time is separate from original container time; explicit chunk mapping can avoid relying on this as a source-clock authority. This does not mean every local transcript is wrong. Fix source timing independently of ASR engine.

**Replacement choices:** use faster-whisper with an external source-clock wrapper as baseline; compare whisper.cpp (does not magically fix timing), WebRTC VAD or Silero for speech cue differences, SenseVoiceSmall through sherpa-onnx (token timestamps and acoustic tags; model-specific licence must be checked), Qwen3-ASR small + forced alignment (published multilingual support, device compatibility and actual quality unknown), or suitable CTC/RNNT/TDT + alignment when available. Parakeet language suitability, model licensing and 6GB fit must be verified. None is promoted by public metrics alone. Acoustic features/CLAP, BEATs or PANN-style encoders can nominate hypotheses, not prove payoff.

Sources: [pinned faster-whisper audio](https://github.com/SYSTRAN/faster-whisper/blob/v1.2.1/faster_whisper/audio.py), [transcribe](https://github.com/SYSTRAN/faster-whisper/blob/v1.2.1/faster_whisper/transcribe.py), [VAD](https://github.com/SYSTRAN/faster-whisper/blob/v1.2.1/faster_whisper/vad.py), [FFmpeg resampler](https://ffmpeg.org/ffmpeg-resampler.html), [WhisperX](https://github.com/m-bain/whisperX), [sherpa-onnx SenseVoice](https://k2-fsa.github.io/sherpa/onnx/sense-voice/pretrained.html), [OBS VOD tracks](https://obsproject.com/kb/twitch-vod-track-guide).

## 4. HOW to represent factual evidence without an elaborate graph

Minimal logical record types (not actual implemented schemas):

| Record | Essential fields |
|---|---|
| Source | content identity, stream/clock version, duration, canonical origin/epoch |
| RawProof | immutable evidence ID, source, actual point/span, modality, extraction version, raw receipt/hash |
| Observation | raw proof reference, literal/visible/acoustic content, region/track or speaker, availability/uncertainty |
| Claim | proposition with actor/referent/role, status observed/reported/inferred/unknown, polarity/stage, support and contradict IDs |
| Dependency | required or optional context, relation type and allowed source/span, support group |
| Candidate | distinct hypothesized event/payoff, legal bounds, essential references, optional context, missing info, family |
| RunReceipt | input/clock/version/packet, budget, model and delivery receipts, errors/terminal status |

A known claim uses an OR of independently sufficient alternatives, each with AND across mandatory supporting observations. Do not combine plausible-looking leaves from different entities as one proof. Material contradiction is separate from absence or optional relationship failure. Temporal envelope overlap may mean order is unknown; strict order does not imply cause. Use direct clock arithmetic for before/meets/overlap rather than ask a model to invent relations.

Strict deterministic validation:
- schema and types, exact current source/packet/reference ID existence;
- rational/half-open containment for point and interval; actual realized render source times rechecked;
- legal duration and source scope; no mandatory missing reference, unresolved material contradiction, or unsupported required dependency;
- optional error retained as explicit degraded/unknown, not a global cascade;
- no automatic repair of invented reference, time, entity, fact or schema truncation;
- structural pass means **eligible for semantic/editorial assessment**, not factual proof.

WinRT OCR word API exposes text and rectangle, not confidence; never fabricate scores. Store raw text/boxes/orientation; reverse-map ROI/tile geometry into source display coordinates. Merge only compatible same-instance overlapping boxes, preserve conflicting literal numbers/fragments. Associate time tracks using geometry, text compatibility, screen epoch and a bounded gap with explicit unmatched/new/ended states. Do not count repeated OCR frames as new events. Consider CPU RapidOCR or mobile PP-OCR model as alternatives, Tesseract on clean crops, GoMatching for learned text tracking only if justified. Typed displayed value/conditional offer/observed transition/confirmed outcome are separate. A visible $778 payment display does not alone prove money transferred.

Same principle for gameplay and IRL. Entity/state/goal/beneficiary and credited actor matter. Per-game HUD regimes, OCR/row tracks and state counters can be optional specialists; replay/menu/overlay transitions invalidate stale state. Authorized game/demo telemetry optional, align to source clock with multiple real landmarks and confidence, never assume availability or truth. In silent visual IRL, before/transition/after of same object may support a visible action; subjective spoken verdict remains attributed speech. No compulsory chat or telemetry.

Sources: [W3C PROV](https://www.w3.org/TR/prov-overview/), [OWL-Time](https://www.w3.org/TR/owl-time/), [JSON Schema](https://json-schema.org/overview/what-is-jsonschema), [Ego4D hands and objects](https://ego4d-data.org/docs/benchmarks/hands-and-objects/), [FactBank](https://aclanthology.org/J12-2002/), [WinRT OCR word](https://learn.microsoft.com/en-us/uwp/api/windows.media.ocr.ocrword), [GoMatching](https://github.com/Hxyz-123/GoMatching), [PaddleOCR](https://www.paddleocr.ai/main/en/version3.x/pipeline_usage/OCR.html), [RapidOCR](https://rapidai.github.io/RapidOCRDocs/main/en/), [ByteTrack](https://github.com/ifzhang/ByteTrack).

## 5. HOW to discover, construct and select clips

### Exact retrieval first
Use source-scoped sorted arrays or SQLite relational observation/coverage tables. Half-open overlap is `obs.start < R AND obs.end > L`; contained evidence checks both ends, with exact native PTS for points. B-tree source/start index with residual overlap or integer range index and exact postfilter. Scope filtering precedes top-K where possible. Index source time and provenance, not semantic truth; FTS5 BM25 (lexical) and conditioned exact cosine (optional semantic embeddings) can retrieve relevant observations, never establish a claim. Only consider approximate ANN/database if scale, memory and held-out retrieval recall justify it.

Cache decoded artifacts, embeddings and semantic queries separately, keyed on source/stream/actual PTS, exact media content/transform, decoder/model/processor/config and relevant version. No stale reuse from a file path or nearby timestamp. For events/candidates, maintain immutable snapshot of observations and their coverage.

### Independent scout lanes
- Speech route nominates answers, reactions, reversals, explicit verdicts or reports.
- Visual route nominates meaningful changes/possible transitions, preserving silent action; generic motion is activity cue.
- Audio route nominates acoustically distinctive regions, not event facts.
- Optional UI/game state route only within valid detected regime.
- Source-spread exploratory reserve for low-salience and missing-modality cases.

Keep independent per-lane ranking/uncertainty and bounded nomination union, not global merging of raw incomparable scores. Compare candidate feasibility/coverage at same cost. If only transcript anchors survive, the visual route has not been demonstrated to contribute.

### Deterministic constructor around actual event hypotheses
For an anchor and target local claim:
1. Search backwards for necessary premise, actor/referent and action in scope.
2. Search forwards for observed or attributed outcome, material qualifier, correction or reaction. Distinguish continuation of same target from next topic.
3. Build required proof set and essential span from supported refs. Handle unresolved dependencies explicitly.
4. Enumerate legal start/end pairs based on real utterance/observed scene/state landmarks around the essential span. Preserve paired alternative endpoints, not incompatible start from one narrative with end from another.
5. Select complete minimum sufficient variants within 6–45s. If essential span too long or external setup necessary, reject full family, or nominate independently supported truthful mini-story. Never pad irrelevant footage merely to satisfy length.
6. If crucial evidence missing, broker one bounded acquisition request targeted to a precise unresolved question, then rerun structural gate. Do not loop retry because confidence is low.

Deduplicate **event/payoff identity**, not time overlap alone. Two variants of same gift/kill/review are one opportunity even with different bounds; a distinct event may overlap source setup. Keep uncertain merges explicit. Apply user nonoverlap and cap after eligibility. Weighted interval scheduling can be exact for fixed nonnegative interval utilities with cap; extra family constraints break the simple recurrence, require representative selection or bounded explicit constraint optimization. No forced quota.

### Strong alternatives to our current generative scout
- Simple transcript/visual/acoustic anchors plus deterministic construction, no heavy scout: baseline.
- Exact embedding retrieval (CLIP/SigLIP/DINO-style representations) on actual selected observations, with temporal context and region evidence; similarity is not an action or payoff proof.
- Learned temporal proposals (BSN/BMN, ActionFormer, TemporalMaxer, Moment-DETR/Lighthouse) may propose locations/spans rather than generate prose. Their pretrained features, temporal grids and known labels/query assumptions must match. ActionFormer official repo notes some inference configurations >10GB; Lighthouse previous dev trial increased core coverage but no complete cuts. No drop-in quality claim.
- Small learned pairwise preference ranker eventually, conditional on verified candidate layer and rights-cleared human choices.

Sources: [SQLite FTS5](https://sqlite.org/fts5.html), [SQLite RTree](https://sqlite.org/rtree.html), [Faiss exact index guidance](https://github.com/facebookresearch/faiss/wiki/Guidelines-to-choose-an-index), [BSN](https://arxiv.org/abs/1806.02964), [BMN](https://arxiv.org/abs/1907.09702), [ActionFormer](https://github.com/happyharrycn/actionformer_release), [TemporalMaxer](https://github.com/TuanTNG/TemporalMaxer), [Moment-DETR](https://github.com/jayleicn/moment_detr), [Lighthouse](https://github.com/line/lighthouse).

## 6. HOW to use a model intelligently rather than mandate it everywhere

Keep model input a compact, immutable packet of actual observation IDs, source clocks, literal evidence/claims and coverage. Question identifies unresolved material fact or editorial criterion; model may nominate, classify, explain, rank, or abstain. No source video upload, fabricated facts or source time. Return exact IDs, claim states and reason; independently validate, never treat parse success as factual support.

Direct local 4B selector is a **comparison** and possible initial model role, not a requirement. A retrieval-only method, a small ranking model, a targeted local VLM or a different externalized model-serving configuration may ultimately win. Generic automatic 9B escalation is not justified by earlier grounded performance or latency. Distinct quality-vs-cost decision must be measured later. Astra technical critique specifically cautioned against making a weak local factual verifier a compulsory gate; direct frozen control and independent select/review alternatives should be compared.

### Candidate inference replacements worth researching further
| Choice | Practical role and limitations |
|---|---|
| Existing llama.cpp 4B | Pinned baseline, quantized local, explicit receipt needed; not proof of factual reliability. |
| HF Qwen3-VL-2B direct processors | Different lower-capacity visual specialization/practical preprocessing visibility. Native PyTorch GPU activation/KV/projector costs; 6GB fit not verified. Still/video tracking issues need clock adapter. |
| ONNX Runtime GenAI / ORT encoders | Native Windows CUDA/CPU/DirectML options; actual model/export compatibility and device placement; useful for inexpensive independent feature/OCR/ranking components before porting whole VLM. |
| Ollama | Easier serving interface, often same llama.cpp core; not independent perception architecture. Context and device behavior must match. |
| vLLM | Different batching/KV approach, usually Linux/WSL on Windows; unverified 6GB resident budget, not an initial migration simply for speed. |
| OpenVINO | Alternate CPU/compatible Intel paths, not RTX4050 acceleration by default. |
| AV-native alternative | Qwen2.5-Omni BF16 official memory requirements exceed local 6GB even for short inputs; quantized/other checkpoints need real verification. Existing LFM native AV receipt not reliable semantics. Split modality evidence remains sensible. |

Check exact licence, model family, pinned runtime, processor, actual tokens and evidence parity. Avoid non-commercial-research-only checkpoints for commercial deployment without permission. Don't download or test any now.

Sources: [Qwen3-VL-2B](https://huggingface.co/Qwen/Qwen3-VL-2B-Instruct), [ONNX Runtime GenAI](https://github.com/microsoft/onnxruntime-genai), [vLLM GPU install](https://docs.vllm.ai/en/stable/getting_started/installation/gpu/), [Ollama context](https://docs.ollama.com/context-length), [OpenVINO requirements](https://docs.openvino.ai/2026/about-openvino/release-notes-openvino/system-requirements.html), [Qwen2.5-Omni memory](https://github.com/QwenLM/Qwen2.5-Omni#minimum-gpu-memory-requirements).

## 7. HOW to optimize an actually reliable workload

Instrument first, then optimize the identified critical path. The major compute concern is expensive inference/repeated visual work, not default rendering speed.

- Separate requested/applied device, offloaded layer counts, projector device, model buffer, CPU decoding, transfer, KV/context, loading, prefill, generation, queue wait, render, timeout and terminal receipt. GPU allocation alone not execution proof; CPU_Mapped not GPU model layers.
- Cache raw artifacts, embeddings and exact prompt/KV prefixes under different namespaces. Identity must include actual ordered media bytes/IDs and positions, preprocess/transform, model/projector, runtime/template/context/quantization, tokens, and eviction. Timestamp/order substitution invalidates affected prefix. Don't assume cache changes are behaviorally bit-identical.
- Use source-clock decode registry for overlapping requests: sort targets, reuse GOP seek/decode, batch exact acquisition, not semantic events. Memory bounded ring/metadata; no full VOD copies. CPU decode baseline versus GPU decode/scale/host transfer if measured beneficial.
- One heavy GPU lease initially on 6GB. Independent CPU feature tasks bounded by count AND bytes/physical-core thread budget. ASR and VLM may need serial residency. Honor lazy ASR generators and only unload when active/queued work ended. Account memory peaks, driver/desktop occupancy, thermals and cancellation. No arbitrary concurrency optimum.
- Context budget accounts actual processed media+text+markers+reserved output, not nominal FPS or model size. Cancellation requires parent wall deadline and verified owned-task quiescence; runtime generation timeout is not whole-wall timeout. Preserve partial coverage receipts. No quota padding.
- Report independently accepted distinct clips/source hour, accepted clips per processing minute, false accept, missed feasible events, actual device costs, and coverage. Extra compute is useful only when it increases credible yield or coverage at acceptable cost.

Sources: [llama.cpp b13099 server](https://github.com/ggml-org/llama.cpp/blob/b13099/tools/server/README.md), [KV implementation](https://github.com/ggml-org/llama.cpp/blob/b13099/src/llama-kv-cache.cpp), [CTranslate2 memory](https://opennmt.net/CTranslate2/memory.html), [NVIDIA FFmpeg SDK](https://docs.nvidia.com/video-technologies/video-codec-sdk/13.1/ffmpeg-with-nvidia-gpu/), [Nsight](https://docs.nvidia.com/nsight-systems/UserGuide/index.html), [Python bounded queue](https://docs.python.org/3/library/queue.html).

## 8. HOW to establish evidence that the new design actually works — later only

### Distinguish stages of failure
For each source-first meaningful event or mini-payoff, distinguish:
1. worthwhile source opportunity;
2. feasible complete interval within duration rules;
3. raw retrieval reaches core;
4. candidate bank contains legal essential span;
5. actual evidence delivered supports required claim(s);
6. selected candidate and realized render contain essential material;
7. independent factual source-aware acceptance, clip-only standalone comprehension, viewer preference and distinct identity.

If candidate-bank feasibility is zero, larger reranker cannot find a missing candidate. If evidence is absent or ambiguous, acquire it or abstain. If factual and standalone but boring, work on preference objective. If good cut exists but rank never sees it, fix retrieval. If a good moment is picked but context missing, improve construction. This localizes work rather than changing model blindly.

### Future experiment gates (not authorized for execution now)
- A source manifest with rights, actual clock, grouping (original source/creator/session/game), and feasible reference intervals frozen before model output. Separate multiple valid boundary pairs, mini and full, unknown/negative, modality-needed strata.
- Independent source-first inventory, clip-only viewer and source-aware factual review; grades frozen before arm identification. Human preference and factual validity distinct; mixed opinions/ties/neither preserved. Existing AI proxy reviews not human gold.
- Pair exact same workloads for computational comparison; match brief/source/caps for system-quality comparison; fixed resource budget for useful-throughput comparison. No unreported timeouts, hidden retries or forced quota.
- Measure distinct accepted events, feasibility/core/complete-span/strict-boundary separately, false accept, duplicates, missed visual-only events, coverage, cost and latency. Include zero output and zero-positive scopes, mark N/A rather than divide by zero.
- Establish margins and resource limits before seeing outputs, require independent held-out source/creator/game groups and actual rendered technical integrity. No post-hoc tuning or promotion on repeated 5 source dev set. Inconclusive if sample too small.
- Only compare replacement modules affecting the measured loss. Keep control/rollback even if new candidate architecture replaces major components. No claim of new speed or quality until actual evaluation authorized.

Sources: [Diagnosing Error in Temporal Action Detectors](https://www.ecva.net/papers/eccv_2018/papers_ECCV/papers/Humam_Alwassel_Diagnosing_Error_in_ECCV_2018_paper.pdf), [GEBD](https://github.com/StanLei52/GEBD), [WILDS](https://proceedings.mlr.press/v139/koh21a.html), [summary evaluation critique](https://arxiv.org/abs/1903.11328), [SelectiveNet](https://proceedings.mlr.press/v97/geifman19a.html).

## 9. Future learning path — not a prerequisite today

If a verified candidate layer exists, investigate small RankNet/Bradley–Terry or CPU ordinal rank head trained on rights-cleared editor preferences, rather than requiring a larger end-to-end language model. Align finished creator clips to actual raw source intervals using authorized edit decision lists or piecewise alignment with audio and visual fingerprints, handle crop/retime/repeated material, preserve uncertain offsets and transformations. Unselected footage is not automatically negative; use adjudicated hard negatives, same-event boundary variants, pairs with ties/neither, diverse random exploration and group splits. Popularity/exposure is not equivalent to objective preference. Use frozen embedding features first; LoRA/encoder training only if there is a defensible information gap and resource evidence. No data acquired, no training.

Sources: [source video alignment research](https://arxiv.org/abs/2203.02654) (verify exact method before use), [OpenTimelineIO](https://opentimelineio.readthedocs.io/en/latest/tutorials/otio-serialized-schema.html), [RankNet](https://www.microsoft.com/en-us/research/publication/learning-to-rank-using-gradient-descent/), [Datasheets for Datasets](https://arxiv.org/abs/1803.09010).

## 10. Prioritized development sequence — design recommendation, not permission to act

**Phase A: contract/clock reliability.** Design source/stream clock identity, actual delivery receipts, observations/coverage, typed claim/ref gate; evaluate current or replacement acquisition only when authorized. Do not spend effort on graph database, blind 9B escalation or decoder optimization before source integrity.

**Phase B: simplest evidence baseline.** Shared exact index, independent cheap lanes, source-spread coverage, deterministic legal candidate variants and no forced output. Keep old stock as experimental control. Establish raw and capped candidate feasibility ceiling.

**Phase C: targeted semantic review.** Evidence contract given to a replaceable direct selector/ambiguity verifier; compare against no large model and simple ranking. One bounded material re-acquisition, no open-ended graph or mandatory LMM gate. Distinct truthful, readable output.

**Phase D: replace/optimize only justified components.** Choose acquisition, ASR/OCR/model, retrieval/temporal/ranking alternatives based on measured failure layer and device/quality constraints. New parts can replace old ones entirely; the interface and evidence contract stay stable.

**Phase E: independent evaluation and optional learning.** Human preferences/source group holdout, truthful source-linked results, projected cost/quality frontier. Only if enough rights-cleared independent data, learn ranking and later consider actual encoder fine-tuning.

## Research package map
This blueprint summarizes 50-question answers, earlier deep technical research, and two actual text-only Astra High planning reviews. Companion appendices retain the detailed mechanisms, external sources, alternative designs and unanswered questions. The older stock, models, decoder, database and selector are comparison baselines only. No production switch, code, experiments, model downloads or media processing have been authorized or performed during this design round.
