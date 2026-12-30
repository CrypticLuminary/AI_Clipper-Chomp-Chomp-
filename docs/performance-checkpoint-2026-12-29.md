# Chomp-Chomp performance engineering checkpoint — 2026-12-29

Goal: reduce actual processing time without reducing event recall, clip completeness, source integrity or decoded export quality. Keep GPU, CPU and hosted-model execution distinct. Local changes remain uncommitted.

## Baseline evidence

- RTX 4050 Laptop GPU, 6,141 MiB VRAM, driver 610.91, 12 logical CPU processors. NVENC video encoding works, but the initial CTranslate2 4.9.1 Whisper CUDA inference failed with missing `cublas64_12.dll`; device enumeration/constructor success did not prove inference. ONNX Runtime had CPU/Azure providers only; installed llama.cpp was CPU-only. Existing Qwen 4B and 9B model+projection weights are approximately 2.95 and 6.60 GB (decimal), so the latter cannot be assumed to fully fit in VRAM even before context/activation overhead.
- Retained historical synthetic scale job (110 exact drafts): total 110.075s, export 103.45s (~94%), batch 6.203s, audio scan 0.242s, ASR 0s. Smoke jobs ~10–13s had ~9–10s rendering. These are not a profile of the 54-minute production VOD; the dominant stage changes with input, model and clip count.

## Measured improvements

| Intervention | Baseline | Optimized | Interpretation |
|---|---:|---:|---|
| Actual Studio Store progress persistence, mocked 2 GiB acquisition burst | 514 writes, 5.262s median | 3 writes, 0.267s median | 94.9% lower orchestration-only elapsed time. Cancellation check remains per callback; transport, hashes, receipt and validation unaffected. |
| Strict post-render decode + audio level/LUFS/true peak, synthetic 15s portrait | 3 passes, 0.437s median | 1 pass, 0.347s median | 20.5% lower QA-stage time, equal metrics and byte-identical renders in audible/silent fixtures. Not total render speed. |
| Real small local ASR on identical 25s frozen IRL PCM, two warm repeats | auto threads mean 4.37s | 4 threads mean 3.21s, 6 threads 3.86s | 1.36x with 4 threads on this sample, exact transcript/timing hash parity. No blanket change based on one sample. |
| RTX4050 encoder, synthetic 8s 720p30 input | x264 0.495/0.550/0.608s | NVENC 2.138/0.507/0.508s | Warm encode slightly faster, cold initialization slower. Not equal visual bitrate/quality proof. |
| Synthetic 6s 1080p30 to portrait with CPU crop/scale | x264 0.889/0.814/0.733s | NVENC 1.211/0.660/0.651s | Warm GPU encoder reduced elapsed on this graph; decode/filter and QC remain CPU work. Not end-to-end VOD or quality proof. |

Known-unusable CUDA ASR requests now route to CPU before assigning cache provenance, preserving effective device and fallback reason and reusing equivalent CPU transcript cache. DLL detection uses secure Windows loader semantics; a real encoder forward succeeded on fallback. Continue checking actual inference; missing runtime is a deployment issue rather than absence of NVIDIA hardware.

A serious large-recording I/O issue was identified: repeated full SHA256 scans of the same original for every ShotComposer clip. The in-progress source binding experiment requires real OS deny-write/delete sharing and exact file identity, not a timestamp-only cache. Adoption is conditional on all checks, mandatory fallback outside supported filesystems, and unchanged renders.

## GPU installation

User explicitly approved project-local installation. Isolated ignored `outputs/gpu-runtime` used; preserve existing CPU runtime and models, no global PATH/system edits or external media transfers. CUDA12 portable llama.cpp version must match existing runtime compatibility; official NVIDIA cuDNN9 library set must be verified by package checksum. Stage actual ASR and 4B/9B vision inference separately to avoid exhausting 6 GB VRAM. Do not declare a backend accelerated unless actual encoder/decoder or vision inference completes; record peak memory and elapsed.

## Provider experiments: keep remote usage explicit

See `provider-pilot-optimization.md`. This is an offline bounded harness only: no key read, no network/paid calls, no production auto-fallback. DeepSeek R1 official distills include 7B and 8B text reasoning, not an identified official 9B vision checkpoint. The existing 9B is Qwen. A text reasoner cannot recover unseen visual events. [Official DeepSeek R1](https://github.com/deepseek-ai/DeepSeek-R1). Meta's [model guide](https://dev.meta.ai/docs/choose-a-model) lists multimodal Ember/Spark; Ember is the lowest-cost initial research candidate and Spark an escalation candidate, both subject to actual account availability and held-out quality/latency checks. Existing credits are unverified and no spending is approved by GPU-runtime permission. [Published Meta pricing](https://dev.meta.ai/docs/pricing-rate-limits) gives $0.18/audio hour for voice transcription ($0.162 for 54min), and token pricing for reasoning. Do not send private media or use paid APIs without explicit authorization and a hard budget.

GPU runtime smoke and source binding regressions completed below. No whole-VOD speedup or clipping-quality improvement from these microbenchmarks is claimed.

## Verified CUDA installation and actual backend measurements

Official portable llama.cpp b13099 Windows CUDA 12.4 and NVIDIA cuDNN 9.10.2.21 were downloaded, SHA256-verified, and extracted only into the project-local ignored runtime directories. Installed file receipts and smoke markers remain; downloaded installers were removed after verification, reclaiming ~1.46 GB. No global PATH or system install. Existing CPU models/runtime retained. Normal `Start-Chomp.cmd` unchanged; new `Start-Chomp-GPU.cmd --check` passed local Studio startup and HTTP smoke. Use the GPU launcher and select CUDA with CPU fallback for Whisper and GPU hardware profile when desired. It won't claim a CUDA backend simply because configuration requested it.

| Actual inference | CPU | CUDA / hybrid | Evidence |
|---|---:|---:|---|
| Whisper small, same frozen 25s IRL utterances, warm | 4.37s auto / 3.21s 4 threads mean | initial 0.927/0.952s; actual installed helper 1.086s | CUDA FP16 encoder/decoder, peak 795 MiB. CPU and GPU segmentation/timing differ; no accuracy equivalence claim. |
| Qwen 4B, exact same synthetic image and structured verdict, 12,288 context | first 2.954s; warm .991s | initial first 1.074s/warm .349s; actual opt-in first .987s/warm .322s | 37/37 language layers on GPU; image projector remains CPU, peak 4,329 MiB observed. Both tiny verdicts correct; no clip-quality claim. |
| Qwen 9B, bounded partial GPU test, 12,288 context | not measured | first 4.742s/warm 2.608s | 16/33 layers on CUDA, remainder CPU; peak 3,155 MiB. Correct tiny verdicts, no speed comparison against CPU. |

Warm llama requests can use prompt cache. Cold load and startup overhead are separate. Hardware accelerator and resource utilization observed, not inferred from settings. The app uses explicit opt-in code with runtime/device provenance, CPU startup fallback, no cross-backend dialogue cache reuse, and separate job identities for adaptive GPU routing with unknown eventual device. Runtime paths exist only in this checkout, not in a GitHub clone. The experimental CPU thread budget is opt-in.

The actual RTX4050 also passed three compiled ShotPlan NVENC parity tests (30fps/29.97/VFR incl. late audio). Frame PTS/count, decoded AAC, measured loudness and crop behavior matched CPU; small clips were slower on NVENC due startup and transfer overhead. GPU profile now preserves the compatible ShotComposer plan; a failed NVENC encode or strict verification falls back to CPU before promotion. Do not promise GPU encoding speed for every tiny clip.

Windows local NTFS source binding adopted after actual ShotComposer fixture verification: 3 full cryptographic source hashes reduced to 1, exact preview SHA retained. OS read sharing denies external writes and rename/delete for the processing scope; an established identity mismatch invalidates the scope, preventing publication. Unsupported storage or existing writers retain original full hashing. Tiny 14s fixture was slightly slower from lock setup, so avoided repeated reads on large media is the measured structural benefit, not a claimed whole-VOD speedup.

## Real Studio end-to-end performance

See `studio-gpu-end-to-end-benchmark.md` and `tools/benchmark_studio_gpu.py`. One label-blind first-minute range of the frozen 180s IRL recording, same pinned Qwen4B model and transcript, same two-call budget, 1 requested clip, separate cold output roots. The first two attempts uncovered a production STORY crash when YOLOX was disabled: local `import os` shadowed the imported module, before any model call. Removed only that redundant import and reproduced the failure with an inert provider regression; successful arms then used the same intended workload.

| Metric | CPU | GPU |
|---|---:|---:|
| Studio cold wall time | 122.446s | 30.157s |
| Story/batch stage | 112.604s | 23.002s |
| Prompt processing, 3297 tokens | 79.013s | 16.416s |
| Export stage | .978s | 1.161s |
| Requested / selected / generated / independently verified draft | 1/1/1/1 | 1/1/1/1 |
| Actual model calls | 2 | 2 |
| Actual H.264 encoder | libx264 | h264_nvenc |

4.06x lower end-to-end time (75.37% elapsed reduction), principally story-model inference rather than export encoding. Both automatically selected exactly [51.680,60.000)s, 8.333s rendered, 540x960, decoded H.264/AAC, matching audio mean/loudness/peak and individual receipt hashes. No shortfall, no framing diagnostic, both NEEDS_REVIEW and zero human approvals. GPU peak 4339 MiB, sampled utilization 97%, 37/37 local model layers, no fallback. Different encoder compression/output bytes and actual file sizes; identical selected source cut is not proof of semantic/editorial quality. Pinned transcript excludes ASR time; legacy CPU and portable GPU executable/profile are real configuration comparison rather than an isolated kernel comparison; OS cache not flushed. This cannot be generalized to the 54-minute/17GB workload without a dedicated benchmark. The test is bounded and has no external media or paid inference. No commit/push.

Final integrated offline regression of the optimization batch: **723 passed, 4 skipped** in 94.02s. Three opt-in NVIDIA parity tests were also run explicitly with actual hardware and passed; the remaining private/local GTA replay is opt-in and was not run. GPU launcher `--check` and local HTTP startup passed. This suite precedes any later optional research experiments. The regular CPU launcher was not changed, and no source was deleted or copied unnecessarily; the newly acquired installer archives were removed after checksum and extraction verification. D: retained roughly 16.9 GiB free.
