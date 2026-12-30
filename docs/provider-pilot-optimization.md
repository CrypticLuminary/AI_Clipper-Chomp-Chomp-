# Provider optimization research: bounded editorial judgment, not remote video processing

Date: December 29, 2026. No live endpoint was called, no API key or account balance was read, and no private recordings were transmitted. No new model weights were acquired. Default Studio processing is unchanged.

## Recommended model roles

| Candidate | Appropriate experiment | Limitation / decision |
|---|---|---|
| Existing local Qwen 4B | First-pass scout for evidence-bearing ambiguous events | Retain as local baseline; measure actual GPU placement and prefill/decode latency. |
| Existing local Qwen 9B | Selective second-pass complete-cut judgment | Not a blanket upgrade; precision/recall and total runtime must improve on equal packets. |
| DeepSeek R1 distilled 7B/8B | Text-only transcript/structure adjudication | Official release lists 1.5B, 7B, 8B, 14B, 32B, 70B, not 9B. These distills cannot replace visual observation. Validate exact model/license/runtime before loading or downloading. [Official R1 repository](https://github.com/deepseek-ai/DeepSeek-R1) |
| DeepSeek VL2 / Janus Pro | Possible offline visual reviewer on same evidence | VL2 active parameter counts are not total resident weight sizes; official small demo needs much more memory than a laptop GPU. Janus-Pro-7B has image understanding, but temporal quality and performance are unmeasured. No download recommended now. [VL2 official repository](https://github.com/deepseek-ai/DeepSeek-VL2), [Janus-Pro model card](https://huggingface.co/deepseek-ai/Janus-Pro-7B) |
| DeepSeek `deepseek-flash` | Hosted image+text bounded verdict | Current V4.1-Flash-1214 alias, not a portable 9B model; 8B input/16B output active parameters do not imply total weights or RTX4050 fit. JSON-object mode needs local schema checks. [Vision](https://api-docs.deepseek.com/guides/vision/), [model announcement](https://deepseek.com/en/news/deepseek-v4-1-flash/), [JSON mode](https://api-docs.deepseek.com/guides/json_mode/) |
| Meta `muse-ember-1.1` | First hosted experiment: few-frame/text editorial completeness, low cost | Model/API availability and speed on user's account unverified. [Ember docs](https://dev.meta.ai/docs/muse-ember) |
| Meta `muse-spark-1.3` | Stronger hosted adjudicator, same bounded packet | Higher token price; must prove incremental quality or eliminate sufficient local work to justify. [Spark docs](https://dev.meta.ai/docs/muse-spark) |
| Meta Muse Voice Transcribe | Separate opt-in ASR + speaker attribution A/B | Test WER, timing, speaker turns, latency/uploads before replacing faster-whisper. At published $0.18/audio hour, 54 minutes costs $0.162 before any other usage. [Speech API](https://dev.meta.ai/docs/speech-to-text) |

A third-party Qwen-based 9B distill described as DeepSeek is not equivalent to an official 9B checkpoint: require exact model card/revision/hash, modality support, license, quantization, and actual device benchmarking. Do not equate total/active params or assume vision survives a text-only distillation.

## What was implemented and tested locally

`chomp/director/provider_pilot.py` provides an isolated `plan_review` dry-run and `PilotSession.review` with mandatory injected mock transport. There is intentionally **no network client, credential lookup, auto fallback, retry, production route, or billing action**. Both explicit session opt-in and fixture authorization must be supplied before the injected transport can run. These are barriers to accidental use, not rights verification; callers must independently establish content-transfer and purchasing authority. Only synthetic or expressly approved public fixtures belong in this research experiment. No real provider execution is claimed.

The plan sends one already nominated interval, ordered transcript IDs and still-frame IDs, one exact anchor ID, and a compact verdict contract (complete/incomplete/abstain). Fixed caps: 45s context, 32 observations, 4 inline frames at <=256 KiB each, <=8 KiB UTF-8 evidence text, <=1.5 MB total serialized request, 512 completion tokens, <=30s requested transport timeout, <=8 calls per session, <=64 KiB returned response. Rejects mismatched response model, duplicate JSON fields, unknown or out-of-order beat IDs, incorrect turn ID, extra/missing verdict fields, malformed/truncated replies, tool-call/refusal replies, oversized replies and known completion-budget overruns. Timeout detected even if injected transport returns late; the future actual transport still must enforce connect/read/total deadline and bounded reads. No text/image data or exception strings are logged by the harness. SHA256 packet and request IDs support identical-input comparison; image MIME checks are signature-only, and real transport must decode/resize verified images and enforce token-meter and cost caps before sending. Byte caps do not bound provider token accounting by themselves.

- Meta request uses documented endpoint `https://api.meta.ai/v1/chat/completions`, strict schema response and `store:false`. See [Meta structured output](https://dev.meta.ai/docs/structured-output) and [Chat Completions request/response](https://dev.meta.ai/docs/api-reference/chat-completions/schemas). Storage choice does not establish retention or user consent.
- DeepSeek request uses `https://api.deepseek.com/chat/completions`, non-thinking mode, JSON object, same prompt and evidence, local exact verdict validation. [Chat Completions API](https://api-docs.deepseek.com/api/create-chat-completion/) documents these fields.
- `tests/test_provider_pilot.py`: **35 passed in 0.15s** using tiny synthetic text/PNG fixture and mocked response transport; no HTTP. This verifies request planning and defensive response handling, not editorial accuracy, availability, throughput, or actual charges.

## Illustrative cost comparison, not authorization to spend

[Meta published pricing](https://dev.meta.ai/docs/pricing-rate-limits) and [DeepSeek pricing](https://api-docs.deepseek.com/quick_start/pricing/) list current rates. Example: eight packets each 4,000 billable uncached input tokens plus 512 billed completion tokens. Illustrative only; actual image/reasoning tokens, account access, credits and billing caps unverified. No account/credential request was made.

| Model | Per million input/output USD | Eight-request illustration |
|---|---:|---:|
| Ember 1.1 | 0.07 / 0.35 | $0.00367 |
| Spark 1.3 | 1.25 / 4.25 | $0.05741 |
| DeepSeek Flash off-peak | 0.15 / 0.60 | $0.00726 |
| DeepSeek Flash peak | 0.30 / 1.20 | $0.01452 |

Do not assume zero-cost access, prior credits, or that hosted inference wins wall-clock. Next steps for a real pilot require explicit spend and data-transfer authorization, a validated provider model listing/credits/budget, exact endpoint allowlist, no redirects or tools, secret injection outside logs, provider-specific token-meter preflight, bounded reads, no auto retries/fallback, and an independent hard spending cutoff. If these cannot be assured, leave cloud disabled and use local-only modes.

## Decisive performance experiment

1. First repair evidence recall and event-significance ranking on all relevant content. If a collision's decisive visual evidence or a conversational turn never reaches the packet, neither a larger local language model nor a hosted reviewer can fix it. Keep stock eight-slot allocation as baseline.
2. Freeze packet hashes, candidate IDs, evidence sampling and held-out label split before model selection. For each independent packet choose one verdict; compare local Qwen 4B, local 9B, Ember and Spark/DeepSeek only if explicitly allowed. The pilot limits can omit context; record coverage rather than tuning a test packet by label. Run cold and warm timings; keep inference/model-loading/queue/encoding/transfer/response latency separate. Log only numeric timing/tokens, model IDs, hashes and statuses to the benchmark, with authorized evidence stored locally.
3. Score complete-cut precision/recall, abstentions, false story/anchor, chronology, source-grounded claims, and duplicate pressure at unchanged investigation budget. IDs/schema correctness is not a semantic quality score. Track actual GPU/CPU backend, peak memory, total job time, observed network time and actual billed cost. Compare end-to-end wall time under the same candidate budget; avoid simply stacking another model call.
4. Adopt a selective local-first cascade only if held-out quality meets or beats baseline and total latency/cost improves. A hosted pilot that times out/fails must abstain or surface a review state, not silently call another paid provider. Keep clips/exports wholly local and beholden to existing source and QA gates. If no win, retain local stock.
