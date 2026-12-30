# Chomp-Chomp: future learned visual-encoder path — research only
Date: 2026-12-30. Status: deferred until first-principles intelligence audit and baseline/oracle measurements are completed. No media acquisition, download, inference, model training, paid API, code change, or commit was performed for this report. This is a proposed research design, not a demonstrated solution.

## 1. Is the proposed idea sound?

Yes, with a critical distinction. Large collections of short videos can help a visual encoder learn recurring high-value visual patterns, but *finished Shorts are not ground truth for complete clips in unedited VODs*. Shorts have undergone selection, crop, overlay, caption, soundtrack, editing, pacing, and audience/platform distribution. A classifier trained to distinguish Shorts from VOD fragments may learn the editor or format rather than the meaningful event. It may fail at identifying an event's setup, original temporal boundaries, visible proof, or recipient's delayed reaction.

Chomp's target is a variable-length standalone, grounded, worthwhile event interval (6–45s, usually ~30s), possibly no output. First verify that source observations and candidate coverage can represent complete events. Then test learned ranking or encoding to improve the specifically measured weak stage. Do not make a large training run a substitute for fixing evidence availability.

In R12: 10/10 playable, 5 shortlist, 1 coherent standalone, 0 polished; strict menu oracle 0/32 provisional events despite raw strict oracle 11/32 and packet reach 21/32. Four of five scenes escalated 4B→9B; first six selected final review packets had no frame evidence. R13 graph rejected, R15 stills rejected (no boundary gain), R14 motion proxies not semantic events. Thus an encoder trained on beautiful Shorts might improve moment recognition while leaving the actual bottlenecks intact.

## 2. Research precedents and what they do/don't prove

| Research question | Original evidence and source | Practical Chomp interpretation |
|---|---|---|
| Can shortness be a training signal? | Xiong et al., Less Is More, CVPR 2019, [paper](https://arxiv.org/abs/1903.00859), [CVF full paper](https://openaccess.thecvf.com/content_CVPR_2019/papers/Xiong_Less_Is_More_Learning_Highlight_Detection_From_Video_Duration_CVPR_2019_paper.pdf), [authors' project](https://vision.cs.utexas.edu/projects/highlights/). Noise-aware ranking between clips of shorter and longer user videos. | Credible weak supervision precedent. Short duration is an imperfect proxy; modern platform formats introduce added confounds. Do not classify all Shorts as positive or all long fragments as negative. |
| Can human edits give stronger labels? | Sun, Farhadi et al., [ECCV raw/edit ranking paper](https://grail.cs.washington.edu/wp-content/uploads/2015/08/sun2014rdh.pdf), [author site](https://aliensunmin.github.io/project/at-a-glance/), [2016 extended paper](https://pubmed.ncbi.nlm.nih.gov/27541871/). Pairwise ranking of selected versus unselected segments in corresponding raw videos; latent loss handles noisy selection. | Most relevant design: align creator-approved short extracts back to original raw VOD and train on raw media with same-source negatives. Unselected material is weak negative/unlabeled, not guaranteed uninteresting. |
| Can audience replay supply data at scale? | Sul, Han & Lee, Mr. HiSum, NeurIPS 2023 [paper](https://papers.nips.cc/paper_files/paper/2023/hash/7f880e3a325b06e3601af1384a653038-Abstract-Datasets_and_Benchmarks.html), [original repo](https://github.com/MRHiSum/MR.HiSum), [metadata](https://github.com/MRHiSum/MR.HiSum/blob/main/dataset/DATASET.md). 31,892 YouTube-8M-derived videos and replay statistics, features/importance labels. | Source for an auxiliary replay-score ranking baseline without gathering new raw video. Replays reflect attention (including repeated instructions, controversy, viewer search, selection bias and existing edits), not necessarily share-worthy standalone moments. Popularity >50k views creates sampling bias. |
| Is worthiness conditional on intent? | Lei, Berg & Bansal, QVHighlights, NeurIPS 2021, [paper](https://arxiv.org/abs/2107.09609), [official repo](https://github.com/jayleicn/moment_detr), [annotations](https://github.com/jayleicn/moment_detr/blob/main/data/README.md). Human-language query, relevant intervals, 5-point saliency. | Distinguish search relevance from highlight score. Use the annotation structure and temporal metrics as inspiration; a matching interval need not be a complete clip. Annotation license CC BY-NC-SA 4.0 (code MIT); no assumption that commercial use or raw video rights follow. |
| Are trimmed video-category features suitable to localize an event in a long video? | Alwassel, Giancola & Ghanem, TSP, ICCVW 2021 [paper](https://arxiv.org/abs/2011.11479), [code/weights](https://github.com/HumamAlwassel/TSP). Train encoder on activity plus foreground vs background with video context; reported improvement on temporal localization/proposal/captioning tasks. | Direct reason to add before/after context and same-source background negatives. A finished positive edit by itself does not teach where it starts/ends. |
| Can efficient temporal heads regress boundaries rather than pick fixed menus? | Zhang et al., ActionFormer ECCV 2022, [paper](https://arxiv.org/abs/2202.07925), [repo](https://github.com/happyharrycn/actionformer_release). Multiscale local attention over features, point-wise class and boundary predictions. | Candidate architecture for later trained proposal head with explicit essential interval and allowable boundaries. Repo reports some Ego4D training ~4.5GB but inference >10GB; this is source/feature specific and cannot be extrapolated to our RTX4050. |
| Can a broad pretrained representation work frozen? | [CLIP](https://arxiv.org/abs/2103.00020) [code](https://github.com/openai/CLIP) uses image/text contrastive supervision. [DINOv2](https://github.com/facebookresearch/dinov2) [model card](https://github.com/facebookresearch/dinov2/blob/main/MODEL_CARD.md) supports frozen image feature probes; code/weights Apache 2.0. [MoViNets](https://research.google/pubs/movinets-mobile-video-networks-for-efficient-video-recognition/) [tutorial](https://www.tensorflow.org/hub/tutorials/movinet) provides streaming video action features. | Compare existing CLIP, compact DINOv2 image features + ordered temporal pooling, compact genuine video features; static features alone miss action direction. MoViNet action classifications do not measure worthiness. Choose by matched local benchmark. |
| Can self-supervised video encoders preserve motion? | [VideoMAE](https://arxiv.org/abs/2203.12602) [official repo](https://github.com/MCG-NJU/VideoMAE) masked video reconstruction (repo majority CC BY-NC 4.0), [V-JEPA 2](https://github.com/facebookresearch/vjepa2) frozen attentive probes and motion-aware features (majority MIT; portions separate terms). | Useful research candidates after rights and runtime verification; large models and frame sequences may exceed our budget. Not evidence these models recognize inherently entertaining moments. Do not pretrain from scratch. |
| Can we reduce adaptation cost or transfer teacher knowledge? | [Hinton et al. distillation](https://arxiv.org/abs/1503.02531), [Hu et al. LoRA](https://arxiv.org/abs/2106.09685), [official implementation](https://github.com/microsoft/LoRA). | Train inexpensive head on cached features; if frozen representation fails controlled diagnostic, try limited adapters on a small encoder. Distill local/appropriately licensed teacher soft-labels only with adjudication, no paid API required. Teacher errors/terms matter. Using Astra for QA does not authorize training a model from its outputs; check applicable provider terms before any distillation. |
| How to align published clips and avoid reupload leakage? | [VCSL](https://arxiv.org/abs/2203.02654), [code](https://github.com/alipay/VCSL), segment-level copy detection; [SSCD](https://arxiv.org/abs/2202.10261), [code](https://github.com/facebookresearch/sscd-copy-detection) compact copy descriptors. | For creator-provided files, source alignment with sampled frame fingerprints/temporal consistency and optional audio fingerprints, human adjudication; hash/near-duplicate groups before train/test split. Don't copy their internet collection workflows. |
| Why shortcuts matter? | [Geirhos et al., Shortcut Learning](https://doi.org/10.1038/s42256-020-00257-z) describes strong in-distribution scores based on spurious cues that fail at transfer. | Test within raw VODs and unseen creators; counterfactually remove or insert format cues (only on authorized materials). A model whose score follows subtitles, vertical crop or popularity should be rejected. |

These papers concern varied tasks/domains, not a validated Chomp result. Consult the full licenses for each checkpoint, code, dataset, and model output before use.

## 3. Dataset stages and rights

### P0 — prerequisite, no learning yet
Finish source-first human definition of worthwhile event, complete-cut oracle and modality/boundary tests. Existing R12 five windows, 32 provisional AI labels and known failures are diagnostic only, not final human gold. Use separate source-disjoint dev/test examples; actual criteria, acceptable starts/ends, evidence, and abstention reasons must be frozen before comparing models.

### P1 — feature-only external sandbox (conditional)
If the measured bottleneck is ranking, test a lightweight head on a small versioned subset of a licensed *precomputed* dataset such as Mr. HiSum's replay scores and corresponding YouTube-8M feature representation. This can test learning mechanics; it cannot fine-tune a pixel encoder, recover native audio/video, prove actual clip quality or replace source-level holdout. Dataset repository explicitly says [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) and requires YouTube service/API compliance. QVHighlights annotations are [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/) per original [repo license section](https://github.com/jayleicn/moment_detr#license); use only in appropriately permissible experimental scope and do not incorporate in commercial training absent sufficient rights. Other raw-video rights separately apply.

### P2 — paired and unedited creator material (strongest)
Request or obtain original raw VOD plus mutually authorized published clip exports from participating creators or use our own clips made from recordings explicitly licensed for model training. Do not assume a creator's campaign-supplied editing permission includes ML training; check scope, third-party music/game/likeness/rights and restrictions before ingestion. Store source license and permission proof, allowed processing/learning/deployment and retention/deletion rules, dataset attribution. Hold rights-unknown records in a manifest-only quarantine, never feature-extract/learn from them. No mass downloading from YouTube/Shorts/TikTok/social platforms merely because footage is public. [YouTube Terms](https://www.youtube.com/t/terms) and [API Developer Policies](https://developers.google.com/youtube/terms/developer-policies) govern permitted access/download/automated use; [license help](https://support.google.com/youtube/answer/2797468) clarifies that YouTube cannot grant third-party rights and CC BY has conditions. Verify creator's actual rights and use authorized source delivery, not acquisition workarounds.

Prefer one positive matched to a raw source and several source-relative hard negative intervals. For an edited Short with cuts/sped footage, map continuous portions to the original separately and mark discontinuities; if missing context, never treat entire edit as a contiguous source cut. Match via frame descriptors and monotonic temporal alignment plus optional audio fingerprint; store match uncertainty and inspect ambiguous matches. A human verifies boundary labels independently in full source. Source-level user permissions, privacy, approved derivatives, and attribution all remain explicit. If privacy or license restricts cloud uploads, only local work.

### P3 — scale only after P1/P2 success
Proposed initial engineering budget, not optimal sample-size theory: collect 100–200 independently labeled event families over 10–20+ opted-in source groups, include positives/negatives, quiet speech, silent visual action, reaction-delayed, multilingual and hard negatives. Add diverse creator/genre groups iteratively. Reserve independent untouched sources/creators from the beginning; later expand to thousands only if learning curves, source-clustered intervals and false-positive budgets justify. Keep valuable but unselected events unlabeled unless confirmed negative (positive-unlabeled risk).

## 4. Suggested data contract (proposed, not implemented)

```json
{
  "schema": "chomp-learning-v1",
  "source_id": "opaque-stable-id",
  "origin": {"source_group": "vod-group", "creator_group":"opaque", "domain":"irl", "language":"ko"},
  "rights": {"license_id":"verified", "training_permitted":true, "commercial_permitted":false, "proof_ref":"locally-verified-reference", "retention_until":null},
  "asset": {"sha256":"source-digest", "duration_ms":3249813, "timeline":"source-PTS"},
  "derived": {"clip_group":"same-event-and-reupload", "edits_mapped":true, "alignment_segments_ms":[[1050,3000,100300,102250]], "alignment_confidence":"verified"},
  "observation_index": [{"id":"F1", "pts_ms":100300,"modality":"visual","feature_version":"pinned-hash"}],
  "event_family_id":"one-event-many-acceptable-cuts",
  "event_type":["interaction","reaction"],
  "required_spans_ms":[[99000,100300],[100300,102250],[105000,108000]],
  "acceptable_start_ms":[97500,99000],
  "acceptable_end_ms":[108000,110500],
  "candidate_ms":[98000,109000],
  "worthwhile":"yes",
  "standalone_complete":"yes",
  "grounded":"yes",
  "novelty":0.7,
  "hard_negative_type":null,
  "review":{"label_tier":"adjudicated_human","raters":["r1","r2"],"uncertainty":"low","criterion_version":"v1"},
  "split":"train"
}
```

Values illustrative, no real media/identities. For genuine data, record separate fields for observed facts and inferences; unknown remains allowed; missing/ambiguous evidence not silently negative. Use one immutable source timebase, sampled frame PTS, aligned audio time, actual observation IDs, feature-extractor/model version + checkpoint hash, preprocessing details, label tier (original weak selection/replay vs human consensus), split group manifest hash. Multiple alternate acceptable cuts are variants, not independent positives. Hold near duplicates, reuploads, short/raw pairs, windows, creators together in split groups. Audit exact hashes and near duplicate alignment across splits before scoring.

## 5. Labels, negative sampling and objectives

Each raw source contains candidate windows, positive essential evidence, alternative boundaries and context. For matched human positive interval c+ and same-source clearly negative c-, first test pairwise ranking loss:

Loss_rank = -log(sigmoid(score(c+) - score(c-))).

Weight weak labels by verified alignment/annotation confidence; never force all nonselected candidates to zero. Long and short-video class membership is auxiliary noisy supervision, not gold. Rank value only after grounding and completeness eligibility. If a score learns "edited vs raw", it is unfit.

Negatives must reflect real failure:
- Same food-handling routine, same game HUD/round activity, same crowded UI, no causal payoff.
- Donation proof at last 0.52s, missing recipient reaction (~6s outside) vs complete interval. Same visual style and duration where possible.
- Start four seconds after setup, end midway through thought, correct action but missing hold time, nearby context without action.
- Repeated similar event and duplicate view; distinct events with similar scenery.
- Loud speech/no meaningful event, quiet worthwhile dialogue and silent decisive action.
- Visually similar frame when an item is merely approached vs taken; avoid unsupported identity/causation.
- Deliberately compare caption/overlay/no-overlay and matched crop/shot density on permitted test assets without obscuring necessary event evidence.

Learn separate heads for:
1. Event present and evidence availability / unknown.
2. Relative worthwhile value, optionally campaign/query-conditioned.
3. Temporal essential region and acceptable start/end over ordered features.
4. Standalone completeness, hold/reaction sufficiency, duplicate risk.
5. Abstention/calibration.
Use masks for undefined labels; ordinal value head + pairwise ranking better than only binary clip-vs-nonclip. Localized before/during/after features and audio/ASR timing remain essential; a visual encoder cannot infer unseen audio tone or speech, and static frames cannot guarantee motion direction. Contrastive alignment of visual/text or positive clip representations may help retrieval, but compare against rank-only and direct supervised temporal losses. Train a simple temporal TCN/attention head on cached sequential features before full model adaptation.

Teacher–student path (deferred): use human labels as anchor. A local teacher with proven audiovisual capability can generate confidence-qualified probabilities and event atom evidence; human-verify a representative audit before soft-target distillation, include human-loss term and low-confidence masks. Do not distill model hallucinations, source outside-cut claims, or incomplete boundaries. Use Astra as independent reviewer only unless training-output rights are affirmatively verified; [OpenAI terms](https://openai.com/policies/terms-of-use/) restrict certain model-development uses, and [services agreement](https://openai.com/policies/services-agreement/) is a separate regime rather than automatic permission for ChatGPT Plus. No paid calls on this research pass.

## 6. RTX4050 6GB, storage and no-spend feasibility

No training or runtime benchmark occurred. Approximate planning only:
- 100,000 × 30s videos = 833.3 hours. At illustrative 2 Mb/s compressed total bitrate, ~750 GB; 1 million = ~8,333 h and ~7.5 TB. This already exceeds spare disk capacity. Actual file sizes and rights constraints vary.
- Cached visual embeddings 1/s, 768 dimensions, fp16: 100k × 30 × 768 × 2 bytes = 4.608 GB raw vectors; 1M = 46.08 GB (additional metadata, audio, masks, indices, and temporal features extra). Single pooled vector loses timeline evidence. Cache fixed source observation rows once; reuse for repeated head experiments; use chunked dataset reads rather than retaining all in RAM.
- Approximate FP32 Adam full training weights+grads+two moment states ~16 bytes/parameter before activations and intermediates, implementation-dependent. A 100M encoder can require ~1.6 GB just for these tensors; a 1B encoder ~16 GB before activations. Mixed precision can reduce selected memory costs but not eliminate optimizer/master weights/activations. Therefore 6GB is not enough for huge video backbone full fine-tuning in a normal setup. Quantized 4B inference fitting GPU does not imply training fits.
- P1 cache embeddings with compact already available backbone (benchmark 100 clips). Head-only CPU/GPU small batches with sharded features. Compare logistic linear probe vs temporal head; if head succeeds stop there. If frozen representation demonstrably fails, benchmark compact encoder adaptation (partial layers or low-rank adapters, mixed precision/gradient checkpointing, batch=1, gradient accumulation). Record actual allocated and reserved peak, concurrent ASR/VLM memory, seconds/step, data load, time/epoch, wall and storage. Reject if infeasible or quality unchanged. LoRA reduces trainable weights/optimizer costs, not all activations.
- [PyTorch AMP](https://docs.pytorch.org/docs/stable/amp.html), [activation checkpointing](https://pytorch.org/blog/activation-checkpointing-techniques/) may trade runtime for memory; measure on correct hardware and do not claim savings without benchmark.
- User no-spend workflow: local first with durable checkpoints; a later legitimately eligible free Colab notebook may provide acceleration, but [Colab FAQ](https://research.google.com/colaboratory/faq.html) says limits/GPUs fluctuate, no guaranteed access, and free usage restrictions apply. Do not use multiple accounts to bypass usage or background automation restrictions; no cloud upload of source without explicit permission and source terms. Train on rights-cleared feature datasets if permitted. No cloud procurement or paid provider use is assumed.

## 7. Study design and decision gates

All thresholds below are proposed preregistration points, not proven performance. No tuning on five existing R12 windows or provisional 32 families; no reused final holdout.

| Gate | Proposed decisive test | Stop/reject if |
|---|---|---|
| G0, before starting learning | Source-first human agreement, complete-cut oracle stage loss, synchronized evidence sufficiency, data rights verified. | Need source evidence or boundary pipeline first; label definitions unreliable; licensing ambiguous. |
| G1, frozen-feature evaluation | On creator-disjoint test, compare heuristic/CLIP/compact video frozen heads (linear and temporal) using same data budgets, same candidate/observation pool; validate known action direction/continuity and before-after tests. | Learned score mostly duration/style/creator; no better ranking nor more efficient review at matched quality; cannot recover required observations. |
| G2, weak supervision ablation | Matched raw positive vs verified source-relative negative alone; compare adding licensed replay labels, short-vs-long weak pairs, teacher soft labels individually. Same architecture and dev budget; use creator and event grouping. | Weak source gives no measurable uplift or worsens hard negatives/calibration; no permission for teacher outputs. |
| G3, temporal localization | Test boundary head with actual complete vs incomplete same-event windows; measure essential interval coverage, acceptable boundary hit, tail hold, false-complete. Compare against fixed padding and free-boundary oracle at equal observation cost. | Improved timestamp/IoU score without actual standalone completeness, or menu still discards setup/payoff. |
| G4, adapter only if necessary | Freeze vs partial/LoRA with same dataset split and compute gates; all adaptation choices on dev. | Peak VRAM/hardware infeasible, longer cold VOD cost, no consistent uplift beyond head, degraded uncertainty. |
| G5, independent actual product | Fresh full source VODs; no forced clip counts. Blinded cut-only visual+audio review; report visible truth, complete, worthwhile, duplicate, quiet-/language-/domain-specific errors. | No statistically credible source-clustered gain in strong-event recall and complete-clip precision at matched processing budget. Reject even if training loss falls/high external benchmark score. |

Target a preregistered meaningful difference tied to current architecture (e.g. +15 percentage points feasible-event reach at matched per-VOD nomination/time budget, or same recall at roughly half compute; then +complete-cut precision with no higher hard-negative/duplicate count). Track precision at top k *and* precision vs recall coverage/abstention; don't manufacture precision by outputting nothing or recall by outputting every interval. Within source held-out data compare NDCG, pairwise ordering accuracy, temporal recall@k/tIoU, essential span coverage vs multiple acceptable starts/ends, factual error rate, unknown rate, calibration Brier/reliability, per-domain source-level bootstrap intervals. Window counts are correlated; bootstrap by creator/source, report sample counts, not inflated thousands of independent frames. Repeated candidates are one event family.

Practical outcome: a small, validated temporal learning component can eventually improve both coverage and compute economics, but a huge finished-Shorts dataset may teach the wrong target. Start with paired source evidence and tiny head once first-principles diagnosis shows a representation/ranking bottleneck. Preserve stock and compare on frozen development/untouched data before adopting a learned encoder.
