# Studio setup and validation

## Local models

Run **Start-Chomp.cmd** from this checkout. In Complete stories, Auto starts Qwen3-VL 4B, then releases it before loading Qwen3.5 9B if the first model fails to load, yields no complete story or falls short in the final scene with enough calls remaining. With fewer than four calls left it uses 9B directly. Manual model selection remains available. The second review receives nominated timestamps without the scout's guesses. Spoken stories can use transcript-only follow-up. Verify all claims against playback.

Studio checks the GGUF names and SHA-256 hashes in chomp/local_runtime.py. Place the matching pairs under models/story or set CHOMP_STORY_MODELS. Use CHOMP_LLAMA_SERVER for a llama-server outside PATH and the existing sibling runtime. Start-Local-Editor.cmd is optional for a standalone 4B server. Source distribution excludes weights, environments, FFmpeg, llama.cpp, video and downloaded tools.

## Campaign setup

Paste a public HTTPS link into Campaign settings. Studio reads the public brief and applies recognized settings. For sign-in pages paste the official text under **Paste a campaign brief** and click **Read brief**. Paste a v1 profile to validate against its rules or leave the campaign blank for manual settings. **Detach** restores the fields whose imported values remain unchanged.

Check source, time limits, duration, count, layout, aspect, resolution, captions, sound restrictions and required tags. Confirm the exact authorized source and interval yourself. A share link cannot prove a local file is the same recording. Correct conflicts in the brief. Save the profile as JSON to reuse. Each campaign ZIP draft contains video, available SRT, profile, source manifest, post metadata and checks. Confirm logos, language, eligibility, platform terms, AI scope, deadlines, sponsor requirements and audience manually. Studio never joins or publishes campaigns.

### Campaign documents and large files

Choose up to ten PDF, TXT or Markdown files together under **Campaign documents**. Studio attaches document hashes and page numbers to detected settings. It proposes general closing lines and skips episode-specific examples. Check all proposed rules. Unreadable pages, source rights, eligibility and current release status need operator review. A cast directory is a list of potential matches. A personal name and handle must appear together on two sampled lower thirds before Studio suggests the handle. This uses optional Windows OCR on the opening seconds. It cannot identify a speaker by appearance. Verify every tag and title in playback.

For a large recording on another drive, the local CLI reads the existing file in place. Use a Studio requirements JSON with Complete stories (mode STORY), dialogue_only set to true, and captions set explicitly. The command accepts repeated --campaign-document arguments, --local-model 4b, 9b or auto, and an optional --transcript. Use --rights-ref and --acknowledge-permission only for an authorized source. The browser upload path still copies the source. Long local ASR jobs now cache overlapping four-minute sections. Resuming requires identical source, audio track, model settings and cache.

### Dialogue decisions and repeatable checks

Dialogue-only review uses a transcript and skips visual discovery. When the budget covers only part of a recording, MiniLM ranks short blocks against the campaign guidance within each region. Without matching evidence, routing falls back to regional midpoints. The model nominates turns. Studio generates up to four feasible continuous windows per nomination and compares their opening and closing lines. The model can reject all candidates or choose one complete story per reviewed scene. Payoff evidence must lie inside the chosen window at or after the turn. A partial review can miss strong events. For visual action leave dialogue-only off.

Run python -m tools.audit_story --store STORE REFERENCES JOB_ID [JOB_ID ...] to compare automatic cuts, ignoring manual revisions. REFERENCES is JSON with a source_id from the recording manifest and an events array. Each event has a label and times_ms with five integers in order, earliest acceptable start, required setup, decisive turn, required payoff end and latest acceptable end. Keep these labels outside generation. Review coverage, menu coverage, selection and final export are separate measurements. The audit measures interval inclusion only. It cannot verify meaning, visual quality or speech accuracy.

## Queue, quality and edits

Select multiple local files or add YouTube links under **YouTube queue and quality**. Each source has its own job and clip count. Up to 500 jobs can wait. Links are deduplicated within one submission. Keep Studio open. Local uploads are copied and require free disk space. Use separate jobs for separate transcripts or permissions.

The default source ceiling is 1080p. Select 360p to 2160p or best available separately from export resolution. Use 10, 15, 20, 30 or 60 minute sections. Context is capped at ten minutes and half the section. With 30 and 5, windows cover 0-30, 25-55, 50-80 minutes. Shared footage is fetched once. One section can download ahead and one heavy editor runs at a time. Enable **Keep source sections** before processing if you want to trim or regenerate a rolling clip later. Otherwise sections are released.

Automatic Shorts can use a recurring edge face for a streamer panel. Use **Streamer above screen** with manual rectangles to adjust. Choose among ten caption styles and ten families of synthesized sound accents with twenty variations each. Auto accents use Story review. The editor offers manual trims, new framing and context requests.

## Local checks on 13 December 2026

- 496 automated tests passed. Synthetic briefs covered themes from the eight supplied campaign examples. The campaign URL transport used a simulated public page. A JavaScript harness verified application, detach and late-response handling.
- Real GTA sample, 142-165 seconds. Auto made four model calls and selected 150.640-157.824 seconds with YOLOX enabled and automatic split. Total elapsed about 506 seconds on CPU. Direct 9B with blinded review took about 248 seconds and produced identical video. It corrected a guessed facial reaction but still speculated about the car's motion. There were no transcript cues for this excerpt.
- Real xQc sample, 134.170-166.690 seconds. Local 9B used a supplied transcript and camera and screen rectangles. The vertical output includes audio and captions.
- Exact test on real footage produced 110 non-overlapping short drafts. HTTP playback of clip 110 and download of the complete 13,907,597 byte ZIP passed, including a CRC check of every entry. This measures delivery reliability. Story quality at this scale remains unverified.
- A local 165-second source substituted for YouTube transfer in four overlapping windows. FFmpeg, selection and cleanup ran normally. Five disjoint clips retained video and audio. DNS failure prevented a live YouTube test. No live campaign-site compatibility or seven-hour throughput claim is made.
- The experimental weight edit remains separate. The active models use verified original files.

## Automatic episode review on 13 December 2026

The private test used an 18,292,970,840-byte 4K episode, both supplied campaign PDFs, a local Whisper Small English transcript and the original Qwen3-VL 4B weights. Four model calls reviewed two of 73 regions after transcript routing across the full 54-minute recording. Requested two 12–34 second vertical drafts with a 22-second preference, fit framing, minimal captions and the approved CTA rotation. All comparisons below exclude Studio revisions. The inputs and drafts stay outside version control.

| Run | Automatic result | Finding |
| --- | --- | --- |
| Free choice of evidence IDs | Two drafts | One connected an opening question to a later answer. One began on song lyrics and cut the challenge short. |
| Restricted windows with optional empty response | No drafts | The complete challenge appeared in the menu, but the reviewer abstained twice. |
| Explicit reason with a reject option | One draft | The challenge included the resolution. The other payoff was one utterance outside the chosen window. |
| Adjacent cited ending with identical setup and turn | Two drafts | The editor recovered the complete challenge and ended the other clip before the unrelated reply. |

The last run took 217 seconds in the processing pipeline with a cached transcript. Source spans were 2,310,720–2,333,180 ms and 361,480–386,980 ms. Two name-card frames matched the challenge participant and handle. Studio withheld a cast suggestion for the pool conversation. The second cut is a different exchange from an earlier pool moment in the review targets. The editor never reviewed that earlier turn. Budget limits still matter.

Both MP4s have 1080×1920 H.264 video, stereo AAC audio and subtitles. A loopback HTTP test compared range playback with each ZIP entry, validated the archive CRC and render hashes, and checked four cited beats per draft. Caption reading speed, uncertain words, creator-first titles and current-episode eligibility still need review. These are development examples from one episode. The results cannot establish overall model accuracy or campaign acceptance.

## Five drafts and portrait caption review on 13 December 2026

For a local replay, start Studio and search Activity by the first eight characters of the job ID. Open Video checks. The title and CTA buttons seek to the sampled frame. The speed count seeks to the highest reading load, using the clip-local SRT matched to its recorded SHA-256. A cue is flagged above 24 estimated characters per second or below 250 ms. These are diagnostic thresholds. Check dialogue against playback.

The 4B editor requested five clips from the same full episode. It reviewed seven of 73 regions in 14 calls. Five non-overlapping cuts passed the configured selection constraints without reserve cuts. The pipeline took 539.9 s with an existing transcript and audio scan. Worker peak RSS of 146.8 MiB excludes the local model server, GPU and FFmpeg. A separate short comparison on the same excerpt used two 9B calls in 104.5 s and three 4B calls in 110.3 s. The 4B edit retained the opening question that the 9B edit omitted. This comparison cannot establish a general model advantage.

Studio re-rendered all five through the revision workflow. Checks compared the new start, end, title, closing line and four beat references against the original job. The latest videos were reviewed via frame samples, local HTTP and a ZIP test. The original input and time spans were left intact.

| Original rank | Story | Duration | Fast or brief cues | Review |
| --- | --- | --- | --- | --- |
| 1 | Music performance | 23.60 s | 4 of 15 | Possible lyrics. Check campaign fit and name. |
| 2 | Another take | 22.46 s | 5 of 15 | Printed name matched. Listen for transcription mistakes. |
| 3 | Performance introduction | 24.86 s | 6 of 18 | Weak payoff. Verify name and last line. |
| 4 | Who brought whom | 18.14 s | 0 of 6 | Check possible merged speaker turns and name. |
| 5 | Dispute about respect | 25.50 s | 4 of 14 | Verify name and fast dialogue. |

The portrait fit layout reserves the bottom 35 percent for app controls. Minimal uses white bold Segoe UI with an outline and shadow, a nominal 71 px at 1080 pixels wide, and a smaller size for wide lines. Replaying all 67 distinct subtitle overlays on black with FFmpeg and measuring the bright glyphs gave x=200–793 and y=1117–1240 on a 1080×1920 canvas. The fourth opening shows the same words once in the title. Its downloadable SRT retains all six cues. This measurement applies to this preset, font environment and episode.

Text recognition matched all ten sampled overlays. Each video had measurable audio, and all 30 ZIP entries passed CRC checks. The first 128 bytes of each served MP4 matched its archived copy and the whole MP4 matched its recorded digest. These checks cannot verify names, cut quality, ASR accuracy or campaign approval.

A separate replay of the seven saved options through dialogue scoring and scheduling demoted probable lyrics and selected a verbal exchange in their place. The stage introduction remained. This was a scoring experiment on the same episode. The five comparison exports above retain the original choices. New managed text-only model runs can reuse matching decisions by source, runtime and full request. Explicit retries bypass that cache.

## Reviewing a local recording

Use **Open original** on Windows when the video already lives on another drive. Select one local video in the Windows file chooser. Studio reads that original and stores its location in the private job request. The browser receives a session key, filename and size. The selection clears the source permission confirmation. Confirm the rights and source range for the recording you actually chose. Keep the file on the same accessible drive through rendering and future revisions. Disk space is still required for analysis, drafts and archives. **Copy recordings into Studio** is the alternative for batch file selection.

Episode Clips imports default to a 1080 px short edge, fit framing and minimal captions when the brief leaves those choices open. Studio labels these as defaults. Existing style choices and presets take precedence over defaults. Explicit campaign rules remain separate. Dialogue-only review remains opt-in because it omits visual action.

In Activity, search for the video filename, clip count or short job ID. Open a result and expand Captions to see individual phrases. Select Show fast captions to isolate lines with little reading time. Click a line to pause at its start. Notes are saved when choosing Approve, Revisit or Reject. Notes that have not been saved survive sorting and filtering in the current page only. Approved only packages current approved videos. All drafts includes rejected and undecided videos too. Neither action publishes or certifies a campaign.

### Verification scope

The JavaScript component test uses the shipped form, event handlers and a DOM test double. The private episode check used the two campaign PDFs, the five existing clips and a substituted chooser response for the 18,292,970,840-byte original. No new decisions were recorded against that episode. The HTTP test checked local selection, campaign settings, five playback byte ranges, 68 timed lines and the 30-entry draft archive. A separate synthetic recording exercised the no-copy worker, session-bound selection, approval archive, rejection and changed-file checks. The native chooser and browser layout still need a visual pass on Windows. The in-app browser did not reach the loopback server.
