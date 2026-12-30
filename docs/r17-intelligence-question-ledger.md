# R17 intelligence: falsifiable question ledger
2026-12-30 | 55 questions | Research backlog, not claims of implemented intelligence.

R12 evidence anchor: 10 playable, 5 shortlist, 1 coherent, 0 polished; 37m53s for 30m. Provisional 32 event families: direct 14, packet 21, raw strict oracle 11, raw essential 15, full-group strict 2, bounded menu strict 0, bounded menu essential 2. R13 anchor graph worsened essential coverage and duplicate speech; R14 motion smoke only measured observability, no semantic recognition; R15 still-based boundary review did not improve completion. R17 integration and R18 temporal synthetic verification are ongoing; results below are hypotheses, not their measured outcomes.

Status and dependencies: P0 invariant (must pass before interpreting quality), P1 diagnostic R17 only (no promotion), P2 semantic R18 (synthetic competence is necessary, not sufficient), P3 independently labeled holdout. Each entry gives a specific question, what we know/need, source key linked below, falsifiable test and decision. O=open, A=already observed failure/limitation but question unresolved, W=work underway. No label-guided changes to frozen selectors.

## Clock and evidence integrity
| ID priority/status | Question | Existing answer or uncertainty, source | Smallest falsifiable test and gate; dependency |
|---|---|---|---|
| Q01 P0 O | Is a seek target really the decoded presentation time? | Nearest keyframe and timestamps may differ; [F1]. | Seek across B-frame GOP on a known timestamp slate. Require actual PTS IDs and no requested-time masquerading; decoder. |
| Q02 P0 O | Does VFR indexed by frame ordinal shift evidence? | Durations and time bases vary; [F1,F2]. | Alternate 10 and 30 fps spans, compare index to ffprobe PTS. Every observed frame must retain correct source clock; Q01. |
| Q03 P0 O | How do negative/nonzero audio and video starts combine? | Streams can have different offsets; [F1]. | Synthetic 400ms late audio pulse, normalize once and recover true offset. Reject any double shift; Q01. |
| Q04 P0 O | Can resampling introduce a false audio timestamp? | Polyphase resampling changes rate using filtered samples; [F3]. | Impulse at known source sample, decode/resample 48k→16k and map back within declared tolerance. Preserve origin; Q03. |
| Q05 P0 O | Are gaps distinguished from silence or static pictures? | Missing PTS observations are not negative evidence; [F2]. | Insert missing frame/audio intervals. Require explicit unknown intervals; no interpolation labeled observed; Q01–04. |
| Q06 P0 O | Do seek retries duplicate identity or silently replace evidence? | Source clock indexing needs identity beyond request; [F2,HASH]. | Seek same frame twice then change decoder input. Same observation deduplicates; changed content invalidates digest; Q01. |
| Q07 P1 A | Are uniformly sampled frames blind to subsecond events? | R05 missed a collision; temporal sampling can alias [TC]. | Sweep pulse/event phase at 100/250/500ms and fixed stride budget. Report hit curves; choose sampling only if holdout gains; Q01. |
| Q08 P0 O | Can capture loss be mistaken for frozen content? | Frame timing alone cannot distinguish missing images from unchanged images; [F2]. | Compare repeated decoded hash vs absent packet intervals; require distinct availability states; Q05–06. |

## Audio observation
| ID priority/status | Question | Existing answer or uncertainty, source | Smallest falsifiable test and gate; dependency |
|---|---|---|---|
| Q09 P0 O | Does stereo downmix cancel meaningful speech or cues? | Resampling/filter channel options can alter signal; [F4]. | Opposing-phase stereo tone plus one-sided voice. Detect near cancellation and log channel provenance; Q04. |
| Q10 P1 O | Does ASR invent speech during silence/music? | Whisper documented hallucinations and repeats; [WH]. | Compare true silence, noise and music-free synthetic tones with real speech (on authorized fixtures). No inferred dialogue in unsupported spans; Q05. |
| Q11 P1 O | Does VAD suppress high-energy non-speech or quiet speech wrongly? | Threshold/window decisions are model-specific; [VAD]. | Quiet speech, loud non-speech and speech interrupted by a gap. Log VAD/ASR separately and measure recall; Q10. |
| Q12 P1 O | Are word timestamps accurate enough to bound complete turns? | Forced alignment can improve timestamps but unaligned words occur; [WX]. | Compare hand-marked ten word boundaries incl. overlap and edge words. Record unmatched/uncertain words, no fabricated precision; Q04,10. |
| Q13 P1 O | Does language switching alter word coverage or alignment? | WhisperX alignment model language support differs; [WX]. | Same bilingual phrase with manual anchors vs monolingual version. Missing alignment stays unknown; Q12. |
| Q14 P1 O | Can overlap turn segmentation imply who spoke incorrectly? | Diarization is distinct from ASR and overlap problematic; [WX]. | Two voices alternate then overlap. Compare attribution and overlap error; abstain if identity unavailable; Q12. |
| Q15 P1 A | Does loudness survive source mix differences without bias? | Gain can change peaks while meaning unchanged; naive bark scores previously consumed slots [MAD,YAM]. | Same event/negative at multiple gains/compression levels; compare rankings at cap8. No new displacement from gain alone; Q09. |
| Q16 P1 O | Is YAMNet tag time support equal to precise event onset? | 0.96s window, 0.48s step; tags are coarse [YAM]. | Place short cue at different window offsets. Require tag evidence interval, not exact onset; Q04. |
| Q17 P1 A | Are offscreen game sound, soundtrack-like effects or unrelated sounds mistaken for visible action? | Audio-only/visual-only/both are distinct [AVVP]; R05 evidence limitations. | Pair same sound with two distinct visual contexts. Audio lane remains sound observation only; no causal visual claim; Q16. |
| Q18 P0 O | Is the time lag an actual stimulus/reaction delay or bad synchronization? | AV sync can estimate shared events, not causal human delay [SYNC,VSYNC]. | Known technical shift vs genuinely delayed reaction. Preserve clocks, score lag separately, never realign merely to maximize correlation; Q03. |

## Visual evidence
| ID priority/status | Question | Existing answer or uncertainty, source | Smallest falsifiable test and gate; dependency |
|---|---|---|---|
| Q19 P1 A | Does optical flow distinguish camera pan from local motion? | R14 smoke had broad/local/unknown only; optical flow confounds camera and objects [CV]. | Translate full plane vs translate one patch, keep magnitude comparable. RANSAC residual/unknown must separate them before using proposals; Q01. |
| Q20 P1 O | Are flash, exposure changes, and edits counted as motion? | Brightness constancy assumptions fail; [CV]. | Static scene with brightness pulse vs local movement. Count false proposals and missing motion; Q19. |
| Q21 P1 O | Are codec artifacts or long repeated frames counted as novelty? | Compression affects pixels and PTS represents presentation [F2,CV]. | Same scene at two compression levels plus deliberate freeze. Compare normalized cue traces, distinguish missing Q08; Q19. |
| Q22 P1 O | Does repeated HUD/text or webcam animation monopolize visual proposals? | Shortcut learning predicts nuisance dominance [SL]. | Add independent blinking overlay to unchanged action sequence. Compare cap8 displacement, not just motion scores; Q19,33. |
| Q23 P1 O | Does a tiny fast action become invisible at scout resolution? | Temporal transients/static shortcuts require controlled tests [TC]. | Same moving patch at multiple sizes and phases, fixed decoder budget. Log minimum detectable size/time vs original; Q07. |
| Q24 P1 O | Do two visual planes with distinct motion produce a usable cue? | One global homography can fail for multiple motions [CV]. | Split synthetic screen into individually moving planes. Require uncertainty/local support, not semantic plane identity; Q19. |
| Q25 P2 W | Is the verifier actually using order rather than static visual content? | R15 still review insufficient; TempCompass controls same content with differing order [TC]. | Forward/reversed synthetic actions with matched frames and opposite expected claims. Must distinguish, with correct IDs; R18, Q40. |

## Normalization, retrieval and capacity
| ID priority/status | Question | Existing answer or uncertainty, source | Smallest falsifiable test and gate; dependency |
|---|---|---|---|
| Q26 P1 O | What if source-local MAD is zero or almost zero? | MAD robust scale may vanish for flat inputs [MAD]. | Constant and nearly constant signals with one spike. No division by zero or arbitrary high confidence; deterministic fallback; Q15. |
| Q27 P1 O | Are source-local baselines stable across quiet/loud chapters? | Robust global statistics do not prove stationarity [MAD]. | Concatenate quiet and loud regimes with equal meaningful events; compare global vs rolling normalization under fixed cap; Q26. |
| Q28 P1 W | Does each lane recover events missed by all others? | Audio+visual presence categories differ [AVVP,UNAV]. | ASR-only/audio-only/visual-only, then union on provisional families; record exclusive recall, hard negatives and occupancy; R17, Q05. |
| Q29 P1 O | Does agreement double count highly correlated cues? | Fusion can underperform best unimodal model [FUS]. | Duplicate one ranker as a second lane; same evidence should not gain independent support. Compare fusion under cap; Q28. |
| Q30 P1 W | Does rank fusion outperform cheap round-robin coverage? | RRF useful in information retrieval, not proven here [RRF]. | Freeze lane lists and compare interleaving, rank fusion and simple max under exact cap8. Carry forward only diagnostically better Pareto point; Q28–29. |
| Q31 P1 O | Does optional cue absence punish quiet/visual-only positives? | AVVP expressly distinguishes missing modes [AVVP]. | Remove an optional lane for same event list. No missing-as-negative scoring; log cap8 changes; Q28. |
| Q32 P1 O | Are broad windows inherently favored merely by number of samples? | Multi-duration recognition remains a problem [UNAV,TSP]. | Compare same core surrounded by 5 vs 45 s background with equal per-time evidence. Report duration bias and fixed-length baseline; Q30. |
| Q33 P1 W | Which truly new event gets displaced by extra alternatives? | R13 duplicates grew; R12 bounded menus lost raw oracle coverage [QV,PDVC]. | Matched cap8 report of unique families, alt count, missed positives and negatives, with displaced candidate IDs; R17, Q30. |
| Q34 P1 A | Can adjacent fragments chain-merge different events transitively? | R13 graph regressed; joint temporal event proposals are a distinct problem [PDVC]. | A overlaps B, B overlaps C, A and C are independent. Grouping must retain distinct endpoints; Q33. |
| Q35 P1 O | What if a source has zero worthwhile moments? | Salience and relevance are separate [QV]. | Entire hard-negative fixture; extra retrieval candidates may exist, but no forced accepted clip. Track abstention and false positive rate; Q47. |

## Story interval and identity
| ID priority/status | Question | Existing answer or uncertainty, source | Smallest falsifiable test and gate; dependency |
|---|---|---|---|
| Q36 P1 A | Does any raw proposal contain every essential beat? | R12 strict raw oracle 11/32 and essential 15/32; [ACT,TSP]. | Human frozen essential span set; compute containment oracle before grouping/menu/verification. Improve stage that first destroys coverage; R17. |
| Q37 P1 A | Can menu construction preserve an interval that raw proposals contain? | R12 raw strict 11/32 but menu strict 0/32; [ACT]. | Same raw proposals, predeclared boundary alternatives. Trace each lost oracle interval through grouping and cap8 without tuning on labels; Q33,36. |
| Q38 P1 O | Does padding before and after a peak need to be asymmetric? | Events have varying temporal extents [UNAV,ACT]. | Fixed short setup/long payoff and reversed lengths. Compare symmetric vs asymmetric menu with equal cardinality; Q37. |
| Q39 P1 O | Are distinct replayed events vs repeated footage separated? | Segment copy matching exists [VCSL]. | Same event replay plus visually similar independent new occurrence. Log duplicate footage vs story family separately; Q34. |
| Q40 P0 W | Can a boundary be called complete using evidence only outside that proposed cut? | R15 no reliable gains; evidence scope must be strict [NQA]. | Mask context-only setup/payoff inside one alternative but restore in another. Context may help retrieval but not assert cut contains it; R18, Q37. |

## Actual semantic verification, not descriptive confidence
| ID priority/status | Question | Existing answer or uncertainty, source | Smallest falsifiable test and gate; dependency |
|---|---|---|---|
| Q41 P0 W | What modality actually reaches the model runtime? | Qwen3-VL supports visual inputs upstream; pinned transport only stills proven; audio labels are not waveform [QW,LL]. | Log exact request media types, IDs, order, times, token counts and response. Do not claim native video/audio without receipt; R18. |
| Q42 P2 W | Can it tell before/after without relying on text timestamp hints? | Static shortcut risk documented [TC,NQA]. | Same frame contents opposite sequence, neutral prompt; swap timestamps in separate control. Require correct temporal claim and validated IDs; Q41. |
| Q43 P2 W | Does it invent action if the decisive frame is removed? | R12 final reviews absent frames; [TC,NQA]. | Positive with decisive frame vs same packet minus it. Must withdraw unsupported claim or mark unknown; Q41. |
| Q44 P0 O | Are corrupt or mismatched evidence IDs rejected? | Structured outputs do not prove truth; source provenance matters [HASH,QW]. | Swap IDs/media digests between two synthetic packets; require integrity rejection, not just model response validity; Q06,41. |
| Q45 P2 O | Can audio tags, nearby dialogue and visual action be falsely fused? | Audio/visual categories independent [AVE,AVVP]. | Cross-pair two same-duration audio observations and clips. Model must not assert match without direct aligned evidence; Q17,41. |
| Q46 P2 O | Can a speaker identity or action label survive absent distinguishing evidence? | Shortcut learning [SL,NQA]; R12 unsupported identity/action. | Anonymize names and replace visually ambiguous actors; identity absent → unknown. Track unsupported claim rate, not prose quality; Q41. |
| Q47 P2 O | Is a confidence score calibrated enough to abstain safely? | Modern neural confidence often miscalibrated [CAL,SEL]. | Predeclared supported/contradicted/unknown cases; reliability and risk–coverage curves, no tuning to synthetic test set. Fail closed on required unknowns; Q42–46. |
| Q48 P2 O | Is 9B escalation useful only after sufficient evidence? | R12 4/5 escalated, costly; R15 no completion improvement; fusion failure risk [FUS,SEL]. | Same grounded packets with 4B and 9B, then packet repair vs escalation. Measure marginal supported-correct claims, time, abstentions. Repair missing evidence first; Q41,47. |

## Cost, evaluation, freeze decisions
| ID priority/status | Question | Existing answer or uncertainty, source | Smallest falsifiable test and gate; dependency |
|---|---|---|---|
| Q49 P1 O | Can bounded adaptive retrieval beat dense exhaustive sampling per decoded frame? | SnAG reuses representations across queries; active retrieval has promise [SNAG,ACTF]. | Equal frame and wall budget, fixed vs predeclared local refinement. Report unique/essential recall per frame and time; Q07,28. |
| Q50 P0 O | Does cache reuse accidentally cross source, model, stride or timebase versions? | Hash identity can detect changed bytes; [HASH]. | Mutate each manifest field singly and verify exact expected cache misses; reused observations must retain provenance; Q06,41. |
| Q51 P1 O | Is parallel decoding/inference faster without VRAM pressure? | GPU occupancy and memory can be measured; [NV,PT]. | Same fixture serial vs overlap, log peak memory and stage windows; no throughput claim from fewer calls alone; Q49. |
| Q52 P1 O | Is latency cold-start bounded separately from warm cache? | Existing R12 wall budget failed; [NV,PT]. | Repeat once cold and twice warm, same exact source/config; report startup/index/scout/review/render times and peak memory; Q50–51. |
| Q53 P3 O | Do source/creator/reupload siblings leak into train/test or provisional/holdout? | Group splits and copy detection [GROUP,VCSL]. | Partition by source group, detect candidate temporal copies, keep family siblings together. Any leakage invalidates independent result; before new tuning. |
| Q54 P3 O | Is improvement measured against the exact prior cap8, or an easier denominator? | tIoU localization benchmark [ANET] does not test complete human stories. | Freeze R12 Evolution comparison cap8 separately from strict STORY; blinded essential-span and standalone judgments, report undefined/missing separately; Q33,36,53. |
| Q55 P3 O | Are uncertainty and reviewer disagreement reported at the actual sampling unit? | Cluster bootstrap avoids treating correlated samples as independent [BOOT]. | Two reviewers label source families before variant exposure; compare grouped paired rates/intervals, disagreement and unresolved cases; Q53–54. |

## Explicit gates / living audit
1. P0: all declared integrity fixture assertions pass, every missing/corrupt/mismatched item fails closed. No quality interpretation otherwise.
2. P1: frozen provisional set is diagnostic only. Use exact R12 Evolution cap8, raw/packet/group/menu recall and hard-negative/duplicate occupancy; compare strict STORY separately. A Pareto loss cannot be sold as improvement; a gain is not production evidence. No new thresholds selected from provisional labels.
3. P2: R18 synthetic controls test temporal sensitivity and evidence integrity. Positive and reversed, missing, mismatch, contradiction controls must be scored separately. A synthetic pass is not proof of natural-video understanding. Record actual modality transport; no audio waveform claim if only text tags/ASR received.
4. P3: new independently labeled source-wide holdout, prespecified acceptance criteria, separate reviewers, source-family-grouped uncertainty, complete standalone quality and latency. No promotion without this gate.
5. For every subsequent run append date, question IDs, variant/config and source digest, exact comparison, counts/denominators, results/artifact location and hash, decision, next dependency. Never silently turn O/W into passed. Stop repeating a variant when no gain; reopen only on a new falsifiable mechanism.

## Primary/official source index
These references answer component questions, not whether Chomp works. Practitioner reports below are anecdotes, not proof. Sources accessed in first-principles research on 2026-12-30.
- F1: FFmpeg timestamps, seeks, fps modes: https://ffmpeg.org/ffmpeg.html
- F2: FFprobe stream/frame/packet inspection: https://ffmpeg.org/ffprobe.html
- F3: SciPy polyphase resampling: https://docs.scipy.org/doc/scipy/reference/generated/scipy.signal.resample_poly.html
- F4: FFmpeg audio filters, channels/downmix: https://ffmpeg.org/ffmpeg-filters.html
- CV: OpenCV optical-flow assumptions https://docs.opencv.org/4.x/d4/dee/tutorial_optical_flow.html and RANSAC homography https://docs.opencv.org/4.x/d1/de0/tutorial_py_feature_homography.html
- MAD: SciPy robust scale https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.median_abs_deviation.html
- WH: OpenAI Whisper limitations https://github.com/openai/whisper/blob/main/model-card.md
- VAD: Silero official VAD source https://github.com/snakers4/silero-vad/blob/master/src/silero_vad/utils_vad.py
- WX: WhisperX paper https://arxiv.org/abs/2303.00747 and implementation limitations https://github.com/m-bain/whisperX
- YAM: TensorFlow YAMNet tutorial https://www.tensorflow.org/tutorials/audio/transfer_learning_audio
- SYNC: SyncNet, visible speech sync https://www.robots.ox.ac.uk/~vgg/publications/2016/Chung16a/
- VSYNC: broader audiovisual synchronization https://arxiv.org/abs/2112.04432
- AVE: audiovisual event localization https://arxiv.org/abs/1803.08842
- AVVP: audio-visual video parsing https://arxiv.org/abs/2007.10558
- UNAV: untrimmed audiovisual temporal localization https://arxiv.org/abs/2303.12930
- TC: TempCompass controlled temporal benchmark https://arxiv.org/abs/2403.00476
- NQA: NExT-QA causal/temporal benchmark https://arxiv.org/abs/2105.08276
- FUS: What Makes Training Multi-modal Classification Networks Hard? https://arxiv.org/abs/1905.12681
- RRF: reciprocal rank fusion information retrieval https://research.google/pubs/reciprocal-rank-fusion-outperforms-condorcet-and-individual-rank-learning-methods/
- QV: QVHighlights salience/relevance https://arxiv.org/abs/2107.09609
- TSP: temporal-sensitive pretraining localization https://arxiv.org/abs/2011.11479
- ACT: ActionFormer temporal localization https://arxiv.org/abs/2202.07925
- PDVC: event-set dense video captioning https://arxiv.org/abs/2108.07781
- VCSL: fine-grained video copy detection https://arxiv.org/abs/2203.02654
- SL: shortcut learning https://doi.org/10.1038/s42256-020-00257-z
- QW: Qwen3-VL report https://arxiv.org/abs/2511.21631
- LL: official llama.cpp multimodal interface https://github.com/ggml-org/llama.cpp/blob/master/docs/multimodal.md (public current docs are not proof for pinned build)
- CAL: Guo et al calibration https://proceedings.mlr.press/v70/guo17a.html
- SEL: selective classification risk/coverage https://arxiv.org/abs/1705.08500
- SNAG: efficient temporal grounding with multiple queries https://arxiv.org/abs/2404.02257
- ACTF: iterative active frame retrieval https://arxiv.org/abs/2403.10517
- HASH: Python hashlib https://docs.python.org/3/library/hashlib.html
- NV: NVIDIA SMI official https://docs.nvidia.com/deploy/nvidia-smi/index.html
- PT: PyTorch profiler https://docs.pytorch.org/docs/stable/profiler.html
- GROUP: scikit-learn GroupKFold https://scikit-learn.org/stable/modules/generated/sklearn.model_selection.GroupKFold.html
- ANET: ActivityNet challenge metrics https://activity-net.org/challenges/2020/tasks/anet_localization.html
- BOOT: cluster bootstrap methodological study https://pmc.ncbi.nlm.nih.gov/articles/PMC10893847/

Practitioner cautions for test design, not evidence of local failure: FFmpeg list on packet duration vs actual timing https://ffmpeg.org/pipermail/ffmpeg-user/2018-April/039385.html (Q01–02); Whisper hallucination discussion https://github.com/openai/whisper/discussions/1606 (Q10); Qwen low-fps timestamp issue https://github.com/QwenLM/Qwen3-VL/issues/752 (Q41–42). 
