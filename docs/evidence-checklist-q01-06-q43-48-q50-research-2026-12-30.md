# Chomp-Chomp evidence checklist: Q1–6, Q43–48, Q50 (2026-12-30)

Research-only answers to the requested 50-question checklist lane. No tests, code changes, model calls, source/label/media/data inspection or external posting. Primary papers and official documentation consulted via public web search. Operational implications are proposed requirements, not new measured results. Earlier evidence remains frozen.

## Q1. Can a viewer understand the clip without watching the preceding VOD?

**Answer:** Standalone comprehension differs from locating a relevant moment. Narrative psychology finds causal connections predict perceived importance and recall. An empirical entertainment-media study found that separate verbal/visual representations improved recall modeling in four clips and contextual dimensions moderated recall. Story-driven egocentric summarization evaluates coherent progression rather than mere representativeness. No universal 30s rule follows.

**Operational implication:** A clip-only reviewer, given no preceding VOD, generated title/rationale or arm identity, should identify the local situation, affected entity, what changed and immediate consequence/meaning. Separate source-aware reviewer checks whether the viewer's interpretation matches the original and whether omitted context changes it. Coherent but untrue fails source fidelity; factually correct but dependent on earlier footage fails standalone comprehension. Relevant audience expertise matters.

**Strength/open question:** Strong narrative comprehension research; medium transfer to short streamer clips, no Chomp measured rate. What is intended audience (game expert versus general viewer)?

Sources: Trabasso & van den Broek [Causal thinking and representation of narrative events](https://www.sciencedirect.com/science/article/pii/0749596X8590049X); [Comprehension Models of Audiovisual Discourse Processing](https://onlinelibrary.wiley.com/doi/10.1111/hcre.12107); [Story-Driven Summarization for Egocentric Video CVPR 2013](https://vision.cs.utexas.edu/projects/egocentric_story/storydriven.html) (34-person user study); [Cognitive and Neural State Dynamics of Narrative Comprehension](https://pmc.ncbi.nlm.nih.gov/articles/PMC8549535/).

## Q2. How distinguish genuine payoff from an interesting-looking moment?

**Answer:** Salience is not completion. QVHighlights annotates query-relevant moments and graded salience separately. Story-driven summarization shows representative/diverse visual content can omit connective events. Mr. HiSum uses most-replayed signals across many users as a large-scale interestingness proxy, not proof of short story completion. Livestream collective-reaction research uses chat responses to predict highlights but cannot establish causality or standalone meaning from audience behavior.

**Operational implication:** Record intended local claim, actual before/action, immediate observed consequence and why meaningful. A loud laugh, motion spike, unusual object or score-shaped graphic nominates a witness; it cannot certify what caused the reaction or whether score is final. A quiet informative answer, actual visible game-state change, reveal or locally resolved joke can be payoff. Separate scout salience, factual witness, event closure and discretionary viewer preference. Not every clip must be dramatic.

**Strength/open question:** Strong separate salience/grounding research, moderate evidence for story progression, no Chomp-specific validation. How trade education, humor, novelty, reaction and campaign relevance? Replay counts are affected by audience/style and possibly confusion.

Sources: [QVHighlights NeurIPS 2021](https://arxiv.org/abs/2107.09609); [Story-Driven Summarization](https://openaccess.thecvf.com/content_cvpr_2013/papers/Lu_Story-Driven_Summarization_for_2013_CVPR_paper.pdf); [Mr. HiSum NeurIPS 2023](https://papers.neurips.cc/paper_files/paper/2023/hash/7f880e3a325b06e3601af1384a653038-Abstract-Datasets_and_Benchmarks.html), [repo](https://github.com/MRHiSum/MR.HiSum), [supplement on duration selection](https://proceedings.neurips.cc/paper_files/paper/2023/file/7f880e3a325b06e3601af1384a653038-Supplemental-Datasets_and_Benchmarks.pdf); [Finding epic moments in live content through deep learning on collective decisions](https://link.springer.com/article/10.1140/epjds/s13688-021-00295-6).

## Q3. Is a coherent mini-story sufficient when the broader event exceeds maximum duration?

**Answer:** Yes if its local claim is truthful and independently resolved. Event segmentation is hierarchical; Ego4D Goal-Step separates goals, steps and substeps and includes essential/optional distinctions. A mandatory 70s span cannot fit a contiguous 45s maximum mathematically. These sources support hierarchy, not a social-clip completeness threshold.

**Operational implication:** Define parent family, distinct local payoff, necessary trigger/action/resolution and material qualifier. A game turn can resolve without overall match result; purchase/price can resolve without taste; device before/after without full tutorial. Count mini variants separately from feasible broader full arcs; track parent grouping but deduplicate local payoff identity. Setup-only or teaser-only is not complete simply because whole event is long. Do not imply full event success.

**Strength/open question:** Strong hierarchical and mathematical evidence, medium transfer; what differentiates two valuable mini claims under same parent from alternate cuts of same claim?

Sources: Zacks & Swallow [Event Segmentation](https://pmc.ncbi.nlm.nih.gov/articles/PMC3314399/); [Ego4D Goal-Step NeurIPS 2023](https://proceedings.neurips.cc/paper_files/paper/2023/hash/7a65606fa1a6849450550325832036e5-Abstract.html), [annotation repo](https://github.com/facebookresearch/ego4d-goalstep).

## Q4. Can omitted setup or a later qualifier make a truthful-looking clip misleading?

**Answer:** Yes. PBS's official accuracy standard requires brevity editing not alter response meaning/context; Reuters and AP establish relevant editorial integrity norms. Narrative evidence supports contextual/causal links in comprehension. Newsroom standards are conservative analogues, not legal advice or proof all entertainment edits are journalism.

**Operational implication:** Check inferred local claim against actual contained evidence and relevant source context, not just literal quote. Missing referent, conditions, correction, negation or revealed joke can materially change interpretation. If requisite context cannot fit legal duration, abstain or narrow claim to truthful mini. Do not require every subsequent event, only qualifiers that change the specific claim; edge-censored uncertainty is not verified closure. Independent source-aware review needed to verify possible distortion.

**Strength/open question:** Strong editorial norm, moderate automated relevance transfer. Which later qualification changes meaning versus merely continuing broader story?

Sources: [PBS Accuracy](https://www.pbs.org/standards/accuracy/); [Reuters Standards](https://reutersagency.com/about/standards-values/); [AP Telling the Story](https://www.ap.org/about/news-values-and-principles/telling-the-story/); [Audiovisual Discourse Processing study](https://onlinelibrary.wiley.com/doi/10.1111/hcre.12107).

## Q5. Return zero rather than force requested quota?

**Answer:** Yes if nothing meets requirements with evidence. Selective classification formalizes lowering accepted error via abstention at the cost of coverage. Rejecting everything is not good quality; measure coverage as well as error. This does not validate any current Chomp confidence score.

**Operational implication:** Treat requested count as cap on qualifying clips; distinguish conditional diagnostics or drafts if explicitly requested. If zero, report whether checked evidence was insufficient, search coverage incomplete, or extraction/model failed, never "no good moments" if unknown. Report accepted distinct count, requested cap, conditional and rejected/unknown reason counts, candidate reach and actual covered source duration. Zero after full valid search is different from zero after missing visual signal. Never fabricate quota.

**Strength/open question:** Strong risk-coverage precedent, unvalidated threshold. Users may accept more risk for draft suggestions than client-ready outputs; choose separately.

Sources: [Selective Classification NeurIPS 2017](https://papers.neurips.cc/paper_files/paper/2017/hash/4a8423d5e91fda00bb7e46540e2b0cf1-Abstract.html); [SelectiveNet ICML 2019](https://proceedings.mlr.press/v97/geifman19a.html).

## Q6. What rationale and uncertainty should accompany output?

**Answer:** Plausible explanation is not necessarily faithful. ERASER distinguishes support-span alignment and faithfulness; NExT-GQA reveals weak temporal substantiation despite strong QA accuracy. A recent Dec 2026 preprint reports even perfect interval IoP failed to recover full-video model answers in 17–24% of cases when only the predicted interval was supplied. This is preliminary model QA evidence, not human clip judgment or new Chomp benchmark.

**Operational implication:** Concise factual receipt: observed subject/action/result, actual source/clip-local timestamps and evidence IDs, attributed dialogue vs observed fact vs inference vs unknown, material qualifier retained, reason for conditional/abstain. Do not claim explanation proves internal reasoning or temporal overlap proves cause. Generated title can use only supported in-crop facts; source-wide context may justify rejection but cannot be imported as if inside cut. Separate title/description factuality from clip quality. Detailed receipt separate from short user-facing note.

**Strength/open question:** Strong rationale distinction, strong grounded QA weakness, newest preprint preliminary. Which uncertainty categories require veto rather than conditional draft? Timing confidence, event identity, speech intelligibility, editorial suitability represent separate targets.

Sources: [ERASER ACL 2020](https://aclanthology.org/2020.acl-main.408/); [NExT-GQA CVPR 2024](https://openaccess.thecvf.com/content/CVPR2024/papers/Xiao_Can_I_Trust_Your_Answer_Visually_Grounded_Video_Question_Answering_CVPR_2024_paper.pdf); [Grounding is Not Evidence, Dec 2026 preprint](https://arxiv.org/abs/2612.44986).

## Q43. Right event with wrong boundaries versus missing the event?

**Answer:** Action localization research decomposes detector errors beyond one tIoU threshold. A family and core witness may be found without a complete admissible crop; low tIoU cannot independently distinguish wrong event identity from correct event/bad start-end. Temporal coincidence alone does not prove that the system identified the event.

**Operational implication:** On frozen source-first event families separate core/direct witness retrieval -> candidate bank contains legal interval with essential evidence -> selected interval contains essential -> valid boundaries and truthful content. Report candidate bank failure (no core/eligible option), boundary failure (core found but missing setup/payoff), rank failure (valid window existed but not selected), semantic false positive (wrong event/claim) and abstention. Full arcs inherently infeasible <=45s form separate count; mini denominator distinct. Signed endpoint errors to allowed pairs, not just IoU (high IoU can miss the crucial last second). This is a future failure taxonomy, not new regrading.

**Strength/open question:** Strong localization error precedent; semantic family/witness criteria need human validation. How assign multi-event clips without duplicate counting?

Sources: Alwassel et al., [Diagnosing Error in Temporal Action Detectors ECCV 2018](https://www.ecva.net/papers/eccv_2018/papers_ECCV/papers/Humam_Alwassel_Diagnosing_Error_in_ECCV_2018_paper.pdf); [Grounding is Not Evidence preprint](https://arxiv.org/abs/2612.44986).

## Q44. Multiple valid boundaries instead of one exact timestamp?

**Answer:** Yes. GEBD employs independent raters and uses best-rater boundary F1 in challenge; DeNet explicitly studies multiple temporal annotation interpretations. DiffGEBD introduces bidirectional prediction/reference alignment and diversity because best-match alone ignores alternative coverage. Boundary benchmarks are not editorial clip judgments.

**Operational implication:** Record semantic core, essential spans and admissible start/end pairs/ranges independently. Do not cross-combine starts and ends from incompatible variants. Strict if legal duration/source plus essential contained and endpoints in a declared compatible pair. Alternative intervals same family not separate successes. Preserve disagreement, not retroactively widen ranges after outputs. Timestamp receipt precision is distinct from human annotation precision.

**Strength/open question:** Strong multi-annotator ambiguity evidence; what tolerances reflect speech/visual sampling uncertainty vs stylistic preference?

Sources: [GEBD ICCV 2021](https://arxiv.org/abs/2101.10511), [official evaluator](https://github.com/StanLei52/GEBD), [challenge metric](https://sites.google.com/view/loveucvpr22/track-1); [DeNet CVPR 2021](https://arxiv.org/abs/2103.16848); [DiffGEBD ICCV 2025](https://openaccess.thecvf.com/content/ICCV2025/papers/Hwang_Generic_Event_Boundary_Detection_via_Denoising_Diffusion_ICCV_2025_paper.pdf).

## Q45. Evaluate factuality, viewer preference, standalone comprehension, duplicate metrics independently?

**Answer:** Yes. QVHighlights annotates moment relevance and graded salience separately. NExT-GQA distinguishes QA and grounding. Otani et al. show classic summary overlap evaluation may be dominated by segmentation and produce competitive random baselines; aggregate overlap isn't proof of quality. Story-driven user comparisons assess perceived narrative separately.

**Operational implication:** Keep separate axes: (1) technical/source integrity, actual local clock, audiovisual alignment and playable correct duration; (2) factual claims supported or attributed: contradicted/unsupported/unknown/material omitted qualification; (3) standalone clip-only identification of local situation/payoff, checked independently by source-aware reviewer; (4) audience-appropriate utility or blinded preference (ties/neither possible); (5) distinct payoff families not duplicate framing or merely same location; (6) feasible family reach, actual accepted yield and runtime/cost. Strong engagement cannot average away false claims. Factually correct clip may bore, interesting clip may mislead, one excellent clip repeated is not two. Hard gate vs preference is explicit product judgment.

**Strength/open question:** Strong evidence for separated benchmark axes and overlap limitations; no universal combined score. Which checks hard-block vs preference? Distinctness may vary by requested campaign.

Sources: [QVHighlights](https://arxiv.org/abs/2107.09609); [NExT-GQA](https://arxiv.org/abs/2309.01327); [Rethinking Evaluation of Video Summaries CVPR 2019](https://openaccess.thecvf.com/content_CVPR_2019/papers/Otani_Rethinking_the_Evaluation_of_Video_Summaries_CVPR_2019_paper.pdf); [story-driven human comparison](https://vision.cs.utexas.edu/projects/egocentric_story/storydriven.html).

## Q46. Accepted distinct clips/source-hour rather than candidate count?

**Answer:** Better product yield metric, not a universal standard or sufficient alone. Candidate count describes raw opportunity/workload and can be large due to duplicates/noise. Summarization evaluation is sensitive to segmentation; selective risk/coverage distinguishes accepting fewer good predictions from empty output.

**Operational implication:** D/H = independently accepted distinct payoff units after dedup divided by total predeclared original source duration actually reviewed/evaluated in hours, including zero-output sources. For partial windows report requested vs covered duration; no extrapolating curated segments to whole-VOD rates. Report D/returned, D/requested cap, known feasible family recall, per-source yield and source-level macro and duration-weighted aggregate. Source event density differs; a no-positive scope can correctly yield zero. Candidate/menu oracle count is diagnostic. Also accepted clips per processing minute, cold/cache time and cost separately. Example hypothetical: 2h 20 drafts/5 distinct accepted yields 2.5 per hour; 8 drafts/6 distinct accepted yields 3/h despite fewer drafts.

**Strength/open question:** Strong arithmetic/evaluation rationale but proposed KPI not published Chomp benchmark. What yield target for actual campaign, source mix, cap and reviewer availability? Compare identical frozen scopes, criteria and cap.

Sources: [Otani et al. CVPR 2019](https://arxiv.org/abs/1903.11328), [SelectiveNet](https://proceedings.mlr.press/v97/geifman19a.html), [Mr. HiSum](https://papers.neurips.cc/paper_files/paper/2023/hash/7f880e3a325b06e3601af1384a653038-Abstract-Datasets_and_Benchmarks.html) (highlight subjectivity).

## Q47. How evaluate visual-only misses in a transcript-first system?

**Answer:** LongVideoBench reports worse results when video frames removed; Video-MME evaluates visual, subtitle and audio modalities separately. Recent benchmark audio-necessity audit finds shortcuts in some supposedly multimodal questions, strengthening need for truly modality-dependent references. Gaming highlights research uses gameplay plus social signals: no single speech cue sufficient.

**Operational implication:** Source-first inventory identifies decisive visual-only, speech-only, nonverbal audio, joint-essential or unknown evidence. Visual-only means independent viewers verify actual visual state/event and transcript cannot establish it, not simply lack of ASR. Include quiet visual action, game UI changes, object interactions, silent payoff. In a future matched-scope/cap comparison of transcript-only, visual-only, audio-only and union, report core reach, legal essential containment and accepted distinct clips by modality-needed stratum. If human modality necessity uncertain, label unknown, never assume silence negative. Scout at correct PTS; actual visual witness must support decisive event, not unrelated picture.

**Strength/open question:** Strong modality-specific video QA and primary gaming research, Chomp transfer unvalidated. How verify truly visual-only necessity when dialogue indirectly describes an action? Independent reviewer modality ablation needed; no such work run.

Sources: [LongVideoBench NeurIPS 2024](https://proceedings.neurips.cc/paper_files/paper/2024/hash/329ad516cf7a6ac306f29882e9c77558-Abstract.html); [Video-MME CVPR 2025](https://openaccess.thecvf.com/content/CVPR2025/papers/Fu_Video-MME_The_First-Ever_Comprehensive_Evaluation_Benchmark_of_Multi-modal_LLMs_in_CVPR_2025_paper.pdf); [Do Modern Video-LLMs Need to Listen? Interspeech 2026](https://www.isca-archive.org/interspeech_2026/kim26s_interspeech.pdf); [Deep Unsupervised Multi-View Detection of Video Game Stream Highlights](https://arxiv.org/abs/1807.09715).

## Q48. Fair benchmark creator/style/session/unseen games?

**Answer:** Random within-source clips are correlated. WILDS demonstrates distribution-shift degradation and domain-aware evaluation; GroupKFold avoids correlated groups spanning train/test. Gaming literature has constrained domains: Yahoo esports highlights demonstrates three MOBA titles; Autohighlight uses LoL; Gameplay Highlights Generation preprint reports generalizing to unseen footage within first-person shooter genre, not every unseen game. Do not overstate title/genre transfer.

**Operational implication:** Rights-cleared grouped manifest with verified original source, creator/session, game/title/genre, editing/layout, language/content type and campaign; near-copies and derivatives within group. Separate diagnostics: time-disjoint same source, new session same creator/game, creator-held-out within genre, unseen title, broader domain-held-out. Unknown creator relation cannot establish independence. Predeclare scopes incl zero positives, product profile, cap/budget, grouped split, independent source-first and clip-only review. Report per-group and low-group outcomes, source-level uncertainty; not dozens of overlapping clips as independent. Never tune on locked holdout or choose seed after outcome. Public pretrained exposure often unknown, so new local test not proof of unseen pretraining input.

**Strength/open question:** Strong ML methodology, title-specific gaming findings; actual Chomp group sample adequacy open. Which independent sources/styles/languages can be cleared and verified?

Sources: Koh et al., [WILDS ICML 2021](https://proceedings.mlr.press/v139/koh21a.html); [GroupKFold official docs](https://scikit-learn.org/stable/modules/generated/sklearn.model_selection.GroupKFold.html); [Real-Time Video Highlights for Yahoo Esports](https://arxiv.org/abs/1611.08780); [Autohighlight League of Legends](https://www.sciencedirect.com/science/article/pii/S2666827022000469); [Gameplay Highlights Generation](https://arxiv.org/abs/2505.07721) (within-genre preprint, not unseen-genre proof).

## Q50. Could a small rights-cleared paired-preference ranker replace some expensive judgments?

**Answer:** Plausibly for prioritization only once evidence/candidate layer is trustworthy. RankNet learns scalar ordering from pair differences and need not be a large neural net. Active pairwise ranking chooses informative comparisons to save annotation cost. Relative preference isn't proof of event truth/closure nor guaranteed absolute quality.

**Operational implication:** Future proposal: compare legally eligible source-backed clips within same source/campaign and criteria. Low-capacity scalar ranker (linear score or tiny MLP) on frozen features such as evidence availability, closure uncertainty, duration, cue ranks and novelty; Bradley-Terry/RankNet sigmoid(scoreA-scoreB) is preference probability, not factual confidence. Label same-family boundary variants, close-scored top rivals, hard negatives vs plausible positives and random/unmarked exploration, not just easy negatives or top outputs; allow neither/tie/uncertain and record disagreement. Cap pairs per source/family; overlapping pairs not independent. After fit, scalar inference can prioritize candidates cheaply while costly review retained for uncertain, risky or unseen-domain cases. Never replace factual/source clock, legal duration, safety or duplicate gates. Learn on human labels rather than distill previous AI grades and call them gold.

Rights-cleared means actual authorization for intended processing, annotation/storage/training, not simply public URL or code license. Maintain provenance and permitted uses, retention/removal and dataset/group context via datasheet. Mr. HiSum author repo documents platform terms; not permission to fetch media. No material acquired here. Future acceptance requires independent creator/session/game holdout, human pair agreement plus accepted distinct yield, factual errors/known family reach, matched cap/runtime/cost; only delegate expensive judgments if no material regression. No numeric threshold invented.

**Strength/open question:** Strong retrieval preference-learning methods; weak evidence for specific Chomp data sufficiency, exact performance and rights. How many independent authorized sources/human pairs are realistically available; which ranker features are stable under domain shift; what decisions user accepts delegating? No training, tests or data use.

Sources: Burges et al., [RankNet: Learning to Rank Using Gradient Descent](https://www.microsoft.com/en-us/research/publication/learning-to-rank-using-gradient-descent/); Ailon, [Active Learning Ranking from Pairwise Preferences](https://www.jmlr.org/beta/papers/v13/ailon12a.html); Chen et al., [Pairwise Ranking Aggregation in a Crowdsourced Setting](https://www.microsoft.com/en-us/research/publication/pairwise-ranking-aggregation-in-a-crowdsourced-setting/); Gebru et al., [Datasheets for Datasets](https://arxiv.org/abs/1803.09010); [Mr. HiSum repo](https://github.com/MRHiSum/MR.HiSum) documented platform terms.

## Bottom line

Separate cue from payoff, standalone viewing from source truth, mini resolution from parent completeness, feasible family recall from raw proposal count, and independent reviewer judgment from rationale. Preserve multiple admissible boundaries and domain-aware source grouping. A small preference ranker is a later conditional prioritizer with rights-cleared human data, not a substitute for sensing or proof. No implementation or experiment performed.
