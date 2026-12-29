# BATCH01 / GPT6 — Completed VOD editor

Review requested. Base work/recovery-r01-framecraft at ba0a22ca503bb09ae18d292352db30f8a67889b6. Local branch feat/batch01-gpt6-vod-editor. No pull request or merge. Self-reported implementation by GPT-6 in Codex Work on Windows. Scope includes the batch modules, YOLOX, Studio controls, acquisition, CLI, scheduling, review, launch scripts, tests and documentation. Existing research and other branches remain separate.

## Why these changes

The old target reported a shortfall but never established enough capacity to deliver the request. Several variants of one moment could occupy the shortlist. In the previous eight-candidate replay, both three-minute excerpts lost all complete cuts before final judgment. The new batch path builds choices across the recording and solves the count and interval constraints together. It keeps the earlier modes for quality-first work.

| Reference | Product choice |
| --- | --- |
| [Context-aware sports action spotting](https://openaccess.thecvf.com/content_CVPR_2020/papers/Cioppa_A_Context-Aware_Loss_Function_for_Action_Spotting_in_Soccer_Videos_CVPR_2020_paper.pdf) | Include lead-in and recovery around brief changes. |
| [Conversation topic segmentation](https://pmc.ncbi.nlm.nih.gov/articles/PMC7909094/) | Compare nearby utterance embeddings and pause boundaries. |
| [QVHighlights](https://arxiv.org/abs/2107.09609) | Separate locating an event from scoring how interesting the cut is. |
| [Video summarization](https://openaccess.thecvf.com/content/ICCV2025/papers/Kim_SummDiff_Generative_Modeling_of_Video_Summarization_with_Diffusion_ICCV_2025_paper.pdf) | Use a global selection budget and non-overlapping intervals. |
| [Claude video-highlights workflow](https://github.com/Aston1690/video-highlights) and [Codex structured responses](https://developers.openai.com/cookbook/examples/codex/build_code_review_with_codex_sdk) | Keep model review optional. Ask for evidence IDs and derive times locally. |
| [OpusClip layout controls](https://help.opus.pro/docs/article/apply-the-layouts) | Preserve per-clip reframe and revision alongside batch settings. |

These are design references. No pretrained sports, summarization or virality models from those papers were imported.

## Local checks

Windows, Python 3.13, FFmpeg, NumPy, PyAV, ONNX Runtime CPU, local MiniLM and COCO YOLOX-S. The external YOLOX-S file was the OpenClipper dynamic-batch FP32 export with SHA-256 afcc56a126d485a7f2ac7a5cb61971339872227aeece6d2d531e723615f26a49. Its accompanying notice identifies upstream YOLOX as Apache-2.0. Weights, media and private transcripts are excluded from Git.

| Recording | Requested | Rendered | Review notes |
| --- | ---: | ---: | --- |
| IRL, 18,935.943 seconds | 100 | 100 | Fast pass, audio and keyframe changes, captions disabled, full-source fit. The later planner replay returned the same 100 intervals. |
| Emiru, 5,335.583 seconds | 20 | 20 | Source hash matched the previous transcript run. MiniLM and captioned full-source fit. |
| IRL excerpt, three minutes | 10 | 10 | Shorter 8–15 second cuts. Nine MiniLM picks and one signal pick. |
| IRL excerpt, three minutes | 5 | 5 | MiniLM, YOLOX enabled. All five winners came from dialogue. |
| GTA V excerpt, three minutes | 5 | 5 | Three YOLOX picks, one dialogue pick, one signal pick. |

These are development runs from successive iterations. All 140 original exports passed per-batch non-overlap, stream, duration and edit interval checks. One audio sample in each export matched its expected source position with peak correlation at zero offset, minimum correlation 0.9855. This is a spot check. It does not verify all audio or prove that every visual frame matches. The final local test run passed 449 tests. Full tests use **python -m pytest -q --basetemp=outputs/short-unique-test-directory**. Use a fresh disposable directory. The ordinary Windows sandbox temp path exceeded a subprocess path limit during the first run.

Studio served the job histories, final clip in each batch including clip 100, partial MP4 responses, ZIP files and download routes. Overlapping test edits returned HTTP 400. The existing Studio revision flow rendered a shorter headphone exchange, with a matching audio sample.

## What worked and what remains uncertain

A first YOLOX run used 360 samples per excerpt. Raw displacement at eight temporally separated peaks missed the collision. A second experiment looked for a subject that had been stable and then disappeared and reappeared. The strongest such observation on the GTA excerpt was at 154.007 seconds. This signal also triggers on camera changes and occlusion. On dialogue-heavy IRL footage the signal provided no selected improvement in the five-clip run. Keep YOLOX optional.

| Previously labeled event | Automatic start–end in excerpt seconds | Within both labeled edge ranges |
| --- | --- | --- |
| GTA officer encounter | 76.570–98.670 | Yes |
| GTA collision | 150.007–158.007 | Yes |
| IRL watch exchange | 39.560–63.940 | Yes |
| IRL headphone interruption | 82.720–112.190 | No, starts too early |
| IRL food stand | 122.210–142.850 | Yes |

The local review revision of the headphone interruption uses 96.520–111.930. It is excluded from the automatic result. The same fixtures informed development. Four complete labeled events out of five on these fixtures cannot estimate precision on new VODs. The previous shortlist used a different candidate budget and is not a controlled comparison. All ten exports in the two five-clip batches used full-source fit after automatic crop uncertainty. Review framing and ASR manually.

The Codex CLI was installed and signed in. Contact sheets were exercised with real footage and model response handling with offline substitutes. The one-second overview missed the car lifting. The YOLOX-assisted sheet captured the tilt at 153.757 and 154.007 seconds, with the approach and recovery on either side. No real Codex model inference was measured. Network resolution to YouTube and PyPI failed in this session. Downloader invocation, caching, permission checks and integrity handling were tested with a simulated transfer. The live download, fresh installation and cross-platform CI are unverified. No publication was performed.

See the [operator guide](../batch-editor.md).
