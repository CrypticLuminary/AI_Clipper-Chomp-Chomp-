# Chomp-Chomp research-only: long-VOD index and retrieval implementation mechanics (2026-12-30)

This note answers thirteen new engineering questions, distinct from the earlier clip boundary/ranking/evaluation research. Internet literature, author repositories and official documentation only. No source-data, labels, media, pipeline inspection, experiment, model call, implementation change, or benchmark was performed. Arithmetic examples are hypothetical, not measurements from Chomp. The objective is to identify implementation contracts and remaining questions, not to advocate a larger model or database.

## 1. Does switching cosine, dot product, and L2 preserve top-k ordering?

**Answer:** Only under specific normalization. For nonzero x and q, cosine is dot(q,x)/(norm(q)norm(x)). With both unit-normalized, squared L2 = 2 - 2 dot(q,x), so maximum cosine/IP and minimum L2 yield the same exact order (up to numeric ties). Without normalization, dot product favors large vector norms. For a fixed query, normalizing that query alone does not remove candidate-norm variation. Faiss returns squared L2, not Euclidean distance.

**Concrete example:** q=(1,0), x=(0.9,0.1), y=(2,2). Raw dot: y=2 > x=.9. Cosine: x≈.994 > y≈.707. The two retrieval policies choose different candidates, not merely different scales.

**Chomp inference:** An index must retain metric, vector normalization, dtype and provider identity. Reject non-finite and zero-norm vectors rather than inserting fake zero evidence. Reusing an old unnormalized index with a new cosine query is invalid. Preserve score direction (distance lower is better, similarity higher is better); never use one score cutoff across metric variants. Normalizing embeddings whose model was explicitly trained for dot-product retrieval may remove useful information; follow that model's contract.

**Open requirement:** Which score contract does each specific encoder prescribe, and does normalization change the same-source candidate ordering? This is a design question, not a test performed now.

Sources: [Faiss MetricType and distances](https://github.com/facebookresearch/faiss/wiki/MetricType-and-distances), [SentenceTransformer model API](https://sbert.net/docs/package_reference/sentence_transformer/model.html).

## 2. Does a one-hour VOD need approximate HNSW or IVF instead of exact flat search?

**Answer:** Not automatically. Flat search calculates distances to every indexed vector. HNSW traverses a proximity graph; IVF assigns vectors to centroid lists and probes a subset. Both approximate by default. IVF-Flat can be exact if all lists are scanned, but then Faiss advises a flat index instead. HNSW avoids IVF training but builds graph edges; search breadth efSearch and IVF nprobe trade recall against cost.

**Scale arithmetic:** A 1-hour source at 2 samples/s has 7,200 vector rows. At d=512 float32, raw vector store is 7,200×512×4=14,745,600 bytes ≈14.1 MiB, excluding metadata/index structures. A single dot-product query touches ~3.69 million vector components; 768-dimensional storage is ~21.1 MiB. At 100 queries the work scales accordingly, but actual wall time depends on hardware, batch size, CPU BLAS, data locality and index build/search. This is not a benchmark. Separate speech/audio/visual lanes and multiscale rows add their own N×d. Index search is not video decoding or embedding inference.

**Chomp inference:** Begin with exact per-VOD search as the recall/correctness comparator; ANN is a possible scaling choice across many assets or very large banks, not the default remedy for slow selection. ANN nearest-neighbor recall means intersection(ANN top-k, exact top-k)/k under the same vectors/metric/filter, not recall of human-worthy events. Account for graph/centroid build, model extraction, RAM and cold/warm query separately. For a single VOD with few queries, overhead may dominate; no claimed device speed until measured.

**Open requirement:** Actual number of query vectors, rows per lane and source lifetime/query repetition; whether any ANN speed benefit exceeds lost neighbors in the genuine workload.

Sources: [Faiss IndexFlat and index sizes](https://github.com/facebookresearch/faiss/wiki/Faiss-indexes), [index choice guidelines](https://github.com/facebookresearch/faiss/wiki/Guidelines-to-choose-an-index), [Faiss FAQ](https://github.com/facebookresearch/faiss/wiki/FAQ), Malkov & Yashunin [HNSW original paper](https://arxiv.org/abs/1603.09320).

## 3. How do we restrict retrieval to one original source and a specific time scope without silently losing valid hits?

**Answer:** Exact filtering of source/time eligibility before scoring yields the exact scoped top-k. Taking a global ANN or flat top-k and then discarding nonmatching rows does not. Even exact global search loses scoped results if the first k rows are outside the scope. pgvector documentation explains ANN post-filtering and iterative search; Qdrant's filtered search can use payload indices and a planner that chooses exact scoring under selective filters, or filter-aware HNSW for larger scopes. Iterative/filtered approximate searches remain bounded by their search settings and are not an exact guarantee.

**Concrete counterexample:** Global first 100 neighbors belong to other sources; scoped best is ranked 101 globally. Post-filter top100 returns zero even though the permitted source has a good match. Oversampling by a fixed factor cannot guarantee recall for arbitrary selectivity.

**Chomp inference:** Partition by exact source SHA/stream/clock version or use in-memory eligible row IDs and scope mask before vector scoring. For [s,e) distinguish full containment vs overlap; context expansion outside scope requires its own explicit permission, not invisible filter relaxation. Maintain exact scoped reference recall; log requested k, actual eligible cardinality, returned count, filter/index strategy and scan limit. A shared global index must not mix tenants/sources or discard candidates before scoped retrieval.

**Open requirement:** Does product support cross-video search or predominantly query within a single asset? Scope semantics for an observation straddling requested edges must be chosen before any search.

Sources: [pgvector official README, filtering/iterative scans](https://github.com/pgvector/pgvector#filtering), [Qdrant vector filtering](https://qdrant.tech/documentation/search-design/vector-search-filtering/), [Qdrant indexing](https://qdrant.tech/documentation/manage-data/indexing/). Implementation pitfall (anecdotal): [pgvector #671](https://github.com/pgvector/pgvector/issues/671) reports different results with index-vs-no-index filtering; [#678](https://github.com/pgvector/pgvector/issues/678) discusses iterative scan design and recall/cost; not Chomp benchmarks.

## 4. Can one long pooled embedding preserve a short meaningful event?

**Answer:** Not guaranteed. For a scalar query-aligned feature averaging 1 for one second and 0 elsewhere, mean over 4s=.25 and over 40s=.025. A short signal is diluted by window duration. Max pooling preserves the strongest coordinate/score but ignores when it occurred, whether it lasted, and whether several maxima belong to the same entity. Component-wise vector maxima may combine incompatible moments; normalized mean can hide strength/duration through angular normalization. Multi-temporal-scale localization and ActionFormer explicitly maintain fine/coarse levels; TemporalMaxer uses local max-pooling on learned clip features, not indiscriminate averaging entire VOD.

**Chomp inference:** Retain fine leaves with PTS and parent interval references. If adding pooled windows, keep scale, observed coverage, support leaves, max/mean/time-weighted summaries and missingness. Avoid comparing a 4s peak with a 45s average as equivalent worthiness. Use a coarse window as retrieval context, recover exact supporting leaves before any semantic claim. Larger duration may also gain more chances of a spurious max; compare conditional score distributions by scale. Do not choose a scale based solely on one known episode.

**Open requirement:** What is the shortest important evidence in each lane and how much fine temporal resolution must survive index aggregation? This establishes representation adequacy, not another ranking model trial.

Sources: [Temporal Action Localization with Multi-temporal Scales](https://arxiv.org/abs/2208.07493); [ActionFormer ECCV 2022](https://arxiv.org/abs/2202.07925); [TemporalMaxer paper](https://arxiv.org/abs/2303.09055), [author repo](https://github.com/TuanTNG/TemporalMaxer).

## 5. Can late-interaction retrieval avoid pooling a whole clip to a single vector?

**Answer:** Yes as a retrieval architecture; ColBERT separately encodes query/document token vectors and sums the maximum similarity of each query token to any document token. This preserves individual matches without running a joint transformer for every corpus pair. But MaxSim does not require matched items to occur in a coherent order, or even the same local event. The max over a longer window can only increase or stay equal for a fixed query leaf, making unbounded larger windows a biased comparison.

**Chomp inference:** A conceptual temporal late-interaction scheme retains query-role vectors and fine source leaves, records each best-match leaf ID/actual timestamp, and aggregates only eligible spans. Useful for finding that a clip contains an object and a reaction cue; not proof the reaction is to that object. Avoid sum across unrelated time regions, length bias, repeated leaves, and forced role matching. Distinguish a retrieval hit from a full contiguous viewer-valid interval.

**Open requirement:** Are distinct query roles actually supported by the selected embedding spaces (object vs action/state vs speech)? If not, late interaction yields false combinations more efficiently. Memory scales with number of kept leaf vectors.

Sources: Khattab & Zaharia [ColBERT SIGIR 2020](https://arxiv.org/abs/2004.12832), [method PDF](https://people.eecs.berkeley.edu/~matei/papers/2020/sigir_colbert.pdf), [ColBERTv2 compression](https://people.eecs.berkeley.edu/~matei/papers/2022/naacl_colbert_v2.pdf). These are text retrieval results, not a validated video method.

## 6. If overlapping windows reuse identical frames or words, should we deduplicate vectors or timestamps?

**Answer:** Distinguish two objects: identical encoder *input bytes/config*, and time membership. Faiss FAQ warns that many identical vectors can fill a top result list and create unfavorable index behavior. Exact feature reuse is safe only when the complete model input and preprocessing contract match. Overlapping temporal encoders can give different vectors for the very same frame/word because surrounding context, prompt, crop or positional state differs.

**Chomp inference:** For deterministic frame-only encoding, content-key a vector blob by exact preprocessed image/config, with an occurrence table of all source+PTS memberships. For text frame clips, identity includes full contextual window and role prompt; never merge solely on matching substring. Deduplicate identical occurrence IDs when a parent window joins children; repeated pixels at distinct PTS remain distinct observed time occurrences. In time pooling, do not count a leaf again for every overlapping window; coverage-weight by unique observed span/leaf support. Top-k by unique observation cluster or time neighborhood may prevent repetitive screen/layout flooding, but exact content similarity cannot collapse semantically distinct later occurrences. Preserve occurrence-to-vector mapping, and report cache reuse separately from family duplicate removal.

**Open requirement:** Does encoder output depend on sequence context or only a single frame, and what are legitimate recurring game UI or commentary moments? Near-duplicate perceptual hashing and exact-byte reuse are different contracts.

Source: [Faiss FAQ: identical/near-identical vectors and duplicate results](https://github.com/facebookresearch/faiss/wiki/FAQ/). [ColBERT](https://arxiv.org/abs/2004.12832) is an example of contextualized token embeddings. This is feature-cache dedup, not previous semantic clip NMS.

## 7. What can query-dependent retrieval do when the user uploads a VOD with no explicit query?

**Answer:** Similarity retrieval requires an actual query vector or other scoring criterion. Query-conditioned moment retrieval (QVHighlights) distinguishes natural-language query relevance from salience; UMT explicitly compares tasks with/without text guidance and notes that highlight preference is subjective. An empty string vector or generic "interesting clip" query is not an empirically grounded universal score. A model trained to answer a query cannot magically discover every relevant event independent of query wording.

**Chomp inference:** Two explicit operating modes: user/campaign intent available -> encode grounded topic/requirements, retain exact original query and separate hard constraints; no intent -> query-free candidate discovery based on diverse source evidence and an explicit generic editorial task (not a fake universal embedding query). Generic concept probes can broaden retrieval but are finite priors, should not gate independent visual/quiet lanes or pretend to cover unasked events. User may optionally steer via a topic after inspection; don't force a question before useful default operation.

**Open requirement:** What is the default user objective: humor, informative complete arc, reaction, novelty, or creator-specific campaign? Different intents can legitimately select different moments. How does the system expose no-query uncertainty without asking for a prompt every time?

Sources: [QVHighlights NeurIPS 2021](https://arxiv.org/abs/2107.09609), [UMT CVPR 2022 paper, with/without text guidance](https://openaccess.thecvf.com/content/CVPR2022/papers/Liu_UMT_Unified_Multi-Modal_Transformers_for_Joint_Video_Moment_Retrieval_and_CVPR_2022_paper.pdf).

## 8. When should multimodal retrieval use AND, OR, reciprocal rank fusion, or missing-lane fallback?

**Answer:** AND intersection enforces all requested conditions but loses results if one modality is unobserved or simply irrelevant. OR union maximizes candidate inclusion across available lists but increases irrelevant hits and needs a budget policy. RRF combines rank positions rather than incomparable numerical scales, RRF(d)=sum_l 1/(c+rank_l(d)) for retrieved d, with finite rank-list windows; original paper reports success on document retrieval, not clip intelligence. Missing from a truncated result list is not actual negative evidence. A completely missing modality differs from an available modality that found no hit. Missing-modality research shows multimodal models can degrade below unimodal counterparts; optimal fusion is dataset-dependent.

**Chomp inference:** OR at discovery for independent speech-only, visual-only or audio-led witnesses; AND only for explicitly required verifiable conditions (e.g. a particular named quote plus a particular visual event), not generic worthiness. If fusing ranks, first define a common semantic/time candidate identity; otherwise adjacent but nonidentical IDs get different votes, or multiple correlated rows accidentally amplify one lane. Keep lane availability/coverage mask and lane contribution receipts, distinguish missing/unscored from observed contradiction. Do not renormalize after missing lanes in a way that makes a one-lane weak hit look universally high. RRF cannot rescue a candidate omitted from every input list and may favor multi-lane coincidence, suppress rare single-lane events. Consider guaranteed independent lane nominations before fusion, within fixed cap.

**Open requirement:** What literal prerequisites are mandatory per task and when is evidence independently sufficient? What capacity per lane prevents one lane from crowding another? No universal weighting supported here.

Sources: Cormack et al. [RRF SIGIR 2009](https://cormack.uwaterloo.ca/cormack/cormacksigir09-rrf.pdf), [Elasticsearch RRF docs: rank window](https://www.elastic.co/docs/reference/elasticsearch/rest-apis/reciprocal-rank-fusion); Ma et al. [Are Multimodal Transformers Robust to Missing Modality? CVPR 2022](https://arxiv.org/abs/2204.05454); [ModDrop original paper](https://arxiv.org/abs/1501.00102). No training recommended under present instructions.

## 9. Is nearest-time joining sufficient to align speech, visual and audio evidence when timestamps drift?

**Answer:** ASOF/nearest joins implement a matching policy, not clock synchronization. DuckDB ASOF returns at most one nearest preceding row; Pandas merge_asof exposes backward/forward/nearest and tolerance. Nearest can associate far-away rows or one modality's earlier state without a coverage guard. AV drift research uses cross-modality correlation with a specified stationary speaker; FFmpeg audio resampling can compensate samples to match existing timestamps, which is not evidence that original physical scene and audio content are synchronized.

**Chomp inference:** Map all lanes to same immutable source-clock identity and record uncertainty/known offset; if drift is independently observed, estimate offset a and rate b in t_ref=a+b*t_lane (or piecewise transforms across discontinuities), using multiple separated synchronization witnesses, not an assumed fps. Distinguish PTS consistency from semantic sync. Then use interval overlap joins for time spans (a.start < b.end and b.start < a.end) or nearest with explicit tolerance for point observations, preserving NULLs and unmatched duration. ASOF for state that truly persists, not instantaneous events. Many-to-many overlaps must retain unique occurrence IDs/coverage union; summing duplicated overlaps inflates counts. No automatic interpolation of ASR gaps or cross-source joins; motion+sound temporal coincidence is not causality.

**Open requirement:** Are lanes derived consistently from exact original timestamp mapping or from independently resampled/trimmed clocks? Which observed residual error permits linking a reaction to an event, and when should bridge remain uncertain? No actual drift measured in this assignment.

Sources: [DuckDB ASOF join](https://duckdb.org/docs/stable/guides/sql_features/asof_join), [Pandas nearest join/tolerance](https://pandas.pydata.org/pandas-docs/stable/generated/pandas.merge_asof.html), Liu & Sato [Recovery of AV synchronization by cross-modality correlation](https://doi.org/10.1016/j.patrec.2009.07.019), [FFmpeg aresample](https://ffmpeg.org/ffmpeg-filters.html#aresample).

## 10. Can a cross-encoder reranker fix missing first-stage retrieval?

**Answer:** Not if its input is restricted to that retrieved set. Sentence Transformers describes retrieving a broad list via lexical or bi-encoder search, then scoring each query/document pair jointly. This can improve precision at increased per-pair cost; it cannot invent candidates absent from its list. Official training docs also warn that reranking a larger set may actually hurt top ranks due to distractors; better recall does not imply monotonically improved precision.

**Chomp inference:** Separate first-stage candidate reach from rerank accuracy conditional on candidate reach. For a fixed retrieved bank, any reranker’s best possible family recall is upper-bounded by candidate bank coverage; expanded context or additional search is a different stage and cost. Make its exact evidence packet and time scope visible: text pair relevance is not visual proof, nor does a compressed embedding contain all local temporal relations. A reranker's high relevance score cannot establish setup/closure or source event truth without seeing appropriate evidence. For single VOD, exact cheap candidate retrieval may remove unnecessary approximation before expensive rerank.

**Open requirement:** Is failure caused by bank omission, representation loss (important visual/speech clue absent), or reranking existing valid hypotheses below weaker ones? Those are independent design questions; don't upgrade a reranker until bank sufficiency is understood.

Sources: [Sentence Transformers Retrieve & Re-Rank](https://www.sbert.net/examples/sentence_transformer/applications/retrieve_rerank/README.html), [cross-encoder training overview and reranking caveat](https://www.sbert.net/docs/cross_encoder/training_overview.html). These are implementation guides, not Chomp measured gains.

## 11. Can retrieval stop early when no relevant event is found?

**Answer:** Exact top-k can terminate when a sound upper bound on all unseen scores is <= current kth score. Fagin's threshold algorithm combines sorted attribute lists and monotone aggregation; under its assumptions the threshold after seen ranks bounds unseen items. This establishes ordering over a specified score, not truth or absence of an interesting event. If scores are approximate, unseen lane missing, query incomplete or objective nonmonotonic, stopping no longer has that guarantee. A top-k list always exists when at least k eligible vectors exist, even if none is meaningful.

**Chomp inference:** Distinguish "no qualifying candidate among checked evidence," "unsearched time/lanes remain," and "exactly no score above a calibrated threshold for a fully covered specified index." An upper bound can skip expensive exact reranking only if it also bounds the actual rerank objective; a bi-encoder similarity is generally not a proven upper bound on cross-encoder output. For cheap scoped exact scans, early exit may save little versus the risk of omitting quiet/short events. Don't say source has no highlights when coverage gap, unknown embedding or no query. Stop at explicit time/call budget with truthful partial coverage, not invent a semantic negative.

**Open requirement:** Is any planned retrieval score demonstrably bounded and monotone enough for exact early exit? Is there a held-out calibrated acceptance target necessary to distinguish no-event from low confidence?

Source: Fagin et al., [Optimal Aggregation Algorithms for Middleware, JCSS 2003](https://www.cs.ubc.ca/~laks/cpsc504/fagin-jcss03.pdf). The guarantee is for abstract scored lists with assumptions, not visual event absence.

## 12. What exact metadata determines whether a cached embedding/index can be reused?

**Answer:** HF cache distinguishes model revision (immutable commit) and branch/tag moving references. SentenceTransformers exposes query/document prompts, task routing, output precision, normalization, truncation/dimension; each may change vector values or interpretation even if model name and dimensionality are identical. Faiss serialized index loading does not itself guarantee trusted contents or semantic compatibility.

**Chomp inference:** Separate three layers:
- **Evidence vector key:** exact source SHA, stream and source PTS/span or content-addressed byte identity; decoder/preprocess version, actual crop/resize/color/audio resample, transcript revision, tokenization/prompt/task role, model repo+resolved commit/weight digest, pooling/normalization/truncation, precision/backend where numerically consequential, expected dimension, schema. For sequence-context encoder include full window/input identity.
- **Index key:** vector bank manifest digest, ordered vector IDs and occurrences, metric, dtype, index type/build parameters and index generation/version; changing index type need not re-encode unchanged vectors. A changed source, lane coverage or bank row invalidates only dependent artifacts, unless bank globally transformed.
- **Query result key:** exact query representation/config, immutable bank generation, source/scope filters, k, search parameters, candidate expansion/fusion version, result schema. Query prompt changes invalidate query cache/results but not necessarily document vectors.
Persist row ID→source/clock/evidence receipt mapping, expected row count, checksums and completion status. Atomic manifest after successful artifact creation; stale partial generations never silently treated as complete. Verify artifact digest and schema before untrusted binary index loading (Faiss warns of malformed file risk); no automatic deletion or global invalidation needed for unaffected lanes.

**Open requirement:** Which preprocessing/component versions are stable and which are intentionally variable? Distinct checkpoints with same d cannot mix without trained alignment. Need compatibility policy before cache-speed claims; no cache was read or edited here.

Sources: [Hugging Face cache design](https://huggingface.co/docs/hub/local-cache), [revision/file download API](https://huggingface.co/docs/huggingface_hub/package_reference/file_download), [SentenceTransformer API](https://sbert.net/docs/package_reference/sentence_transformer/model.html), [Faiss index IO integrity warning](https://github.com/facebookresearch/faiss/wiki/Index-IO%2C-cloning-and-hyper-parameter-tuning).

## 13. Can cosine similarity .85 from one embedding provider be combined with .85 from another as equal confidence?

**Answer:** No universal mapping. E5 authors explicitly note their cosine scores cluster near .7–1 because of low contrastive training temperature; relative ordering matters for retrieval. CLIP uses normalized image/text features and a scale factor to form logits; softmax over chosen text labels yields relative mass conditional on that set, not an absolute event-presence probability. Its official code uses learned logit scale; read actual model implementation rather than assume all providers use a fixed factor. Research on deep retrieval uncertainty models demonstrates unequal relevance-score confidence.

**Chomp inference:** Preserve raw score, direction, model/metric, query, scope and score transformation. Use rank fusion for comparable ordering without presenting probability; rank fusion still cannot calibrate absolute correctness. Source-local ranks/percentiles can resolve scale differences for discovery but conceptually force relative ordering even when every result is irrelevant. Min-max normalization can turn noise into a fake score1; z-scores rely on distribution stability; don't average raw cosines or classifier posteriors across lanes. If a true probability of factual support or relevance is later required, calibrate each provider/task with genuinely independent human binary target and missingness/domain strata; not a self-reported LLM confidence or clip worthiness probability. Conditional CLIP softmax depends on chosen label alternatives; adding irrelevant labels changes denominator. Direct cosine shape is retrieval similarity, not open-set classification.

**Open requirement:** Which exact target is being calibrated (retrieval relevance vs physical object presence vs complete standalone clip)? Different targets require different evidence; reliability cannot be inferred from the score scale. No provider benchmark or calibration fit ran.

Sources: [E5 author model card score distribution FAQ](https://huggingface.co/intfloat/e5-base), [CLIP author repo](https://github.com/openai/CLIP), [actual CLIP model forward scaling](https://github.com/openai/CLIP/blob/main/clip/model.py), [CLIP practitioner issue #310 cosine vs softmax](https://github.com/openai/CLIP/issues/310) (illustration only), [Not All Relevance Scores are Equal, 2021](https://arxiv.org/abs/2105.04651).

## Conclusions: precise contracts before implementation

- A one-hour VOD is small enough in vector-row arithmetic that exact scoped search deserves the first correctness comparison. Do not assume a vector database/ANN is the bottleneck or speed solution.
- Keep evidence-level vectors/unique occurrence identities, query-aware retrieval and source-clock coverage separate from multiscale interval aggregation. Pooling/late interaction must preserve witness time/semantics.
- Discovery should use independent available lanes or explicit query constraints; rank fusion can combine lists but not manufacture calibrated confidence or missing evidence.
- Establish complete cache lineage, scope eligibility and clock mapping. A query, candidate bank, rerank packet, and final source interval are different artifacts.
- Early termination is only a guarantee for a specified bounded score under complete coverage/assumptions; no-result never automatically means no meaningful event.
- Remaining unknowns are Chomp-specific. No code, tests, data, models or media used; any implementation or experiment remains paused until user explicitly requests it.
