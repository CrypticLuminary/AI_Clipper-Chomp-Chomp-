# R01 FrameCraft recovery

The recovery branch starts at `79c4546174806cbe98cc02cadc386e1ce7235e65` on `work/lp09-product-alpha`. The review uses the rejected source interval `[1275900, 1303040)` ms and preserves the original editorial selection and audio profile. Verify the reviewed revision with `git rev-parse HEAD`.

## Pipeline changes

- The Shorts planner qualifies recurring panel geometry before checking face competition. Two verified panels or concurrent faces within one verified panel still trigger review. The edit plan records the unscoped competition result, source-bound anchor, alternate face tracks, and separate webcam container and display crop.
- Studio recording and the job CLI accept an optional source-bound `streamer_anchor` and `subject_plan` in the common ClipControl JSON. Candidates use only seeds and protection spans that intersect the source interval. Studio revisions accept a face box on a loaded source frame. Explicit anchors bind to the source SHA-256, timestamp, and planner cache key.
- Eligible split and gameplay views use ShotComposer through the shared clip renderer. The edit records the ShotPlan, geometry evidence, actual filtergraph, timing, and technical output. Existing editor options such as sound cues, on-screen hooks, GPU encoding, and non-original audio still use the established layout path. ShotComposer validation requires the `director` extra.
- A manual HUD rectangle can widen or reposition a crop while retaining its time path. A conflict with the verified webcam switches the affected segment to a full-source diagnostic. Diagnostic exports remain playable and are excluded from the requirements count.

## Local fixture

| Route | Picture | Lead at least 90% | Companion at least 90% |
| --- | --- | ---: | ---: |
| A · Preserved rejected output | 540×960 full-source fit | 13/13 | 12/12 |
| B · Exact-range automatic | 1080×1920 webcam/gameplay split | 12/13 | 9/12 |
| C · Exact-range assisted | 1080×1920 webcam/gameplay split | 13/13 | 12/12 |

The fractions measure source-box area projected into the visible gameplay crop at the 13 labeled source times. The last frame has a source-occluded companion and is omitted from the companion denominator. Route A preserves source area but places the 16:9 picture in a small strip. Routes B and C allocate 35% of canvas height to the webcam and retain a 27.140-second audio program. Their final 60 fps picture frame ends at 27.150 seconds in the container, 10 ms after the requested end. Four matched two-second audio windows found zero lag at 8 kHz.

YuNet ran locally in OpenCV and the camera panel was supported in all 109 samples. The automatic gameplay path held a single crop. The assisted route used seven operator-supplied seeds and twelve timed companion protection regions. It executed SubjectLock and smoothed the gameplay viewport. The timed companion regions are manual evidence. The per-frame lead observations include tracker losses between seeds.

The ordinary Studio HTTP recording workflow, with the existing source upload and cached ASR and discovery evidence, again selected the exact interval. The local HTTP test requested 1080×1920 and checked playback byte ranges, an operator anchor revision on a decoded source frame, and the download. The recording and revision each executed ShotComposer. The original count request remained UP_TO 3 and selected one clip.

## Reproduction

Point `$source` at the verified full recording and `$transcript` at its original source-time transcript. Keep `$local`, the assisted seed JSON, the preserved A export, and the review files outside the repository. Use the same source path and authorized rights reference in each comparison.

```powershell
python -m chomp --input $source --rights-ref 'Local recovery evidence' --acknowledge-permission --start 1275.900 --end 1303.040 --layout shorts --render --profile final --transcript $transcript --output (Join-Path $local 'B-automatic')
python -m chomp --input $source --rights-ref 'Local recovery evidence' --acknowledge-permission --start 1275.900 --end 1303.040 --layout shorts --render --profile final --transcript $transcript --subject-plan (Join-Path $local 'C-subject-local.json') --output (Join-Path $local 'C-assisted')
python -m pytest -q
```

The local review pack contains a runnable HTTP replay, the source-clock measurement script, the complete before/after frame atlas, media probes, output hashes, and playable A/B/C exports. Keep those files in the private handoff folder.

The Windows suite passed 435 tests with Python 3.13.14, OpenCV 4.14.0 and FFmpeg 9.0.2. It includes left- and right-side panels with competing gameplay faces, independently verified competing panels, faces sharing a panel, camera resize and continuity, cutout safeguards, SubjectLock, and ShotComposer.

## Open acceptance items

- Automatic gameplay identity and seed selection remain open. B misses the companion during lateral motion. C depends on operator input and has lead-tracker gaps. No semantic gameplay model or external vision provider executed.
- The baked game subtitles and generated captions still coexist on several frames. The source interval also starts and ends mid-thought. Some stream overlay text shows at the edge of the assisted crop.
- FFmpeg decoded the complete exports and the frame atlas was checked at the supplied annotations. Continuous visual and listening approval remains open, along with the source-independent real-footage scenario checks and hosted CI.
