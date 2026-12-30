# R40 outside critique: adaptive evidence acquisition is an architecture hypothesis, not a feature

2026-12-30. Independent Astra High asked to challenge selective evidence/specialist scheduling across entire clip pipeline, not just OCR fixes. R38 blind review pending when requested; no inference about it here. R39/40 actual measurements given: checkout "$778" full-frame 0/7 → automatic tiles 7/7; x200 0/7 →2/7; game numeric 50 0/22; full+tile ~7.24× cost, fragments and duplicate words. These are seen-token recovery, not payment/reward truth. R19 synthetic adaptive motion improved, R20 real motion pursued irrelevant region, R29/32 CLIP presence ambiguity, R35/37 temporal encoder context confounds, R31/33 typed downstream evidence fails. No new footage/model calls beyond independent text-only Astra review. No production changes.

## External alternatives checked independently
- [FREE: A Fast and Robust End-to-End Video Text Spotter](https://pubmed.ncbi.nlm.nih.gov/33226946/), [earlier You Only Recognize Once](https://arxiv.org/abs/1903.03299), [research project](https://davar-lab.github.io/publication/tip2021_free.html) use localized text tracks, quality selection and recognition once rather than frame-wise repeated text. [TransDETR official](https://github.com/weijiawu/TransDETR) learns long-range text detection/tracking/recognition. [BMVC 2025 conformal video text spotting](https://bmva-archive.org.uk/bmvc/2025/assets/papers/Paper_1118/paper.pdf) uses tracking with uncertainty. These directly question OCR unit: visible text region over time, not frame or arbitrary tile. Learned trackers require data/runtime and cannot infer a payment from overlay. No downloads.
- [Tesseract official quality guide](https://tesseract-ocr.github.io/tessdoc/ImproveQuality.html) documents image scale/pixel quality, borders, preprocessing and page segmentation modes. Test generic text-line segmentation and bounding box quality, not expected token whitelists on evaluation examples; fix crop borders/size and semantics separately.
- [AdaFrame CVPR2019](https://arxiv.org/abs/1811.12432) learns when/which frame to observe from memory and predicted future reward; [AdaFocus ICCV2021](https://arxiv.org/abs/2105.03245), [official Uni-AdaFocus](https://github.com/LeapLabTHU/Uni-AdaFocus) use a low-cost global stream plus learned task-relevant crops/frame selection. They optimize supervised classification, not generic novelty or interest. R20 motion-chasing failure specifically argues against substituting motion for learned ROI utility.
- [Focus OSDI2018](https://www.usenix.org/conference/osdi18/presentation/hsieh) approximate cheap ingest index plus higher-cost query confirmation; [NoScope](https://dawn.cs.stanford.edu/publications/noscope/noscope-optimizing-neural-network-queries-over-video-scale) video/target-specific cascades, difference detection; [TASTI](https://arxiv.org/abs/2009.04540) and [code](https://github.com/stanford-futuredata/tasti) reuse approximate task-agnostic embeddings across queries; [BlazeIt](https://arxiv.org/abs/1805.01046) optimizes defined query accuracy and cost. Their target/reference detectors have constrained query types; Chomp story utility and expensive specialist accuracy unknown. Test architecture, not import reported speedups or closed-world labels.
- [ExSample](https://arxiv.org/abs/2005.09141) and [project](https://dsail.csail.mit.edu/index.php/exsample/) adapt chunk sampling to novel object instances rather than repeatedly sampling same object; exploration matters when events are rare or spatially clustered. Apply to distinct event-family or text-track discoveries, not raw frame hits; cannot equate object presence to story.
- [VideoStorm NSDI2017](https://www.usenix.org/conference/nsdi17/technical-sessions/presentation/zhang) profiles multi-dimensional quality/resource knobs and allocates resources based on explicit quality/lag targets. Cluster live-camera system, our laptop offline batch costs differ; derive measured runtime/VRAM switch costs rather than copy throughput.
- Active feature acquisition [PMLR 2023](https://proceedings.mlr.press/v202/covert23a) maximizes conditional mutual information with a defined outcome; [PMLR 2021](https://proceedings.mlr.press/v139/li21p.html) uses learned generative surrogate for information gain, [SEFA ICML2025](https://github.com/a-norcliffe/SEFA) notes greedy mutual-information policies can myopically select features. No grounds for claiming estimated information gain without labels, calibrated probabilities and paired counterfactual evidence. Use deterministic marginal utility proxy and full cached counterfactual replay first.
- [When Does Confidence-Based Cascade Deferral Suffice? NeurIPS 2023](https://proceedings.neurips.cc/paper_files/paper/2023/file/1f09e1ee5035a4c3fe38a5681cae5815-Paper-Conference.pdf), [early exit consistent prediction sets](https://proceedings.mlr.press/v244/jazbec24a.html). Confidence can fail if downstream specialists have correlated errors or confidence is miscalibrated; route on measured correct-recovery potential, not raw confidence alone. High-confidence wrong OCR cannot be detected by low-confidence-only routing, so mandatory coverage/exploration.
- [ByteTrack](https://arxiv.org/abs/2110.06864), [official code](https://github.com/FoundationVision/ByteTrack), uses temporal association of low/high-confidence boxes to avoid fragmentation; relevance to sparse region tracking, not direct reading of text or meaning. [Grounding DINO](https://arxiv.org/abs/2303.05499), [official](https://github.com/IDEA-Research/GroundingDINO) human textual target conditions an open-set detector; use actual campaign/task query given before seeing source, not target strings/ROIs learned from evaluator labels, no new weights.
- [Twitch official VOD activity docs](https://help.twitch.tv/articles/en_US/Knowledge/video-on-demand) optional markers/activity spikes and limitations (quiet good moments, unrelated raids). Real user/creator hints can cheaply steer a separate query-conditioned arm; preserve raw-only autonomy.
- Practitioner discussions only: [how to architect video OCR](https://www.reddit.com/r/computervision/comments/1q11ruj) suggests coarse scan, finer search, best-focus ROI; [overlaid text background issues](https://www.reddit.com/r/computervision/comments/1ntluw9) reports detector/OCR struggle with stylized fonts; [incremental subtitle text](https://www.reddit.com/r/computervision/comments/1rj5f1f) describes partial words/box growth and text persistence; [video OCR redundant scrolling](https://www.reddit.com/r/computervision/comments/eossmq) notes repeated scrolling text; [freeze-based slide OCR](https://www.reddit.com/r/LocalLLM/comments/1yb9ghl/video_to_ocr_tool/) notes unchanged slide redundancy and moving webcam confound. These are hypotheses/test design, not measured Chomp results or reliable endorsements.

## New decision questions from source evidence (not existing broad ledger)
| Priority | Atomic question / alternative | Smallest falsifiable test (proposed) and decision |
|---|---|---|
| A1 | Are we allocating to frames, tile boxes, or distinct textual states? | On cached R39/R40 frame/tile outputs, align returned token bbox to original coordinate, group adjacent duplicates separately from true new states. Compare raw token hits vs unique track/state correct recovery, boundary transitions and cost. If track grouping doesn't lower duplicate traffic or loses transient states, retain raw observations and rethink grouping. |
| A2 | Could the observed tile gain be pixel resolution/PSM, not region selection? | Compare cached full/tile on same frames, controlled crop overlap and recognition mode; if absent, explicitly unavailable counterfactual. Future small real scope controlled full res vs target-blind regions same pixel budget. Reject crop policy if gain vanishes at matched resolution/recognizer. |
| A3 | Do tiles recover all text or preferentially an evaluation-known overlay? | Freeze predeclared generic layout/size rules and independently annotate ALL readable visible text cases on source scope before outputs, including tiny transient numbers and irrelevant overlay. Count exact token recall, false strings, duplicates/state accuracy; known $778/x200/game50 regression only. No target-specific crop/whitelist. |
| A4 | Is low OCR confidence a reliable trigger for recovery? | From paired cached full/tile, calculate R=full wrong/missing AND tile correct, then check what fraction would trigger using only full confidence, box size, missingness. Confident wrong and silent misses require independent risk triggers/exploration. If no predictive separation, fixed-budget allocation wins. |
| A5 | Could state change be better than generic motion? | Evaluate cached motion/scene/text timestamp changes vs text recoveries; compare fixed uniform pass, visual-motion trigger and predefined state-change cue under same cost. Avoid querying state derived from tile results before paying tile cost. Motion may chase reactions instead of tiny static UI. |
| A6 | Can stable confident text be reused across time without propagating error? | Cached track segments with exact same displayed amount vs rapidly changing counter; state identity includes location, content, temporal continuity and unknown gaps. Compare unique exact state recall, onset error versus full per-frame oracle. If carry-forward across occlusion/change causes errors, retain sparse observations only. |
| A7 | Can a cheap first-pass detector propose useful ROI without rendering exact text? | Use available full-frame text boxes and generic size/layout/edge masks, no known strings, against independently annotated visible regions. Record coverage vs allocated area and cost. No suitable detection signal means fixed tiles/random exploration baseline, not hallucinated ROI. |
| A8 | What should open-set querying mean in raw-only workflow? | Compare same frozen generic proposals with and without actual provided campaign topic/example (where available), no event-specific label or target number. Distinguish query-conditioned retrieval and default discovery. If query improves relevance but loses unrelated viable candidates, preserve unconditioned lane. |
| A9 | Does refinement change an editorial decision or only create more evidence? | Frozen candidate menu and decision head, compare baseline evidence vs cached acquired evidence vs human-fact oracle (label access only evaluation). Count rescued viable cuts and bad approvals, not new strings. If no decision benefit despite literal OCR wins, stop scheduling OCR for general clip selection. |
| A10 | Can uncertainty and queryability be represented separately? | Partition cases into missing frame, unreadable text, contradictory output, unsupported editorial inference. Route only to acquisition that actually addresses the failure type. Cached paired trials estimate salvage; no remedy for missing semantic capability by repeated same provider. |
| A11 | Will greedy acquisition consume all budget on one noisy UI region? | Compare fixed spatial/temporal coverage floor plus per-family quota vs uncertainty-only greedy replay. Count unique event families and worst-case quiet/transient omissions under identical observed cumulative cost. Reject starvation, preserve exploration. |
| A12 | Is apparent cross-modal agreement actually duplicated context? | Compute lane gain conditioned on others on cached evidence; if CLIP presence or OCR overlay duplicates same event without independent semantic witness, do not amplify confidence. R31/33 typed joins demonstrate support local IDs not semantic truth. |
| A13 | Is adaptive state cheaper than repeatedly interpreting clips? | Compare amortized per-source state updates/track cache and current per-clip calls, counting seeks, crops, startup/switch, normalization, data transfer, VRAM peak, actual wall. Shared cache must be no state beyond observed coverage. If scheduling overhead exceeds savings, use fixed low-cost multimodal features. |
| A14 | Is a new specialist needed at all if existing dense feature ranking recovers episodes? | Baseline fixed cheap features + dense candidate/retained cap curve vs adaptive specialist add-on, matched compute & review. Only retain if complete viable event yield rises, not raw point recall. |
| A15 | How do we know adaptive policy genuinely beats simpler selection? | With paired acquisition cache, profile fixed full, same-cost uniform refinement, target-blind cheap trigger, random exploration and oracle (evaluation only). Freeze development/holdout groups before scoring. If trigger cannot beat uniform/random at equal cost or upper-bound rescue is small, abandon scheduler complexity. |

### Decision gates
No policy sees evaluation strings, hand-cropped ROI, true event timestamps, or final labels. Existing known-token tests are retrospective debugging; source-family-separated holdout needs new labels before outputs. Replay is counterfactual only when exact alternative observations already exist and costs measured; otherwise mark missing, not assume a skipped action's output. Whole-scope true manual opportunity ceiling and exact cut quality matter more than OCR token recall. On equal wall/call cost, compare recall of unique visible states, essential evidence, complete event-family yield, hard negatives and abstentions; count duplicate refinements, pipeline latency and peak memory. Stop if even expensive union does not add supported essential states/editorial value, if no affordable trigger predicts salvage better than fixed uniform, or if expert acquisitions cannot repair semantic failure. Explicitly preserve unknown state and no publication. 

## Independent Astra High actual response and receipt
CLI 0.169.0, requested and actual model gpt-6.3-astra, reasoning effort high, provider openai, approval never, sandbox read-only, isolated ephemeral temp workdir, signed in using ChatGPT, both API keys absent, ASTRA_EXIT=0. No images or media, only aggregates, instruction no browsing/tool/file reads. Literature above independently verified. Response below verbatim first occurrence (CLI duplicates output), no claim that suggested gates/architectures are implemented or proved. Actual R38 output remains outside this review.

## Outside-engineer verdict

I would challenge the premise that **better evidence acquisition is currently the bottleneck in producing better clips**.

R39/40 establishes that changing observation geometry can recover otherwise inaccessible text. R20, R29/32, R35/37 and R31/33 collectively suggest a more fundamental problem. The system can acquire additional observations without resolving the semantic uncertainty that determines whether a moment deserves a clip.

My working hypothesis is that the architecture needs a stronger theory of **event identity, consequence and editorial value** before it needs a more sophisticated scheduler.

R38 remains independent and unresolved. I would preserve it.

## 1. Atomic architecture-changing questions

Each question below has a different architectural consequence.

### WHY — What justifies acquisition?

| Question | Architectural consequence |
|---|---|
| Why should low OCR confidence trigger refinement if the text is irrelevant to every competing event hypothesis? | Replace confidence-driven scheduling with decision-driven scheduling. |
| Why should high-confidence observations escape refinement when their interpretation is ambiguous? | Separate observation confidence from semantic uncertainty. |
| Why acquire more evidence if every plausible result produces the same clip selection? | Introduce a decision-change gate. |
| Why spend compute resolving an ambiguous candidate when another already-supported candidate can fill the same output slot? | Make acquisition compete globally across the VOD. |
| Why assume the most uncertain moments have the highest editorial upside? | Schedule against potential utility and opportunity cost, with abstention. |

### WHAT — What is the actual inference unit?

| Question | Architectural consequence |
|---|---|
| Is the relevant observation a number, a number changing, or a number changing in a particular UI state? | Introduce state transitions and entity association. |
| Does recognizing a checkout amount distinguish viewing, attempting, completing and discussing a purchase? | Represent competing event hypotheses explicitly. |
| Can the same visible state persist through several editorially distinct moments? | Decouple persistent scene state from event occurrence. |
| Does a specialist supply genuinely independent evidence or another correlated rendering of the same pixels? | Group evidence by physical origin and dependency. |
| Is a complete clip identifiable from the moment of peak evidence alone? | Separate event localization from narrative boundary discovery. |
| Is interestingness intrinsically recoverable from the available modalities, or dependent on creator and audience context? | Introduce campaign intent, creator priors or human markers where justified. |

### HOW — Where should computation happen?

| Question | Architectural consequence |
|---|---|
| Can cheap observations identify which expensive observations will be useful before acquisition? | Determines whether adaptive scheduling is learnable at all. |
| Can a UI region be discovered from persistence, layout and temporal change without knowing the eventual target? | Replace fixed refinement menus with reusable layout discovery. |
| Can a stable ROI be tracked and reused until a scene transition invalidates it? | Amortize acquisition across time. |
| Can the system distinguish missing evidence from evidence of absence? | Require explicit visibility, coverage and abstention states. |
| Can the scheduler predict which specialist will resolve a particular ambiguity using only already-observed information? | Determines whether specialist routing beats fixed allocation. |
| Can a later observation retrospectively resolve an earlier event? | Favor offline bidirectional processing for VODs. |
| Does refinement improve final ranking after duplicate suppression and boundary verification? | Move optimization to the final selection objective. |

### ALTERNATE — Which simpler architecture could dominate?

- **What if uniform cheap multimodal coverage plus proposal reranking captures nearly all attainable value?**
- **What if persistent UI tracking eliminates most repeated OCR acquisition?**
- **What if change-point detection produces better proposals than semantic retrieval?**
- **What if open-set novelty relative to the creator’s own VOD predicts interestingness better than recognized event categories?**
- **What if a single creator-supplied campaign description or timestamp contributes more useful information than all visual specialists combined?**
- **What if learning pairwise editorial preferences is substantially easier than learning evidence acquisition policies?**

These are competing system designs. I would give each a credible opportunity to replace parts of the current architecture.

## 2. I would change the decomposition

Full-frame, crop and text are observation mechanisms. They are weak units for defining an intelligent acquisition policy.

I would instead organize the system around unresolved questions.

| Unresolved question | Potential observation |
|---|---|
| What scene or UI state is active? | Cheap scene features, persistent layout, coarse OCR |
| What changed? | Tracked region differences, text transitions, audio changes |
| Which entity changed? | Spatial association and temporal continuity |
| Did the event actually occur? | Before/after state, confirmation, corroborating speech |
| Did it matter? | Reaction, consequence, deviation from baseline |
| Where does the story begin and end? | Precursor, action, resolution and conversational boundaries |

For the checkout example, `$778` supports **amount displayed**. It cannot independently establish payment completion.

For the game example, even perfect recognition of `50` may contribute little without knowing whether it represents currency, damage, inventory, score, a countdown or a static label.

A scheduler should be able to conclude that additional OCR has exhausted its useful contribution while semantic uncertainty remains high.

That is a successful abstention.

## 3. The central scheduling experiment

Before building expected-information-gain machinery, establish whether there is **exploitable heterogeneity in acquisition value**.

Three quantities matter.

1. **Headroom** — How much better could selection become with all available cached evidence?
2. **Concentration** — Is that improvement attributable to a small fraction of acquisition opportunities?
3. **Predictability** — Can cheap, pre-acquisition information identify those opportunities on unseen material?

Adaptive scheduling requires all three.

| Finding | Decision |
|---|---|
| Little headroom | Stop developing acquisition policies. |
| Headroom exists but benefits are diffuse | Favor uniform acquisition. |
| Benefits concentrate but are unpredictable | Favor fixed sampling or randomized exploration. |
| Benefits concentrate and are predictable | Proceed with adaptive scheduling. |
| Evidence improves but selection does not | Investigate interpretation, ranking and boundaries. |

This is the most important architectural test I would run.

An oracle can estimate headroom and concentration retrospectively. Its access to withheld outcomes must never enter the deployable policy.

## 4. Smallest falsifiable real-scope experiments

Use existing cached outputs and existing providers only. Begin with replay wherever coverage permits.

| Experiment | Minimum dependency | Falsifiable result | Stop/go and alternative |
|---|---|---|---|
| **Acquisition ceiling** | Matched real candidates with cheap and refined outputs, independently judged events | Additional evidence rarely changes correct editorial decisions | Stop scheduler work if even favorable retrospective selection has negligible benefit. Investigate ranking. |
| **Trigger predictability** | Same cache, with pre-acquisition features recoverable | Cheap triggers cannot outperform uniform or random allocation at equal cost | Stop intelligent routing. Use fixed coverage. |
| **Persistent-state replay** | Timestamped OCR outputs and scene continuity | Reusing observations within stable states preserves meaningful transitions at materially lower cost | Go on tracking and invalidation. Stop if brief consequential changes disappear. |
| **Semantic sufficiency** | Existing examples with visible numbers and known event context | Correct text still leaves competing event interpretations unresolved | Stop optimizing recognition as a proxy for event detection. Add state and corroboration. |
| **Proposal ceiling** | Independent real-VOD event judgments and existing proposals | Important events never enter the candidate pool | Prioritize coverage and proposal generation. Refinement cannot rescue excluded candidates. |
| **Ranking ceiling** | Existing candidates and independent pairwise preferences | Good complete clips exist but consistently lose to salient fragments | Prioritize reranking and completeness. |
| **Boundary ceiling** | Existing proposals, neighboring timestamps and judgments | Correct event peaks frequently yield incomplete clips | Prioritize temporal reconstruction and exact-cut verification. |

### Smallest credible pilot

I would use approximately **20–30 distinct real event opportunities across several independent source segments**, including uneventful and misleading moments, if available.

Count continuous occurrences as one event. Seven adjacent successful frames are potentially one successful observation episode.

Freeze before evaluation:

- Candidate universe and output quota.
- Available acquisition actions and their measured costs.
- Trigger features available before refinement.
- Editorial judging criteria.
- Holdout grouping by source, session or creator where possible.

Compare four policies under matched total acquisition cost:

1. Uniform fixed allocation.
2. Random allocation.
3. Cheap-feature adaptive allocation.
4. Retrospective oracle allocation, for diagnosis only.

Include a cheap-only reference.

Evaluate **unique, interesting, complete, correctly interpreted clips per VOD-hour**, with actual processing cost and false semantic assertions reported separately.

For an initial engineering gate, I would want adaptive allocation to recover at least half the oracle’s incremental benefit and visibly outperform fixed allocation across independent source groups. That is a proposed investment threshold, not a statistical claim. A small pilot can expose major failure modes but cannot establish generalization.

If the cache contains only previously selected positive windows, it cannot support an unbiased scheduling comparison. Restrict conclusions to conditional acquisition value within those windows.

## 5. Target conditioning without evaluation leakage

This distinction is essential.

| Legitimate deployment information | Hidden evaluation information |
|---|---|
| Campaign requests successful purchases and creator reactions | The evaluated purchase displays `$778` |
| Campaign requests unusually large game rewards | The hidden reward is `50` |
| Game or application identity supplied before processing | Evaluator knows the successful crop coordinates |
| Layout learned automatically from earlier VOD observations | ROI chosen after inspecting missed ground truth |
| General event vocabulary frozen beforehand | Prompt rewritten around the specific failed example |
| Query derived from already-observed transcript or scene state | Query derived from the reference annotation |

Target-conditioned retrieval is legitimate when the target exists independently of the evaluation outcome.

A useful discipline is to record **when and from where each query became available**. A query derived from later VOD content is permissible for offline processing if that derivation is automatic and its cost is included.

R39/40 can motivate a general geometry hypothesis. Repeatedly optimizing against those particular strings risks turning regression cases into the product specification.

## 6. Expected information gain is probably premature

The scheduling objective I would eventually want is:

\[
V(a\mid s)=
\mathbb{E}_{o\mid s,a}
\left[
U(\operatorname{Select}(s,o))
\right]
-U(\operatorname{Select}(s))
-\lambda C(a)
\]

Here, \(s\) is the currently available evidence, \(a\) an acquisition action, \(o\) its possible outcome, and \(U\) the utility of the final selected clip set.

The important detail is **utility of the selected set**. Reducing uncertainty about an irrelevant candidate has little value.

But estimating this requires credible outcome distributions and editorial utility. Current evidence suggests neither is established.

I would start with a deterministic approximation:

- Is there an unresolved consequential distinction?
- Can this specialist plausibly resolve it?
- Could the result change selection or boundaries?
- Is the observation already available from temporal state?
- Is there a cheaper competing action?
- Is the candidate still competitive under the remaining budget?

If these checks cannot beat fixed acquisition, a more elaborate information-gain estimator has a weak justification.

## 7. What would invalidate the entire adaptive architecture?

I would explicitly permit architectural rejection if any of these findings persist under independent real evaluation:

1. **The oracle has negligible editorial headroom.**
2. **Acquisition benefits are broadly distributed**, making uniform processing equally effective.
3. **Useful refinement is unpredictable from cheap observations.**
4. **The trigger misses the very events requiring refinement**, creating a systematic blind spot.
5. **Specialists mostly produce correlated evidence**, increasing apparent confidence without improving correctness.
6. **Better observations consistently fail to improve semantic interpretation.**
7. **Routing, decoding, model switching and memory pressure consume the expected savings** on the actual RTX 4050.
8. **A fixed proposal-and-ranking pipeline matches final clip quality at comparable or lower cost.**

The eighth is sufficient by itself to reject the additional complexity for the current product.

## 8. The simpler architecture I would bet on

**Fixed cheap multimodal coverage → persistent temporal state → diverse proposals → bounded reranking → narrative reconstruction → exact-cut verification.**

| Stage | Design |
|---|---|
| Coverage | Sequential inexpensive features using existing available providers and cached observations. |
| State | Scene continuity, persistent UI regions, speech context, tracked changes and local baselines. |
| Proposals | Union of audio reaction, transcript, scene transition, visual novelty, UI change and supplied markers. |
| Reranking | Evaluate a bounded, diverse proposal set with existing richer providers under a fixed allocation. |
| Reconstruction | Search backward for setup and forward for consequence or resolution, respecting the approximately 30-second limit. |
| Selection | Rank complete candidates, suppress redundant events and abstain where unsupported. |

For 6GB VRAM, I would favor sequential provider passes, reusable timestamped feature caches and batched processing over frequent per-event model switching. Measure total decode, transfer, inference and orchestration cost before choosing the execution strategy.

I would initially learn editorial ranking only if sufficient independent preference judgments exist. Otherwise, use transparent scoring and preserve the comparisons for later learning.

Adaptive acquisition would remain an optional extension at the reranking stage, where the candidate population is smaller and the remaining questions are clearer.

## 9. What can be answered first without expensive new evidence?

In priority order:

1. **Does the existing cache support matched counterfactual replay?**
2. **How many independent events are represented by the reported frame-level results?**
3. **Which recovered observations actually change a semantic conclusion?**
4. **Which semantic changes would alter a selected clip or its boundaries?**
5. **How much existing acquisition repeats unchanged state?**
6. **Can cheap features retrospectively predict useful refinement without target leakage?**
7. **Where are good clips currently lost — coverage, proposal, interpretation, ranking or cutting?**
8. **Does the best feasible fixed policy leave enough headroom to justify adaptive machinery?**

Keep R38 sealed until its planned independent review. Freeze the diagnostic questions and decision criteria beforehand.

**My recommendation:** defer expansion of the specialist scheduler. Establish the acquisition ceiling, trigger predictability and final-selection bottleneck first. My strongest bet is that persistent temporal state combined with diverse proposals and editorial reranking will deliver more useful progress per engineering hour than increasingly sophisticated decisions about where to run OCR or visual encoders.

This is an independent engineering judgment based on the evidence supplied. No external sources, files, tools or model execution were used.

