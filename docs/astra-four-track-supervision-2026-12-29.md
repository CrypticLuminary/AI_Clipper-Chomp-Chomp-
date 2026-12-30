# Astra independent four-track research supervision — 2026-12-29

**Research pre-registration advice, no production changes.** Actual independent Codex CLI `0.169.0`, **gpt-6.3-astra / high**, provider OpenAI, exit 0, read-only sandbox, approval never, ephemeral isolated temporary workspace, public web search enabled; 51 public-web activity markers (not distinct-query count), zero shell markers. Aggregate facts only, no local media/transcript/private document or credential supplied. Full reviewed model answer and sanitized receipt: ignored `outputs/astra-four-track-2026-12-29/`, answer SHA256 `8e7b5b50d8a50e3340a8d8062a9482195032f238b69a0d20f72219c3e32baaba`. This advisory is not a claim that the experiment plans have been executed or that their thresholds were pre-registered before any prior developmental results.

## Why time optimization is the target

Measured B 2831.765s, Story 2400.070s, 9B calls2005.331s, other Story394.739s, outside Story431.695s. Assuming additive unchanged stages, a 15m target leaves Story468.305s (80.5% reduction); 10m leaves168.305s (93% reduction). Deleting all 9B work without replacing it leaves826.434s; 15m then allows only73.566s replacement work if other stages unchanged. New detection must displace costly routing/prep, not simply add another model. Actual B 10 playable, 1 rough shortlist, 0 confirmed publishable; no guarantee of ten viable opportunities. These bounds are conditional arithmetic, not observed speed gains or measured p90.

## Four independent tracks and attribution

| Track | What is genuinely supported | Smallest useful test / control | Recommendation |
|---|---|---|---|
| RHAPSODY | Published podcast replay-index classifier using trained heads and optional HuBERT speech representation; no verified released trained heads. Paper BM25 uses episode title, LLM summaries of 100 transcript segments, validation-derived threshold3.0, F1 .040 on paper's task, trained HuBERT+text .197. | Independent training-free transcript-group lexical/semantic retrieval versus uniform rank and existing stock. Freeze one title or deterministic document-frequency query policy across sources, identical source time/parent utterance IDs. Topic relevance can miss surprising departures or visual events. Raw transcript/campaign/top8 is adaptation, not paper baseline reproduction. | First. |
| TemporalMaxer | Local max pooling is parameter-free *inside* trained temporal detection; I3D features, classification/regression heads, old Linux/Python3.9 runtime. No verified model/license route. | Independently authored 3-bin local max vs 3-bin mean and unpooled controls, same existing features/timestamps/scoring, no new extraction. Retain contributing timestamps; adjacent spikes may spread/merge distinct events. No copied code. | Cheap falsification; reject absent incremental recall or worsened negative/duplicate pressure. |
| ESTimator | Learned CEA anticipation + adaptive OBD, not a raw motion statistic, published ResNet50 feature experiment. Author page code "coming soon." | Fixed previously nominated anchors, same features, compare stock/fixed-duration/transcript pause/adjacent change against causal prediction-error adaptive boundaries. For independent prototype predict via preceding 3 valid features, cosine discrepancy against preceding 30 errors' median+3MAD (proposed only; freeze exact missing/warmup semantics before execution). Better segmentation can still sever payoff. | Second; conditional boundary not event rank. |
| Lighthouse | Released checkpoint possibility: author Zenodo v5 50.8MB CLIP-only Moment-DETR (md5 84adb54a1801f7f2964e3bb5a6e23eaf), ViT-B/32 feature expectation, 150s model limit, learned query-conditioned scores. | Actual released model only after safe checkpoint/provenance/license/isolated-compatible env gate. One authorized short smoke, frozen title/source-neutral query, lexical/MiniLM control; separately report query relevance, saliency, automatic complete cut. 150s windows stride120s →27 windows to cover 3240s, up to4050s window capacity; exact edge/overlap and calibration costs. Eight slots globally. | Last, conditional. Rights field not established; loader uses weights_only=False. No generic CLIP proxy called Lighthouse. |

The author's Lighthouse repo pins NumPy<=1.23.5 whose supported Python versions precede 3.13; no in-place downgrading main environment. Source releases and applicable model/weight/data license must be independently cleared, with exact model/backbone identity and digest, no auto-download scripts or untrusted pickle. Open-source code license does not automatically transfer to weights/data. No download authorized by this document alone.

## Common frozen contract

- Preserve originals, source IDs, stream/timebase/exact PTS, feature versions, existing eligibility, authorization, campaign constraints, context and downstream edit/render/check rules. One intervention per arm; no ensembles/winner stacking. Full eligible source coverage, **8 global investigation slots per fixture**, not 8 per slice/modality/query. Same budget and tie-break (score descending, source timestamp then stable ID). Missing observations explicit.
- Freeze and hash rules, model/feature/query manifest and automatic outputs before evaluation labels. Existing 2 gaming +3 IRL positives are known developmental diagnostics, not independent test. Freeze hard-negative and nearby distinct identities from existing labels, not new post-result cherry-picking; unknown nonlabelled cases are not negatives.
- Same automatic dedup/suppression for all comparable arms; preserve nearby distinct event anchors and report exactly where suppressions occur. Astra proposed temporal IoU ≥0.70 **and** matching automatically derived event identity, or identical parent anchor, as a separate policy candidate, not a silent replacement of stock handling. Never refill after human label inspection; no post-hoc label-directed rescue. One nomination can receive credit for one event, use deterministic one-to-one event matching; duplicate beyond first counted as pressure.
- Direct positive requires the defining evidence actually in packet (spoken/action as applicable), not mere temporal overlap. Report source candidate reach, grounded decisive observation reach, menu oracle, realized complete edit separately. Query-relevant score vs event significance vs complete cut vs delivered/publishable, no conflation.
- Report positive recall@8 distinct/5, gaming /2 and IRL /3; complete positive yield /16 slots and complete-event recall /5, conditional completeness /nominated directly evidenced positives; hard-negative slots +distinct count, unknown count, duplicate slots, nearby-event losses, event-level gain/loss matrix; final technical/shortlisted/confirmed counts separately. Equal 2/5 across different positives isn't improvement.
- For Lighthouse query task, freeze automatic title/source-derived query independent of event labels. Separate human relevance reference from significance label; compare same query/candidate budget with lexical/semantic control. Any label-directed query only isolated oracle after freezing automatic outputs, not promotion credit.

### Conditional boundary test, independent from nomination

Use fixed stock automatic anchors including negatives and duplicates. Equal context and duration constraints; proposed 3 automatic boundary pairs per anchor per arm, compare minimum/mid/max eligible duration as fixed control and existing stock native menu reported separately. Other arms use top-3 automatic valid pairs (missing alternatives remain empty). Auto choose one pair before scoring. Setup, defining action/statement, necessary payoff/reaction, closure and standalone coherence all required, duration and campaign gates unchanged.

Compute menu oracle (at least one proposed pair complete) separately from actually selected complete. Missed nominations remain end-to-end failure, but not counted in conditional numerator; lack of eligible stock anchors = underpowered, not permission to insert labelled anchors. Oracle gain without realized gain means investigate selection. No manual/corrected boundary claimed automatic.

## Proposed development screens (not release approval)

| Check | Screen |
|---|---|
| Nomination | ≥3/5 direct, ≥1 net gain over paired stock AND strongest comparable simple control, both domains represented, no increase in known negatives or duplicates. Compare per-fixture and show event identity losses. |
| Pooling attribution | Nomination screen plus strictly better recall than unpooled and mean. |
| Boundary potential | ≥1 additional distinct oracle-complete positive over strongest equal-menu simple control. |
| Boundary realization | ≥1 additional distinct realized complete positive, no previously complete positive lost. Otherwise diagnostic only, or underpowered if no available anchors. |
| Query retrieval | ≥1 additional distinct query-relevant result over strongest cheap control, no duplicate increase; this is not complete-cut proof. |
| Automatic product candidate | ≥3/5 direct +≥2/5 realized complete; no new hard negatives, duplicate/nearby distinct loss, grounding or authorization regression. |
| Full-source latency | cold p90 ≤900s with quality gates retained; stretch ≤600s. Current one B observation is not baseline p90. |

Developer thresholds are proposed by Astra; if another track already pre-registered different settings, preserve and report them (do not alter after seeing results). Small dev fixture falsifies weak routes; even this screen does not establish generalization. Hold one winner frozen for independent newly annotated source-disjoint holdout with speech-poor events, close successive positives, negative and zero-eligible sources. Freeze holdout size and rule before exposure; if retraining/tuning, obtain fresh holdout.

## Resource and provenance requirements

Pilot resource suggestions: ≤5GiB added peak disk incl deps/cache/temp; retain ≥10GiB free; ≤5.5GiB total GPU peak and no OOM, one GPU job, no new trained models for tracks 1–3, one verified checkpoint/backbone only for Lighthouse, zero paid inference. These are ceilings, not spend targets, and parent may impose tighter limits. Reuse existing feature caches where compatible exact preprocessing/PTS/permissions; do not duplicate decoding, or count shared feature generation as zero in standalone cold deployment. Isolated official downloads only if authorized and verified; preserve main venv and original media.

Cold fresh process + model unloaded/no source-specific reusable results (record OS cache condition); warm model resident with explicitly listed reusable feature assets; cached-feature replay separate category. Record raw stage spans incl decode/ASR/scan/features/model load/transfers/inference/query construction/overlap/selection/story tokens/render/decoded validation, actual backend/precision and resource peaks, no silent fallback. Screening 1 cold+3 warm where cheap; expanded surviving config ≥10 cold/10 warm full-source paired runs with raw times, median and nearest-rank p90 (preliminary with10), only with subsequent supervisor approval. Single fixture replay cannot claim end-to-end latency. Distinguish:
1. paper/code inspection,
2. synthetic compatibility,
3. independently authored adaptation on real source evidence,
4. verified released-model actual inference,
5. full published reproduction,
6. held-out product validation.

## Recommended sequence and stop

Re-establish stock identity/anchor/evidence reach and same budget; transcript-group nomination first; separate boundary-menu generation next; cheap pooling replay; Lighthouse only if remaining visual-evidence gap and verified rights/safe exact runtime. Inexpensive nomination failing to improve recall without raising negatives/duplicates and boundary menu failing to add one complete cut means stop these adaptations and revisit evidence/index, not make judge larger. No broad deployment or report of 10 clips just because ten MP4s are playable.

## Source evidence (primary, independently checked where indicated)

- RHAPSODY [paper including BM25 (§3.2) and Table 2](https://arxiv.org/html/2505.19429), [author repository](https://github.com/younghanstark/rhapsody), [BM25 script](https://raw.githubusercontent.com/younghanstark/rhapsody/master/methods/bm25.py).
- TemporalMaxer [paper](https://arxiv.org/abs/2303.09055), [author repository](https://github.com/TuanTNG/TemporalMaxer).
- ESTimator [ICCV 2025 paper](https://openaccess.thecvf.com/content/ICCV2025/papers/Jung_Online_Generic_Event_Boundary_Detection_ICCV_2025_paper.pdf), [authors' project page indicating code coming soon](https://carpedkm.github.io/projects/online_gebd/index.html).
- Lighthouse [official README](https://github.com/line/lighthouse), [author weight release v5](https://zenodo.org/records/13960580) (indexed primary listing independently confirms file name, size, md5; full direct page access unavailable in supervisor browser, rights unresolved), [actual checkpoint loader](https://raw.githubusercontent.com/line/lighthouse/main/lighthouse/models.py), [package constraints](https://raw.githubusercontent.com/line/lighthouse/main/setup.py), [vision encoder](https://raw.githubusercontent.com/line/lighthouse/main/lighthouse/feature_extractor/vision_encoder.py), [NumPy 1.23.5 release](https://github.com/numpy/numpy/releases/tag/v1.23.5), [PyTorch serialization safety](https://docs.pytorch.org/docs/stable/generated/torch.load.html).

Astra supplied research guidance only; other agents own actual trials and their pre-registration, execution and integrity evidence. No actual local decode/model run, external private content transfer, production edit, commit or push performed in this supervisory assignment.

