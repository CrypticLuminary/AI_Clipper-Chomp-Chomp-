# December 29 engineering checkpoint

Base: `4f320549c7e20b654849c5f17c0e6bc888c8e27a`, branch `feat/batch01-gpt6-vod-editor`. Changes are local, uncommitted, and unpublished.

## Accepted changes

- Rolling and live selection no longer count framing diagnostics as accepted drafts. Preserve separate diagnostic evidence and valid carry-forward; live deduplicates the same epoch/interval and bounds diagnostic retention (24 distinct entries, not a byte quota).
- Studio approval and approved-only archives reject framing diagnostics and missing previews. Displayed results distinguish ready drafts, approved drafts, diagnostics and missing previews; historical shortfalls remain historical when revisions change current counts.
- Dialogue payoff extension rejects unrelated overlapping intervening utterances without rejecting legitimate selected-beat overlap.
- Campaign intake supports explicitly approved alternative recordings and concrete single-file public Drive links, individual source-rights and time-range checks, structured exact social post copy with human review (never burned subtitles). Restricted/folder/Docs links are not video downloads and no sharing permissions are changed.
- Studio now presents a source/configure/review workflow, clearer input/campaign and clip-requirement panels, measured current-stage progress only, responsive review cards, distinct diagnostic filters, individual campaign-source selection, and clears stale confirmations when source/range/profile changes. Captions remain opt-in.

## Evidence and decisions

- Independent Codex CLI reviews used GPT-6.2 Sol and GPT-6.3 Astra; targeted implementation and verification were delegated to suitable agents. These are engineering model reviews, not evidence of local video-model inference.
- Offline boundary graph pilot: 16,264 candidate paths across frozen GTA and IRL examples. Complete positive cuts stayed 0/5; duplicates increased. Retain stock. See `complete-story-search-r02-experiment.md` and `tools/r02_boundary_graph_replay.py`.
- Evidence-reach audit: headphone and rice-cake speech evidence existed but did not reach any stock investigation packet; collision lacked decisive semantic visual evidence. Officer and watch evidence was repeatedly selected. See `r02-evidence-reach-audit.md` and `tools/r02_evidence_reach_audit.py`. Evidence recovery and event-significance ranking should precede a grounded boundary chooser. Do not tune to five frozen labels.
- Public campaign requirements, concrete intake behavior and remaining coverage are documented in `campaign-compatibility-review.md`.

## Verification

- Full Windows offline pytest run: **645 passed, 1 skipped** in 116.90 s (private local GTA replay opt-in excluded). After final UI changes, 21 Studio-specific tests passed in 18.72 s, including actual localhost upload, playback, revision, archive and feedback. Counts overlap; do not sum them.
- Campaign/Drive combination: 72 passed, including synthetic media and mocked public download/redirect/denial scenarios. Not proof of real Drive network availability or campaign readiness.
- Startup smoke passed using existing Python, FFmpeg, PDF reader and local Studio HTTP. Qwen 4B/9B files and runtime discovered, no model inference in the smoke test.
- Headless Chromium visual checks: 1280×900 and 390×844; responsive layout and no horizontal overflow after correction. No user browser session or study screen modified. No external assets.
- `git diff --check` exits cleanly aside from normal line-ending conversion notices. No new model downloads, full-length VOD processing, external submission, commits, pushes, or original media deletion.

## Next decisive work

1. At the same investigation budget, verify automatic retrieval of decisive audio/dialogue/visual evidence and test one domain-neutral ranking alternative against stock on held-out gaming and non-gaming events. Use evidence IDs, compare actual costs, avoid stacking ranking and boundary changes. Then test grounded boundary selection with setup/payoff/closure and approximately 30 seconds as a preference, not a compulsory length.
2. Conduct authorized representative end-to-end Studio clip generation and client-brief QA using existing footage, preserving original files and evidence. Track complete-cut coverage, false nominations, duplicate pressure, decoded audio/video, and actual device/runtime placement. Do not claim release readiness on synthetic regressions alone.
3. Extend campaign asset inventory/conditional rules only when validated (folders, ZIPs, authorized local assets, exact platform/deadline/disclosure requirements). Keep publishing human-reviewed. Wrong-source-interval validation remains a release concern.
