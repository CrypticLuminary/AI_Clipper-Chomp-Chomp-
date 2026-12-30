# R10 TemporalMaxer feasibility and preregistration

## Exact pretrained model: not currently feasible

Primary [paper](https://arxiv.org/html/2303.09055v1) and [official repository](https://github.com/TuanTNG/TemporalMaxer) establish that TemporalMaxer uses pre-extracted clip embeddings from a trained 3D CNN, convolutional projection followed by local max-pooling across levels of a temporal pyramid, and learned class/background and temporal boundary-regression heads. The architecture claims no learnable parameters in the pooling operator, not no learnable parameters or no dependence on training in the whole system. The paper's 2.5ms backbone measurement is not end-to-end raw video latency.

Official implementation's README lists Ubuntu 18.04/A6000, Python 3.9, PyTorch 1.12.1, torchvision 0.13.1, CUDA 11.3 and a compiled C++ NMS extension. THUMOS and MultiTHUMOS use I3D features; EPIC-Kitchens uses SlowFast features and supervised noun/verb labels. The visible official repository tree contains no license file or release/checkpoint listing; README provides feature/annotation archives and train/test commands, not a separately licensed publicly linked pretrained checkpoint. Cannot infer reuse rights from public source availability. No exact checkpoint size/license/immediate acquisition verified. Existing retained Windows Python 3.13 has NumPy/ONNX Runtime but no Torch; there are no matching cached I3D feature tensors in the fixed R02 inputs. No dataset/model/code downloads or runtime installs. The exact architecture's pretrained localization is not reproduced.

## Independent adaptation: frozen before evaluation

Use the paper's small local max-pooling principle only. Chomp already has 73 uniform 2.5s motion/scene-transition bins on each frozen 180.023s fixture. This scalar cue is not a pretrained clip embedding and cannot identify action classes. The hypothesis is that retaining peaks through adjacent temporal levels may improve visual-candidate allocation at negligible additional cost.

- Input: existing R02 source-clock motion/scene rows, untouched frozen proposals/other evidence, exact frozen source identity and acoustic/RMS records; no source decode, no new model, no GPU/API. Reconstruct existing candidate-lane entries from frozen `add_attempts`. Stock nomination IDs in order must match all eight stored IDs in both domains or stop.
- Experimental arm: build three levels of maxpool (kernel 3, stride 2, ignore absent padding; earlier original time wins score ties). Track a unique original observed token through each level; count levels surviving, never synthesize a timestamp or fill unobserved bins. Visual lane ranking score only = raw visual-proposal strength × (1 + survival/3). Preserve raw score, interval, observation IDs, lane alternatives, narrative scoring, and all other lanes. Unchanged RRF/global ranking structure with reserved lane winners and eight slots. Stock is zero-bonus, also the no-pooling control. No learned visual semantics, no fitted regression, no upstream code reuse.
- Pooling can preserve routine high-amplitude scene changes, suppress useful less conspicuous events, and cannot recover absent decisive observations. It changes rank only, not action duration. Any complete-cut effect reflects altered nominated slots, not a learned boundary model.
- Both arms run same deterministic existing `investigate` and `close` diagnostic menu with stock 6–45s bounds, stock RMS snapping, no provider. A diagnostic feasible menu is not an approved cut. Freeze nomination IDs and packet references before opening any label bytes, recording SHA-256; independent existing five positive and five negative labels, no construction from them. Score direct core and packet overlap separately, full-core and complete raw interval coverage, complete menu availability, hard-negative anchors and duplicate pressure, actual elapsed compute. Same 8 slots per fixture, no manual picks.
- Gate: at least one additional unique directly reached positive, no lost complete menu, no increased hard-negative anchors or duplicate pairs. An isolated gate pass is reason for independent held-out follow-up, not adoption. No editorial significance claim merely from overlap or tiny fixture data. Retain stock on failure.
- Runner `tools/r10_temporalmaxer_probe.py`, output `outputs/r10-temporalmaxer-probe`, rejects existing output directory. Unit test `tests/test_r10_temporalmaxer_probe.py`: 3 synthetic tests passed. Await root release before actual frozen replay. No production files altered.

## Supervisor-approved pre-label amendment

Add a mean-pooling control, same kernel/stride/levels and source-observation representative: each pooled token records the mean of present child activations instead of their maximum; provenance follows the child with largest incoming activation (earliest time on ties). At the next level, representative selection uses those mean activations. Rank bonus and all candidate machinery are identical. Stock unpooled remains the simple baseline. The mean control is not a trained model either.

Hard gate: ≥3/5 positives directly reached and ≥1 net improvement over each of stock and mean. Neither gaming nor IRL may gain hard-negative anchors or duplicate pairs relative to the controls. Report complete-menu and realized raw complete-cut coverage separately; eventual product screen ≥2/5 complete cuts, not an expected outcome of this ranking-only experiment. This is a development fixture, not holdout. This amendment and executable script are saved before label bytes load.

## Actual frozen replay results

Decision: **retain stock**, gate failure. All three arms preserve eight slots per fixture. Stock replay exactly reproduced all sixteen frozen nomination IDs. Max-pooling returned the same sixteen IDs in the same order. Mean pooling changed only GTA visual slot 7 (113750 → 146250ms); that new nomination is an annotated hard-negative N3, and its packet overlaps the nearby P2 core only incidentally, not by direct decisive evidence. IRL all sixteen matched by arm pair. No new visual observations or semantic action recognition occurred.

| Metric, both fixtures | Stock | Mean pooling | Max pooling |
|---|---:|---:|---:|
| Slots | 16 | 16 | 16 |
| Direct positive event overlap / 5 | 2 | 2 | 2 |
| Any packet positive overlap / 5 | 2 | 3 | 2 |
| Raw full-core coverage / 5 | 1 | 1 | 1 |
| Raw complete intervals / 5 | 0 | 0 | 0 |
| Diagnostic complete menus / 5 | 0 | 0 | 0 |
| Hard-negative GTA anchors | 0 | 1 | 0 |
| Hard-negative IRL anchors | 4 | 4 | 4 |
| Duplicate raw pairs IoU≥0.70, GTA/IRL | 2/1 | 2/1 | 2/1 |

Healthy algorithm execution, not credible improvement. Direct recall remains P1 and I1 only, missing P2/I2/I3. Max pooling fails ≥3/5 and ≥1 improvement over each control; no realized complete range or complete menu meets eventual 2/5 screen. It does not worsen hard negatives or duration-qualified duplicates but unchanged rankings are not progress. Mean increases negative nominations. Neither is adopted.

Actual local process time 0.05276s; max pooling itself 0.0626/0.0605ms (GTA/IRL), mean 0.0704/0.0716ms, arms including investigation/menu ~2.6–5.6ms each. These are metadata-only compute, not video feature extraction, trained TAL latency or user-product wall time. Four synthetic tests passed. No model call/GPU/media decode/installation/download/production change. Preregistered script SHA `6047acd342418b593db73a470e4dfcb5d65887a9ee0b7816e264f792ddf88ca5`; frozen protocol SHA `f95c09fd791d0a8bf11893e5d1dfb646374f85c67dccac02b8e480f024e40976`; nomination SHA `e410ffa1618db02ec130e0044d3117adfd0d5a58b858280cb1feca10dfa403c2`; scored results SHA `6453d919a766b440ecd30849a55df4c5ceeaDE68F1089214E077D8ED74F227B1` (case insensitive). Evidence directory `outputs/r10-temporalmaxer-probe/`.

Next useful experiment, if any: independent meaningful temporal embeddings paired with a licensed action-localization head and category-grounded test data; sparse scalar motion alone cannot supply absent evidence, and increasing pooling scales/tuning the bonus on these labels would overfit. The paper's pretrained semantic feature dependency is precisely the missing piece.
