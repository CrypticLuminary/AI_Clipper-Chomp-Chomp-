# Chomp-Chomp Studio

Campaign document import accepts multiple PDF, TXT and Markdown files. PDF import requires pypdf from the director dependencies. A new environment installed with `.[batch,asr,director,youtube]` includes it. For an existing environment install pypdf in the Python environment Studio uses, then restart Studio. Scanned PDFs need OCR before importing. Imported text and suggested settings require review.

## Start on Windows

Double-click **Start-Chomp.cmd** in this checkout. Keep its console open while the browser is running. The server only listens on your computer. Existing local examples appear under Activity. The launcher finds an existing local environment, including the installation on D drive. If dependencies are missing it prepares a private environment with uv or pip. This first setup needs internet access. The project also needs FFmpeg and, for local Story mode, llama-server and the model files. It also looks for the existing sibling MiniLM and YOLOX models.

**Captions / subtitles** starts off. Turn it on under Clip requirements to show style and position controls. Speech analysis still works while captions are off. For an existing clip with retained media, open Trim and reframe, switch captions off or on, and render the revision. A campaign with an explicit subtitle requirement can change this setting. Batch CLI users can opt in with --burn-captions.

1. Choose a completed recording, or paste a permitted YouTube video link. Add your permission reference and check the confirmation box.
2. Choose **Complete stories** for grounded review or **Exact batch (drafts)** to prioritize the count. Then enter 1–500 clips and set the length range. Leave overlap off for disjoint source intervals. A 20-clip batch at 15 seconds minimum needs at least five minutes of usable footage.
3. Keep **Analyze speech** on for dialogue. For a quick first pass over a long recording, turn it off and use **Fit source**. A supplied transcript still works. Timestamps must match the original recording.
4. Choose a local vision model or enter a Codex model and confirm the request. **AI editor and processing options** contains the optional YOLOX scan and reasoning budgets. Codex can receive images, speech, speaker labels and preferences. It uses your existing signed-in CLI allowance.
5. Review results by rank or source time. Check the explanation on each clip. Trim a weak opening, mark a face or gameplay region, or keep the full frame. Download one MP4 or a ZIP. ZIP includes all latest clips, regardless of the current filter. Publishing is manual.

**Exact batch** prioritizes the requested count. It can select activity cues and clearly marked fallback intervals. It does not require a minimum editorial score. If the source is too short, exclusions block the available space, or rendering fails, the result shows a shortfall. A fallback is a review cut with no confirmed highlight. **Up to** and **Quality target** retain the older quality gates. Live capture uses those modes only.

**Framing** preserves the full image on a blurred vertical background if automatic framing cannot confidently separate the camera from the action. This can look small. Check and revise the crop before publishing. The original recording stays unchanged.

## Correct caption text

Finish trimming first. In the clip's **Captions** list, click a line to replay it. Open **Trim and reframe**, expand **Correct caption text**, and change only the lines you checked. Render the revision and play it back. Each cue keeps its start and end times. Corrections apply to that clip and leave the source transcript unchanged.

Keep captions enabled and the cut unchanged when correcting text. Later style changes and switching captions off and back on retain the corrected track. To change the cut, select **Reset corrected captions**. The new revision will use the original transcript instead of your corrections.

## Complete stories

The first model pass identifies turns worth investigating. A second pass sees fresh frames around each turn and neighboring dialogue. It can reject, mark incomplete, or cite a setup, turn, payoff and last beat. Each cut needs valid source IDs in order, must preserve the turn, and must fit the requested range without padding. Models can still misinterpret the evidence. Expand **Why these boundaries?** to jump to the cited beats.

Under **Trim and reframe**, expand **Ask the editor to revisit this moment** to request a different start or end around the same turn. Confirm the extra call and leave the time fields unchanged. The original source is needed. If no revised cut passes validation the previous export stays available.

**Budget.** Each 90-second scene can require two model calls. Seven hours can take 560 calls. Lower budgets sample across the source and may miss events. Studio reports coverage and shortfalls. Other stages including transcription and rendering take additional time.

**Local models.** See the [Studio setup and validation guide](studio-validation.md) for Auto, campaign imports, rolling downloads, performance and measured limitations.

**Offline review.** To exchange evidence with an editor without a running model server, use the following command.

~~~powershell
python -m chomp --input recording.mp4 --transcript speech.json --clips 3 --count-mode STORY --story-folder outputs/review --rights-ref creator-grant --acknowledge-permission
~~~

For each pending folder, review request.json and the numbered sheets. Write answer.json containing the same packet digest in the packet field and a decision object matching the supplied schema. Rerun the same command after each round. A changed prompt or image produces a new digest. Treat packets as private source material. Pending reviews exit without exporting a batch. For automatic review replace the folder argument with --story-local 18941 or --evolution-director-model MODEL. The --clips shortcut alone retains its legacy draft behavior.

See [editor evaluation](story-evaluation.md) for the model trials.

## YouTube import

Run **Setup-YouTube.cmd** once while online, then restart Studio. This installs yt-dlp and its default dependencies in a dedicated environment under outputs. FFmpeg and a supported Deno or Node runtime must be on PATH. Follow the [yt-dlp runtime guide](https://github.com/yt-dlp/yt-dlp/wiki/EJS) for supported versions.

Use only completed videos that you have permission to download and edit. Studio passes the canonical video URL to the downloader. It disables playlists, ignores personal downloader settings and does not import browser cookies. Direct link import can fail for access restrictions, unavailable formats, or platform changes. Attach an authorized copy in that case. The Studio download budget is 8 GiB with a 30-minute transfer deadline. For a larger authorized recording, use the source CLI with --max-download-mib and --download-timeout, or use a local file. Studio uploads copy files into the workspace and support up to 32 GiB subject to free space.

## New checkout

Use Python 3.11–3.13, FFmpeg with libass and ffprobe. For example, from PowerShell in the repository root with uv installed, run the following commands.

~~~powershell
uv venv --python 3.13
uv pip install -e ".[batch,asr,director,dev]"
.\Start-Chomp.cmd
~~~

The source archive excludes recordings, models, Python environments and previous jobs. Supply a cached faster-whisper small model or a source-clock JSON transcript to analyze speech. MiniLM uses the pinned tokenizer and quantized ONNX file described in [evolution_memory.py](../chomp/evolution_memory.py). Set CHOMP_STUDIO_MINILM to the model directory. Set CHOMP_YOLOX to an undecoded COCO YOLOX-S ONNX export with a 640-pixel input. Consult the [upstream YOLOX runtime example](https://github.com/Megvii-BaseDetection/YOLOX/tree/main/demo/ONNXRuntime) and check weight provenance before use.

## Command line

Run from the project directory with the environment activated. Replace sample inputs with authorized media and your actual permission reference.

~~~powershell
python -m chomp --input video.mp4 --clips 20 --transcribe --layout fit --rights-ref creator-grant --acknowledge-permission
python -m chomp --input video.mp4 --clips 5 --transcript transcript.json --evolution-embeddings "$env:CHOMP_STUDIO_MINILM" --yolox --rights-ref creator-grant --acknowledge-permission
python -m chomp --input "https://www.youtube.com/watch?v=VIDEO_ID" --youtube-download --clips 10 --transcribe --rights-ref creator-grant --acknowledge-permission
~~~

The last command requires yt-dlp installed in the active environment or on PATH. The launcher adds the dedicated YouTube environment to its own PATH. Use --allow-overlap to permit shared footage. --clips renders automatically. To plan without encoding, use --count-mode EXACT --max-clips 20 without --render and choose --layout fit for speed. Set --evolution-director-model explicitly to opt into the Codex pass. The CLI defaults to eight calls and a 600-second reasoning budget. A bounded pass may cover only part of a VOD.

## How the Exact batch draft editor works

- A local pass splits long gaps inside Whisper segments, compares speech topics using MiniLM when available, and generates candidate dialogue spans. Audio, chat and visual changes also generate alternative windows with different lead-in and recovery time.
- The normal long-recording scan uses keyframes. YOLOX is optional and requests dense sampling at roughly two frames per second. A subject that disappears after a stable sequence and then returns can indicate an interruption. Camera cuts and occlusion also trigger it.
- The optional Director reviews 90-second scenes with additional context. Each packet contains timed dialogue and up to four contact sheets with labeled frames. Returned setup, turn, payoff and final IDs must exist and appear in order. Only the application derives source times. A failed call falls back to local candidates. Look at the reasoning section of evolution_evidence.json for errors.
- With overlap disabled, weighted interval scheduling maximizes total utility at the largest feasible count up to the request. The guarantee applies to the candidate pool. Minimum-length fallback windows make the requested count feasible on unrestricted recordings of sufficient duration. Different spans can still describe the same underlying story. With overlap enabled the editor first prefers separate anchors and always rejects identical intervals.
- Each run records the candidate pool, selected interval evidence, source identity and export checksums. For an extra check run **python tools/check_batch.py PATH_TO_REVIEW_QUEUE_JSON**. It validates the requested count, source intervals, durations and streams, then compares a short audio sample with the original. Silence and unusual mixing may need human verification. A successful sample does not establish every frame or editorial quality.

See [validation and design references](tasks/BATCH01.md).
