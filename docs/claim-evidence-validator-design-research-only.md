# How to implement evidence state without trusting a graph or a model (design-only)

Purpose: a concrete minimum interface/dataflow for Chomp, based on prior observed failures and public standards. No production/source inspection, implementation, test, inference, label/media access, download or external communication in this design. Examples below are hypothetical records, not actual test receipts. No model/provider or new database selected.

## 1. What established systems offer vs what is still a proposed design

- **Provenance:** [W3C PROV-DM](https://www.w3.org/TR/prov-dm/) defines entities, activities, derivation and use; [PROV constraints](https://www.w3.org/TR/prov-constraints/) check consistency of the provenance history. Adopt the separation of input bytes, extraction activity, derived observation and interpretation. It does not establish visual truth.
- **Time:** [OWL-Time](https://www.w3.org/TR/owl-time/) defines temporal interval relations. [FFmpeg rational rescaling](https://www.ffmpeg.org/doxygen/trunk/group__lavu__math.html) supplies the arithmetic needed to preserve native timestamps. Adopt computed interval relationships, not model arithmetic. This cannot determine intra-ASR word order or causality.
- **Actions and factuality:** [Ego4D Hands & Objects](https://ego4d-data.org/docs/benchmarks/hands-and-objects/) annotations distinguish pre/PNR/post states and hand/tool/object boxes. [FactBank factuality research](https://aclanthology.org/J12-2002/) models event modality, polarity and source commitment. For Chomp, use separately typed presence/action/state/report hypotheses. Not every narrative outcome is irreversible or visible.
- **Structured contracts:** [JSON Schema 2020-12](https://json-schema.org/draft/2020-12/json-schema-validation), [Pydantic strict mode](https://docs.pydantic.dev/latest/concepts/strict_mode/) and [discriminated unions](https://docs.pydantic.dev/latest/concepts/unions/) illustrate typed structural validation and selection of record type by discriminator. Exact Pydantic version/compatibility not inspected; custom validation or existing dependency could suffice. [llama.cpp b13099 GBNF](https://github.com/ggml-org/llama.cpp/blob/b13099/grammars/README.md) documents unsupported/dropped schema constraints (including uniqueness and conditional constructs); grammar cannot enforce everything. [RFC 8259](https://www.rfc-editor.org/rfc/rfc8259) warns duplicate JSON object names are not interoperable. Public upstream [#15216](https://github.com/ggml-org/llama.cpp/issues/15216) describes optional fields being lost due to key order, specific version/usage only. Favor simple fixed shape and separately enforce full invariants.
- **References:** [PostgreSQL referential constraints](https://www.postgresql.org/docs/current/ddl-constraints.html) distinguish primary/foreign keys, not-null and referential actions. This is a design analogy; maps and arrays suffice, no database migration.
- **Claim confidence:** [ALCE](https://arxiv.org/abs/2305.14627) separates citation correctness/completeness; [Visual Entailment](https://arxiv.org/abs/1901.06706) distinguishes whether an image supports a proposition; [selective classification](https://arxiv.org/abs/1705.08500) trades accepted-case error risk against coverage. These are not validated multimodal clip verifiers for our domain. Structural pass cannot imply entailment.

## 2. Minimal records, with ownership boundaries

Do not build a graph database. Use immutable source manifest plus arrays of typed records keyed by stable IDs; use dictionary lookups and exact range comparisons. A graph, if needed later, is merely a derived view of explicit refs. Store raw output separately. Suggested record groups:

| Group | Required minimum fields | Owner / meaning |
|---|---|---|
| Source manifest | schema_version, source_id (sha256:<actual source bytes>), source_sha256, stream_id, duration native rational, clock_origin, derivative hash/offset map when applicable | extractor/runtime, never model |
| Proof | proof_id, packet_id, source_id, modality, source_span (point or half-open interval), native timestamp/time_base/origin, derived_sample_sha256, extraction_id, raw pointer, lane_status | extractor. Frame point and ASR span are not interchangeable; estimated ASR times carry alignment method/quality |
| Observation | observation_id, proof_refs[], modality, kind, subject_ref nullable, object_ref nullable, region/track nullable, value, assertion_mode, extractor_or_model_run_id | typed interpretation of proof, NOT automatic truth |
| Claim | claim_id, predicate, actor_ref nullable, object_ref nullable, exact text/value, status, proof_refs[], observation_refs[], scope, polarity, reporter_ref nullable, event_phase nullable, unresolved[] | model proposal or deterministic literal extraction, evaluated separately |
| Dependency | owner_claim_id, referenced_claim_id, role mandatory/context, group_id for alternatives, claimed_relation nullable, computed_envelope_relation nullable, validation_status | contextual or essential; no implied causal edge |
| Candidate | candidate_id, start_ref/end_ref, compiled source cut [s,e), essential_claim_ids[], optional_claim_ids[], closure_requirement (none or specific observed/reported outcome), claimed_closure, unknowns[] | proposal plus deterministic compiler; no approval from shape |
| Run receipt | packet hash, model/projector/runtime hashes, input order, media receipt, schema version, raw output hash, finish data, parse/schema/ref/time/support outcomes, candidate disposition, reason codes | independent validator/orchestrator |

Native time representation: proof source timestamp is stored as a rational, e.g. value = PTS * time_base, plus explicitly mapped source offset; integer ms display is derived. Each ASR segment should record the local reported time and source conversion; don't invent native frame PTS for ASR. A missing lane is a declared coverage gap, not zero-valued fact. Repeated frame aliases refer to a single proof/sample identity; source+clock+hash distinguish two windows' F01.

Minimal assertion mode:
- literal_text (exact OCR/ASR output, not ground truth character accuracy)
- reported (what speaker/UI reports; retain reporter unknown if needed, not fact about world)
- observed_state (visual or auditory narrow description tied to correct proof modality)
- observed_transition (multiple same-entity observations with temporal continuity; may be unknown)
- inferred (hypothesis or interpretation; explicit)
- unknown (question or unavailable evidence)
Keep the **mode** separate from independent **support status**: unchecked, supported, insufficient, contradicted. The model may request a mode but does not self-assign independent support. Keep **structure status** and **editorial status** separate again.

Entity/actor representation: local anonymous track labels or voice clusters, not named identity by co-occurrence. actor can be unknown, subject/object could be same only if direct evidence. Track linkage across cuts, voice-to-face mapping, and previously unseen participant roles are separate uncertain relations. Do not run biometric identification; names only when grounded in supplied explicit evidence.

Proof storage: two IDs for an actual frame and an OCR region of it are logically different records sharing a raw source reference; OCR bounding box coordinates and transform must map back to original pixels. A region or track is meaningful only within a frame/sequence and source clock. The model never invents boxes or timestamps claimed as extracted facts; nullable if not available. Keep raw strings distinct from normalized text. Source manifest/packet hash bind proof IDs even when compact per-window labels reused.

## 3. Dataflow from original clip to a usable decision

1. **Freeze actual evidence.** Source hash once (cache only with source-change checks); store source duration, native time base, source/derivative mapping, exact extracted frame PTS/byte hash, ASR text+span+quality, OCR raw and box, audio tag with provenance. Distinguish independent actual lanes from sampled availability. Derivation IDs link each to extraction recipe. No second copy of original video.
2. **Build packet** with bounded real observations and explicit missing spans; maintain compact aliases mapping to immutable keys. Give model exact readable IDs + time points/spans, not a request to invent arbitrary integer times. Evidence order and packet hash frozen. Context/output token preflight must include actual multimodal tokens. This is retrieval and transport, not proof.
3. **Generate concise claim proposals.** A single model response may be an array of at most N atoms with fixed key order, each typed predicate, local refs, actor/object nullable, requested mode and unknown. Do not require a positive claim or every role. Prompt includes structure because pinned schema isn't necessarily visible to model. Simple schema/grammar used for syntax where supported; exact validation afterward. Bound text lengths and arrays deliberately; use raw receipt finish/context for truncation. No automatic retry/reconstruction.
4. **Strict parse.** Preserve bytes; verify endpoint and media/input receipt. Detect disallowed duplicate JSON fields, parse whole object, verify exact field types (no coercion), enum, cardinality and uniqueness, declared IDs. Truncated, malformed, wrong source or transport failure = incomplete/invalid run; do not repair partial output into approved state. Structurally valid sibling records may be retained as review evidence, never converted into an implicit completed decision.
5. **Resolve refs independently.** Proof map lookup by packet/source hash; require every claimed essential ref to exist, have compatible modality/type, actual availability and time. A raw claim about a visual action citing only ASR is at most reported. Do not silently substitute/correct model ID. Context links with invalid optional target quarantined and diagnosed; only mandatory proof paths block affected claim. No global graph cascade for unrelated facts.
6. **Compute temporal relations.** Compare exact rational times in same source clock. Frame t contained iff s <= t < e. ASR row [a,b) contained iff s <= a and b <= e. Edge reference yields deterministic legal boundary (floor point for start, conservative ceil(point)+1ms for end, exact floor/ceil ASR boundary; verify actual native span). Compare intervals: before if endA < startB, meets if equal, overlap when positive shared extent; strict order of constituent events remains unknown for overlapping evidence envelopes. Never derive temporal relation across sources/unknown offsets. Retain model-claimed relation and computed one as separate fields; a contradictory mandatory relation blocks only claims relying on it. Exact time relation is not causal proof.
7. **Entailment and evidence requirement.** Structural lookup proves identity/location, not support. A literal text agreement and same source time can be mechanically checked; state/action/causal support requires actually interpretable semantic evidence, potentially human independent reviewer or measured model verifier. An OCR result may be wrong even if exact quote equals stored OCR string. If no semantic reviewer is available, keep unchecked/insufficient rather than promote. Allow an explicitly reported outcome if editorial requirement is spoken verdict, not if user needs verified actual payment.
8. **Compile candidate.** Use model-selected lawful start/end refs or existing source-derived boundaries with deterministic policy; compile exact [s,e) and ensure all mandatory evidence lies inside. Do not widen/narrow around failed refs quietly or "fix" title/reason. Required outcomes resolved only when the designated evidence paths satisfy the event-specific requirement. Candidate can be complete, conditional, reject or unknown after editorial review; no claim-support status alone establishes quality. Keep rejected/uncertain candidates separate from default approved outputs.
9. **Display provenance.** Present actual contained ASR/OCR independently of model reasoning, mark unverified hypothesis, source time and evidence provenance; only labels evaluated to the right standard show such validation. Explain missing modalities or rejected proof refs separately. Preserve review audit to locate true bottleneck without leaking arbitrary external context into title.

## 4. Non-executable validator pseudocode (design)

- Read sealed packet and raw result.
- If packet binding, actual input receipt, full parse or run termination is invalid: output "invalid/incomplete run"; keep raw output; no selection.
- Validate each declared ID and record shape, index unique records.
- For each claim, resolve its declared proof/observation IDs; validate source membership, time kind, evidence availability and modality; derive exact envelope relations separately.
- Evaluate mandatory dependency groups using only independently valid supported facts; a group of alternatives can pass on at least one qualifying supported path; unknown is never true. Missing essential proof blocks its dependent owner. Quarantine bad optional context refs without creating new edges.
- Evaluate literal consistency mechanically; semantic support remains unchecked/insufficient unless actual authorized evidence reviewer supports claim.
- For each candidate, resolve boundary IDs, compile exact cut, require legal duration/nonoverlap policy; verify every essential proof and designated closure evidence is in interval. Reject conflicting/unresolved mandatory claims; retain uncertainty report. No silent selection amendment.
- Write receipt per record and per stage, plus original unmodified input/output hashes, not a single verified Boolean.
- Editorial value judgment is independent, and final accepted candidate only when defined quality criteria and required support gates pass.

A flat design is sufficient: record checks O(number of records+references) with indexed lookups, exact times O(1) comparisons per edge. For dependency traversal use bounded DAG or detect cycle and block actual mandatory cycle; optional cycles not proof. No transitive causal inference; no all-pairs explosion. Actual costs depend on packet sizes and implementation; not benchmarked.

## 5. Examples (hypothetical)

### Held food versus bite versus reported taste
F1 at 10000ms: hand holds food away from mouth. F2 at 10400ms: food near lips. T1 [11000,12800): speaker says "tastes like the usual one."
- C1 "food held": visible state, F1; if independently reviewed clear, supported.
- C2 "bit the food": inferred action, F1/F2 insufficient for complete contact/progression unless images actually show that. Unknown rather than false; do not use classifier confidence or T1 to fill motion. A better motion sequence may support contact, but swallowing is yet another claim.
- C3 "speaker reported similar taste": reported, T1; support as report only, anonymous speaker if no reliable actor link. A spoken food-review outcome may qualify a story; no objective taste claim.
- If candidate ends before 11000ms, T1 is outside and cannot be essential proof for its payoff. Context may guide retrieval but cannot support the selected cut.

### Displayed amount versus completed payment
F10: UI checkout button displays "$50". O10: OCR string "$50", box near checkout label. F11: UI processing. A missing confirmation later.
- C10 literal display of $50: exact literal agreement O10, independently review OCR if needed; verified only as displayed text once provenance/reading established.
- C11 attempted/processing: F11 supports UI status as displayed; not final success.
- C12 paid $50: uncertain inference, essential confirmation missing. Even recognition of a general success screen without same transaction/amount identity does not prove settlement. Do not let unrelated edited overlay or reported amount act as transaction confirmation.
- If later authoritative confirmation exists and is authorized, bind same transaction ID and amount; otherwise outcome unknown. Editorial story may be about an offer/attempt/failure, not confirmed payment, if those facts and narrative closure are present.

### Optional context versus mandatory closure
C20 "UI offers reward" observed; C21 "player accepted reward" requires actual choice/receipt. C22 unrelated earlier context references missing ID X9. Quarantine C22 optional link; C20 remains independently eligible as observation, C21 blocked. If E1 envelope [1000,2000) overlaps E2 [1500,2500), claimed direct strict before fails at envelope level; both independent observations may remain valid. Do not turn overlap into simultaneity of constituent actions or a causal story. R41/R43 prior structural behavior motivates this isolation, not evidence of improvement in selection.

## 6. Failure policy, future acceptance criteria (not executed)

Structural acceptance must require 100% of retained essential proof IDs bound to correct actual source+packet, exact clock boundaries and required containment, no hidden correction; invalid transport/parse/duplicate/type or required ref is never accepted. Optional edge errors are isolated and logged without promoting a previously false/unsupported claim. Invalid stage outputs preserve failure denominators and elapsed/runtime cost. Replays of identical immutable inputs should produce identical deterministic validator receipts (not identical model outputs). Test categories later: wrong packet same alias, forged ID, duplicate JSON key, truncated complete-looking raw text, pre/post modality mismatch, point exactly at end, fractional PTS, overlapping ASR, optional broken pointer, mandatory missing closure, mandatory dependency cycle, unknown lane, repeated OCR banner, hidden name attribution, UI offer vs receipt, same-entity continuity gap. These are future criteria only, not tests run here.

Semantic acceptance: independent human or measured verifier assesses exact claim support with direct/partial/contradicted/unknown and separately assess exact-cut editorial completeness. Use source-first labels, holdout, positive/control/near-context negative and varied domains; report coverage + selective error and candidate-set opportunity, not accuracy on only accepted models. Compare same evidence/selection budget and actual wall time to stock, preserve stock unless approved criteria pass. No fixed empirical threshold can be inferred from prior tiny clustered samples. A strict validator may reduce false approvals but also lose real candidates, which must be measured later. Grammar cannot fix perception, deterministic refs cannot verify taste, and a state ledger is not inherently more intelligent than direct selection.

## 7. Key decision

The smallest useful change **in principle** is the evidence packet + typed claim records + external deterministic checks + explicit unknown, not a new graph platform or heavy model. The proposal is deliberately separable: evidence acquisition, hypothesis generation, validation, factual review and editorial review have different guarantees. New production integration and any test remain unauthorized during the research-only phase.

