# Chomp-Chomp research-only: atomic timing, ranking and evaluation questions (2026-12-30)

Scope: literature and official documentation only. No code, tests, model calls, media processing, label inspection, or new experimental results. Each item distinguishes an answer supported by external evidence from a Chomp-specific design inference and an unresolved question. The examples below are invented interval arithmetic, not new source analysis. Do not change stock based on this note.

## 1. Which exact sample belongs to [start,end), and can two adjacent intervals share a frame?

**Answer:** Use half-open source intervals: a presentation timestamp p belongs when start <= p < end. FFmpeg's trim/atrim describe end as the first discarded video frame/audio sample, and separately expose time-base, frame-number and sample-number arguments. Timestamp options are not equivalent to counting frames/samples when timestamps are inexact. Trim does not reset timestamps; re-timing is separate.

**Chomp implication:** Store the requested continuous interval and the realized first/last video PTS plus first/last audio sample separately. Two adjacent requested intervals should not double-assign a boundary sample. Rational time-base arithmetic avoids integer-ms rounding silently switching ownership. A video frame occupies an interval, so visual coverage may legitimately extend from its PTS until the next presentation time; don't confuse sample ownership, duration and exact semantic transition.

**Unresolved:** If requested boundary falls between source PTS values, which visual policy (first at/after versus nearest) is preferred while preserving the audio seam, and what maximum measured error is acceptable?

Sources: FFmpeg official [trim](https://ffmpeg.org/ffmpeg-filters.html#trim), [atrim](https://ffmpeg.org/ffmpeg-filters.html#atrim), [implementation](https://www.ffmpeg.org/doxygen/trunk/trim_8c_source.html).

## 2. Does seeking to millisecond t guarantee a frame at t; why is fps × t unsafe?

**Answer:** PyAV frame PTS is interpreted in its own rational time base. Seek normally lands at a nearby keyframe, not an exact requested presentation frame; decode forward and verify actual PTS. With variable frame rate, non-zero stream origin or reordering, frame ordinal derived from nominal fps is not a reliable timestamp.

**Chomp implication:** Maintain original source SHA, stream ID, rational PTS/time_base, stream origin and any derivative-clock transform; preserve actual sampled time alongside intended sampling target. PTS/DTS must not be confused. A fixed 2-second sampling grid is a requested schedule, not proof of a frame precisely every 2 seconds. Seek may technically decode earlier keyframes, but only in-scope PTS should be accepted as evidence.

**Unresolved:** Do actual source types need per-stream origin correction or piecewise mapping after timing discontinuities? A timestamp receipt is not an audiovisual synchronization proof.

Sources: PyAV [time](https://pyav.org/docs/stable/api/time.html), [container seek](https://pyav.org/docs/develop/api/container.html), [frame information](https://pyav.org/docs/stable/api/frame.html). Practitioner illustration only: [PyAV discussion #1113](https://github.com/PyAV-Org/PyAV/discussions/1113), a user reports faster inaccurate seeking and the discussion highlights time-base conversion and variable-frame-rate pitfalls.

## 3. Is an ASR utterance-end timestamp the last spoken sample?

**Answer:** No. WhisperX adds VAD and forced phonetic alignment because ordinary utterance timestamps are imprecise. Its own repo warns that some words cannot be aligned and overlapping speech remains difficult. Timestamp precision in the JSON is not error calibration.

**Chomp implication:** Represent an ASR boundary as evidence with uncertainty/coverage, not a mathematically clean cut. An endpoint outside a recognized utterance can still cut an unrecognized voice, laugh or breath. Alignment may sharpen speech boundaries but should not supplant meaningful visual payoff. Do not advertise complete audio verification from text-only review.

**Unresolved:** For low-confidence multilingual, music-over-speech and interruptions, how much speech seam evidence is enough to mark a boundary admissible rather than conditional? No universal padding justified by this literature.

Sources: Bain et al., [WhisperX Interspeech 2023](https://www.isca-archive.org/interspeech_2023/bain23_interspeech.html), [official repo limitations](https://github.com/m-bain/whisperX).

## 4. Can two sparse frames establish order of an action and reaction within one 2s gap?

**Answer:** Not without further observation. Allen's interval algebra distinguishes before, meets, overlaps, contains and converses rather than forcing every pair into before/after. If A.end could be as late as 11.5 and B.start as early as 10.8, even if their nominal estimates are 10.9/11.2, A-before-B isn't guaranteed.

**Chomp implication:** Represent uncertain occurrence envelopes [earliest,latest]; assert A strictly precedes B only when all allowed assignments agree (A.latest < B.earliest; equality requires a specified meets convention). Observed frame A at t1 and frame B at t2 prove sampled appearances at those times, not continuous transitions. In edited videos distinguish source presentation order from actual chronological occurrence. The correct result may be alternatives or unknown, not enforced total order.

**Unresolved:** Which pairs actually require further temporal distinction for clip validity? Avoid expensive dense sampling for a relation that has no viewer consequence.

Sources: Allen interval algebra exposition and relation matrices [Thomas Alspaugh/UCI](https://ics.uci.edu/~alspaugh/cls/shr/allen.html); primary work on imprecise relations [Schockaert et al. PDF](https://faculty.washington.edu/mdecock/papers/sschockaert2008c.pdf). These are temporal formalisms, not video causal inference methods.

## 5. Does annotation disagreement mean one editor was wrong?

**Answer:** Not necessarily. GEBD asks multiple raters to segment content and its challenge evaluates against the best-matching rater per video; DeNet explicitly studies alternative temporal interpretations and multi-label evaluation. Annotation disagreements can also be genuine errors, which need independent evidence review.

**Chomp implication:** Preserve per-rater admissible (start,end) *pairs* and semantic claim IDs. Do not average two distinct valid cuts into a meaningless cut or independently combine earliest start with latest end from incompatible variants. An interval may legitimately start with explicit question, or start with an already self-contained answer, depending on desired scope. Retain reasons for legitimate disagreement.

**Unresolved:** How reliably can independent editors distinguish alternative legitimate cuts from omitted mandatory setup? What is the agreement before and after a common sufficiency rubric?

Sources: Shou et al. [GEBD ICCV 2021](https://arxiv.org/abs/2101.10511), [challenge metric](https://sites.google.com/view/loveucvpr22/track-1), [official annotations/evaluation repo](https://github.com/StanLei52/GEBD); Zhou et al. [DeNet CVPR 2021](https://arxiv.org/abs/2103.16848).

## 6. Is reporting max tIoU over several reference cuts sufficient to evaluate a menu?

**Answer:** No: it credits a single best match even when a menu repeatedly proposes the same boundary. Bidirectional set alignment is a researched alternative: DiffGEBD ICCV 2025 evaluates prediction-to-reference and reference-to-prediction boundary F1 separately and combines them; it also reports diversity. That is a boundary metric, not a proof of clip worthiness.

**Chomp inference:** Use max strict/essential match for *oracle reach at a fixed menu cap* only. Separately report predicted-to-reference valid-family precision, distinct reference families reached, and repeated assignments. A bipartite one-to-one family match can count unique covered families without granting every nested cut a new true positive; several legitimate alternative intervals in a family remain one event for distribution metrics. Label unmatched but unreviewed intervals unknown, not false positives automatically.

**Unresolved:** When clips legitimately combine two worthwhile families, how should one output count for multi-event coverage versus viewer focus? Preserve a separate many-family containment diagnostic rather than redefining one-to-one assignment after outputs.

Source: Hwang et al., [DiffGEBD ICCV 2025, sections 5.2–5.4](https://openaccess.thecvf.com/content/ICCV2025/papers/Hwang_Generic_Event_Boundary_Detection_via_Denoising_Diffusion_ICCV_2025_paper.pdf). The symmetric alignment and diversity proposal is relevant without running its model.

## 7. Can tIoU distinguish a tiny missing punchline from harmless extra context?

**Answer:** No. IoU is symmetric overlap/union; deleting an essential last second and adding a nonessential last second may have very similar IoU. Alwassel et al. diagnose action detection errors beyond aggregate mAP, including annotation consistency and localization issues. GEBD separately scores absolute/relative point distance.

**Chomp inference:** Report signed start/end errors, absolute distances to nearest acceptable boundary *pair*, mandatory evidence containment, and context excess separately. E.g. with a reference [10,40), predictions [10,39) and [10,41) have IoU 29/30 and 30/31, nearly indistinguishable, but if resolution lives in [39,40), only the second contains it. Do not punish a longer correct clip if extra context is harmless and meets duration/boundary specification. Separate clipping a response mid-word from leaving out a material qualifier.

**Unresolved:** Which source-specific endpoint tolerances are meaningful for fast game events versus slower discussion? Avoid choosing thresholds from five development sources.

Sources: Alwassel et al., [Diagnosing Error in Temporal Action Detectors ECCV 2018](https://www.ecva.net/papers/eccv_2018/papers_ECCV/papers/Humam_Alwassel_Diagnosing_Error_in_ECCV_2018_paper.pdf), GEBD [challenge definitions](https://sites.google.com/view/loveucvpr22/track-1).

## 8. How should recall count a 75-second arc under a hard 45-second clip limit?

**Answer:** A contiguous crop cannot contain an essential span longer than 45s. Hierarchical activities are well established, e.g. Ego4D Goal-Step annotations separate goals, steps and substeps, but duration feasibility is a mathematical product constraint, not a learned model property.

**Chomp inference:** For full feasible recall, denominator F = {reference families with at least one annotated admissible interval satisfying duration <=45 and >=6}; report infeasible count separately, never silently remove after seeing output. If F empty, report N/A rather than 0% or 100%. General full coverage can still report 0/N with stated structural impossibility. A mini that conveys its own truthful result gets a mini label/denominator, not promoted to a full arc. For ranges, feasibility requires existence of a valid start/end pair under all mandatory containment and duration constraints, not simply comparing one representative duration.

**Unresolved:** Which campaign or requester explicitly permits a shorter arc versus a multi-part longer result? Keep scope choice independent of metric selection.

Source: Song et al., [Ego4D Goal-Step NeurIPS 2023](https://proceedings.neurips.cc/paper_files/paper/2023/hash/7a65606fa1a6849450550325832036e5-Abstract.html), [annotation schema/repo](https://github.com/facebookresearch/ego4d-goalstep). The duration denominator above is a Chomp inference, not claimed as their published metric.

## 9. What makes a mini arc independent rather than merely a high-scoring subclip?

**Answer:** Event segmentation research finds humans parse activity at multiple conceptual and sensory granularities. Goal-Step distinguishes task steps by functional relevance; a substep can have its own bounded purpose even when a broader goal remains open.

**Chomp inference:** Mini arc should identify a local trigger/claim, observable action/state change, and sufficient immediate resolution in the crop itself. Include any later qualifier that materially reverses/limits that local claim; do not import unrelated future commentary merely to finish the parent narrative. Distinguish local information payoff, visual transformation, humorous reaction and broad outcome. A food order/price may resolve a purchase question without resolving taste; a game score change may resolve a turn without resolving the match. Correlated variants of one payoff are not independent families.

**Unresolved:** How to adjudicate two viewer-valuable but different mini claims from the same parent arc? Do not collapse all into duplicate by shared broad topic or inflate coverage by counting arbitrary choices of endpoints.

Sources: Zacks & Swallow [Event Segmentation](https://pmc.ncbi.nlm.nih.gov/articles/PMC3314399/), [Goal-Step paper relevance annotations](https://openreview.net/pdf?id=3BxYAaovKr). Transfer from cognition/procedural videos to edited streamer footage remains unvalidated.

## 10. Why can ordinary temporal NMS suppress two adjacent events?

**Answer:** Greedy NMS deletes scores with sufficiently overlapping temporal intervals. In dense or overlapping action scenes, meaningful different actions may share much of their supporting context. The Ego4D Moment Queries 2023 report explicitly analyzes highly-overlapping annotations and modifies Soft-NMS.

**Chomp implication:** A 30-second explanation and 22-second reaction may share setup and yield high IoU yet convey different claims. Conversely, two intervals with different long context and same payoff are duplicates. Use interval overlap only as an efficient conflict candidate, then distinguish same exact event/key evidence versus truly adjacent distinct event. Soft-NMS can retain plausible alternatives, but a softened time penalty alone does not solve semantic identity.

**Unresolved:** How many same-context distinct events are actual editorially separable? No single overlap threshold is justified for all streamer domains.

Source: [NMS Threshold matters for Ego4D Moment Queries, 2023](https://arxiv.org/abs/2307.02025). Their action localization and challenge success are not evidence of streamer-clip dedup validity.

## 11. How can nested duplicates pass a conventional IoU threshold?

**Answer:** If [20,30) lies inside [10,50), IoU=10/40=0.25; containment ratio overlap/min(duration)=1. Segment-copy research treats partial copies/localization rather than entire file similarity; VCSL provides pairwise copy-segment annotations and an overlap-aware evaluation implementation.

**Chomp inference:** Same-source interval equality and containment cheaply catch possible literal nested duplicates. Store intersection/min duration and directed coverage intersection/duration of each cut, not only IoU. Then compare actual event core and claim identity: a nested clip giving a different local payoff should survive if its distinct value is established. A shared payoff with no material new insight should compete, preferring sufficient context and clean boundaries over shorter arbitrarily. Cross-source/re-encoded near-copy matching is a separate content-alignment problem; never infer identity from same object alone.

**Unresolved:** What counts as a material new payoff versus alternate crop in a campaign that requests multiple distinct clips? Exact temporal containment ≠ same editorial purpose.

Sources: He et al., [VCSL CVPR 2022](https://arxiv.org/abs/2203.02654), [official temporal alignment script/repo](https://github.com/alipay/VCSL). The simple containment fraction above is our arithmetic, not VCSL's entire metric.

## 12. Can dynamic programming replace greedy top-N with overlap constraints?

**Answer:** Weighted interval scheduling is exact for a finite list of contiguous candidate intervals, additive fixed scalar utilities, and hard non-overlap. Sort by finish, predecessor p(j) largest previous end<=start; recurrence V(j)=max(V(j-1),w(j)+V(p(j))). For cardinality k add a dimension: V(j,k)=max(V(j-1,k),w(j)+V(p(j),k-1)); sorting/predecessors O(n log n), capped DP O(nK), no model required. Use at most K, not force exactly K.

**Chomp inference:** This answers only allocation *after* candidate quality exists. If quality weights are unreliable, exact optimization accurately chooses wrong things. Same-family alternatives not necessarily temporally conflicting, overlap may be allowed for distinct events, and diversity depends on selected set, violating standard additive/no-overlap assumptions. Don't use DP objective as semantic clip-worthiness.

**Unresolved:** Is hard non-overlap actually required by campaign, or only redundant payoff avoidance? If overlapping permitted, need other constraints or conflict-graph formulation.

Sources: [Princeton course notes, weighted interval scheduling](https://www.cs.princeton.edu/courses/archive/spring13/cos423/lectures/06DynamicProgrammingI.pdf), [University of Toronto algorithms notes](https://www.cs.toronto.edu/~vassos/c73-notes/Notes.pdf). Cardinality dimension is direct recurrence extension.

## 13. Can a diversity objective replace semantic deduplication?

**Answer:** DPPs model preference for dissimilar subsets and constrained submodular summarization balances relevance and redundancy. These mechanisms rely on the similarity representation; dissimilar visuals alone do not establish distinct narrative claims.

**Chomp inference:** Candidate utility remains first-stage gate; only then diversity/novelty allocation. A simple set utility sum(w_i)+lambda×distinct family coverage is justified only if family identity is credible. Penalize unsupported duplicate hypotheses rather than hard-merging from shared location/topic; preserve high-quality adjacent events. For a per-source clip budget and semantic conflict graph, exact general optimization is not guaranteed by the easy WIS recurrence; small top pools may admit enumeration/constraint solving later, without promising performance now.

**Unresolved:** Whether diversity measured by speech/visual embeddings, shared evidence IDs, or human payoff identity best predicts reviewer judgment. No need a DPP or new model before that representation question.

Sources: Kulesza & Taskar [Learning DPPs](https://proceedings.mlr.press/r9/kulesza11a.html); [Gaze-enabled Egocentric Video Summarization via Constrained Submodular Maximization](https://pmc.ncbi.nlm.nih.gov/articles/PMC4784707/). Neither is proof of end-to-end social clip quality.

## 14. Does high confidence justify publication, or does abstention make quality metrics misleading?

**Answer:** Guo et al. show classifier scores may be miscalibrated; temperature scaling fits a held-out set. Geifman & El-Yaniv formalize risk/coverage: selective systems can reject uncertain cases to lower accepted risk, trading away coverage. Raw similarity, motion, ASR confidence and self-reported model certainty are not interchangeable quality probabilities.

**Chomp inference:** Distinguish evidence confidence, source identity confidence, closure confidence and editorial suitability. Report accepted error among returned clips plus absolute complete clips per cap, coverage by source, reject/unknown rates, and missed family coverage. Zero returned clips is abstention, not perfect precision. Thresholds require independent representative human decisions; temperature scale cannot calibrate an arbitrary unvalidated scalar score with tiny correlated samples. Reliability plots/Brier score only meaningful for stated probabilistic target.

**Unresolved:** What is a calibrated unit: factual support, event completeness, or client preference? Which failure of the current system is most costly? Calibration needs held-out source/session diversity, not random clips from same video.

Sources: [Guo et al. ICML 2017](https://proceedings.mlr.press/v70/guo17a.html); [Selective Classification NeurIPS 2017](https://papers.neurips.cc/paper/2017/hash/4a8423d5e91fda00bb7e46540e2b0cf1-Abstract.html), [author implementation](https://github.com/geifmany/selective_deep_learning).

## 15. Does temporal adjacency imply a causal prerequisite, and what is an optional dependency?

**Answer:** Temporal and causal annotation are separate tasks. Bethard et al.'s event pair corpus found some causal relations lack a simple BEFORE relation; a time-order constraint can rule out contradictions without establishing reason. Ego4D Goal-Step and Ego-Exo4D explicitly distinguish essential/optional steps and evaluate task dependencies.

**Chomp inference:** An edge should specify relation type (observed relative time, coreference, semantic prerequisite, claimed cause, context only), support/uncertainty and whether required for a *specific viewer question*. A scene following laughter may be unrelated; an inserted reaction shot may not be causally tied to preceding B-roll. Require local supporting speech/action evidence before claiming causal closure. A false obligatory edge lengthens cuts, a false optional edge can remove setup and falsify the answer. Don't infer full event causality from two frames or temporal correlation; use flat evidence role groups until dependency semantics verified.

**Unresolved:** Which dependencies are actually viewer-essential rather than merely procedural? Defining mandatory context is prior to graph inference; no guarantee adding edges improves clip selection.

Sources: [Building a Corpus of Temporal-Causal Structure, LREC 2008](https://aclanthology.org/L08-1018/); [Ego-Exo4D procedural benchmark](https://link.springer.com/article/10.1007/s11263-025-02557-6); [Goal-Step task relevance](https://openreview.net/pdf?id=3BxYAaovKr).

## 16. Should unmarked temporal regions be used as negative labels?

**Answer:** No unless exhaustively reviewed for the exact target notion. Retrieval evaluation research by Buckley and Voorhees studies incomplete relevance judgments and proposes more robust measures instead of assuming missing judgments are nonrelevant. Even robust metrics cannot make incomplete labels exhaustive.

**Chomp inference:** Keep confirmed positive, confirmed hard negative, explicit unknown and unreviewed distinct. Report judged-only precision, family reach against known labels, unknown/unmarked output counts and denominator scope. Hard negative standalone interval touching a longer valid mini does not make the larger cut automatically wrong. A pool of clips from all systems can obtain post-freeze clip-only judgments without pretending source-first family recall is exhaustive; label discrepancy is an insight, not permission to rewrite frozen labels retrospectively.

**Unresolved:** How much independent source coverage is necessary before calling recall a reliable estimate? Bpref is a retrieval analogy, not directly a video-clip metric or remedy for hidden positives.

Source: Buckley & Voorhees, [Retrieval Evaluation with Incomplete Information, SIGIR 2004](https://www.nist.gov/publications/retrieval-evaluation-incomplete-information), [DOI](https://doi.org/10.1145/1008992.1009000).

## 17. Which preference pairs should a future human ranker be asked to label?

**Answer:** Pairwise comparison measures relative preference, not absolute quality. Research on active ranking samples uncertain or informative pairs rather than all n(n-1)/2, and accounts for differing annotator reliability. QVHighlights separates query-relevant temporal moments from graded salience, illustrating separate signal types.

**Chomp inference:** Under a finite annotation budget, design distinct strata: same event different boundary (identifies closure effect); competing top candidates from distinct families (ranking); close-scored valid versus conditional (decision boundary); hard negatives vs plausible positives (false positive check); random/unmarked exploration (missed candidates and selection bias). Record both tie and neither acceptable; randomize left/right and mask algorithm identity. Sample positives from source-first inventory as well as selector pool. Do not rely only on top results or easy negatives: the former misses undiscovered events, latter can inflate pairwise accuracy while failing real choices. Rank position policy and uncertainty sampling are hypotheses, not current implementation.

**Unresolved:** How much disagreement is genuine taste/campaign preference versus evidence error? Use repeated and held-out annotators and report pair type. No training, labeling or tests authorized now.

Sources: Chen et al., [Pairwise Ranking Aggregation in a Crowdsourced Setting](https://www.microsoft.com/en-us/research/publication/pairwise-ranking-aggregation-in-a-crowdsourced-setting/); Ailon, [Active Learning Ranking from Pairwise Preferences](https://www.jmlr.org/beta/papers/v13/ailon12a.html); [QVHighlights NeurIPS 2021](https://proceedings.neurips.cc/paper/2021/hash/62e0973455fd26eb03e91d5741a4a3bb-Abstract.html).

## Priorities (research judgment only)

1. Define the exact source clock and uncertainty truth contract; this is deterministic and necessary regardless of model.
2. Separate claim/family identity, local sufficient mini outcome and parent full outcome. A family can have several defensible endpoint pairs, not all cross-products.
3. Evaluate set-level precision/coverage, endpoint errors, semantic sufficiency and duration feasibility separately; cap-menu oracle is not selected output quality.
4. Consider dedup/allocation after trustworthy claims; NMS/WIS/DPP cannot repair a bad event score.
5. Calibration and relative rankings need genuinely independent human judgments; hold off any new experiment until user explicitly resumes testing.

No runtime or quality gain is claimed. The specific uncertainties above are outstanding research questions; no pipeline edits or experimental execution.
