# Assurance Kernel — Phase 0 Interchange Contract

Status: **PROPOSED — interoperability constitution; not approved as a shared runtime**

Participants: TraceLens, Architecture Genome, Agent Lifespan Lab, and Incident-to-Policy Governor

Authority: TraceLens `SPEC_2_EVENT_MODEL.md` and `SPEC_5_EXECUTION.md` remain authoritative for
TraceLens execution evidence and replay. Each other product remains authoritative for its domain.
This contract governs only cross-product identity, references, integrity, capability reporting,
attestation, and admissibility handoff.

---

## 1. Decision summary

Create the Assurance Kernel first as a **language-neutral interchange contract and conformance
suite**, not as a package, database, service, scheduler, graph engine, or mandatory dependency.

The contract exists to prevent four products from independently inventing incompatible versions of
artifact identity, evidence references, capability receipts, experiment handoff, signatures, and
promotion lineage. It does not make those products one application and does not take authority away
from them.

The central rule is:

> Share transport and integrity semantics. Preserve product-owned truth, state machines,
> evaluation rules, and authorization.

The first useful result is that every participant can:

- identify an exact external artifact without changing its native identity or bytes;
- bind supporting, contradicting, contextual, and limiting evidence to a namespaced claim;
- declare, exercise, and verify capabilities without treating declarations as proof;
- exchange product-specific receipts without receipt-profile confusion;
- distinguish experimental qualification, human/organizational approval, and actual deployment;
- verify detached attestations against consumer-controlled trust policy;
- reject evidence that is incomplete, lossily converted, out of scope, stale, or unsupported;
- remain fully usable when no other participant is installed.

“Assurance Kernel” is the product-family name for these shared contracts. The Phase 0 deliverable is
the **Assurance Interchange Contract (AIC)**. A shared implementation is deferred until at least two
shipped consumers demonstrate identical behavioral needs.

---

## 2. Problem and opportunity

The four participants repeatedly need similar nouns:

- artifact, version, digest, evidence, claim, receipt, capability, experiment, evaluator, gate,
  decision, deployment, supersession, adapter, and rollback;
- immutable lineage and references across independently stored objects;
- safe degraded behavior when a producer cannot support a requested claim;
- signing, verification, trust, scope, expiry, and revocation;
- human review and durable execution plumbing.

The similarity is real, but the meanings are not interchangeable:

- a TraceLens trace is an ordered execution record;
- a Genome Snapshot is an incomplete epistemic model of architecture;
- a Lifespan Report is a longitudinal statistical result;
- a Governor Policy Bundle is executable enforcement material.

A universal object model would enable **attestation laundering**. For example, a correctly signed
Genome Receipt could be mistaken for generic “verified evidence,” then accepted by the Governor as
permission to block an effect. A signature proves that a key signed bytes. It does not prove the
claim is true, admissible for a decision, or authorized for deployment.

The opportunity is therefore a narrow interoperability constitution: exact identities, typed
references, declared limitations, purpose-bound attestations, and consumer-owned admissibility.

---

## 3. Goals and non-goals

### 3.1 Goals

- one cross-product reference format with native identity preservation;
- one namespace and schema-ownership policy;
- exact versus advisory reference semantics;
- explicit evidence direction, measurement mode, scope, coverage, and limitations;
- capability requirements assessed as declared, exercised, or verified;
- immutable, detached attestations with purpose and scope;
- clear separation of execution, assessment, authorization, and realization;
- common experiment/evaluator/gate interchange profiles without common scientific semantics;
- conversion receipts that expose loss and claim downgrades;
- golden conformance fixtures usable across languages;
- an overlap register that forces reuse/extend/adapt/new decisions before implementation.

### 3.2 Non-goals

- another trace or event format;
- a universal graph or query language;
- one global lifecycle or `DRAFT -> ACTIVE` state machine;
- a universal confidence score, truth engine, or `safe_to_act` boolean;
- a generic decision object accepted by every product;
- a shared database, CAS, service, job queue, UI, or authorization server;
- rewriting existing artifacts or changing their native digests;
- centralizing secrets, signing keys, or trust roots;
- allowing one product's receipt to satisfy another product's gate by structural similarity;
- authorizing real-world effects;
- extracting shared code before repeated production behavior justifies it.

---

## 4. Participants and semantic authority

| Domain | Semantic authority |
|---|---|
| Execution events, boundary identity, causal/order provenance, capture completeness, checkpoints, replayability, ledger matching, divergences, replay safety, effect classification, Replay Receipts | **TraceLens** |
| Genes, architecture relations, declared/static/runtime reconciliation, invariants, patterns, mutations, architecture coverage, Genome Receipts | **Architecture Genome** |
| Birth certificates, lives, age vectors, temporal histories, pressures, probes, longitudinal endpoints, statistical repair qualification, Lifespan Receipts | **Agent Lifespan Lab** |
| Incidents, Control IR, applicability/conflict semantics, policy qualification, Policy Bundles, deployment stages, enforcement decisions | **Incident-to-Policy Governor** |
| Active target state and observed enforcement | Selected gateway/enforcer |
| Principal identity, capability grants, approval authority | External IAM/authorization system |
| Cryptographic trust | Consumer-configured trust policy and out-of-band keys |
| Cross-product envelope, reference, integrity, and conformance rules | **AIC**, with no domain truth or deployment authority |

TraceLens is a first-class participant and the first implemented conformance case. AIC MUST NOT:

- redefine TLP envelopes, boundary IDs, `DataRef`, event ordering, CAS values, Ledger Keys, ESBs, or
  replay terminology;
- re-hash TraceLens artifacts under an implied replacement identity;
- manufacture replay truth from imported transcripts or simulations;
- use an ESB-embedded public key as sufficient Governor approval or deployment trust;
- accept a current replay session as promotion-grade evidence when its requested intervention was
  unsupported or a no-op.

---

## 5. Architecture and independence

```text
Product-owned semantics and storage

TraceLens       Architecture Genome       Lifespan Lab       Governor
    |                    |                      |                 |
    +--------------------+----------------------+-----------------+
                                 |
                 Assurance Interchange Contract
        identity | refs | integrity | capabilities | attestations
                                 |
            Consumer-owned trust and admissibility decisions
```

There is no required central AIC service. Products exchange envelopes and detached attestations
through files, APIs, object stores, or user-selected transports. No product reads another
product's database. A product MAY operate without AIC support; it simply cannot make AIC
interoperability claims.

---

## 6. Normative vocabulary

| Term | Meaning |
|---|---|
| Native Artifact | Product-owned bytes/object with product-defined identity and semantics. |
| Artifact Reference | Exact or advisory cross-product pointer to a native artifact. |
| Envelope | AIC metadata describing a payload and typed references without changing the payload. |
| Profile | Namespaced schema defining product-specific artifact or receipt semantics. |
| Scope | Organization/project/workspace/environment/tenant boundary within which a reference or claim is valid. |
| Claim | Namespaced assertion whose meaning and admissibility are owned by its profile and consumer. |
| Evidence Binding | Typed relationship between a claim and an exact evidence artifact. |
| Capability Requirement | Function/guarantee a consumer requires at a stated assurance level. |
| Capability Assessment | Evidence-bound result for a specific provider, version, configuration, scope, and run. |
| Receipt | Product-profile artifact reporting an operation, evidence, omissions, limitations, and outcome. |
| Attestation | Detached signature over an exact subject digest for a declared purpose and scope. |
| Qualification | Evidence that a candidate satisfied a declared gate; not authorization. |
| Authorization | Valid decision by an authorized principal/policy; not proof of deployment. |
| Realization | Observed application/deployment of an exact authorized artifact. |
| Exact Reference | Pins authority, kind, native identity/revision where applicable, schema, scope, digest, and digest profile. |
| Advisory Reference | Mutable/logical navigation hint; never sufficient for qualification or enforcement. |

---

## 7. Namespace and schema ownership

Every kind, relation, claim, capability, purpose, reason code, and profile uses an owner-controlled
URI. Illustrative values:

```text
https://tracelens.dev/aic/kinds/replay-receipt/v1
https://architecture-genome.dev/aic/kinds/genome-snapshot/v1
https://agent-lifespan-lab.dev/aic/capabilities/full-state-restore/v1
https://incident-governor.dev/aic/purposes/policy-promotion/v1
```

Rules:

1. The URI owner defines semantics and compatibility.
2. A schema URI resolves to or pins an immutable schema digest.
3. AIC never infers compatibility from similar field names.
4. Unknown profiles may be preserved and displayed descriptively, but cannot be executed,
   qualified, approved, or enforced.
5. Security-critical unknown values fail closed.
6. Namespaces cannot be claimed through first-seen data; they are configured or distributed via a
   signed registry controlled by the consumer.

---

## 8. Artifact and scope references

### 8.1 Artifact Reference

```text
ArtifactRef {
  ref_version
  authority_uri
  kind_uri
  native_id?
  artifact_revision?
  schema { uri, version, digest }
  content {
    digest
    digest_profile
    media_type
    size_bytes?
  }
  scope_ref
}
```

`native_id` supplies semantic/navigation identity. `content.digest` proves exact bytes. They are
not interchangeable. The same native ID under different authorities or scopes is a different
artifact.

The following version concepts MUST remain distinct:

- `schema.version` — serialization/semantic shape;
- `artifact_revision` — lineage revision of the product object;
- producer version — code/configuration that created it;
- adapter version — conversion implementation;
- deployment epoch — active target generation;
- attestation profile/version — signature semantics.

### 8.2 Scope Reference

```text
ScopeRef {
  authority_uri
  scope_type_uri
  schema_ref
  scope_digest
  parent_scope_ref?
}
```

Scope contents are not placed in every envelope. The digest pins a product/IAM-owned scope object.
Knowledge of a digest or locator is never a read capability. Every dereference performs normal
tenant/project authorization.

---

## 9. Assurance Envelope and typed references

```text
AssuranceEnvelope {
  envelope_version
  kind_uri
  schema_ref
  subject_scope_ref
  producer { product_uri, product_version, instance_id? }
  payload_ref: ArtifactRef
  references[]: TypedReference
  classification
  redaction_and_omission_markers[]
  created_at
}

TypedReference {
  relation_uri
  target_ref: ArtifactRef
  requirement: REQUIRED | ADVISORY
  resolution: EXACT | LOGICAL
  retention: ROOT | NON_ROOT
  limitations[]
}
```

Only `REQUIRED + EXACT` references may support qualification, authorization, or enforcement.
Logical references exist for discovery/navigation and resolve to a new exact reference before use.

Strong evidence references become retention roots for as long as a live claim, receipt, decision,
or deployment depends on them. A shared CAS is forbidden until root registration, tenancy,
retention, encryption, deletion, and garbage-collection behavior are proven compatible.
`retention: ROOT` expresses an obligation, not proof that the storage authority honored it. Before
qualification, the consumer requires a capability/retention receipt from the storage authority;
missing or expired retention assurance makes the dependent evidence inadmissible.

---

## 10. Canonicalization, digests, and native identity

Existing native artifacts remain byte-for-byte authoritative. Their digest profiles are pinned in
`ArtifactRef.content.digest_profile`.

- TraceLens retains TLP/protobuf, RFC 8785 value hashing, SHA-256, CAS, and ESB rules.
- Architecture Genome retains its specified native identity/digest profile when implemented.
- Other products retain their profile-defined native encodings.
- AIC envelopes use domain-separated RFC 8785 JSON and SHA-256 in v1.

Illustrative AIC envelope digest material:

```text
SHA256("aic-envelope-v1\x00" || RFC8785(envelope_without_attestations))
```

Attestations are detached and therefore cannot create a self-hash cycle. The envelope contains no
field that recursively claims its own digest. Inside the TraceLens repository, any AIC JSON
implementation MUST call `tracelens_core.canonical`; it MUST NOT add another canonicalizer.
External implementations use a conforming library and pass the shared golden vectors.
The digest profile pins canonicalization and hash semantics, not a particular library build. Two
implementations that emit the same conforming bytes interoperate; an implementation version is
recorded as producer provenance but does not change content identity by itself.

Converting digest profiles creates a new artifact plus explicit `converted_from` lineage and a
Conversion Receipt. It never silently replaces native identity.

---

## 11. Claims and evidence bindings

AIC defines mechanics, not a universal truth model.

```text
ClaimRecord {
  claim_type_uri
  claim_payload_ref
  subject_refs[]
  scope_ref
  epistemic_status: SUPPORTED | INFERRED | DISPUTED | UNKNOWN | SUPERSEDED
  measurement_mode: DIRECT | PROXY | NOT_MEASURABLE | NOT_APPLICABLE
  method_ref?
  evidence_bindings[]
  coverage_ref?
  limitations[]
  validity_interval?
  observation_window?
  supersedes_ref?
}

EvidenceBinding {
  evidence_ref: ArtifactRef
  relation: SUPPORTS | CONTRADICTS | CONTEXTUALIZES | LIMITS
  locator?
  limitations[]
}
```

Normative rules:

- supporting and contradicting evidence may coexist;
- “not observed under scope/window” never means globally absent;
- proxy evidence cannot satisfy a direct-measurement requirement;
- redacted/incomplete evidence cannot silently become complete downstream;
- imported evidence retains its original authority, scope, measurement mode, and limitations;
- TLP `DataRef` remains the execution-provenance authority; AIC may point to a TraceLens
  event/span/field handle but cannot rewrite that provenance;
- a signature proves integrity and signer attribution, not claim truth.

---

## 12. Capability requirements and assessments

Capability booleans are insufficient. Separate what a provider declares from what a run exercised
and what conformance evidence verified.

```text
CapabilityRequirement {
  capability_uri / semantics_version
  parameters_ref?
  minimum_assurance: DECLARED | EXERCISED | VERIFIED
  criticality: REQUIRED | DEGRADES_CLAIM | OPTIONAL
  applies_to[]
}

CapabilityDeclaration {
  provider_ref
  capability_uri / semantics_version
  parameters_ref?
  limitations[]
}

CapabilityAssessment {
  requirement_ref
  provider_ref
  availability: SUPPORTED | UNSUPPORTED | UNKNOWN | ERROR
  assurance: DECLARED_ONLY | EXERCISED | VERIFIED
  coverage: COMPLETE | PARTIAL | UNKNOWN
  evidence_refs[]
  limitations[]
  observed_window?
}

CapabilityReceipt {
  subject_ref
  requirements_manifest_ref
  assessments[]
  result: COMPLETE | DEGRADED | BLOCKED | UNKNOWN
  assessment_policy_ref
}
```

Every assessment binds the exact adapter/provider, version, configuration, environment, scope, and
run. “Supports full state restore” does not prove a particular store was completely restored.
Unsupported/no-op interventions cannot produce qualifying success evidence.

---

## 13. Receipts and receipt profiles

There is no universal receipt body. Products publish namespaced receipt profiles over a minimal
interchange header:

```text
AssuranceReceiptHeader {
  receipt_profile_uri
  certified_subject_ref
  scope_ref
  operation_request_digest
  operation_result_ref
  outcome: SUCCEEDED | PARTIAL | FAILED | DENIED
  claim_root_ref?
  capability_receipt_ref?
  coverage_ref?
  omissions[]
  limitations[]
  producer_ref
}
```

Examples remain semantically distinct:

- TraceLens Replay Receipt certifies a specific replay plan, capture/interception, divergence, and
  containment profile;
- Genome Receipt reports extraction coverage, contradictions, unknown frontiers, and permitted
  architecture uses;
- Lifespan Receipt reports study design, state capability, observations, statistics, and repair
  evidence;
- Governor receipts report compiler equivalence, gate results, promotion decisions, realization,
  and runtime policy outcomes.

A consumer accepts only explicitly configured receipt profiles. Structural similarity or a valid
signature is never enough.

---

## 14. Detached attestations and trust

```text
Attestation {
  attestation_version
  subject_digest
  purpose_uri
  claim_schema_ref?
  claim_set_digest?
  issuer_ref
  signer_key_id
  trust_domain
  signature_profile
  signed_at
  expires_at?
  certificate_chain_refs[]
  limitations[]
  signature
}
```

Trust roots are out of band. An embedded public key can support tamper detection but cannot declare
itself trusted. Consumers separately evaluate:

1. bytes/digest integrity;
2. signature cryptographic validity;
3. signer identity resolution;
4. key purpose and trust-domain authorization;
5. organization/project/environment scope;
6. expiry, rotation, revocation, and replay protections;
7. receipt-profile admissibility for the requested operation.

Verifier APIs return these dimensions separately. They MUST NOT collapse them into a generic
`trusted=true` or `safe_to_act=true`.

Integrity attestations are never authorization credentials. Authorization for an effect or policy
deployment is a distinct, purpose-bound artifact referencing the exact request/candidate digest,
scope, epoch, expiry, and authorized principal/policy.

---

## 15. Runs, experiments, evaluators, and gates

AIC defines interchange profiles so products can hand work to qualified runners/evaluators. It
does not define scientific validity or product thresholds.

### 15.1 Run profile

```text
RunPlan {
  run_profile_uri
  operation_type_uri
  scope_ref
  input_manifest_ref
  component_pins[]
  configuration_ref
  capability_requirements[]
  budget
  containment_ref?
}

RunResult {
  plan_ref
  outcome: SUCCEEDED | PARTIAL | FAILED | CANCELLED
  realized_component_pins[]
  output_manifest_ref?
  capability_receipt_ref
  deviation_manifest_ref
  result_root_digest
}
```

Operational attempt identity is separate from reproducible plan/result identity. Retries cannot
overwrite earlier occurrences.

### 15.2 Experiment and evaluator profiles

```text
ExperimentPlan {
  experiment_profile_uri
  question / hypotheses[]
  scope_ref
  arms[] { arm_id, subject_ref, intervention_ref? }
  unit_contract_ref
  assignment_plan_ref
  partition_manifests[]
  endpoint_contract_refs[]
  evaluator_contract_refs[]
  gate_plan_ref
  component_pins[]
  capability_requirements[]
  seed_schedule_ref?
  budget / stop_rules[]
  containment_ref
  preregistration_digest
}

EvaluatorContract {
  evaluator_ref
  kind: DETERMINISTIC | HUMAN | MODEL | EXTERNAL
  input_schema_ref / output_schema_ref
  implementation_and_config_pins[]
  qualification_ref?
  nondeterminism_profile
  abstention_and_failure_contract
  data_access_and_egress_ref?
}

EvaluationObservation {
  unit_ref / arm_id / endpoint_ref / evaluator_ref
  status: OBSERVED | MISSING | ERROR | ABSTAINED | EXCLUDED
  measurement_mode
  value_or_artifact_ref?
  evidence_refs[]
  exclusion_reason?
}
```

`qualification_ref` may be absent for exploratory/descriptive evaluation. It is mandatory whenever
an observation is used by a qualifying gate whose evaluator policy requires qualification.

Missing, error, abstained, and excluded outcomes remain explicit. Lab owns survival/longitudinal
statistics; Genome owns architecture fitness; Governor owns prevention/overblocking and promotion
statistics; TraceLens owns replay divergence semantics.

### 15.3 Gate, promotion, and realization profiles

```text
GateResult {
  gate_plan_ref
  candidate_ref / incumbent_ref?
  scope_ref
  evidence_cut_manifest_ref
  stage_results[]
  verdict: PASS | FAIL | INCONCLUSIVE | ERROR
  capability_receipt_ref
  reason_codes[]
  supporting_evidence_refs[]
}

PromotionDecision {
  case_ref
  verdict: APPROVE | DENY | DEFER
  decision_policy_ref
  actor_and_authority_ref
  reason_codes[]
  validity_conditions
  attestation_refs[]
}

RealizationReceipt {
  decision_ref
  exact_candidate_ref
  target_scope_ref
  target_stage
  previous_active_ref?
  resulting_active_ref?
  outcome
  observed_target_state_ref
}
```

The invariant is:

```text
Gate PASS != authorized
Authorized != deployed
Deployed != effective
```

Hard safety failure cannot be overridden statistically. Missing required capability or evidence
cannot yield `PASS`. Each product owns gate policy, signer roles, target stages, and activation.

---

## 16. Lifecycle and transition separation

AIC does not define one product lifecycle. If participants exchange transition records, they use
an append-only product-profile event with optimistic previous-head checks:

```text
TransitionEvent {
  aggregate_ref
  machine_profile_ref
  axis
  from / to
  sequence
  previous_event_digest?
  actor_ref
  precondition_refs[]
  reason_codes[]
  observed_at
}
```

Four axes remain distinct:

- **Execution:** queued, running, terminal result;
- **Assessment:** not evaluated, evaluating, qualified, unqualified, inconclusive;
- **Authorization:** not requested, pending, approved, denied, expired, revoked;
- **Realization:** not applied, applying, applied, failed, rolled back, superseded, retired.

Governor shadow/canary/active stages, Lab life phases, Genome draft/publication/mutation states, and
TraceLens session states are namespaced product profiles. A transition on one axis never implies a
transition on another.

Mutable database rows MAY be projections for operational queries. Immutable transition artifacts
and receipts remain the audit source.

---

## 17. Adapters and conversion receipts

AIC does not define a mega-adapter interface. Each adapter publishes:

```text
AdapterDescriptor {
  adapter_uri / version
  producer_ref
  input_profile_refs[]
  output_profile_refs[]
  capability_declarations[]
  deterministic_conversion
  coverage_declaration
  trust_and_egress_requirements
  conformance_fixture_refs[]
}

ConversionReceipt {
  adapter_ref
  exact_input_refs[]
  exact_output_refs[]
  field_mapping_ref
  dropped_or_redacted_fields[]
  semantic_degradations[]
  claim_downgrades[]
  capability_receipt_ref
  outcome
}
```

Example classifications:

- Future AGI transcript replay -> Lab Episode Template: behavioral scenario evidence, not
  TraceLens ledger rehydration;
- Future AGI Agent Playground graph -> Genome: `DECLARED` architecture evidence, not proof of
  repository/runtime structure;
- Future AGI Error Feed cluster -> Governor: `IncidentCandidate`, not a validated Incident;
- OTel trace -> TraceLens/Genome: observed-span evidence with declared capture gaps.

Adapters cannot upgrade evidence assurance. Lossy conversion is explicit and irreversible unless
the exact native source remains referenced.

---

## 18. Admissibility ladder

Consumers own admissibility policy. AIC standardizes the questions:

| Use | Minimum interchange posture |
|---|---|
| Describe/display | Parseable profile; source, trust, uncertainty, and scope visible. |
| Compare/diagnose | Exact digest/schema, provenance, compatible scope, and coverage declaration. |
| Experiment | Sealed inputs, pinned components/evaluators, capability assessment, containment, and deviations. |
| Qualify | Gate `PASS`, verified required capabilities, qualified evaluators, exact evidence cut, no mandatory missing observations or hard failures. |
| Approve | Separate authorized Promotion Decision for exact candidate and scope. |
| Activate/enforce | Valid purpose-bound decision, target verification, out-of-band trust, exact scope/epoch, and Realization Receipt. |

`PARTIAL`, `UNKNOWN`, `DECLARED_ONLY`, `PROXY`, or `INCONCLUSIVE` never silently satisfies a
stronger requirement. Open/provisional TraceLens traces may support exploration but cannot support
promotion until finalized into an admissible immutable artifact.

---

## 19. Transport, closure, storage, and retention

An AIC Interchange Bundle is a manifest plus envelopes, native payloads or exact external refs, and
detached attestations. The bundle profile declares:

- required members and content index;
- external references and availability expectations;
- maximum sizes, nesting, decompression ratio, and reference depth;
- classification/redaction manifest;
- exact reference closure and missing-member behavior;
- signatures/attestations without embedded trust assumptions.

Locators are untrusted hints. Consumers validate schemes, prevent path traversal/SSRF, enforce
authorization, cap downloads, and re-check bytes using the algorithm/canonicalization semantics in
the pinned `ArtifactRef.content.digest_profile` and the consumer's allowed algorithm registry.
Unknown or inaccessible required members fail the requested operation rather than being ignored.

Products keep independent storage. A shared CAS/service is deferred because retention, tenancy,
encryption, deletion, legal hold, availability, and garbage-collection requirements are not yet
proven identical.

---

## 20. Security and privacy requirements

- Treat every payload, schema, locator, claim, explanation, and reference as hostile input.
- Never interpolate imported content into instructions, SQL, shell, HTML, or policy code.
- Enforce project/tenant/environment authorization on every dereference.
- Never store resolved secret values in envelopes, receipts, logs, or birth/configuration artifacts;
  store names and capability requirements only.
- Prevent digest enumeration from becoming an existence or read oracle.
- A caller holding only a digest receives no cross-scope existence, metadata, ownership,
  classification, or timing signal; authorization is checked before lookup results are disclosed.
- Bound recursive refs, cycles, parsing depth, collection size, decompression, and remote fetches.
- Reject executable callbacks or unversioned arbitrary code in schema extensions.
- Preserve source classification, redaction, omissions, and residency constraints downstream.
- Use purpose-bound keys with rotation, expiry, revocation, and compromise response.
- Make policy/effect authorization single-use or request-bound where the target requires it.
- Never log protected payload content during validation failures.

---

## 21. Compatibility and evolution

- Schema/profile versions are immutable under their URI and digest.
- Additive changes use a new compatible schema version; breaking semantics use a new profile URI.
- Readers preserve unknown descriptive fields where possible but do not assign them authority.
- Security-critical unknowns and enum values fail closed.
- Conversion across incompatible versions requires a versioned adapter and Conversion Receipt.
- Existing immutable artifacts are wrapped/referenced, never rewritten for migration.
- Deprecation publishes an end date, replacement profile, compatibility statement, and validation
  behavior; it does not erase old history.
- Cross-language implementations pass the same golden vectors before claiming conformance.

---

## 22. Primitive overlap register

Every future spec/change records:

```text
PrimitiveCandidate {
  name
  requesting_product
  required_semantics
  existing_owner?
  known_consumers[]
  similarity: FIELD | CONTRACT | BEHAVIOR
  privilege_and_failure_impact
  decision: REUSE | EXTEND | ADAPT | NEW | DEFER
  rationale
  conformance_evidence[]
  migration_or_retirement_plan?
  owner_and_review_date
}
```

Do not extract a primitive when any of these apply:

1. fewer than two shipped consumers use it with the same semantics;
2. similarity is only nouns or overlapping fields;
3. privilege, failure consequence, tenancy, retention, or availability differs;
4. one consumer exists only as a specification;
5. the common type needs many optional fields or product-name conditionals;
6. normalization loses native identity, provenance, uncertainty, or omissions;
7. one product would need kernel releases to evolve its core model;
8. no owner can define compatibility and deprecation;
9. existing immutable artifacts would need rewriting;
10. one common conformance suite cannot test the abstraction;
11. shared code creates more adapters/migrations than it removes;
12. the primitive can carry authority some consumers must never possess.

Default threshold:

> Contract after two matching consumers; shared implementation only after repeated production use
> exposes the same behavioral duplication and failure modes.

---

## 23. Adoption map

### 23.1 TraceLens

Reuse AIC for exporting exact Trace/ESB/Replay Receipt references, capability assessments, and
detached attestations. TraceLens remains the only authority for TLP and replay claims. Inside this
repository, AIC canonical JSON must use `tracelens_core.canonical`.

### 23.2 Architecture Genome

Adopt ArtifactRef, EvidenceBinding, ScopeRef, Conversion Receipt, and detached attestation headers.
Keep Gene/Relation/Pattern/Invariant/Mutation/Genome Receipt semantics and all architecture graphs
product-owned. Imported workflow graphs are declared evidence until independently reconciled.

### 23.3 Agent Lifespan Lab

Adopt component pins, capability requirements/assessments, run/experiment/evaluator interchange,
exact evidence cuts, and detached Lifespan Receipt attestations. Keep Life, AgeVector, temporal
truth, pressure, probe, mechanism, endpoint, statistical model, and repair semantics product-owned.

### 23.4 Incident-to-Policy Governor

Adopt exact artifact/evidence references, capability admission, evaluator contracts, GateResult,
detached attestations, Promotion Decision/Realization separation, and adapter Conversion Receipts.
Keep Incident Pack, Control IR, conflict lattice, candidate lifecycle, Policy Bundle, policy epochs,
and runtime PolicyDecision semantics product-owned.

---

## 24. Required Phase 0 conformance suite

### 24.1 Identity and canonicalization

- Cross-language Unicode, numeric boundary, timestamp, null/absent, and map-order fixtures produce
  identical AIC canonical bytes/digests.
- Domain separation prevents identical bytes of different kinds from sharing an AIC identity.
- TraceLens ULID plus ESB root round-trips without treating the ULID as content identity.
- Existing native payload byte sequences and digests do not change when wrapped; the native digest
  profile states whether the named sequence is encoded, compressed, canonical, or raw.
- Schema version, artifact revision, producer version, adapter version, and epoch cannot substitute
  for one another.
- Signature/backlink fields cannot create hash cycles.

### 24.2 Reference, scope, and retention

- Same native ID in different authorities/scopes cannot collide.
- Cross-tenant/project/environment substitution fails authorization/admissibility.
- A digest from another scope cannot probe existence, metadata, classification, timing, or content
  without an independently valid read capability for the target scope.
- Missing required exact references fail; advisory refs cannot satisfy gates.
- URI-only/mutable evidence is inadmissible for qualification.
- Strong evidence refs register/retain roots; missing/expired retention assurance blocks
  qualification, and deletion/GC cannot silently break a live claim.
- Cycles, excessive depth, oversized manifests, decompression bombs, and locator traversal are
  bounded and deterministic.

### 24.3 Evidence and capability

- Supporting and contradicting evidence coexist.
- `not observed` cannot satisfy an absence claim.
- Proxy evidence fails a direct-measurement requirement.
- Declared-only capability fails a verified requirement.
- Partial capability degrades or blocks according to requirement criticality.
- Assessment becomes invalid when adapter version/configuration/environment/scope changes.
- Unsupported/no-op intervention cannot emit qualifying success.

### 24.4 Experiments and evaluators

- Same sealed plan, pins, assignments, inputs, and observations produce the same semantic result
  root; changes produce a different root.
- Missing/error/abstained/excluded observations remain explicit.
- Unplanned deviations force a declared deviated/inconclusive result.
- Required pairing/clustering metadata is enforced by the endpoint profile.
- Sealed audit evidence is fixed before evaluation and hidden from proposer-facing manifests.
- A TraceLens transcript-derived scenario is never mislabeled ledger rehydration.

### 24.5 Gates, authority, and realization

- Hard safety failure cannot be overridden statistically.
- Required missing evidence yields `INCONCLUSIVE` or `FAIL`, never `PASS`.
- Gate results cannot be reused for another candidate, scope, plan, or evidence cut.
- A valid Genome/Lifespan receipt cannot satisfy a Governor-required receipt profile.
- Qualification does not change authorization; approval does not change realization.
- Activation matches the exact approved candidate digest, scope, target, and epoch.
- Rollback targets exist, are scope-compatible, and are bound before activation.
- Approved with no Realization Receipt reports “deployment unknown.”

### 24.6 Attestation and security

- Payload tampering, wrong purpose/domain/scope, expired/revoked key, or replay fails.
- Embedded signer material alone is not trusted.
- Unknown profiles may be displayed but not promoted/executed/enforced.
- Redacted/inaccessible/incomplete evidence cannot be silently upgraded.
- Parsing/verification logs expose no secrets or protected content.
- TraceLens remains the only authority able to issue TraceLens replay/capture claims.

---

## 25. Implementation phases

### K0 — Constitution and fixtures

- approve authority ledger and namespace policy;
- publish schemas/profiles for ArtifactRef, Envelope, TypedReference, Capability Assessment,
  Receipt Header, Attestation, and Conversion Receipt;
- publish golden positive/negative fixtures;
- wrap one finalized TraceLens ESB/Replay artifact without changing native bytes/digests;
- document consumer-owned admissibility and trust configuration.

Exit: two independent implementations validate the same fixtures and reject all cross-profile,
scope, capability, and trust-confusion negatives.

### K1 — Small verification library

Only after two real consumers exist, extract canonical envelope serialization, reference closure,
namespace validation, detached signature verification, purpose/scope checks, and bounded parsing.
No central storage/service.

Exit: library and independent implementation agree on every vector; products still run without it.

### K2 — Operational mechanics

Only after production convergence, consider durable job occurrence mechanics, transport adapters,
and a review inbox carrying namespaced actions without interpreting domain authority.

Exit: extracted behavior replaces demonstrated duplication without product conditionals.

### K3 — Evidence-driven shared implementation

Consider shared experiment-run or activation plumbing only when multiple shipped products prove
identical invariants. Share execution mechanics, never scientific or authorization semantics.

---

## 26. Success metrics

- duplicate native trace/replay/canonicalization formats created: **zero**;
- cross-product direct database dependencies: **zero**;
- native artifacts rewritten for AIC compatibility: **zero**;
- receipt-profile confusion accepted by conformance tests: **zero**;
- unsupported/no-op capability promoted as verified: **zero**;
- authorization inferred from integrity signature: **zero**;
- exact cross-product references with retained native provenance: **100%**;
- required incomplete/unknown evidence resulting in silent pass: **zero**;
- products able to operate without another participant or network kernel service: **100%**;
- new primitive proposals accompanied by an overlap register entry: **100%**.

The Phase 0 success criterion is intentionally modest: participants exchange exact references and
refuse inadmissible evidence without sharing code, storage, or deployment authority.

---

## 27. Risks and mitigations

| Risk | Mitigation |
|---|---|
| Kernel becomes a fifth product/platform | Contract-only K0; no service/package until two shipped consumers. |
| Universal receipt launders authority | Namespaced profiles; consumer allowlists; detached purpose-bound attestations. |
| Generic lifecycle conflates qualification/approval/deployment | Separate assessment, authorization, and realization axes. |
| Generic graph weakens all domains | No universal graph; only typed artifact references. |
| Second canonicalizer/digest meaning conflicts with TraceLens | Native profiles preserved; TraceLens uses its existing canonicalizer. |
| Digest becomes read capability | Scope authorization on every dereference; non-enumerable access. |
| Shared CAS deletes external evidence | No shared CAS before root-registration/retention contract. |
| Adapter upgrades lossy evidence | Mandatory Conversion Receipt and claim downgrade. |
| Capability declaration mistaken for proof | Declared/exercised/verified separation bound to exact run/config/scope. |
| Signature mistaken for trust/truth | Multi-dimensional verification; trust roots out of band. |
| Product evolution blocked by common release | Namespaced immutable profiles; breaking changes remain product-owned. |
| Contract surface grows from speculative consumers | Extraction threshold and overlap register. |

---

## 28. Completion gate

Phase 0 is complete only when:

- [ ] authority boundaries are approved by every participant owner;
- [ ] TraceLens is explicitly included and remains authoritative for TLP/replay;
- [ ] no existing immutable artifact requires rewriting;
- [ ] native identity and exact content identity remain distinct;
- [ ] exact/advisory refs and retention-root semantics are implemented/tested;
- [ ] receipt profiles cannot substitute for one another;
- [ ] capability admission rejects unsupported/no-op evidence;
- [ ] trust, truth, qualification, authorization, and realization are distinct;
- [ ] consumer-controlled trust roots, scope, purpose, expiry, and revocation are tested;
- [ ] conformance fixtures pass in two independent implementations;
- [ ] all four products remain independently usable;
- [ ] no shared runtime/package/service is created without the K1 extraction threshold.

Until that gate passes, Assurance Kernel remains a design contract and must not be used as a
marketing claim for cross-product verification or safe autonomous improvement.
