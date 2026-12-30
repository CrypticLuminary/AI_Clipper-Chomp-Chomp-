# Evidence-first semantic search checkpoint — 2026-12-30

This checkpoint preserves the existing Studio workflow and the experimental evidence-first
research path. It is not a production-quality clip-selection release. The opt-in
source-clock shadow does not control the stock selector; the operator search CLI is
separate. NVDEC backends are explicit research-only alternatives, not transparent
replacements or defaults. No creator-level independent human-labeled holdout exists.

## Verification summary (local Windows development, not generalization)

- R57: actual one-minute Studio opt-in regression retained the exact stock request
  hashes and selected cut; receipt-only instrumentation did not alter selection.
- R42: actual five-minute fixed-model Studio CPU 615.0s (partial timeout, 2/4 scenes)
  vs GPU 101.9s (4/4 scenes). Both produced one technically reviewable but different
  cut. Not equal-work speedup or editorial equivalence.
- R62/R64: fixed-evidence local 4B and 9B direct editor diagnostics produced no
  valid eligible clip. A stronger independent reference located one supported
  short query-specific excerpt; this did not establish production selection quality.
- R66: actual query retrieval, speech strict occurrence Recall@3 4/4 vs uniform 0/4;
  CLIP 4/10 vs uniform 2/10. Scores remain uncalibrated, not absence detection.
- R68: dense visual grid 5/5 strict occurrence at three vs sparse 4/5; rank-1
  2/5 vs 3/5. More samples are not necessarily better ranking.
- R72: one exposed ordered query with multilingual text and dense visual evidence
  produced a source-first provisional 6.06s geometry option, temporal IoU .9665.
  Query-specific diagnostic, not a generic highlight or human-approved clip.
- R73B: actual five-minute cold indexing 30.416s, 150 sampled points and 120
  estimated speech rows; actual local CUDA ASR and CPU text/visual models, persisted
  vector/FTS5 indexes. First attempt exposed a SQLite backup transaction stall;
  commit-before-backup regression fixed it. OS cache was not flushed on retry.
- R74B: actual 54-minute original full-resolution software decode attempt stopped
  at hard deadline 1082.63s, all 1625 grid JPEG artifacts acquired, ASR 7/11 chunks
  (35min), no complete ASR/PTS packet or searchable index. Source post-stop full SHA
  verified unchanged. Do not claim completed full-video indexing or extrapolation.
- R75: actual matched two-minute 4K path, CPU PyAV4 35.064s vs NVDEC scale/download
  18.878s, 60/60 exact sampled PTS, hardware decode verified. BGR hashes did not match.
- R77/R78: selected-only native NV12 transfer plus CPU reconstruction 13.382s
  on prior two-minute scope, 60/60 timestamps and checksums, only 1/60 exact BGR/JPEG
  matches. CLIP top3 overlap 22/24 vs scaled 19/24, top1 5/8; not interchangeable
  evidence. Different decode and cache conditions, no production promotion.
- R79: actual operator CLI smoke 26.316s: 60s source, 30 frame points, 19 estimated
  ASR rows, separate persisted lexical/text/image banks, three-query sessions per
  lane. All seven commands exited zero. Separate interpreters, model/process load
  included; not a measured full-VOD throughput or clip-quality result.
- R81: prospective same-session automatic discovery comparison, source-derived
  seed retrieval raw core reach 6/10 vs generic and seed-only 3/10; often cross-event
  additions. Anchored strict capped geometry 0 vs 1/1. Do not promote.
- R82/R83: one actual stronger query-planning reference provided six source-grounded
  intents, five passed strict structure, one ordered phase overlapped. Each used
  three seed references, leaving zero incremental retrieval budget. Geometry-only
  audit, no selection, no claim of additional retrieval improvement.

## Operator CLI (experimental, private authorized local input only)

Use the primary project Python environment with PyAV/OpenCV, local ASR, ONNX Runtime
and tokenizers; the separately verified local CPU PyTorch/Transformers/safetensors
environment is required for the image-dense lane. Explicit local pinned model
directories are required; the CLI performs no model downloads.

```powershell
# Run from repository root, substituting authorized local paths and available interpreters.
$Primary = '<primary Python executable>'
$TorchCPU = '<CPU Torch Python executable>'
$Media = '<authorized local H264 8-bit 16:9 origin-zero video>'
$Acquire = '<new local acquisition directory>'
$Index = '<new local index directory>'
$MiniLM = '<pinned MiniLM ONNX directory>'
$CLIP = '<pinned official CLIP directory>'

& $Primary -B -m chomp.semantic_search_cli acquire $Media $Acquire --end-ms 60000 --backend cpu --audio-stream 0 --asr cuda --timeout-seconds 90
& $Primary -B -m chomp.semantic_search_cli index $Acquire $Index
& $Primary -B -m chomp.semantic_search_cli dense $Index text_dense --model-root $MiniLM
& $TorchCPU -B -m chomp.semantic_search_cli dense $Index image_dense --model-root $CLIP
& $Primary -B -m chomp.semantic_search_cli query $Index lexical 'first search' --repeat-query 'second search'
& $Primary -B -m chomp.semantic_search_cli query $Index text_dense 'first search' --model-root $MiniLM --repeat-query 'second search'
& $TorchCPU -B -m chomp.semantic_search_cli query $Index image_dense 'first search' --model-root $CLIP --repeat-query 'second search'
```

Queries return exact source-clock witnesses with unverified relevance, not final
clip decisions. The from-zero acquisition contract is intentionally restricted;
CPU and NVDEC seek/VFR generalization not asserted. GPU backend selection is
explicit; fallback defaults off. The native NV12 backend exposes additional
clock/checksum/color checks, but its reusable implementation has only pure-control
coverage; research gate blocks ordinary index construction from either NVDEC backend.
Partial frame journals and ASR chunks are preserved; only verified complete
acquisition can build a normal index. Cooperative deadline checks cannot forcibly
interrupt every synchronous ASR call, so long operator work needs an external
bounded supervisor. Keep disk reserve and original media unchanged.

## Asset and privacy policy

No source audio/video, raw ASR/labels, private campaign briefs, generated clips,
customer data, model weights, licensed external author source, caches, environments
or local credentials are shipped. Source-bound research runners and granular receipts
that would disclose private source IDs, paths or exact observed quotes remain local;
the aggregate results above are intentionally sanitized. Synthetic test fixtures
are not media evidence. Existing isolated provider pilot code remains opt-in; no
external request is made by the ordinary Studio or this checkpoint process.

Model/license references: [MiniLM Apache-2.0](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2),
[CLIP repository MIT](https://github.com/openai/CLIP/blob/main/LICENSE) with the
[model-card research/deployment caution](https://huggingface.co/openai/clip-vit-base-patch32),
[multilingual E5 small MIT](https://huggingface.co/intfloat/multilingual-e5-small).
The separate temporal-head research comparator used author code and cached
research-only weights; it is not shipped as a production component.

## Tests and history

Focused Windows project-environment checks: 222 passed, then 183 passed
(one persistence test overlaps), plus the isolated portable FTS5 persistence
regression passed after removing dependency on a source-specific local runner.
Tests validate software contracts; real model semantic quality is separately
qualified above. No new heavy media/model run was performed for checkpointing.

Logical commits retain local history in the independent checkpoint branch. The
existing remote feature branch had divergent commit identities despite identical
tree content; it is not overwritten, merged, reset or force-pushed. Explicit
experimental status and previous baseline are preserved.
