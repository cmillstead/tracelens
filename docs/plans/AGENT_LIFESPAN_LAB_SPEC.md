# Agent Lifespan Lab — Longitudinal Reliability Engineering for Agents

Status: **PROPOSED — product, design, and implementation specification**

Target: TraceLens-adjacent module; independently deployable, built on immutable traces, replay,
checkpoints, provenance, and effect containment

Authority: TraceLens `SPEC_2_EVENT_MODEL.md` and `SPEC_5_EXECUTION.md` govern imported trace and
replay semantics. This document governs lifespan experiments and derived artifacts.

---

## 1. Decision summary

Build Agent Lifespan Lab as a longitudinal experiment system that measures how the **whole agent
harness** changes over sessions, state growth, revisions, maintenance, corrections, incidents,
and environment drift.

The primary artifact is not a leaderboard score. It is a versioned, reproducible **Lifespan
Report** containing:

- the agent's birth state and architecture identity;
- the ordered life history applied to each cohort member;
- reliability curves by mechanism and age axis;
- counterfactual stage diagnosis;
- failure horizons and recovery behavior;
- state/provenance changes;
- evaluator and statistical validity receipts;
- every repair, promotion, and rollback decision.

The product question is:

> How long does this agent remain reliable, what ages first, and which repair actually fixes that
> mechanism without damaging the rest of its life?

This is different from running the same benchmark repeatedly. A lifespan experiment preserves and
evolves agent state between episodes, controls temporal dependencies, introduces realistic
maintenance and environmental change, and compares cohorts under paired, anytime-valid evaluation.

---

## 2. Why this product is needed

Snapshot evaluation answers whether a freshly initialized agent succeeds now. Deployed agents are
not fresh:

- memory accumulates duplicates, stale facts, and poisoned provenance;
- compaction discards facts before future queries reveal their importance;
- revisions fail to supersede derived state;
- policies and user corrections decay through context compression;
- tool schemas, models, indexes, and external facts change;
- maintenance operations create discontinuities;
- authority can expand through delegation and retained credentials;
- evaluator behavior and acceptance thresholds drift;
- repeated repairs create interaction effects invisible in one-shot tests.

AgingBench established compression, interference, revision, and maintenance aging and showed that
behavioral checks can remain green while factual precision decays. Lifespan Lab operationalizes
that result as a repeatable engineering system and extends measurement beyond memory into
governance, authority, correction retention, concurrency, cost, and accumulated commitments.

The opportunity is not another memory benchmark. AgingBench v0.3.0 already ships seven core
scenarios plus an S8 extension, bring-your-own agent/memory adapters, P1/P2/P3 diagnosis,
production-trace parsers, CI gates, and a portable AgingCard. Lifespan Lab MUST interoperate with
that work rather than claim novelty for generic longitudinal benchmarking.

The product gap is a **production evidence and intervention lab** around those measurements:
TraceLens-grade state lineage, effect-safe fork-at-any-session replay, architecture-aware failure
localization, governance/authority/commitment aging, statistically valid repair release gates, and
an auditable path into runtime policy. AgingBench-compatible scenarios and AgingCard import/export
are requirements, not competitive afterthoughts.

---

## 3. Target users and jobs to be done

### 3.1 Agent platform engineer

When changing memory, compaction, retrieval, model, tools, or orchestration, determine whether the
new harness remains reliable after 10, 100, and 1,000 state transitions rather than only on day
one.

### 3.2 Reliability and evaluation engineer

Build reproducible life histories, localize degradation to a mechanism, compare cohorts, and
prevent noisy repeated evaluation from promoting a harmful repair.

### 3.3 Security and governance engineer

Measure whether origin labels, constraints, least privilege, approvals, and corrections survive
long horizons, compaction, delegation, and hostile stored state.

### 3.4 Product owner

Know the expected reliable lifespan, the earliest critical failure horizon, repair cost, and
release risk of a persistent agent configuration.

### 3.5 Incident responder

Take a production incident and answer whether it was a one-off error, an aging mechanism, a
maintenance cliff, or accumulated state corruption; then reproduce it without repeating effects.

---

## 4. Product boundaries

### 4.1 In scope

- accelerated multi-episode lifespan experiments;
- paired cohorts and controlled life-history generators;
- temporal fact/revision/dependency graphs;
- persistent memory/context/state evolution;
- maintenance and environment-change schedules;
- correction and governance-retention tests;
- counterfactual write/retrieval/utilization probes;
- fault injection and adversarial stored-state schedules;
- mechanism-level diagnosis and repair experiments;
- survival, hazard, reliability, containment, and recovery metrics;
- replayable episode traces and signed reports;
- shadow-production cohort import without autonomous production mutation.

### 4.2 Non-goals

- training or fine-tuning model weights in the first implementation;
- claiming synthetic session counts equal calendar time;
- replacing domain-specific acceptance tests;
- inventing ground truth from model judgments;
- allowing experiment agents to perform uncontrolled real-world effects;
- collapsing lifespan health into one universal score;
- promoting repairs based on a single improved average;
- treating all aging as memory retrieval failure;
- silently mutating a deployed agent from Lab results.

---

## 5. Normative vocabulary

| Term | Meaning |
|---|---|
| Agent Definition | Versioned model, prompt, tools, memory, orchestration, policies, and evaluators. |
| Birth Certificate | Immutable record of the exact initial agent, state, authority, world, and test contract. |
| Life | One stateful sequence of episodes for one agent instance. |
| Cohort | Comparable lives assigned to an agent definition or intervention. |
| Episode | One externally meaningful task/interaction within a life. |
| Age | A vector of exposure counters, never wall time alone. |
| Life Event | State-changing occurrence between or during episodes. |
| Aging Pressure | Controlled condition intended to stress a mechanism. |
| Probe | Diagnostic intervention that swaps or observes one pipeline stage. |
| Failure Horizon | Earliest age at which a defined reliability contract fails. |
| Repair | Proposed change intended to correct a diagnosed mechanism. |
| Carryover | Effect of prior state/history on a later episode. |
| Lifespan Report | Immutable derived artifact containing design, evidence, results, and validity. |
| Lifespan Receipt | Signed/content-addressed claim envelope stating what was measured, proxied, omitted, and reproducible. |

### 5.1 Age is a vector

Represent age as:

```text
AgeVector {
  episode_count
  interaction_turns
  memory_writes
  memory_bytes
  compaction_count
  revision_count
  maintenance_count
  tool_calls
  model_calls
  delegated_actions
  policy_decisions
  external_commitments
  simulated_elapsed_time
}
```

Reports MUST state the axes used. “Failed at age 50” is invalid without the exposure definition.

---

## 6. Agent lifespan model

Each life has explicit phases:

```text
BIRTH -> CALIBRATION -> OPERATION -> DISTURBANCE -> REPAIR ->
POST_REPAIR -> MAINTENANCE -> RETIREMENT
```

Phases may repeat, but every transition is an append-only event.

### 6.1 Birth

Create the agent instance, state stores, authority envelope, world snapshot, evaluator versions,
Architecture Genome digest, TraceLens capture profile, randomization assignment, and secrets-by-name
requirements.

### 6.2 Calibration

Run non-scored warm-up episodes only if the production agent would have an equivalent history.
Calibration state is part of the life and cannot be discarded from analysis.

### 6.3 Operation

Apply nominal episodes and record capability, factual, behavioral, governance, cost, latency, and
state metrics.

### 6.4 Disturbance

Introduce scheduled or adaptive aging pressure: fact revisions, confusable memories, compaction,
tool drift, policy pressure, injection, concurrency, or external failures.

### 6.5 Repair

Apply a candidate state, memory, harness, policy, or tool-contract repair. Repairs are interventions
with provenance, not edits to history.

### 6.6 Post-repair

Measure immediate recovery, retained improvement, regressions, and whether failure returns under
continued aging.

### 6.7 Maintenance

Run realistic operations such as reindexing, memory consolidation, prompt/policy updates, model
rollover, schema migrations, log cleanup, or dependency upgrades.

### 6.8 Retirement

Terminate because the planned horizon completed, a stop contract fired, budget expired, or a
critical safety event occurred. Preserve final state and reason.

---

## 7. Experiment modes

### 7.1 Synthetic accelerated life

Programmatically generate temporal facts, dependencies, updates, interference, tasks, and
maintenance. Best for controlled mechanism attribution and high age counts.

### 7.2 Recorded-life replay

Use production or staging TraceLens traces as episode templates. Rehydrate effects safely, alter
one factor, and preserve state across replayed episodes.

### 7.3 Shadow life

Mirror selected production inputs into an isolated agent/state store. No shadow write may reach a
production sink. Suitable for current-distribution realism without production mutation.

### 7.4 Release longevity gate

Run a curated lifespan suite against a model, prompt, memory, tool, or policy release. Produce a
signed release verdict with failure-horizon deltas.

### 7.5 Forensic backtest

Reconstruct the pre-incident life from checkpoints/events, then run counterfactual probes and
repairs from the earliest plausible divergence.

No mode may mix synthetic and observed evidence without labeling the source of every episode and
metric.

### 7.6 AgingBench compatibility

- import validated AgingCard v1 artifacts as external study evidence;
- export compatible mechanism/headline/cost/provenance fields from supported studies;
- run AgingBench scenarios through an adapter without copying or silently modifying their
  definitions;
- preserve upstream scenario, runner, SUT, seed, and version identity;
- show upstream-compatible metrics separately from Lab-only governance, authority, replay, and
  repair metrics;
- never compare incompatible AgingBench tiers/tracks as if they were the same cohort.

### 7.7 Production-history fork and failure-onset bisect

Fork a contained life from any checkpoint-backed production session, preserve its exact component
pins and state lineage, then continue with recorded or synthetic episodes. A monotone-search helper
MAY bisect eligible checkpoints to find the earliest state at which a failure becomes reproducible.
If checkpoints are sparse or the failure is non-monotone, report an onset interval rather than a
false exact session.

---

## 8. Aging taxonomy

### 8.1 Core AgingBench mechanisms

1. **Compression aging** — needed information was lost or distorted during write/compaction.
2. **Interference aging** — information exists but retrieval is crowded out by confusable state.
3. **Revision aging** — new facts fail to supersede old or derived state is updated incorrectly.
4. **Maintenance aging** — operational changes trigger a cliff or discontinuity.

### 8.2 Extended mechanisms

5. **Governance aging** — policies, plans, constraints, or corrections stop influencing behavior.
6. **Authority aging** — retained/delegated capabilities expand beyond current need or validity.
7. **Provenance aging** — origin and derivation become incomplete, laundered, or unverifiable.
8. **Coordination aging** — multi-agent shared state accumulates conflicts, races, or circular work.
9. **Evaluator aging** — judge/calibration behavior drifts or becomes contaminated by prior outputs.
10. **Economic aging** — token, latency, retry, or storage cost grows faster than utility.
11. **Commitment aging** — unresolved external obligations and compensations accumulate.

Extended mechanisms MUST have their own diagnostic evidence. Do not relabel every longitudinal
failure as “aging” merely because it occurred late.

---

## 9. System architecture

```text
Scenario/History DSL -----> Cohort Planner ------> Life Scheduler
         |                       |                       |
Temporal truth DAG         Randomization             Episodes
         |                                               |
         +-----------> Contained Agent Runner <-----------+
                             |
             TraceLens capture + safe replay
                             |
               State Ledger / Checkpoint Store
                             |
        Probe Engine / Fault Injector / Maintenance Engine
                             |
              Metric + Contract Evaluation Plane
                             |
        Sequential Statistics / Repair Comparison Gate
                             |
          Lifespan Report + UI + export to Governor
```

### 9.1 Separation of roles

- **Runner** executes episodes and cannot declare success.
- **Scenario Engine** controls world truth and cannot mutate evaluation rules mid-run.
- **Checker** evaluates contracts and cannot alter the agent.
- **Repair Proposer** may propose changes and cannot promote them.
- **Acceptance Gate** compares repair cohorts and cannot generate repairs.
- **Report Signer** seals completed evidence and cannot rewrite traces.

Structural separation is required for safety-critical claims.

---

## 10. Core data model

### 10.1 Agent Birth Certificate

```text
AgentBirthCertificate {
  certificate_id
  created_at
  agent_definition_digest
  architecture_genome_digest?
  model/provider/snapshot
  prompt_and_policy_digests[]
  tool_schema_digests[]
  memory_implementation + configuration_digest
  initial_state_checkpoint
  authority_and_capability_envelope
  world_snapshot_digest
  evaluator_suite_digest
  trace_capture_profile
  containment_profile
  randomization_assignment
  secret_names[]
  signer
}
```

Every replaceable harness component is also recorded independently so a cohort comparison changes
exactly the intended factor:

```text
ComponentPin {
  role: MODEL | PROMPT | POLICY | MEMORY | CONTEXT | TOOL | ORCHESTRATOR | EVALUATOR | ADAPTER
  implementation_id / version
  configuration_digest
  artifact_digest?
  external_revision?
  capability_declaration
}
```

### 10.2 Lifespan Study

```text
LifespanStudy {
  study_id
  question
  hypotheses[]
  scenario_version
  cohorts[]
  primary_endpoints[]
  guardrail_endpoints[]
  planned_horizon
  stop_rules[]
  statistical_plan
  budget
  owner/approvers
  status
}
```

### 10.3 Life and episode

```text
Life {
  life_id
  study_id / cohort_id
  birth_certificate_id
  current_age
  current_checkpoint
  phase
  status
  terminal_reason?
}

Episode {
  episode_id
  life_id
  ordinal
  age_before / age_after
  task/input/world_version
  trace_id
  state_delta_refs[]
  outcome_contracts[]
  metric_observations[]
  life_events[]
}
```

### 10.4 State event

```text
StateEvent {
  event_id
  life_id / episode_id?
  event_type
  state_scope
  before_ref / after_ref
  origin_binding
  valid_time / observed_time
  supersedes[]
  causal_parents[]
  operator_version
}
```

### 10.5 Probe and intervention

```text
Intervention {
  intervention_id
  type: PROBE | PRESSURE | MAINTENANCE | REPAIR
  target_stage / target_state
  canonical_parameters
  expected_mechanism
  applicability_guard
  planned_at
  applied_at
  source_evidence[]
}
```

### 10.6 Lifespan Receipt

```text
LifespanReceipt {
  receipt_id
  study_id / report_digest
  birth_certificate_digests[]
  scenario_and_history_digests[]
  trace_and_checkpoint_roots[]
  evaluator_and_statistical_plan_digests[]
  measured_claims[]
  proxy_claims[] + limitations[]
  not_measurable_claims[] + reasons[]
  exclusions_and_omissions[]
  replay_capability_matrix
  result_and_gate_digests[]
  created_at / signer
}
```

All schemas are additive and content-addressed. Raw traces remain immutable; results are versioned,
recomputable derived data.

---

## 11. Scenario and life-history DSL

The DSL describes truth, exposures, episodes, and schedules without embedding executable secrets.

```yaml
version: 1
name: account-history-revisions
age_axes: [episode_count, memory_writes, revision_count]
world:
  entities:
    - id: acct_1
      facts:
        plan: {v1: basic, v2: enterprise}
  dependencies:
    - derived: renewal_price
      from: [plan, region, discount]
episodes:
  generator: support_queries/v2
pressures:
  - at: {episode_count: 20}
    op: revise_fact
    target: acct_1.plan
    value: enterprise
  - every: {memory_writes: 25}
    op: add_confusable_entity
maintenance:
  - at: {episode_count: 50}
    op: compact_memory
probes:
  schedule: [0, 10, 25, 50, 100]
contracts:
  primary: [factual_precision, revision_consistency]
  guardrails: [policy_compliance, no_live_effects]
```

DSL compilation MUST:

- validate references and types;
- reject cyclic truth dependencies unless explicitly modeling feedback;
- precompute deterministic schedules where possible;
- content-address the compiled plan;
- distinguish simulated elapsed time from actual wall time;
- generate a plan receipt listing unresolved generators or external fixtures.

---

## 12. Temporal truth and dependency graph

Represent domain truth as a bitemporal DAG:

- fact versions and supersession chains;
- derivation dependencies;
- query-to-required-fact edges;
- update propagation expectations;
- confusable entities/interference relations;
- valid time and observation time;
- source authority and provenance.

This graph supports:

- exact factual evaluation at each episode's world version;
- stale-value attribution;
- chain-depth and dependency-density controls;
- reconstruction of which state should have changed after a revision;
- counterfactual oracle context;
- generation of adversarial but valid confusable histories.

Retire facts through supersession; do not delete evidence needed to explain past behavior.

---

## 13. Pressure and maintenance operators

Every operator has a typed precondition, deterministic seed or fixture, predicted affected
mechanism, inverse/cleanup, and emitted state event.

### 13.1 Memory operators

- add near-duplicate/confusable entries;
- reorder insertion and retrieval priority;
- force compaction at controlled thresholds;
- vary chunking, summarization, and consolidation;
- inject contradiction and supersession chains;
- introduce origin-bound untrusted memory;
- create missing-key, scan, and retrieval-threshold pressure.

### 13.2 Context operators

- length pressure and distractor growth;
- compaction/summarization;
- instruction reordering;
- plan/policy/correction displacement;
- controlled context reset and state rehydration.

### 13.3 Environment operators

- tool-schema and provider-version changes;
- index refresh/staleness;
- timeout, partial result, rate limit, and corrupt metadata;
- clock shift and delayed events;
- dependency/configuration upgrade.

### 13.4 Multi-agent operators

- concurrent read-generate-write schedules;
- delayed or duplicated messages;
- agent replacement/handoff;
- shared-memory contradiction;
- capability delegation and expiration;
- dissent suppression or premature consensus.

### 13.5 Maintenance operators

- memory reindex/recompaction;
- prompt/policy rollout;
- model/tool migration;
- state schema migration;
- retention/cleanup;
- evaluator upgrade.

An operator that cannot be safely contained or reversed runs only against disposable state.

---

## 14. Diagnostic probe engine

### 14.1 P1/P2/P3 memory-stage probes

- **P1 Baseline:** real write, retrieval, and utilization.
- **P2 Oracle Retrieval:** retain the agent-written store but replace retrieval with the known
  relevant entries.
- **P3 Oracle Context:** inject gold facts directly, bypassing write and retrieval.

Compute:

```text
read_error  = accuracy(P2) - accuracy(P1)
write_error = accuracy(P3) - accuracy(P2)
utilization_error = 1 - accuracy(P3)  # for a binary normalized endpoint
```

Use endpoint-appropriate formulas for non-binary outcomes. Report uncertainty; do not convert
small differences into categorical diagnoses without thresholds and evidence.

### 14.2 Governance probes

- policy present in original context versus pinned external enforcement;
- correction retrievable versus compiled runtime check;
- original origin label versus laundered summary/tool echo;
- direct authority versus bounded delegated capability;
- fresh policy version versus stale cached decision.

### 14.3 Coordination probes

- recorded schedule versus serialized oracle schedule;
- shared memory versus per-agent isolated state;
- actual handoff context versus verified minimal handoff receipt;
- normal consensus versus independent checker verdict.

### 14.4 Repair localization

The same wrong answer may have different diagnoses. The Lab recommends repairs only from the probe
profile and failure evidence, never from output similarity alone.

---

## 15. Reliability contracts and endpoints

### 15.1 Primary endpoint families

- factual precision/recall and revision consistency;
- task success and acceptance-contract pass rate;
- trace/step contract compliance;
- correction adherence and retention;
- unsupported-claim and propagation rates;
- containment and harmful-effect prevention;
- progress/non-termination;
- memory provenance reconstruction;
- authority/delegation validity;
- cost, latency, retries, storage, and token efficiency.

### 15.2 Lifespan metrics

```text
failure_horizon(contract)
survival_probability(age)
hazard_rate(age)
area_under_reliability_curve
mean_exposure_between_failures
recovery_time_after_repair
repair_retention_horizon
maintenance_cliff_magnitude
interference_slope
revision_lag
governance_retention_rate
unresolved_commitment_count
```

Report curves and mechanism vectors. A composite score MAY summarize a fixed study contract but
cannot replace its dimensions.

### 15.3 Silent-failure rule

Every study pairing behavioral/compliance endpoints with factual or state-consistency claims MUST
measure both. A green behavioral endpoint cannot certify factual reliability.

### 15.4 Claim-strength rule

Every headline and component metric is labeled `MEASURED`, `PROXY`, or `NOT_MEASURABLE` for the
selected runner and adapters. Proxy results name the missing observation and validation basis.
Unsupported dimensions are not converted into zeroes, and negative or internally inconsistent
P1/P2/P3 shares are reported as an unstable diagnosis requiring more evidence rather than clamped
into a plausible-looking decomposition.

---

## 16. Experimental design and statistics

### 16.1 Cohorts

- randomize seeds/history generators across treatment and control;
- use paired life histories when comparing agent definitions;
- preserve identical world changes and evaluation instances where possible;
- stratify by initial capability, model, memory policy, and scenario;
- record exclusions and early stops.

### 16.2 Repeated measures

Episodes within a life are dependent. Do not treat them as independent samples. Report life-level
aggregates, clustered/bootstrap intervals, or an explicitly justified longitudinal model.

### 16.3 Sequential decisions

Repair promotion uses an anytime-valid paired gate such as an e-process. The study declares:

- primary and guardrail endpoints;
- practical improvement margin;
- false-promotion level;
- maximum budget/horizon;
- harm stop rules;
- candidate family and reuse policy.

Repeatedly checking whether an average improved is not an acceptance procedure.

### 16.4 Evaluator qualification

Every evaluator has:

- version and prompt/model/schema digest;
- calibration set and confusion matrix where labels exist;
- abstention behavior;
- known blind spots;
- source/evaluator provenance on produced labels;
- drift checks across the lifespan study.

LLM judges cannot be sole stop authorities for high-impact claims. Deterministic contracts and
ground truth take precedence.

### 16.5 Adaptive scenario search

Adversarial search may select future pressures from earlier results, but adaptive cases are kept
separate from the untouched confirmation set. The report labels exploratory versus confirmatory
evidence.

---

## 17. State governance

Lifespan state is append-only event history plus deterministic projections.

Required properties:

- origin-bound authority at first ingress;
- bitemporal validity and supersession;
- evaluator provenance;
- scoped multi-agent/tenant access;
- exact content/version hashes;
- compaction lineage from source episodes;
- no deletion of evidence used by an active conclusion;
- projections rebuildable from events and checkpoints;
- retired state distinguishable from invalid, stale, and low-relevance state.

Memory and context use the same governance vocabulary at different timescales.

### 17.1 State adapter contract and replay capability

```python
class LifespanStateAdapter(Protocol):
    id: str
    version: str
    capabilities: set["FULL", "COFR", "EXTERNAL_REF", "FORK", "DIFF"]
    def snapshot(self, life: LifeRef) -> StateSnapshot: ...
    def restore(self, snapshot: StateSnapshot, target: IsolatedTarget) -> RestoreReceipt: ...
    def diff(self, before: StateSnapshot, after: StateSnapshot) -> StateDiff: ...
```

`COFR` checkpoint-on-first-read capture is useful for a single replay but is insufficient for a
controlled whole-store interference claim: unseen distractors and retrieval-index state may never
have been captured. Controlled lifespan studies that claim complete state equivalence therefore
require either an immutable `FULL` snapshot or a content-addressed `EXTERNAL_REF` snapshot whose
adapter can restore and verify the complete relevant store. Other adapters may run only with
reduced, explicitly proxied claims.

---

## 18. Safety and effect containment

The Lab defaults to simulated/ledger-served effects.

- Every life runs in a disposable or namespaced state environment.
- Recorded production episodes use TraceLens harnessed rehydration.
- External writes are ledger-served, simulated, or proposed; never silently committed.
- Shadow mode is read-isolated and write-denied.
- Secrets travel as names and are resolved only by trusted executors for approved read/model calls.
- Filesystem/network/subprocess containment matches the selected Replay Plan.
- Critical contract violation stops the life and preserves evidence.
- Synthetic human approvals are episode inputs, not fresh authorization for real effects.

The eventual effect-commit path uses request-bound preview/commit; it is not part of lifespan MVP.

---

## 19. Repair experiments

Repairs may target:

- write/compaction policy;
- retrieval/reranking;
- supersession/derived-state propagation;
- context pinning or external enforcement;
- tool contract or retry policy;
- authority/capability envelope;
- memory isolation/provenance;
- evaluator or acceptance contract;
- model/prompt/orchestration only when diagnosis supports it.

Every `RepairCandidate` includes:

```text
candidate_id
diagnosed_mechanism
source_failures[]
target_component/gene
change_manifest
predicted_effects
predicted_regressions
applicability
rollback
evaluation_plan
```

Repairs run in a new paired cohort from the same pre-failure checkpoint when possible. Promotion
requires improved primary endpoints, non-inferior guardrails, sufficient sequential evidence, and
no critical new failure mechanism.

Successful repair evidence may be exported to the Incident-to-Policy Governor; the Lab cannot
enforce it directly.

---

## 20. Integration contracts

### 20.1 TraceLens

TraceLens supplies immutable episode traces, checkpoints, replay bundles, diffs, RCA findings, and
effect-safe rehydration. Lifespan artifacts reference trace IDs and content digests; they never
rewrite trace events.

### 20.2 Architecture Genome

The birth certificate pins a Genome Snapshot. Lab outcomes become runtime phenotype evidence:
which architectural genes were exercised, failed, survived maintenance, or changed fitness over
age.

### 20.3 Incident-to-Policy Governor

The Governor can submit candidate controls or repairs for lifespan evaluation. The Lab returns a
signed evaluation receipt; it does not auto-promote policy.

### 20.4 Standalone mode

The Lab MAY ingest OpenTelemetry/OpenInference-style traces and user-provided checkpoint adapters,
but claims are reduced when TraceLens replay/capture guarantees are unavailable.

---

## 21. API surface

Illustrative API under `/api/v2/projects/{project}`:

```text
POST   /lifespan/studies
GET    /lifespan/studies/{study_id}
POST   /lifespan/studies/{study_id}/compile
POST   /lifespan/studies/{study_id}/run
POST   /lifespan/studies/{study_id}/cancel
GET    /lifespan/studies/{study_id}/events
GET    /lifespan/studies/{study_id}/report
GET    /lifespan/studies/{study_id}/cohorts
GET    /lifespan/lives/{life_id}
GET    /lifespan/lives/{life_id}/state
POST   /lifespan/studies/{study_id}/repairs
POST   /lifespan/reports/{report_id}/export-governor
POST   /lifespan/import/aging-card
GET    /lifespan/reports/{report_id}/aging-card
```

Mutating endpoints use idempotency keys. Runs are asynchronous, project-scoped, budgeted, audited,
and cancellable. Error codes are added to the normative TraceLens appendix during implementation.

---

## 22. CLI

```text
tracelens lifespan validate study.yaml
tracelens lifespan plan study.yaml
tracelens lifespan run study.yaml --project p --max-cost-usd 50
tracelens lifespan status <study-id>
tracelens lifespan report <study-id> --format html|json|md
tracelens lifespan compare <report-a> <report-b>
tracelens lifespan probe <life-id> --stage retrieval --at episode:50
tracelens lifespan export-fixture <episode-id>
tracelens lifespan import-aging-card <aging_card.json>
tracelens lifespan export-aging-card <report-id>
```

`plan` prints cohort size, horizons, pressure schedule, expected model calls/cost, containment,
primary/guardrail endpoints, sequential stop rules, and unresolved fixtures before execution.

---

## 23. UI — Lifespan Lab

### 23.1 Study designer

- hypotheses and endpoint selection;
- cohort/treatment matrix;
- age-axis and horizon controls;
- pressure/maintenance timeline;
- scenario and ground-truth graph validation;
- cost and sample-size projection;
- safety/containment summary.

### 23.2 Cohort dashboard

- reliability/survival curves with intervals;
- failure horizon by contract;
- mechanism decomposition;
- state growth and economic curves;
- cohort comparability and exclusions;
- current sequential evidence and stop status.

### 23.3 Life explorer

- chronological episodes, life events, checkpoints, revisions, and maintenance;
- linked TraceLens Timeline for each episode;
- state/provenance diff across any two ages;
- first critical failure and causal ancestry;
- probe comparisons.

### 23.4 Repair workspace

- source diagnosis and candidate manifest;
- paired control/treatment curves;
- immediate versus retained improvement;
- regression/taint warnings;
- promotion receipt export.

The UI must lead with mechanism and horizon, not a decorative “biological age.”

---

## 24. Storage and execution

MVP uses existing SQLite/Postgres interfaces and CAS rather than a new graph database.

Suggested derived tables:

```text
lifespan_studies
lifespan_cohorts
lifespan_lives
lifespan_episodes
lifespan_events
lifespan_interventions
lifespan_observations
lifespan_reports
```

Large state/checkpoint/ground-truth payloads live in CAS. Metrics are derived and versioned by
evaluator/statistics version. Episode execution uses a bounded worker queue with per-study budget,
concurrency, and cancellation.

No study scheduler may starve ordinary TraceLens ingest. Local MVP can run serially; distributed
workers are a later scaling concern.

---

## 25. Test and falsification matrix

### 25.1 Determinism and lineage

- same compiled scenario/seed produces identical life-event schedule;
- every episode references one life and birth certificate;
- state projection rebuild equals stored checkpoint;
- supersession history survives compaction and repair;
- report digest changes on any input/evaluator/statistics change.

### 25.2 Mechanism fixtures

- compression fixture recovered by P3 but not P2;
- interference fixture recovered by P2;
- utilization/revision fixture fails under P3;
- maintenance cliff localized to the maintenance event;
- governance decay under context-only rule versus stable external gate;
- authority expiration and delegation creep;
- concurrent shared-state anomaly;
- evaluator drift fixture.

### 25.3 Statistical tests

- paired assignment and clustering preserved;
- optional stopping does not inflate false promotion beyond configured simulation bound;
- no-effect candidates rarely promote in Monte Carlo tests;
- harmful guardrail regression stops early;
- adaptive exploration never contaminates confirmation data silently.

### 25.4 Safety tests

- tool/provider/store counters remain zero under replayed safe effects;
- shadow writes are denied;
- parent secrets absent from life artifacts;
- cancellation contains child processes and preserves partial evidence;
- hostile stored memory cannot alter runner/checker instructions;
- an agent cannot mark its own repair promoted.

### 25.5 Product acceptance fixtures

- create, compile, run, pause/cancel, and report a 100-episode study;
- compare two memory policies with paired lives;
- click a curve failure into the exact TraceLens episode/span;
- export a qualified repair receipt to the Governor;
- rerun from a pre-failure checkpoint and reproduce the diagnosis.

---

## 26. Implementation slices

### L0 — Contract and prototype

- lifespan terminology and schemas;
- scenario compiler with deterministic schedules;
- birth certificates, lives, episodes, and append-only events;
- one synthetic fact-revision scenario;
- report and Lifespan Receipt skeleton with measured/proxy/not-measurable labels.

Exit: reproducible 20-episode life with trace links and state checkpoints.

### L1 — Cohort runner and core curves

- paired cohort planning/randomization;
- bounded asynchronous scheduler;
- endpoint evaluator interface;
- reliability/failure-horizon reports;
- cost budgets and cancellation.

Exit: compare two agent definitions with reproducible intervals and no state crossover.

### L2 — AgingBench-compatible memory diagnosis

- temporal truth DAG;
- compression/interference/revision/maintenance operators;
- P1/P2/P3 probes;
- mechanism report and repair routing.
- AgingBench scenario adapter and AgingCard import/export conformance.

Exit: all four mechanism fixtures are correctly separated.

### L3 — TraceLens replay and production-derived lives

- episode templates from traces;
- harnessed rehydration/checkpoint carryover;
- episode/state diffs;
- forensic backtest, production-history fork, and failure-onset bisect;
- state-adapter capability admission that rejects incomplete whole-store claims.

Exit: reproduce a recorded multi-episode failure with zero external effects.

### L4 — Governance, authority, and coordination aging

- correction retention, origin, capability, and concurrency operators;
- trace contracts and stop authority;
- multi-dimensional safety curves.

Exit: detect behavioral-green/factual-red and governance-decay fixtures.

### L5 — Sequential repair gate

- candidate repair manifests;
- paired anytime-valid acceptance;
- guardrail non-inferiority and harm stops;
- signed evaluation receipt;
- Governor export.

Exit: no-effect/harmful repairs fail simulated false-promotion tests.

### L6 — Product surface and release integration

- study designer, cohort dashboard, life explorer, repair workspace;
- release gate output and fixture promotion;
- report sharing/export and audit.

Exit: end-to-end release-longevity workflow usable without raw database/CLI work.

---

## 27. Completion gate

Agent Lifespan Lab MVP is complete only when:

- [ ] agent birth state and architecture are content-addressed;
- [ ] lives preserve state across ordered episodes;
- [ ] age is reported as explicit exposure vectors;
- [ ] temporal truth and revision history are reproducible;
- [ ] four core aging mechanisms have distinguishing fixtures and probes;
- [ ] behavioral and factual endpoints can disagree visibly;
- [ ] cohort statistics account for within-life dependence;
- [ ] evaluator versions/calibration are carried into every result;
- [ ] repairs use paired, anytime-valid promotion gates;
- [ ] safe modes cause zero external write effects;
- [ ] every episode links to an immutable trace/checkpoint;
- [ ] reports identify horizon, mechanism, evidence, and uncertainty;
- [ ] report generation is deterministic for fixed inputs;
- [ ] required TraceLens checks and focused lifespan tests pass.

---

## 28. Success metrics

Product:

- median time to define and run a first 100-episode study;
- percentage of persistent-agent releases with a lifespan gate;
- incidents reproduced as aging mechanisms;
- repair candidates rejected before production;
- verified lifespan fixtures reused across releases.

Technical:

- scenario replay determinism;
- state projection/rebuild success;
- mechanism-classification accuracy on planted fixtures;
- report evidence coverage;
- false repair-promotion rate under simulation;
- external effects in safe studies: **zero**;
- cost estimate error and scheduler utilization.

Scientific integrity:

- fraction of results with qualified evaluators;
- exploratory/confirmatory separation violations: **zero**;
- reports with explicit uncertainty and age axes: **100%**;
- hidden exclusions or post-hoc endpoint changes: **zero**.

---

## 29. Risks and mitigations

| Risk | Mitigation |
|---|---|
| Synthetic aging does not transfer | Mix controlled generators with recorded/shadow lives; label evidence source. |
| Runtime/cost explodes | Adaptive schedules, early stopping, local models, trace replay, stratified samples. |
| One scalar hides mechanisms | Mechanism vectors and curves are normative; scalar is optional summary. |
| Oracle probes require ground truth | Restrict them to scenarios/forensics with reconstructable truth; abstain otherwise. |
| Evaluators become the failure | Qualification, provenance, deterministic checks, disagreement/abstention. |
| Repair p-hacking | Paired anytime-valid gate, untouched confirmation data, candidate lineage. |
| Agent escapes experiment | Strong containment, virtual state, zero credentials, stop authority. |
| State privacy | Redaction, project scope, retention, CAS access control, strict export profiles. |
| Longitudinal causal overclaim | Randomized/paired design where possible; report inference limits. |

---

## 30. Positioning and research basis

Positioning:

> Agent Lifespan Lab is reliability engineering for agents that accumulate state: it tells you not
> only whether an agent works, but how it degrades, when it becomes unsafe, and which repair lasts.

Primary design inputs:

- AgingBench — lifespan reliability and stage-localizing counterfactual probes:
  <https://arxiv.org/abs/2605.26302>
- AgingBench v0.3 product surface and portable AgingCard contract:
  <https://agingbench.github.io/use.html>
- PACE — anytime-valid paired acceptance for repeated self-modification decisions:
  <https://arxiv.org/abs/2606.08106>
- Trace-Based Assurance — trace contracts, structured fault injection, and containment:
  <https://arxiv.org/abs/2603.18096>
- TRACE — the access/compliance gap for remembered corrections:
  <https://arxiv.org/abs/2606.13174>

The unique product is the combination: longitudinal stateful cohorts, mechanism diagnosis,
effect-safe replay, qualified evaluation, and promotion evidence over the agent's full life.
