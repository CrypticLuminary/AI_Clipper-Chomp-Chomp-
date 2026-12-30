# Astra latency architecture research — 2026-12-29

**Research only; no production change.** Actual independent Codex CLI session: `codex-cli 0.169.0`, model `gpt-6.3-astra`, effective reasoning effort **high**, provider OpenAI, exit 0, read-only sandbox, approval never, fresh ephemeral temporary workspace, public search enabled. Sanitized receipt recorded 22 public-web activity markers and zero shell-command markers (not a query count). Aggregate engineering metrics only were supplied; no local footage, transcripts, credentials or repository access was needed. Full reviewed model answer and receipt are retained in ignored `outputs/astra-latency-2026-12-29/`; raw response SHA-256 `e2b7b9cd9f3449bfba75c48acc8d838e60a8866a6928025f27d109dc27b7a4fc`. This is architecture guidance, not benchmark proof.

## 1. Measured critical path and ranked recommendation

B, 54-minute 4K/17 GiB source, RTX4050 6GB/Windows:

| Stage | seconds | share of 2,831.765 s |
|---|---:|---:|
| internal CUDA ASR | 125.788 | 4.4% |
| visual scan | 192.0 | 6.8% |
| 9B calls, 34 completed | 2005.331 | 70.8% |
| 4B calls, 2 completed | 33.489 | 1.2% |
| rest of Story, inter-scene preparation and timeout | 361.250 | 12.8% |
| render | 92.611 | 3.3% |
| unaccounted remainder | 21.296 | 0.8% |

Story took 2400.07s (~84.8% of end-to-end); only 17/37 scenes reviewed; 10 technically playable drafts, 1 rough editorial shortlist, **0 confirmed ready**. The sticky promotion after two legitimate 4B declines allocated time to partial CPU/GPU 9B (16/33 layers), not evidence-backed promising events. Its measured 9B scout p50/p90 64.32/76.36s; judge 35.68/111.17s; interscene prep 17.02/19.27s. Prefill ~1018s and generation ~987s: both matter. Removing all 9B time alone leaves 826.434s (13m46s), before any replacement work. Thus optimize **calls and candidate value** before low-level media throughput.

1. **Routing**: propose fixed 4B first, one constrained verifier where evidence allows, no sticky upgrade on a legitimate negative, bounded extra evidence then one retry. Default 9B budget zero is a *test arm*, not an adopted change; introduce at most 1–2 only after measured incremental valid rescues. Preserve legitimate reject/abstention versus invalid technical response. R06 cached 4-frame 4B scout/judge ~9–10s each but not the full B packet; 9B judge23–25s invalid/no rescue; p50 simulation 37/37 scouts, p90 33/37, no real end-to-end proof.
2. **Event-first candidate retrieval**: preserve source-clock ASR words, speaker provenance/uncertainty, pauses and visual cues; generate question–answer, setup–payoff and conflict–resolution chains crossing scene boundaries. Use existing cached MiniLM lexical/semantic retrieval as optional evidence, not standalone significance. Rank distinct events by campaign match, evidence completeness and novelty before choosing boundary variants; include independent visual-only exploration quota so dialogue does not crowd out silent action. Model directly compares observed boundary IDs with setup/action/payoff/aftermath evidence, not guessed timestamps. Test a zero-generative-discovery baseline. Astra's 40–80 inexpensive proposals, 16 initial distinct candidates expanding to24 and ~25% visual quota are hypotheses only, not tuned thresholds. R05 lost closure/duplicate margin; R07 recovered one known reply but 0/5 complete; R08 failed to add positives; R09 YAMNet was .469s inference but added hard negatives, no complete-cut improvement. Do not re-adopt these blindly.
3. **Evidence reuse and coalesced decode**: original immutable source, exact PTS/time base/stream and transform/version keyed thumbnail/cache; keep candidate/evidence and campaign decisions separate. Sort requests and group nearby ranges to avoid repeated keyframe seeks; CPU prefetch next candidate under one decoder owner, bounded 2-candidate queue and at most two preparation workers initially. Compare same-frame CPU baseline, grouped CPU, then NVDEC-scaled selected-frame readback. Keep exact existing high-resolution evidence where necessary; duplicate original file/proxy not required. NVDEC support is codec/profile/build-dependent; don't assume small target resolution avoids full reference-frame decoding, and preserve VFR PTS, frame order, original audio stream and output semantics. A full 1Hz RGB 320×180 54m scan would retain ~534 MiB uncompressed; prefer compact features/bounded cached stills.
4. **One GPU compute owner**: ASR then verified idle-unload (640 MiB peak savings already measured), then resident 4B. Do not load both models or ASR+story concurrently. Overlap CPU retrieval and preparation first; ASR+NVDEC feasibility second. Test one inference slot before multiple; provisional 768MiB VRAM headroom is a guard, not a demonstrated safe threshold. Abort for paging/OOM/thermal or quality issues. Keep CPU fallback explicit.
5. **Actual token/time reuse**: stable instructions prefix, varying evidence last; measure cache hits, actual prefill/image encoding/generation separately. Compact 64–128 token structured output is experimental and must retain evidence IDs, boundaries, verdict, closure and reason; compare semantic accuracy, not JSON validity only. Test logical/physical batch separately from multi-slot, avoid speculative decoding or extra resident model on 6GB until evidence. No speed credit assumed from caching.

## 2. Numeric budgets, not promises

Under unchanged measured ASR + scan + render, serial base =410.399s. Ideal simultaneous ASR and scan, then render, base =284.611s; no overlap proven. ASR-only plus render =218.399s, but unacceptable as general-purpose default without matching visual recall. A valid warm source index and transcript could leave render92.611s plus other work. These are *conditional* floors; no absolute physical minimum known.

Allocate a speculative 60s for all other prep, index, startup, final checks and overhead (includes measured 21.296s remainder); that requires eliminating most repeated 17–19s interscene work. Assume 10s or16s per one-pass 4B verification, not measured distributions; original B's 2 calls averaged16.7445s.

| deadline | serial inference seconds (10s/16s calls) | ideal overlap inference seconds (10s/16s calls) |
|---|---:|---:|
| 5m | -170.4 (0/0) | -44.6 (0/0) |
| 10m | 129.6 (12/8) | 255.4 (25/15) |
| 15m | 429.6 (42/26) | 555.4 (55/34) |

A complete 9B scout+judge+prep sums component p50≈117s and p90≈207s, not measured joint percentile. At 15m serial gives only ~3 or2 such review cycles.

| Hypothetical workload, no 9B | 10s/call | 16s/call |
|---|---:|---:|
| cold serial: 20 verified candidates +4 retries | 11m50 | 14m14 |
| cold ideal ASR/scan overlap: 12+3 | 8m15 | 9m45 |
| warm valid index: 12+2 | 4m53 | 6m17 |

These are estimates conditional on unchanged render costs (roughly same ten output workload), not performance results. Five minutes cold isn't credible at current stage costs; 15m first measurable target, 10m cold conditional, five minutes only an indexed-repeat aspiration. Ten qualified from20 requires ≥50% realized yield; from12 ≥83.3%; neither established. Return the actual qualified count and statuses at deadline, including zero, never padding or mixing framing diagnostic/manual review into final accepted. Separate technical previews, candidate evidence, human-confirmed editorial readiness.

## 3. Experiments, quality and stop gates

Astra proposed a larger programme. Start with a bounded existing frozen-fixture pilot under supervisor approval, before authorizing the multiple-hour held-out experiments below. Do not use labels to retrieve or construct candidate packets.

**E1 — routing / call economics:** replay exact frozen evidence across existing routing, fixed 4B identical prompts, single-pass concise 4B; 9B only disjoint uncertain/stratified comparisons. Forward/reverse/shuffle order to expose sticky routing. Freeze observations, record latency per stage/call, model/device/invalid/valid declines/rescues; blind complete-cut, negative, duplicate, context and timestamp gates. Use existing frozen 8 real +4 synthetic as cheap *diagnostic*, known limited and repeated; no claim of noninferiority on tiny data. Expanded preregistered test: 60 packets with 24 positives,24 hard negatives,12 duplicate variants, target ≥60% inference-time decrease, ≥23/24 positives preserved and zero added accepted negatives, duplicates or grounding/authorization failures versus stock. Astra estimate 2–4 GPU-hours for expanded stage; not approved by this research. Because stock itself confirmed zero ready on B and real small judges failed, acceptance must require some positive complete identities, not just equal rejection. 9B enabled only with valid net rescues.

**E2 — candidate recall / event versus frame:** same candidate budget, compare stock scene order, deterministic ASR event chains, visual source-derived features and hybrid; use blind label-after-freeze distinct-event recall + complete-cut availability at 12/20/30, negatives/duplicates, per modality; no model required at initial discovery stage. If no additional complete positives, reject rather than use score inflation. Expanded held-out 6 independent 45–60m videos (2 dialogue,2 visual,2 mixed) with annotators marking all eligible opportunities incl fewer-than-ten cases, aim 90% recall@30 and 10 distinct complete opportunities@20 where >=10 exist, with better qualified/sec. Separate development/held-out. Astra estimates 4–8 GPU +16–24 reviewer hours (expanded only).

**E3 — actual decode and scheduling:** small authorized VFR/4K source excerpt, exact same requested PTS and transforms, baseline repeated extraction vs grouped CPU vs grouped NVDEC after checking local FFmpeg capability. Measure elapsed, frame/PTS correctness and bytes, decoded audio, decoder utilization, VRAM/headroom, CPU/disk. No GPU contention during tests. Benchmark prefix/cache and compact structured outputs independently so no stacked claims. Only once E1/E2 justify quality, compare serial vs bounded overlap using winning architecture; cold startup and legitimate warm index separate, randomize repeated order. Expanded proposal: 3 held-out sources ×3 cold/3 warm repetitions per configuration, 12–20 GPU-hours estimates, not immediate scope. End-to-end cold median <900s first with blind quality; 600s only after measured overlap; keep extra scheduling complexity only if ≥20% end-to-end improvement and no semantic/technical regression. p90 requires sufficient repeats, not sums of p90 component times.

For delivered outcomes, blind two human judges (third adjudicator) review campaign, meaningful standalone setup/payoff/closure, contextual fidelity, titles/captions/framing and no unauthorized media. Independently decode final delivered output, audio/PTS/duration/sync; track duplicate event identities separately from near-identical edits. Count independently qualified clips at 5/10/15m, time-to-first/fifth/tenth only if reached, never assume ten possible. No broad redesign/route adoption based solely on simulation or research.

## 4. Primary technical documentation independently checked

- [Installed llama.cpp b13099 server documentation](https://github.com/ggml-org/llama.cpp/blob/b13099/tools/server/README.md): cache_prompt enabled by default, common-prefix KV reuse, slot/timing support; backend batch sizes can affect logits. The exact installed build documents reuse of the common token prefix; multimodal embedding reuse or identical outputs cannot be assumed merely from stable image IDs. Inspect actual counters and same-evidence quality.
- [Installed llama.cpp b13099 grammar documentation](https://github.com/ggml-org/llama.cpp/blob/b13099/grammars/README.md): constrained grammar and subset of JSON Schema are supported; grammar performance caveats, and schema alone does not instruct the model. Validate allowed IDs and semantic grounding after response.
- [FFmpeg main options](https://ffmpeg.org/ffmpeg.html#Main-options): accurate input seeking usually decodes from an earlier seek point. Coalesced exact extraction can avoid redundant work but must be measured against stock exact source clocks.
- [NVIDIA FFmpeg hardware acceleration](https://docs.nvidia.com/video-technologies/video-codec-sdk/13.1/ffmpeg-with-nvidia-gpu/index.html) and [NVDEC API guide](https://docs.nvidia.com/video-technologies/video-codec-sdk/13.1/nvdec-video-decoder-api-prog-guide/index.html): device-resident decoding/scaling and supported profile tables, not proof of local build compatibility, actual equivalent frames or VRAM behavior. NVENC already verified but does not establish decoder behavior.
- [CUDA 12.6 concurrent execution guide](https://docs.nvidia.com/cuda/archive/12.6.0/cuda-c-programming-guide/index.html#asynchronous-concurrent-execution): hardware-dependent concurrency, context constraints and transfer requirements, not guarantee of full overlap.

**Supervisor decision requested:** First E1 + E2 short, frozen no-label-selection diagnostic, then same-frame decode microbench if worthy. Preserve current fallback and quality/permission gates; do not spin hours on full redesign. This latency report complements prior `docs/astra-platform-architecture-2026-12-29.md` and does not supersede empirical research results.

