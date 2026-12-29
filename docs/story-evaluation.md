# Story editor evaluation

## What the tests establish

Three minutes of xQc footage were transcribed with local Whisper small. I reviewed the timed speech and sampled frames using the offline packet workflow. I nominated four events and rejected an unexplained pause. The PC crash admission runs from 72.760 to 89.200 seconds, the reversal from 116.110 to 128.470 and the computer scream joke from 138.610 to 166.690. I set the webcam and desktop rectangles manually. The three 540×960 previews contain H.264 video, AAC audio and captions. One audio sample per export matched the original recording at zero measured offset. ASR words and caption speed still need review. This is assisted editing.

The [SoccerNet action spotting task](https://www.soccer-net.org/tasks/action-spotting) separates a decisive instant from its surrounding footage. [Lighthouse](https://github.com/line/lighthouse) implements highlight detection and natural-language moment retrieval. Chomp uses these distinctions in its two passes. Neither project's weights run here.

## Model failures

The local SmolVLM2 256M Q4 model ran on CPU with llama.cpp. For three minutes each of IRL and gaming footage it produced zero validated stories. It copied frame labels into descriptions, returned invalid event IDs and exhausted part of the time budget. A signed-in Codex CLI failed to initialize in this environment. Qwen3-VL 4B is an untested replacement candidate. Name resolution failed before any weights downloaded.

I reduced the task to two alternatives. For seven dialogue moments I compared a reference cut against its front and back halves, reversing the presentation order for each comparison. SmolVLM2 chose correctly in both orders on 2 of 14 pairs. For four separate car frames it chose the first option in both orders every time. At 153.757 and 154.007 seconds the car visibly tilts. This diagnostic tests order sensitivity and cannot establish a cause inside the network.

## Experimental dialogue checkpoint

The version 1 checkpoint contains 1,152 learned ridge regression weights on top of the existing frozen MiniLM embeddings for the first utterance, entire cut and last utterance. Training used eight local xQc Shorts with Whisper word timings and 76 ordered comparisons of complete edits with truncated versions. This assumes existing edits are good references. Some contain montage cuts and several may reuse the same material. Long text can exceed the encoder's token limit.

| Evaluation set | Full vs truncated | Full vs shifted | Full vs padded |
| --- | --- | --- | --- |
| Three IRL, one GTA, three xQc moments | 11/14 | 5/14 | 1/7 |
| Six separate Emiru transcript examples | 10/12 | 10/12 | 5/6 |

Shifted edits replace a line at one end with an adjacent line on the other side. Padded edits add one line at both ends. A longest-cut rule would win every truncation comparison and fail every padding comparison. None of these tests measures highlight discovery. Scores use small developer-selected examples, with no independent editor ratings. A second run adding 35 targeted preferences to training reduced Emiru performance to 9/12, 8/12 and 4/6. That version was discarded.

A broader search around known turns still proposed unrelated lines, including the travel discussion before the headphone exchange. The checkpoint therefore supplies optional suggestions only. Use --trial-dialogue with --story-local 18941 and --evolution-embeddings PATH. Studio uses CHOMP_TRIAL_DIALOGUE=1 with the local provider and CHOMP_STUDIO_MINILM. Keep the feature off for normal work. To retrain, supply ordered JSON transcripts of completed edits.

~~~powershell
python -m chomp.story_ranker MINILM_DIRECTORY new-weights.json short1.json short2.json
~~~

The editor never uses this ranker or YOLOX alone for final story admission. The next meaningful evaluation is a fresh set of full-length recordings with independent labels for the event, acceptable edges and misleading negatives. Include silent visual turns and low-energy dialogue. Compare against the same time budget and count complete stories, near duplicates, missed turns, false positives and review time.

## Reproduce boundary comparisons

Run `python -m tools.evaluate_story MINILM_DIRECTORY references.json` from the repository root. Paths are relative to the reference file. Each triple is the zero-based start, last utterance of the first half, and inclusive end after splitting pauses. The five win columns are front half, back half, one line earlier, one line later and both extra lines. Higher counts indicate the ranker preferred the reference. These are diagnostic intervals, separate from production inference.

~~~json
[
  {"transcript":"irl.json","spans":[[6,9,13],[26,27,30],[34,36,40]]},
  {"transcript":"gta.json","spans":[[4,7,10]]},
  {"transcript":"xqc.json","spans":[[16,18,24],[32,33,34],[37,39,41]]},
  {"transcript":"emiru.json","spans":[[10,11,13],[62,65,70],[90,92,95],[111,114,117],[119,121,123],[124,125,130]]}
]
~~~

