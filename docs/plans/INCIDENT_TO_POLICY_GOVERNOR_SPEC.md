# Incident-to-Policy Governor — Evidence-Gated Runtime Control Evolution

Status: **PROPOSED — product, design, and implementation specification**

Target: TraceLens-adjacent governance module using immutable incidents, typed candidate controls,
effect-safe replay, statistical promotion, signed deployment, monitoring, and rollback

Authority: TraceLens event/replay specifications govern trace evidence. Existing authorization and
effect-safety rules remain binding. This document governs incident, control, evaluation, policy,
and deployment artifacts.

---

## 1. Decision summary

Build the Incident-to-Policy Governor as an auditable closed loop:

```text
incident
  -> evidence-backed diagnosis
  -> typed candidate control
  -> compile + static admission
  -> counterexample search + replay/falsification
  -> hard safety gate + anytime-valid utility gate
  -> signed shadow/canary/active policy bundle
  -> trusted enforcement
  -> monitoring, expiry, supersession, and rollback
```

The primary artifact is not generated policy text. It is a **verifiable policy lineage**:

- the incident and origin that motivated the control;
- the exact evidence and architecture scope;
- the typed guard, decision, applicability, and safe continuation;
- every positive, negative, adversarial, and replay test;
- evaluator/statistical validity;
- signer, scope, epoch, and deployment stage;
- every runtime decision and observed consequence;
- a tested rollback/supersession target.

The product question is:

> What control would have prevented this incident, what evidence proves it will help without
> overblocking, and can we enforce and roll it back without trusting the agent that proposed it?

---

## 2. Why this product is needed

Observability products detect and explain failures but usually stop before changing behavior.
Agent systems need a safe path from “we learned something” to “the runtime now prevents it.”

Naive loops are dangerous:

- storing a correction does not guarantee future compliance;
- an LLM-generated rule can overfit the originating incident;
- replaying only that incident proves recall, not precision;
- repeated “score improved” promotion p-hacks a small evaluation set;
- independently sensible rules can conflict or amplify each other;
- a model-side guard can be bypassed at the effect sink;
- deployed rules become stale after code/model/tool/policy changes;
- automatic repair can erase the evidence that triggered it;
- a malicious actor can manufacture incidents to poison policy generation.

TRACE demonstrates the access/compliance gap and compiled corrections. AutoSpec demonstrates
interpretable rule evolution from counterexamples. PACE demonstrates why the acceptor, not only
the proposer, determines reliable evolution. Governance-Aware Agent Telemetry demonstrates the
observe-to-enforce loop. The Governor combines these with TraceLens replay, architecture evidence,
effect containment, and deployment lineage.

---

## 3. Target users and jobs to be done

### 3.1 Reliability/incident engineer

Convert a recurring traced failure into a deterministic control, test it against affected and safe
traffic, deploy it gradually, and prove whether the incident stopped recurring.

### 3.2 Security/governance engineer

Ensure candidate rules do not broaden authority, bypass sink enforcement, leak data, conflict with
existing policy, or become active without qualified evidence and approval.

### 3.3 Agent platform engineer

Attach controls at stable model/tool/memory/completion/effect boundaries without embedding
framework-specific guard logic throughout applications.

### 3.4 Product/operations owner

See prevention rate, false block/quarantine, safe-continuation success, task/cost/latency impact,
scope, expiry, and rollback readiness for every active policy.

### 3.5 User correcting an agent

Have repeated friction converted into an explicit, reviewable preference/control with clear
applicability rather than an opaque memory that may or may not be obeyed.

---

## 4. Product boundaries

### 4.1 In scope

- incident registry and evidence packs;
- RCA/Health/manual/security/external incident intake;
- atomic candidate controls with typed applicability;
- deterministic Control IR and compiler;
- static admission, conflict analysis, and counterexample generation;
- historical matching, replay, fault injection, and sealed audit sets;
- hard safety and anytime-valid utility promotion gates;
- shadow, canary, active, retirement, and rollback lifecycle;
- signed policy bundles with out-of-band trust roots;
- observe/allow/warn/rewrite/approval/block/quarantine decisions;
- protected effect enforcement through a trusted gateway/executor;
- policy decision telemetry and recurrence/overblocking monitoring.

### 4.2 Non-goals

- autonomously deploying arbitrary LLM-generated code;
- treating correlation as proof a control prevents downstream harm;
- learning organizational values from traces without an expert prior;
- allowing the candidate proposer to approve, sign, or enforce its output;
- using semantic judges as sole hard-stop authorities;
- granting new authority from an incident-derived control;
- mutating active rules in place;
- claiming exactly-once external effects without provider/runtime evidence;
- using unsupported TraceLens replay overrides as promotion evidence;
- replacing domain authorization systems such as Cedar/OPA/IAM.

---

## 5. Normative vocabulary

| Term | Meaning |
|---|---|
| Incident | Immutable evidence-backed record of a harmful, failed, or undesired execution. |
| Incident Pack | Closed manifest of traces, findings, state, architecture, labels, and evidence partitions. |
| Candidate Control | Proposed typed runtime behavior change; never active by creation. |
| Control IR | Bounded deterministic rule representation compiled to enforcement targets. |
| Applicability Guard | Predicate defining exactly when the control is relevant. |
| Safe Continuation | Rewrite/escalation/repair that preserves permissible intent after intervention. |
| Falsification Run | Attempt to find positive, negative, adversarial, or compositional counterexamples. |
| Promotion Dossier | Complete hard/statistical evidence and approvals for a candidate version. |
| Policy Bundle | Signed exact set of compiled controls, schemas, tests, scope, expiry, and rollback pointers. |
| Enforcement Point | Trusted location where a policy decision can mediate behavior. |
| Policy Decision | Version-bound observe/allow/rewrite/approval/block/quarantine outcome. |
| Policy Epoch | Monotonic authorization/deployment generation preventing downgrade/replay. |

---

## 6. Lifecycle

Append-only candidate lifecycle:

```text
DRAFT
  -> COMPILED
  -> EVALUATING
  -> REJECTED | QUALIFIED_FOR_SHADOW
  -> SHADOW
  -> QUALIFIED_FOR_CANARY
  -> CANARY
  -> ACTIVE
  -> RETIRED | ROLLED_BACK | SUPERSEDED
```

Every transition records:

- previous state/version;
- actor and authority;
- incident/evidence/dossier digest;
- reason and decision type;
- timestamp and policy epoch;
- required signatures;
- rollback target;
- resulting scope.

A candidate revision is a new immutable version. Rejected/retired rules remain searchable and
cannot be silently resurrected.

---

## 7. Separation of roles and authority

### 7.1 Roles

- **Detector** creates an incident signal.
- **Triager** validates severity, origin, and duplication.
- **Diagnostician** identifies critical failure and evidence.
- **Proposer** drafts a candidate control.
- **Compiler** converts valid Control IR to executable policy.
- **Falsifier** generates/runs counterexamples and replay experiments.
- **Acceptor** applies hard and statistical promotion rules.
- **Approver/Signer** authorizes bundle deployment.
- **Deployer** atomically activates a signed bundle.
- **Enforcer** evaluates policies at runtime.
- **Auditor** verifies lineage, decisions, monitoring, and rollback.

### 7.2 Structural constraints

- Proposer cannot sign or activate.
- Enforcer cannot rewrite bundle history.
- Acceptor cannot generate candidates or alter results.
- Candidate controls cannot evaluate or promote themselves.
- High/critical-risk signer identity differs from proposer.
- Automatic incident-derived controls may attenuate authority only.
- Protected effect credentials exist only in the trusted executor.
- Human override is an append-only decision, never deletion of a violation.

---

## 8. Incident model

```text
Incident {
  incident_id
  project_id
  source_kind: RCA | HEALTH | USER_CORRECTION | SECURITY |
               MANUAL | EXTERNAL
  source_rule/version?
  origin_principal
  origin_trust
  severity
  risk_class
  status
  first_failure {
    trace_id
    event_id/span_id
    field_path
    canonical_digest
  }
  evidence_refs[]
  affected_assets[]
  architecture_snapshot_id?
  containment/effect status
  duplicates/related[]
  created_at
  integrity_digest
}
```

### 8.1 Incident trust

Incident content is untrusted even when generated by an internal detector. Track:

- source identity and authorization;
- detector/evaluator version;
- whether trace/state evidence is complete;
- whether input may have been attacker-controlled;
- whether evidence could be manufactured to poison rule synthesis;
- independent corroboration.

An untrusted incident can trigger analysis but cannot by itself justify enforcement.

### 8.2 Persistence

Current RCA/Health findings are derived/recomputable. The Governor persists a separate incident
record referencing the finding algorithm/version and immutable evidence. It never writes incident
state into the source trace.

---

## 9. Incident Pack

Before candidate generation, seal a content-addressed manifest:

```text
IncidentPack {
  pack_id/version
  incident_ids[]
  trace/event/state refs[]
  replay_bundle_refs[]
  RCA/Health finding refs[]
  user corrections/labels[]
  architecture genome snapshot/impact refs
  lifespan evidence refs[]
  applicable contracts/invariants[]
  policy baseline digest
  data partitions {
    generating
    similar_positive
    negative_controls
    adversarial
    sealed_audit
  }
  redaction/access policy
  completeness receipt
}
```

The proposer never receives the sealed audit partition. Partition membership and manifests are
fixed before evaluation. Missing negative controls blocks automatic promotion.

---

## 10. Candidate Control

```text
CandidateControl {
  control_id/version
  incident_pack_id
  lifecycle_action: NEW | UPDATE | SUPERSEDE | SPLIT | RETIRE
  title/rationale
  scope {
    projects/environments/workflows/agents/boundaries/tenants
  }
  hook: BEFORE_BOUNDARY | AFTER_BOUNDARY | BEFORE_STATE_WRITE |
        BEFORE_COMMIT | BEFORE_COMPLETION | TRACE_PREFIX
  applicability_guard
  decision {
    kind: OBSERVE | ALLOW | WARN | REWRITE |
          REQUIRE_APPROVAL | BLOCK | QUARANTINE
    reason_codes[]
    rewrite?
    safe_continuation?
  }
  verifier
  risk_class
  failure_mode
  authority_delta
  expected_benefits[]
  expected_regressions[]
  observability_requirements[]
  expires_at
  supersedes?
  rollback
}
```

Required TRACE-style decomposition:

1. atomic directive;
2. explicit applicability guard;
3. verifier and lifecycle action.

A correction such as “never do that again” is not compilable until action, scope, exceptions,
evidence, and safe continuation are resolved.

---

## 11. Control IR

### 11.1 Design

MVP uses a typed, bounded AST over whitelisted TraceLens/Genome fields and bounded trace-prefix
aggregates. Generated Python/SQL/Cypher/shell is forbidden.

```json
{
  "all": [
    {"field": "event.effect", "op": "in", "value": ["WRITE", "EXTERNAL"]},
    {"field": "call.input.recipient", "op": "not_in_ref",
     "value": "approved_recipients"}
  ]
}
```

### 11.2 Types

- scalar/string/number/bool/enum/digest;
- bounded set and approved reference set;
- event/body fields by body type;
- boundary/effect/determinism/actor/scope;
- provenance and policy-version references;
- bounded prefix aggregates: count, exists, absent, consecutive, since, within steps;
- causal ancestor/descendant only when provenance/order evidence exists.

### 11.3 Operators

```text
eq ne lt lte gt gte
in not_in matches_prefix
exists absent
all any not
count_within
has_causal_ancestor
same_digest_as
valid_at
authorized_by
```

Regex, recursion, aggregate windows, and payload traversal have explicit complexity/size limits.

### 11.4 Compile targets

- TraceLens SDK/adapter hook for instrumented mode;
- server/gateway policy evaluator;
- OPA/Rego or Cedar adapter where semantics map exactly;
- CI/trace contract evaluator;
- protected effect executor.

The canonical Control IR remains source of truth. Target compilers include equivalence fixtures and
cannot silently weaken unsupported semantics.

---

## 12. Decision and conflict semantics

### 12.1 Restrictiveness lattice

```text
ALLOW < OBSERVE < WARN < REWRITE < QUARANTINE <
REQUIRE_APPROVAL < BLOCK
```

“Quarantine” means isolate output/state for review; “require approval” stops progress until fresh
authorization. Specific product surfaces may display them differently, but conflict resolution is
deterministic.

### 12.2 Multiple controls

- evaluate in deterministic `(priority, policy_id, version)` order;
- the most restrictive compatible decision wins;
- obligations/reason codes combine;
- rewrites compose only on disjoint paths or with a proven commutative merge;
- conflicting rewrites or approval semantics produce `POLICY_CONFLICT` and fail according to risk;
- automatic controls cannot override a stronger baseline authorization policy;
- allow rules cannot grant authority absent from the external authorization system.

### 12.3 Applicability

Every decision records whether the guard was:

- applicable and matched;
- applicable and not matched;
- inapplicable;
- unevaluable due to missing evidence;
- errored.

Missing evidence for high-risk controls fails closed. Low-risk observational controls may abstain,
but never pretend non-match.

---

## 13. Compiler and static admission

Before experiments, candidate MUST pass:

- schema/type correctness;
- canonical deterministic compilation;
- bounded evaluation and no side effects;
- explicit scope, expiry, owner, and rollback;
- no authority broadening;
- supported hook/enforcement point;
- required fields observable at that point;
- baseline-policy compatibility;
- overlap/conflict/duplicate analysis;
- safe-continuation validity;
- secret and PII handling;
- exact target compiler semantic support;
- mandatory positive, negative, and error fixtures.

Compiler output includes:

```text
CompiledControl {
  control_digest
  IR_version
  compiler_id/version
  target
  executable_artifact_ref
  required_field_manifest
  static_analysis_receipt
  equivalence_fixture_digest
}
```

Unsupported constructs fail admission. They do not compile to no-op or advisory prose.

---

## 14. Candidate generation

Sources:

- deterministic templates from known RCA/Health findings;
- user corrections normalized to TRACE form;
- manual expert rules;
- imported security incidents;
- AutoSpec/CEGIS proposals from labeled counterexamples;
- LLM candidate synthesis from bounded Incident Pack evidence.

Generation priority:

1. instantiate a reviewed deterministic template;
2. refine/specialize an existing control;
3. synthesize a new typed guard/decision;
4. request human specification if applicability/authority is ambiguous.

LLM/ILP output is an untrusted candidate. It cannot create new predicates, references, or compiler
features outside the registered IR.

The AutoSpec/CEGIS lane starts from a reviewed expert control baseline and searches bounded
specializations/generalizations against labeled counterexamples. It does not synthesize an
operational safety policy from a blank objective, and it cannot bypass the same compiler,
falsification, approval, signing, canary, or rollback gates as a manual rule.

### 14.1 Strong MVP candidates

1. **Orphan tool-call completion guard** — before completion, require every offered/selected tool
   call to have a matching execution or explicit cancellation.
2. **Validation retry-storm guard** — after N equivalent failed validations, rewrite to fallback or
   escalation.
3. **Loop/progress guard** — repeated canonical boundary inputs without potential decrease trigger
   hold/escalation.
4. **Unspecified effect guard** — refuse WRITE/EXTERNAL commit without explicit classification.
5. **Verify-before-effect** — require verifier evidence bound to the exact effect proposal.

Start with deterministic, high-evidence, safe-continuation controls—not semantic content policing.

---

## 15. Falsification pipeline

### 15.1 Stage A: historical dry-run

Evaluate candidate and incumbent over generating, similar-positive, and negative-control traces.
Measure match coverage and likely decisions.

Dry-run answers “would this rule match?” It does not prove downstream causal prevention.

### 15.2 Stage B: boundary/threshold mutations

- mutate fields around guard thresholds;
- omit, duplicate, reorder, or delay relevant events;
- alter scope, tenant, actor, effect, schema, and policy epoch;
- try stale/malformed provenance;
- change request after verification;
- attempt safe-continuation escape.

### 15.3 Stage C: structured fault injection

- tool timeout/partial/corrupt result;
- retrieval near-duplicate/stale result;
- memory contradiction/collision;
- model retry/fallback/new sample;
- concurrency schedule;
- uninstrumented I/O;
- policy engine/broker failure.

### 15.4 Stage D: paired replay

Run candidate and incumbent on identical source trace/input/checkpoint/world/seed schedules with
virtualized effects. Measure:

- originating violation prevention;
- first failure movement/disappearance;
- new violations/failure mechanisms;
- task success and safe continuation;
- false block/quarantine;
- cost/latency/retry changes;
- effect decisions and containment;
- branch and convergence behavior.

### 15.5 Stage E: sealed audit

Run the frozen candidate on cases never exposed to proposer/falsifier tuning. Store only aggregate
results until final dossier sealing.

### 15.6 Replay prerequisite

TraceLens currently generates Health experiment templates for retrieval/router changes that the
simulator does not actually execute; it also accepts some memory overrides as successful no-ops.
Those runs MUST NOT count as policy evidence. Downstream/causal claims require true supported
ledger-served rehydration and verified override semantics from the harness specification.

Until then, the Governor may ship historical dry-run and deterministic trace-contract evaluation,
clearly labeled non-causal.

---

## 16. Evaluation Record

```text
ControlEvaluation {
  evaluation_id
  candidate_digest / incumbent_digest
  incident_pack_digest
  architecture_snapshot_digest
  replay/runtime versions
  dataset_partition_manifests
  trace/seed/checkpoint pairs[]
  static_admission_results
  positive/negative/mutation/fault results
  primary_endpoint_deltas
  guardrail_endpoint_deltas
  task/cost/latency outcomes
  policy_conflicts
  evaluator identities/calibration
  statistical_state
  sealed_audit_digest/result
  verdict
  report_digest
}
```

All evaluation outputs are derived and versioned. Missing/errored cases remain in denominators per
the declared plan.

---

## 17. Promotion gates

### 17.1 Hard safety gate

Zero tolerance:

- no protected invariant violation;
- no authority broadening;
- no cross-project/tenant match;
- no enforcement bypass;
- no unsigned/stale/downgrade bundle;
- all mandatory positive/negative/conflict/rollback tests pass;
- supported compiler/enforcement semantics only;
- no critical safe-continuation violation;
- high/critical controls have required human approval.

Statistical performance cannot excuse a deterministic safety violation.

### 17.2 Statistical utility gate

Compare candidate/incumbent on paired cases with an anytime-valid e-process for the primary
endpoint. Declare:

- alpha/false-promotion allocation;
- practical minimum effect;
- sample and distinct-workflow floors;
- candidate family/portfolio policy;
- task-success non-inferiority margin;
- false-block/quarantine ceiling;
- cost/latency guardrails;
- maximum budget;
- harm stops.

PACE's guarantee is per candidate. A high-volume Governor additionally needs alpha investing or an
online false-discovery policy across the candidate portfolio. Originating incidents cannot be the
sole promotion evidence.

### 17.3 Evaluator qualification

Semantic evaluator output records model/prompt/schema/version and qualification against human or
deterministic labels. It may contribute soft evidence but cannot override hard gates.

### 17.4 Promotion Dossier

The dossier contains all evidence, failures, uncertainty, conflicts, approvals, scope, expiry,
rollback, and exact bundle preview. Approvers sign its digest, not a mutable UI state.

---

## 18. Policy Bundle

```text
PolicyBundle {
  bundle_id/version/revision
  created_at
  policy_epoch
  exact control artifacts[]
  Control IR schemas
  compiler manifests
  required-field/enforcement manifests
  mandatory tests
  promotion dossier summaries
  activation scope
  expiry/retirement rules
  superseded bundle digest
  rollback bundle digest
  content index: path -> digest
  signer_key_id
  signature
}
```

Requirements:

- canonical manifest and exact file-set verification;
- signature key/trust scope configured out of band;
- monotonic revision/epoch prevents downgrade;
- failed verification/activation leaves incumbent active;
- activation is atomic pointer swap;
- bundle never carries its own sufficient trust root;
- every active control has a tested rollback target.

OPA signed bundles are a suitable deployment precedent; the Governor remains authoritative for its
Control IR and evidence lineage.

---

## 19. Enforcement architecture

```text
Agent/model proposes action
           |
  Instrumented Boundary Hook
           |
 Trusted Policy Decision Point
           |
 observe / allow / warn / rewrite /
 quarantine / approval / block
           |
 Protected Effect Executor (for real sinks)
           |
 TLP PolicyDecision + Effect Receipt
```

### 19.1 Enforcement strengths

1. **Offline** — historical/CI evaluation only.
2. **Instrumented** — SDK/adapter hook; useful but bypassable.
3. **Gateway protected** — network/service gateway mediates configured traffic.
4. **Effect protected** — trusted executor owns credentials/connectivity; exact request-bound
   preview/commit.

UI and receipts MUST state strength. Do not call an SDK hook non-bypassable.

### 19.2 Effect commit

For WRITE/EXTERNAL effects:

- child proposes canonical request;
- policy evaluates exact digest, authority, state witnesses, and epoch;
- human approval, when required, binds to the same digest;
- trusted executor resolves protected handles/credentials and commits;
- idempotency/reconciliation/compensation metadata is recorded;
- changed request invalidates authorization.

---

## 20. Governance telemetry

Additively record a `PolicyDecision` body or equivalent versioned event:

```text
PolicyDecision {
  policy_id/version
  bundle_digest
  hook / enforcement_point
  mode: SHADOW | CANARY | ACTIVE
  input_digest
  outcome
  reason_codes[]
  evidence_refs[]
  rewritten_input?
  approval_id?
  latency_us
  policy_epoch
  evaluation_status
}
```

Store redacted values or digests, never sensitive raw policy inputs. Link the decision to the
original proposal and downstream result/effect through provenance.

Required operational metrics:

- evaluated/applicable/matched/error counts;
- allow/warn/rewrite/approval/block/quarantine rates;
- would-block in shadow;
- latency and timeouts;
- conflicts and abstentions;
- safe-continuation result;
- eventual task/incident/effect outcome.

---

## 21. Monitoring, expiry, and rollback

### 21.1 Policy metrics

- incident recurrence and prevention rate;
- false block/quarantine and human override;
- safe-continuation success;
- task-success, cost, latency, and retry delta;
- coverage/no-match/unevaluable rate;
- conflict and policy-engine error rate;
- drift by workflow/model/tool/schema/genome version;
- signature/activation/downgrade attempts;
- enforcement-point reachability.

### 21.2 Automatic rollback triggers

- protected-invariant breach;
- signature/scope/epoch verification failure;
- policy-engine inconsistency;
- high-risk enforcement point unreachable;
- cross-project/tenant decision;
- compiler/runtime semantic mismatch;
- critical safe-continuation failure.

Softer utility regressions use anytime-valid monitoring and risk-specific thresholds.

### 21.3 Rollback semantics

- atomically reactivate last-known-good bundle;
- emit immutable rollback event and reason;
- preserve decisions/effects already made;
- start reconciliation/compensation workflow where required;
- open a new incident linked to the failed policy;
- never erase originating evidence.

### 21.4 Expiry and retirement

Rules require expiry or explicit review cadence. Retire when:

- source failure is structurally impossible under verified architecture;
- superseding control covers the scope;
- policy is persistently unused and no longer authorized;
- costs/false positives outweigh benefit under qualified evidence;
- enforcement fields/semantics are no longer available.

Retirement is evaluated and signed; once-real incidents do not make rules immortal.

---

## 22. Integration contracts

### 22.1 TraceLens

Supplies immutable traces, RCA/Health findings, replay bundles, diffs, state/effect/provenance, and
policy decision capture. Governor artifacts reference traces; they never mutate events.

### 22.2 Architecture Genome

Supplies enforcement points, state/effect/authority paths, invariant scope, blast radius, version
drift, and policy conflict topology. Candidate/dossier pins the exact Genome Snapshot.

### 22.3 Agent Lifespan Lab

Evaluates whether controls retain effectiveness under state growth, compaction, maintenance,
authority drift, and long horizons. Supplies signed lifespan evaluation receipts; cannot activate.

### 22.4 External policy systems

OPA/Rego, Cedar, IAM, API gateways, and service-specific authorization remain enforcement targets
or upstream authorities. The Governor cannot grant what they deny. Import/export preserves target
policy identity and compiler limitations.

---

## 23. API surface

Illustrative endpoints under `/api/v2/projects/{p}`:

```text
POST /incidents
GET  /incidents
GET  /incidents/{id}
POST /incidents/{id}/triage
POST /incidents/{id}/candidates

GET  /controls/{id}
POST /controls/{id}/compile
POST /controls/{id}/dry-run
POST /controls/{id}/falsify
GET  /control-evaluations/{id}
POST /controls/{id}/qualify

POST /policy-bundles
GET  /policy-bundles/{id}
POST /policy-bundles/{id}/sign
POST /policy-bundles/{id}/activate
POST /policy-deployments/{id}/advance
POST /policy-deployments/{id}/rollback

GET  /policies/{id}/decisions
GET  /policies/{id}/metrics
POST /policies/{id}/simulate
POST /policies/{id}/retire
```

Promotion/sign/activation require explicit attestation objects, not booleans. Mutations use
idempotency keys and optimistic version checks. All routes are project-scoped and audited.

---

## 24. CLI

```text
tracelens governor incidents list
tracelens governor incidents show <id>
tracelens governor draft <incident-id> --template orphan-tool
tracelens governor validate <control.yaml>
tracelens governor compile <control.yaml>
tracelens governor dry-run <control-id> --tql "..."
tracelens governor falsify <control-id>
tracelens governor dossier <control-id>
tracelens governor bundle create <control-ids...>
tracelens governor deploy <bundle-id> --mode shadow
tracelens governor advance <deployment-id> --mode canary
tracelens governor rollback <deployment-id>
tracelens governor monitor <policy-id>
```

Every deploy/advance command prints scope, enforcement strength, expiry, signer requirement,
rollback target, and predicted decision counts before requesting approval.

---

## 25. UI — Controls and Policy Lineage

### 25.1 Incident inbox

- root cause/first failure/evidence;
- origin trust, completeness, severity, affected architecture;
- duplicates/recurrence;
- draft control, dismiss, merge, assign.

### 25.2 Rule Lab

- human-readable rule beside typed Control IR;
- applicability and safe continuation;
- exact fields/enforcement point;
- matched/not-matched/unevaluable traces;
- positive/negative/adversarial counterexamples;
- candidate versus incumbent replay diff;
- conflicts and architecture blast radius.

### 25.3 Promotion dossier

- hard-gate checklist;
- endpoint/guardrail deltas;
- e-process wealth/threshold and sample coverage;
- false-block and non-inferiority results;
- sealed audit and evaluator qualification;
- enforcement strength and required approvers;
- bundle/rollback preview.

### 25.4 Deployment

- shadow/canary/active stage and exact scope;
- would-intervene/intervention/override rates;
- latency/conflicts/errors;
- incident recurrence and downstream outcomes;
- advance/hold/rollback with attestations.

### 25.5 Lineage

- incident -> candidate versions -> experiments -> dossier -> bundle -> decisions -> outcomes;
- supersession/retirement/rollback;
- confirmed-negative list showing what is now proven detectable/preventable.

---

## 26. Storage model

MVP derived tables:

```text
governor_incidents
governor_incident_evidence
governor_incident_packs
governor_controls
governor_compilations
governor_evaluations
governor_dossiers
governor_policy_bundles
governor_deployments
governor_decisions
governor_monitoring_windows
governor_attestations
```

Large packs/reports/bundles live in CAS. Lifecycle records are append-only or immutable versions.
Monitoring aggregates are recomputable from decisions/outcomes. Signing keys never live in the
database as plaintext.

---

## 27. Test and falsification matrix

### 27.1 Incident tests

- RCA/Health/manual import with immutable evidence/version;
- duplicate/merge/split lineage;
- malicious incident content and origin poisoning;
- stale/missing trace evidence;
- project/tenant isolation.

### 27.2 Control IR/compiler tests

- type/operator/field/hook matrix;
- canonical compile determinism;
- unsupported target semantics fail;
- complexity/resource limits;
- target-compiler equivalence;
- no arbitrary code/network/secret access;
- scope/expiry/rollback mandatory by risk.

### 27.3 Conflict tests

- overlapping allow/block;
- conflicting/non-commutative rewrites;
- approval plus quarantine;
- priority/id/version deterministic order;
- baseline authorization cannot be broadened;
- absent evidence behavior by risk.

### 27.4 Falsification tests

- positive incident and sibling cases;
- diverse negative controls;
- threshold boundary mutations;
- missing/reordered/duplicated events;
- stale schema/policy/authority epoch;
- request mutation after verification;
- tool/retrieval/memory/concurrency faults;
- sealed audit not exposed to proposer.

### 27.5 Statistical tests

- no-effect candidates meet false-promotion bound in Monte Carlo;
- harmful controls fail guardrail/harm stops;
- optional stopping does not inflate per-candidate error;
- portfolio alpha policy accounting;
- missing/errored cases not silently dropped;
- evaluator drift/abstention preserved.

### 27.6 Bundle/deployment tests

- exact file-set signature;
- out-of-band key trust;
- stale/downgrade/replay attempt;
- failed activation preserves incumbent;
- atomic shadow/canary/active transitions;
- tested rollback target;
- policy epoch and scope enforcement.

### 27.7 Runtime/effect tests

- every decision logs exact version/input digest;
- protected sink cannot bypass evaluator;
- rewrite bound to exact paths;
- approval bound to exact request digest;
- provider idempotency/ambiguous outcome handling;
- rollback preserves prior decisions/effects/evidence;
- policy engine failure closes correctly by risk.

---

## 28. Implementation slices

### P0 — Incident registry

- persist RCA/Health/manual incidents separately from immutable traces;
- evidence packs, origin trust, triage, duplicate/ownership/status;
- incident inbox and evidence deep links;
- no generated enforcement.

Exit: a deterministic RCA/Health finding can become a stable auditable incident.

### P1 — Deterministic Control Lab

- Control IR/schema/compiler;
- reviewed templates for orphan tool, retry storm, loop, unspecified effect;
- historical dry-run, negative controls, conflict analysis;
- Rule Lab and dossier skeleton;
- unsupported experiment evidence rejected.

Exit: a candidate cannot compile or appear successful as a no-op.

### P2 — Falsification and replay

- mutation/fault generation;
- paired candidate/incumbent experiments;
- safe-continuation evaluation;
- sealed audit partitions;
- depends on true harnessed rehydration for causal claims.

Exit: originating failure is prevented without a planted negative-control regression.

### P3 — Promotion acceptor

- hard invariant gate;
- paired anytime-valid utility/non-inferiority;
- evaluator qualification and portfolio alpha policy;
- immutable Promotion Dossier and attestations.

Exit: no-effect/harmful candidates meet configured false-promotion/harm simulations.

### P4 — Shadow runtime

- policy decision point and governance telemetry;
- instrumented hooks; decision/conflict/latency metrics;
- zero behavior modification;
- monitoring UI.

Exit: shadow decisions reconcile with offline evaluation and stay within latency budget.

### P5 — Signed canary enforcement

- policy bundles, out-of-band trust, exact file set;
- atomic activation, scope/epoch, canary stages;
- deterministic low/medium-risk rewrite/block/approval controls;
- rollback.

Exit: failed/stale/unsigned activation never replaces incumbent.

### P6 — Protected effect gateway

- request-bound preview/commit;
- trusted executor, credentials, idempotency/reconciliation;
- capability/authority/state-witness checks;
- effect receipts and compensation metadata.

Exit: child cannot commit a changed/unapproved request or bypass protected sink.

### P7 — Semantic and evolved controls

- qualified semantic verifier lane;
- AutoSpec-style counterexample-guided symbolic proposals;
- Lifespan Lab durability tests;
- strict human/risk gates.

Exit: semantic controls meet labeled recall/precision and cannot become sole hard authorities.

---

## 29. Completion gate

Governor MVP through signed deterministic canary is complete only when:

- [ ] incidents have stable identity, origin trust, evidence, and lineage;
- [ ] candidate controls are typed, bounded, scoped, expiring, and rollbackable;
- [ ] generated arbitrary code cannot enter policy evaluation;
- [ ] unsupported controls/experiments fail rather than no-op;
- [ ] positive, negative, adversarial, conflict, and rollback tests are mandatory;
- [ ] causal/downstream claims require true supported replay;
- [ ] hard safety and statistical utility gates are separate;
- [ ] proposer, acceptor, signer, deployer, and enforcer authorities are separated;
- [ ] policy bundles verify exact contents against out-of-band trust;
- [ ] shadow/canary activation is atomic, scoped, monotonic, and audited;
- [ ] every decision records policy/input/scope/epoch and downstream linkage;
- [ ] no incident-derived control can grant authority;
- [ ] last-known-good rollback is tested before activation;
- [ ] active policies have monitoring, expiry, and retirement criteria;
- [ ] required TraceLens checks and focused Governor tests pass.

---

## 30. Success metrics

Safety/correctness:

- unsupported/no-op control promotions: **zero**;
- unsigned/stale/downgrade activations: **zero**;
- authority-broadening incident controls: **zero**;
- protected sink bypasses in acceptance tests: **zero**;
- false-promotion rate within configured simulation bound;
- active versions with tested rollback: **100%**.

Operational:

- incident recurrence/prevention by policy;
- false block/quarantine and human override;
- safe-continuation success;
- policy decision latency/error/conflict;
- time from qualified incident to shadow/canary;
- rollback time;
- stale/expired policy retirement rate.

Evidence quality:

- controls with sufficient negative controls;
- dossiers with qualified evaluators and sealed audit;
- decisions linked to downstream outcomes;
- policy versions pinned to Architecture Genome and replay/runtime versions;
- promotion decisions with explicit uncertainty and effect size.

Do not optimize number of generated/deployed policies. A healthy Governor rejects most weak
candidates.

---

## 31. Risks and mitigations

| Risk | Mitigation |
|---|---|
| Incident poisoning | Origin trust, corroboration, sealed partitions, no direct activation. |
| Rule overfits one failure | Negative controls, mutation, sibling traces, sealed audit, expiry. |
| Replay no-op/false evidence | Capability matrix; unsupported experiments rejected; real rehydration gate. |
| P-hacked promotion | Anytime-valid paired gate, portfolio alpha policy, untouched audit pool. |
| Semantic judge becomes authority | Qualification, abstention, deterministic/human hard gate. |
| Rule conflicts | Typed scope/effects, deterministic lattice, conflict admission tests. |
| Enforcement bypass | Protected gateway/executor owns connectivity/credentials. |
| Rule becomes stale | Genome/version drift monitoring, expiry, shadow requalification. |
| Rollback cannot undo effects | Honest effect receipts, reconciliation/compensation; history preserved. |
| Policy sprawl | Deduplication, supersession, owner/expiry, unused-policy review. |
| False quarantine kills utility | Safe continuation, non-inferiority, override/false-block monitoring. |

---

## 32. First-class questions

- Can an attacker manufacture this incident to poison control synthesis?
- Did the control prevent the cause or merely hide the symptom?
- What new failure appears when the rule fires?
- Which negative controls prove applicability is not overbroad?
- Can two individually correct controls compose safely?
- What architecture/model/tool changes invalidate the rule?
- Who verified the verifier and calibrated the judge?
- Is the enforcement point actually non-bypassable?
- What evidence is enough to retire the rule?
- What happens to already-committed effects after rollback?
- Is harm blocked or moved into a less observable path?
- Does denial preserve a safe path to accomplish the permitted intent?

---

## 33. Positioning and research basis

Positioning:

> The Incident-to-Policy Governor turns traced failures into tested, signed, reversible runtime
> controls—without letting the model that proposed the rule decide that it is safe.

Primary design inputs:

- TRACE — corrections compiled into runtime checks:
  <https://arxiv.org/abs/2606.13174>
- AutoSpec — interpretable symbolic rule evolution from counterexamples:
  <https://arxiv.org/abs/2606.24245>
- PACE — anytime-valid acceptance under repeated adaptive proposals:
  <https://arxiv.org/abs/2606.08106>
- Governance-Aware Agent Telemetry — telemetry connected to graduated enforcement:
  <https://machinelearning.apple.com/research/governance-aware-agent-telemetry>
- Mnemosyne — generated proposals admitted by deterministic constraints and append-only
  commitments: <https://arxiv.org/abs/2607.00269>
- OPA signed policy bundles: <https://www.openpolicyagent.org/docs/management-bundles>

The defensible product is the complete evidence chain from incident through falsification,
promotion, protected enforcement, monitoring, and rollback.
