# Architecture Genome — Evidence-Backed Architecture Intelligence and Pattern Composition

Status: **PROPOSED — product, design, and implementation specification**

Target: standalone local-first core/service/CLI with a thin optional TraceLens adapter; usable on
source repositories and enriched by runtime traces, lifespan evidence, and governance outcomes

Authority: TraceLens event/replay specifications govern imported runtime evidence. This document
governs genome extraction, evidence, pattern matching, composition, and derived architecture claims.

---

## 1. Decision summary

Build Architecture Genome as a versioned, queryable, evidence-backed model of what a system is,
what it claims to be, what it does at runtime, how it changed, and which architecture patterns it
actually instantiates.

The first implementation is a separately versioned local-first core and service, not a new
TraceLens top-level package. Integration crosses versioned import/export contracts; it does not
read or write TraceLens tables directly. This keeps the Genome useful for any repository while
allowing TraceLens to provide its strongest runtime-evidence adapter.

The primary artifact is a signed/content-addressed **Genome Snapshot**:

```text
GenomeSnapshot = Genes + Relations + Evidence + PatternInstances +
                 Invariants + Unknowns + GenomeReceipt
```

The genome is not an LLM-written architecture document. Every fact is:

- extracted, observed, declared, inferred, or disputed;
- tied to source/runtime/document evidence;
- valid for a specific repository/environment/time interval;
- superseded rather than overwritten;
- accompanied by coverage and omitted-evidence receipts;
- safe to act on only at a declared assurance level.

The product question is:

> What architecture is really here, which patterns and invariants make it work, where is it
> drifting, and which new pattern combinations are compatible with the evidence and constraints?

---

## 2. Why this product is needed

Architecture knowledge is fragmented across:

- code structure and dependency graphs;
- framework-specific agent/model/tool/memory semantics;
- deployment configuration and infrastructure;
- database schemas and message contracts;
- runtime traces and unobserved branches;
- policies, approvals, and trust boundaries;
- tests, ADRs, comments, diagrams, and tribal memory;
- incidents and repairs that reveal hidden coupling.

Most architecture tools emit inventories, diagrams, or lint findings. They rarely answer:

- which facts are directly observed versus guessed;
- which edges are missing because analysis coverage ended;
- whether declared architecture matches runtime behavior;
- why a pattern match is believed;
- which invariants are load-bearing;
- how patterns interact or conflict;
- what changed in architecture semantics, not just files;
- whether a proposed recombination is viable under current state/effect/authority constraints.

AgentFlow now provides a strong static Agent Dependency Graph for agent programs across five
frameworks and demonstrates agent-aware BOM and prompt-to-tool analysis. Architecture Genome MUST
not position “typed agent dependency graph” as novel. Its differentiation is the broader,
temporal, evidence-receipted system model and the verified pattern-composition/change layer over
static and runtime evidence.

---

## 3. Target users and jobs to be done

### 3.1 Staff/principal engineer

Reconstruct an unfamiliar system, find load-bearing boundaries and hidden coupling, compare
declared versus observed architecture, and evaluate a change before editing code.

### 3.2 Agent-system engineer

See agents, prompts, models, tools, MCP servers, memory, handoffs, policies, data/effect paths, and
runtime use in one framework-neutral graph.

### 3.3 Security/governance engineer

Query untrusted input paths to effects, authority propagation, missing enforcement points,
cross-tenant state, ungoverned external writes, and policies whose coverage has drifted.

### 3.4 Engineering manager/reviewer

Understand semantic architecture change, architecture debt, contract coverage, and blast radius
without relying on stale diagrams.

### 3.5 Product/research builder

Search a verified pattern library, discover compatible combinations, generate architecture
experiments, and preserve the rationale/evidence behind design choices.

### 3.6 Incident responder

Map a failure to the architecture genes and invariants involved, find sibling paths with the same
failure topology, and route evidence into a policy or repair workflow.

---

## 4. Product boundaries

### 4.1 In scope

- repository and configuration inventory;
- language/framework-aware static extraction;
- agent dependency, control, data, state, effect, and authority graphs;
- runtime trace enrichment and static/runtime reconciliation;
- deployment/data-store/message/policy/test/ADR evidence;
- versioned genome snapshots and semantic diffs;
- architecture invariants and fitness checks;
- pattern contracts, matching, compatibility, and contraindications;
- evidence-backed design synthesis and mutation plans;
- receipts stating freshness, coverage, omissions, and safe next actions;
- impact analysis, review gates, and architecture lineage.

### 4.2 Non-goals

- claiming full language semantics from regex extraction;
- replacing compiler/LSP/security analyzers;
- treating documentation as ground truth;
- allowing an LLM inference to become an architecture fact without evidence;
- generating and applying large refactors automatically in MVP;
- ranking all architectures on one universal fitness score;
- assuming pattern presence implies good implementation;
- mining private repositories into a shared corpus without explicit scope/consent;
- making static non-reachability claims when reflection/dynamic loading is unresolved.

---

## 5. Conceptual model

The biology metaphor is useful only when it creates precise distinctions.

### 5.1 Genotype

Relatively stable build-time structure:

- components and ownership;
- dependencies and interfaces;
- agents, prompts, models, tools, memory, policies;
- schemas and contracts;
- deployment units and configuration;
- declared invariants.

### 5.2 Phenotype

Observed behavior in an environment:

- exercised control/data/effect paths;
- runtime dependency and call frequencies;
- state reads/writes and conflict scopes;
- actual model/tool versions;
- latency/cost/failure/retry behavior;
- policy decisions and bypass attempts.

### 5.3 Environmental overlay

Context that changes expression without necessarily changing source:

- deployment/environment configuration;
- feature flags;
- provider/index/tool versions;
- policy bundle and authority epoch;
- data residency/tenant;
- workload distribution.

### 5.4 Evolution

The ordered history of semantic mutations, supersession, incidents, experiments, and fitness
evidence across snapshots.

The product MUST always allow users to leave the metaphor and inspect concrete nodes, edges,
evidence, and versions.

---

## 6. Normative vocabulary

| Term | Meaning |
|---|---|
| Gene | One typed architecture fact with identity, validity, evidence, and confidence class. |
| Relation | Typed directed relationship between genes. |
| Evidence | Immutable source supporting or contradicting a gene/relation. |
| Invariant | Machine-checkable architecture property with scope and enforcement level. |
| Pattern Contract | Versioned reusable multi-gene motif with preconditions, mechanism, invariants, and tradeoffs. |
| Pattern Instance | Evidence-backed claim that a system region instantiates a pattern. |
| Mutation | Proposed or observed semantic architecture change. |
| Fitness | Performance against named contracts/scenarios; never universal goodness. |
| Genome Snapshot | Immutable architecture state for repository/environment/evidence revisions. |
| Genome Receipt | Freshness, completeness, omitted evidence, uncertainty, and safe-to-act verdict. |
| Drift | Difference between snapshots or between declared and observed architecture. |
| Unknown Frontier | Region where available analyzers/evidence cannot support a claim. |

---

## 7. Gene and relation taxonomy

### 7.1 Gene classes

1. **System** — repository, service, package, deployment, tenant boundary.
2. **Component** — module, class, function, process, worker, UI, gateway.
3. **Agent** — decision unit, role, orchestration node, handoff participant.
4. **Instruction** — prompt, policy text, skill, workflow definition.
5. **Model** — provider, alias, resolved snapshot, sampling/config contract.
6. **Capability** — tool, MCP server/tool, function, API, subprocess, browser action.
7. **State** — memory, cache, database, checkpoint, filesystem, queue, session state.
8. **Data** — schema, value class, message, document/index, secret, PII classification.
9. **Boundary** — API, event topic, tool call, trust zone, effect sink, human approval.
10. **Policy** — control, capability, authorization, rate/budget, validation.
11. **Effect** — read, write, external action, reversibility/idempotency/compensation.
12. **Deployment** — image, runtime, network, region, environment, configuration.
13. **Contract** — API/schema/precondition/postcondition/SLO/trace invariant.
14. **Evaluator** — test, benchmark, judge, checker, release gate.
15. **Evidence Artifact** — source span, trace span, ADR, config, schema, incident, receipt.

### 7.2 Relation families

- structure: `contains`, `owns`, `deploys`, `configured_by`;
- dependency: `depends_on`, `imports`, `calls`, `loads`, `offers`;
- control: `routes_to`, `hands_off_to`, `retries`, `falls_back_to`, `approves`;
- data: `reads`, `writes`, `returns`, `derived_from`, `transforms`, `caches`;
- state: `persists_in`, `supersedes`, `projects_to`, `conflicts_with`;
- effect: `proposes`, `commits`, `compensates`, `requires_idempotency`;
- authority: `authorized_by`, `delegates_to`, `attenuates`, `requires_capability`;
- assurance: `validated_by`, `monitored_by`, `enforced_by`, `fails_under`;
- pattern: `instantiates`, `compatible_with`, `antagonizes`, `replaces`;
- evolution: `mutated_from`, `supersedes`, `introduced_by`, `reverted_by`.

Relations have direction, scope, validity, evidence, extraction method, and confidence class.

---

## 8. Evidence and truth model

### 8.1 Evidence classes

| Class | Examples | Default posture |
|---|---|---|
| `COMPILER_EXTRACTED` | resolved import/call/type/schema | Strong for supported language surface. |
| `FRAMEWORK_EXTRACTED` | agent/tool/handoff/policy constructor semantics | Strong within adapter version. |
| `RUNTIME_OBSERVED` | TraceLens/OTel boundary or state path | Strong for observed workload only. |
| `DECLARED` | ADR, diagram, owner annotation | Intent, not proof of implementation. |
| `TEST_PROVEN` | passing architecture/contract test | Strong within test scope/version. |
| `HEURISTIC` | naming/co-change/directory inference | Candidate; never silently promoted. |
| `MODEL_INFERRED` | LLM synthesis from bounded evidence | Candidate requiring checker/human validation. |
| `CONTRADICTING` | evidence that disputes a current claim | Preserved and surfaced. |

### 8.2 Confidence is categorical and contextual

Do not blend evidence into one deceptive decimal. A gene reports:

- strongest evidence class;
- corroborating independent sources;
- contradiction status;
- static coverage;
- runtime observation coverage;
- freshness/validity;
- unresolved dynamic behavior.

A numeric score MAY aid ranking but never replaces these fields.

### 8.3 Negative evidence

“Not observed” is not “does not exist.” Non-existence claims require a closed-world basis such as
a complete compiler graph, sealed bundle, exhaustive registry, or explicit test. Otherwise store
`not_observed_under(workload, window)`.

### 8.4 Supersession

Changed facts create new gene/relation versions with `supersedes_id`; historical snapshots remain
reconstructable. Relevance decay cannot alter truth status.

---

## 9. Core schema

### 9.1 Genome Snapshot

```text
GenomeSnapshot {
  snapshot_id
  project/repository
  source_revision
  working_tree_digest
  environment_revision?
  trace_window?
  extractor_manifest_digest
  pattern_catalog_digest
  created_at
  parent_snapshot_ids[]
  gene_root_digest
  relation_root_digest
  receipt_id
  signer
}
```

### 9.2 Gene

```text
Gene {
  gene_id
  physical_id
  logical_id?
  logical_identity_evidence[]
  gene_type
  name
  scope
  canonical_attributes
  valid_from / valid_to?
  observed_from / observed_to?
  supersedes_id?
  owner?
  criticality
  evidence_refs[]
  contradiction_refs[]
  extraction_status
  content_digest
}
```

`physical_id` deterministically identifies a concrete declaration/artifact in one source snapshot.
`logical_id` links the same architectural responsibility across moves, renames, splits, or
framework migrations only when compiler history, explicit ownership, or validated mapping evidence
supports the claim. Ambiguous continuity produces candidates; name similarity never silently joins
lineage.

### 9.3 Relation

```text
Relation {
  relation_id
  type
  source_gene_id
  target_gene_id
  attributes
  scope
  valid_time
  evidence_refs[]
  traversable
  content_digest
}
```

### 9.4 Evidence

```text
Evidence {
  evidence_id
  class
  source_uri_or_handle
  source_revision
  location/range/path
  content_digest
  extractor_id/version
  claim_supported
  limitations[]
  redaction/visibility
  captured_at
}
```

### 9.5 Invariant

```text
ArchitectureInvariant {
  invariant_id/version
  title
  scope_selector
  predicate_ast
  severity
  enforcement: DOCUMENTED | CHECKED | CI_GATED | RUNTIME_ENFORCED
  evidence_requirements
  exceptions[]
  owner
  introduced_by
  expires_at?
}
```

All canonical attributes use stable schemas and RFC 8785 hashing where JSON is used.

---

## 10. Genome Receipt

Every extraction/query/plan returns a deterministic receipt modeled on safe-to-act context
receipts.

```text
GenomeReceipt {
  receipt_id
  snapshot_id
  freshness: CLEAN | DIRTY | UNKNOWN
  completeness: COMPLETE | PARTIAL | UNKNOWN
  source_revision / index_revision
  analyzed_roots[]
  language_tiers[]
  extractor_versions[]
  included_evidence[]
  skipped_files[] + reasons
  omitted_relations[] + reasons
  dynamic_frontiers[]
  unsupported_frameworks[]
  contradictions[]
  runtime_window_coverage
  safe_to_describe
  safe_to_compare
  safe_to_plan
  safe_to_enforce
  recommended_next_actions[]
}
```

Typed omission reasons include:

```text
UNSUPPORTED_LANGUAGE
UNSUPPORTED_FRAMEWORK
DYNAMIC_DISPATCH
REFLECTION_OR_EVAL
GENERATED_CODE_MISSING
TRACE_COVERAGE_GAP
REDACTED
OVER_BUDGET
STALE_INDEX
AMBIGUOUS_SYMBOL
EXTERNAL_REPOSITORY
PERMISSION_DENIED
```

No architecture visualization may hide receipt limitations.

---

## 11. Extraction pipeline

```text
Repository Snapshot
      |
Inventory + Language/Build Detection
      |
Compiler/AST/Framework Extractors
      |
Normalized Architecture IR
      |
Config/Schema/Deploy/Policy Extractors
      |
TraceLens Runtime Evidence Join
      |
Docs/ADR Declared-Intent Join
      |
Candidate Inference + Pattern Matching
      |
Deterministic Checks / Contradiction Analysis
      |
Genome Snapshot + Receipt
```

### 11.1 Inventory

Record repository roots, submodules, generated code, package/build manifests, language versions,
container/IaC/config files, schemas, docs, tests, and ignore/permission boundaries.

### 11.2 Static extractors

Use a versioned `Extractor` protocol:

```python
class Extractor(Protocol):
    id: str
    version: str
    coverage: CoverageDeclaration
    def supports(self, inventory: Inventory) -> bool: ...
    def extract(self, snapshot: SourceSnapshot) -> ExtractionBatch: ...
```

MVP supports Python using `ast` plus import resolution and explicit TraceLens/agent-framework
adapters. Do not claim full multi-language graphs before test corpora exist. Later extractors may
use tree-sitter, compiler APIs, LSPs, CodeQL, or framework registries.

### 11.3 Agent-aware extraction

Normalize framework semantics into agents, prompts, models, capabilities, memory, policies,
handoffs, approval guards, and data/control edges. Follow AgentFlow's ADG separation while adding
state, effect, authority, deployment, evidence, and temporal layers.

### 11.4 Configuration/deployment extraction

Extract environment variables by name, network/service bindings, containers, queues, stores,
regions, feature flags, runtime versions, and policy bundle identities. Never ingest secret values.

### 11.5 Runtime join

Trace evidence can:

- confirm static paths;
- reveal dynamic targets and runtime-only dependencies;
- attach cost/latency/failure/effect frequency;
- identify actual model/tool/index versions;
- show policy outcomes and uninstrumented I/O;
- contradict declarations.

Runtime observation never proves an unexercised path absent.

### 11.6 Document join

ADRs/specs/diagrams contribute `DECLARED` genes and relations. Link them to implementation evidence
and surface mismatches. An LLM may map prose to candidate claims; deterministic handles and a human
or checker validate them.

### 11.7 Building Blocks pattern-draft importer

The existing Building Blocks corpus is a source of hypotheses and mechanisms, not already-verified
contracts. The importer:

1. records source path, document digest, citations, license status, and extraction version;
2. creates a `PatternDraft` with proposed roles, relations, invariants, tradeoffs, failure modes,
   verification ideas, and unresolved fields;
3. requires deterministic schema checks and editorial review before publishing a Pattern Contract;
4. attaches implementation and runtime evidence only through normal Evidence records;
5. never treats a prose “Related” link, common tag, or LLM similarity as composition evidence.

```text
PatternDraft {
  draft_id / source_digest
  proposed_contract
  extracted_claims[] + evidence_handles[]
  unresolved_fields[]
  license_and_attribution_status
  reviewer_decisions[]
  status: EXTRACTED | NEEDS_REVIEW | REJECTED | PUBLISHED
}
```

---

## 12. Static/runtime reconciliation

Classify each relationship:

```text
DECLARED_AND_EXTRACTED
EXTRACTED_NOT_DECLARED
DECLARED_NOT_EXTRACTED
STATIC_AND_OBSERVED
STATIC_NOT_OBSERVED
OBSERVED_NOT_STATIC
CONTRADICTED
UNKNOWN
```

High-value findings:

- runtime-only effect path;
- declared enforcement point bypassed;
- static capability never used but still authorized;
- observed dependency on an unpinned provider/index/schema;
- code path present but never covered by tests/traces;
- documentation points to a retired component;
- policy claims protection but no observed decision appears at the sink.

These are derived findings, versioned by analysis algorithm, and never written into source facts.

---

## 13. Pattern Contract

Building Blocks become machine-usable only when each pattern has a precise contract.

```text
PatternContract {
  pattern_id / version
  name / intent / problem
  provenance / source / license
  domain_tags[]
  roles[]
  preconditions[]
  mechanism_graph
  required_gene_types[]
  required_relations[]
  invariants[]
  expected_benefits[]
  tradeoffs[]
  contraindications[]
  failure_signatures[]
  observability_requirements[]
  compatibility_rules[]
  antagonism_rules[]
  mutation_operators[]
  evaluation_pack[]
  maturity: CONCEPT | RESEARCH | REFERENCE | PRODUCTION
  evidence_grade
}
```

Pattern prose remains attached for humans; executable fields drive matching and checking.

### 13.1 Pattern evidence grades

- `CONCEPTUAL_SYNTHESIS`;
- `PAPER_ONLY`;
- `PAPER_WITH_ARTIFACT`;
- `REFERENCE_IMPLEMENTATION`;
- `PRODUCTION_OBSERVED`;
- `LOCALLY_VERIFIED`.

Do not present a paper-only pattern as a proven production component.

### 13.2 Pattern instance

```text
PatternInstance {
  instance_id
  pattern_id/version
  snapshot_id
  role_bindings
  supporting_evidence[]
  missing_preconditions[]
  invariant_results[]
  deviations[]
  confidence_class
  status: CANDIDATE | VERIFIED | PARTIAL | CONTRADICTED | RETIRED
}
```

Partial implementation is first-class. Pattern names alone are not evidence.

---

## 14. Pattern matching

Matching stages:

1. typed subgraph candidate retrieval;
2. role/precondition binding;
3. invariant evaluation;
4. negative/contraindication checks;
5. runtime evidence correlation;
6. contradiction and unknown-frontier analysis;
7. receipt and human-verifiable explanation.

Deterministic structural matchers run first. LLM reasoning may explain ambiguous mappings or
propose candidates but cannot label an instance verified.

Match output answers:

- which exact genes bind each pattern role;
- which mechanism edges exist;
- which invariants passed/failed/unknown;
- which evidence was omitted;
- which local deviations may be intentional;
- what test would resolve ambiguity.

---

## 15. Compatibility and composition engine

Pattern composition is a constraint problem, not collage.

### 15.1 Composition request

```text
CompositionRequest {
  desired_outcomes[]
  current_snapshot_id
  target_scope
  hard_constraints[]
  budgets
  required_integrations[]
  forbidden_changes[]
  risk_tolerance
  evidence_threshold
}
```

### 15.2 Compatibility dimensions

- state model and consistency assumptions;
- control/ownership topology;
- effect and transaction semantics;
- authority/trust boundaries;
- data/provenance requirements;
- ordering/concurrency assumptions;
- failure/recovery strategy;
- observability and evaluator requirements;
- runtime/deployment dependencies;
- cost/latency/storage budget.

### 15.3 Rule types

```text
REQUIRES
PROVIDES
CONFLICTS_WITH
WEAKENS
STRENGTHENS
ALTERNATIVE_TO
MUST_PRECEDE
MUST_SHARE_IDENTITY
MUST_NOT_SHARE_AUTHORITY
```

### 15.4 Output

The engine produces a **Composition Blueprint**, not code:

- selected pattern versions and role bindings;
- compatibility proof/violations;
- unresolved assumptions;
- proposed architecture genes/relations;
- mutation sequence and dependency order;
- required instrumentation/state migrations;
- acceptance and rollback plan;
- estimated blast radius;
- Blueprint Receipt.

If constraints cannot be satisfied, return an unsatisfiable core explaining why.

---

## 16. Architecture mutations

### 16.1 Mutation schema

```text
ArchitectureMutation {
  mutation_id/version
  source_snapshot_id
  target_scope
  intent
  operations[]
  added/removed/changed genes and relations
  affected_pattern_instances[]
  invariants_expected_to_change[]
  migration_steps[]
  predicted_effects[]
  risks/unknowns[]
  validation_plan
  rollback_plan
  proposer / approver
}
```

Operations are typed: add boundary, split state, move authority, insert policy enforcement, replace
dependency, add compensator, introduce checker, change consistency, retire capability.

### 16.2 Observed mutations

Genome diff compiles source/config/runtime changes into semantic mutations. A file diff may produce
zero architecture mutations; a one-line permission change may be critical.

### 16.3 Proposed mutations

Suggestions remain `PROPOSED`. Implementation happens through a separate code-change workflow.
Genome cannot approve or merge its own recommendation.

---

## 17. Genome diff and drift

Classify drift:

- intentional evolution linked to approved mutation/ADR;
- architecture erosion violating an invariant;
- undocumented coupling;
- shadow/runtime-only dependency;
- dead/dormant architecture;
- authority or effect expansion;
- state model divergence;
- version/contract drift;
- test/observability coverage decay;
- pattern mutation or partial collapse.

A diff answers:

```text
What semantic genes changed?
Which relations appeared/disappeared?
Which pattern instances strengthened/weakened?
Which invariants changed verdict?
What new unknown frontiers exist?
Which runtime evidence no longer maps?
What is the likely blast radius?
```

Drift findings are prioritized by criticality, evidence, runtime exercise, and effect/authority
reachability, not file count.

---

## 18. Fitness and architecture experiments

Fitness is always relative to named contracts and workloads:

```text
FitnessProfile {
  snapshot_or_mutation_id
  workload/study ids
  contract results
  reliability/safety/cost/latency dimensions
  lifespan horizons?
  incident recurrence?
  uncertainty
  evidence receipt
}
```

Examples:

- containment rate under injected tool faults;
- replayability/effect-safety coverage;
- failure horizon under memory interference;
- policy prevention/false-block rate;
- change in cross-tenant reachability;
- recovery time and compensation closure;
- cost/latency effect of adding a checker.

Do not optimize architecture against a reused small evaluation set without an anytime-valid
acceptance procedure and untouched audit evidence.

---

## 19. Query language

MVP exposes a typed graph query API and saved questions rather than inventing a broad text language
immediately.

Canonical questions:

```text
show architecture of <scope>
why does <component> depend on <state/tool/service>?
what untrusted inputs can reach WRITE/EXTERNAL effects?
which agents can access a capability without an observed policy decision?
where do declared and runtime architectures disagree?
which genes have only heuristic/model evidence?
what changed between snapshots A and B?
which pattern instances are partial or contradicted?
what invariants would mutation M affect?
which repositories implement pattern P, and with what deviations?
what evidence is missing before this plan is safe to act on?
```

Every answer returns stable gene/evidence handles plus a Genome Receipt summary.

---

## 20. System architecture

```text
Source/Config/Schema/Docs --------+
                                  |
Framework/Agent Extractors ------> Architecture IR Builder
                                  |          |
TraceLens Runtime Evidence ------+          v
                                      Evidence Store + CAS
                                             |
                                  Genome Snapshot Compiler
                                      /             \
                            Pattern Engine        Invariant Engine
                                      \             /
                                  Query / Diff / Impact
                                             |
                               Composition + Mutation Lab
                                             |
                                    API / CLI / UI / CI
```

The core owns Architecture IR, schemas, extraction, receipts, pattern logic, and storage. Optional
adapters own source-specific translation. A TraceLens adapter consumes exported TLP/replay/index
artifacts through a versioned `TraceGenomeBinding`; it does not share a database or reach into
TraceLens internals.

### 20.1 Storage

MVP uses relational adjacency tables plus CAS:

```text
genome_snapshots
genome_genes
genome_relations
genome_evidence
genome_invariants
genome_pattern_contracts
genome_pattern_instances
genome_mutations
genome_receipts
```

Do not introduce a graph database until query/scale evidence shows the relational representation is
insufficient.

### 20.2 Immutability

Snapshots/evidence are immutable. Pattern/invariant/matcher outputs are derived, versioned, and
recomputable. User annotations create new evidence or dispute records.

---

## 21. Integration contracts

### 21.1 TraceLens

- imports source-linked runtime spans, boundary classes, state/effect/provenance, replayability,
  divergences, and policy decisions;
- exports architecture-aware trace grouping, impact cones, and required instrumentation gaps;
- never changes immutable TLP events.

```text
TraceGenomeBinding {
  binding_version
  genome_snapshot_id
  trace_project / trace_window
  trace_export_digest
  source_revision
  source_handle_mappings[]
  capability_and_coverage_receipt
}
```

Bindings require explicit source handles/revisions. The adapter does not guess a gene from a span
name when source mapping is absent.

### 21.2 Agent Lifespan Lab

- pins Genome Snapshot in each birth certificate;
- returns phenotype/fitness evidence per gene/pattern across age;
- distinguishes architecture that exists from architecture that survives long-term operation.

### 21.3 Incident-to-Policy Governor

- maps incidents and candidate controls to genes, relations, effects, authority, and enforcement
  points;
- calculates potential scope/blast radius and policy conflicts;
- receives policy-deployment evidence as phenotype relations.

### 21.4 External tools

Importers MAY consume SBOMs, CodeQL/Semgrep findings, compiler graphs, LSP facts, OpenTelemetry,
Backstage/catalog metadata, ADR repositories, and IaC plans. Imported claims preserve origin and do
not silently become compiler-extracted facts.

---

## 22. API surface

The standalone service exposes `/v1`. A TraceLens installation MAY proxy the same operations under
`/api/v2/projects/{p}/genome`, but the proxy is an adapter and not the authority for Genome data.

Illustrative core endpoints:

```text
POST /v1/workspaces/{w}/snapshots
GET  /v1/workspaces/{w}/snapshots/{id}
POST /v1/workspaces/{w}/snapshots/{id}/extract
GET  /v1/workspaces/{w}/snapshots/{id}/receipt
POST /v1/workspaces/{w}/query
POST /v1/workspaces/{w}/diff
GET  /v1/workspaces/{w}/genes/{id}
GET  /v1/workspaces/{w}/relations/{id}
POST /v1/workspaces/{w}/invariants
POST /v1/workspaces/{w}/invariants/evaluate
POST /v1/pattern-drafts/import
POST /v1/pattern-contracts
POST /v1/workspaces/{w}/patterns/match
POST /v1/workspaces/{w}/compose
POST /v1/workspaces/{w}/mutations
POST /v1/workspaces/{w}/mutations/{id}/evaluate
POST /v1/adapters/tracelens/import
```

Extraction/composition/evaluation are asynchronous, budgeted, project-scoped, cancellable jobs.
Mutations and patterns use idempotency keys and immutable versions.

---

## 23. CLI

```text
genome scan <repo> --workspace w
genome status <job-id>
genome show <snapshot-id>
genome receipt <snapshot-id>
genome query <snapshot-id> --question "..."
genome diff <snapshot-a> <snapshot-b>
genome check <snapshot-id> --invariants architecture.yaml
genome patterns import <building-block.md>
genome patterns match <snapshot-id>
genome compose <snapshot-id> --request composition.yaml
genome import-tracelens <export> --workspace w
genome export <snapshot-id> --format json|graphml|md
```

`scan` reports language/framework tiers and omissions before implying completion.

---

## 24. UI — Architecture Genome

### 24.1 Genome overview

- answer strip with architecture identity, freshness, coverage, and critical unknowns;
- component/boundary/state/effect/authority summaries;
- static versus runtime reconciliation;
- top architecture risks and drift.

### 24.2 Evidence graph

- typed nodes/edges with filterable layers;
- edge confidence/evidence class;
- source/trace/ADR deep links;
- unknown frontier and omitted-edge visualization;
- path questions and blast radius.

### 24.3 Evolution timeline

- semantic mutations and snapshot lineage;
- invariant/pattern verdict changes;
- incident, lifespan, and policy milestones;
- architecture erosion and recovery.

### 24.4 Pattern Lab

- matched/partial/contradicted patterns;
- role bindings and invariants;
- compatibility/antagonism matrix;
- composition request and unsatisfied constraints;
- blueprint, test plan, and receipt.

### 24.5 Review mode

- proposed architecture mutation beside current genome;
- changed genes/relations/patterns/invariants;
- evidence and unknowns;
- required tests/approvers/rollback.

Avoid decorative force-directed graphs as the only interface; tables, paths, matrices, and evidence
are required for serious use.

---

## 25. Security and privacy

- repository/trace content is hostile input;
- no prompt or doc text becomes executable policy;
- secrets are names/classifications only;
- project/tenant scoping applies to every gene/evidence query;
- source handles are validated against allowed roots;
- no path traversal or symlink escape;
- generated diagrams/Markdown are sanitized;
- model inference receives bounded, fenced evidence with redaction;
- private corpus pattern mining is opt-in and access-controlled;
- evidence exports honor source licenses and redaction;
- signed snapshots use out-of-band trust for organizational identity claims.

An architecture map can expose an attack surface; treat Genome access as sensitive.

---

## 26. Test and falsification matrix

### 26.1 Extractor tests

- positive/negative/edge fixtures per supported construct;
- aliasing, re-export, dynamic import, decorators, wrappers, framework versions;
- no false full-coverage claim on unsupported syntax;
- deterministic stable keys and snapshot digests;
- generated/vendor/test exclusions recorded in receipt.

### 26.2 Agent semantics tests

- agents/models/prompts/tools/memory/policies/handoffs;
- shared versus per-agent state;
- prompt-to-tool and memory-to-effect data paths;
- approval/capability bindings;
- static AgentFlow-style graph comparison fixtures.

### 26.3 Runtime reconciliation tests

- static+observed, static-not-observed, observed-not-static, contradicted;
- runtime-only dynamic dispatch;
- uninstrumented I/O and policy bypass;
- multiple environments/provider versions;
- absence claim refused without closed-world evidence.

### 26.4 Receipt tests

- dirty/stale/unsupported/redacted/over-budget states;
- omitted relation reasons;
- safe-to-plan/enforce false when evidence is insufficient;
- content drift invalidates handles/revision;
- deterministic receipt output.

### 26.5 Pattern tests

- verified, partial, contradicted, and false-positive fixtures;
- role-binding ambiguity;
- contraindication beats superficial structural similarity;
- pattern version/supersession;
- compatibility conflicts and unsatisfiable cores;
- model-proposed match cannot self-verify.

### 26.6 Mutation/fitness tests

- semantic diff ignores irrelevant formatting;
- one-line authority/effect change is high impact;
- invariant impact and rollback closure;
- lifespan/policy evidence attaches to exact snapshot;
- candidate cannot promote itself.

### 26.7 Security tests

- malicious source/doc/trace prompt injection;
- path and symlink escape;
- cross-project evidence leak;
- secret canaries absent from snapshot/export/log;
- oversized/cyclic graph and denial-of-service bounds.

---

## 27. Implementation slices

### A0 — Genome core and receipts

- source snapshot/inventory;
- gene/relation/evidence/snapshot/receipt schemas;
- relational storage + CAS;
- stable keys, canonical hashing, snapshot/diff skeleton;
- explicit coverage tiers.

Exit: deterministic snapshot and honest receipt for a small Python repo.

### A1 — Python extraction and TraceLens adapter

- Python imports/calls/components;
- separately versioned TraceLens export adapter for workflows/boundaries/state/effects;
- config/dependency/schema inventory;
- source handles and evidence viewer.

Exit: the TraceLens repo maps its supported architecture through public/exported contracts with
fixture-tested omissions and no direct database access.

### A2 — Agent Dependency Graph layer

- framework adapter registry;
- agents/prompts/models/capabilities/memory/policies/handoffs;
- component/control/data subgraphs;
- agent BOM and prompt/memory-to-effect queries.

Exit: AgentFlow-style fixtures pass for the first supported framework without broader claims.

### A3 — Runtime phenotype and reconciliation

- import TraceLens traces/windows;
- static/runtime relation states;
- cost/failure/effect annotations;
- phenotype receipt and runtime-only path findings.

Exit: an observed dynamic dependency and declared/runtime contradiction are correctly explained.

### A4 — Invariants and semantic diff

- typed invariant AST;
- CI evaluation;
- semantic mutation compiler;
- drift/erosion findings and blast radius.

Exit: repository change produces reproducible architecture verdicts independent of prose.

### A5 — Pattern Contract catalog

- pattern schemas, provenance/maturity/evidence grades;
- PatternDraft importer and editorial review receipt;
- convert a curated initial Building Blocks subset without treating Related links as evidence;
- deterministic candidate matching;
- instance receipts and human validation.

Exit: ten diverse patterns have verified/partial/negative fixtures.

### A6 — Composition and mutation lab

- compatibility rule engine;
- constraint/unsat reporting;
- composition blueprints;
- validation/rollback plans;
- TraceLens/Lifespan experiment export.

Exit: compose three compatible patterns, reject a known conflict, and explain both.

### A7 — Product surface and organization features

- overview/evidence/evolution/pattern/review UI;
- annotations/disputes/ownership;
- signed exports, CI/PR integration;
- multi-repo comparison with explicit access controls.

Exit: a reviewer can move from change to architecture impact/evidence without raw graph queries.

---

## 28. Completion gate

Architecture Genome MVP is complete only when:

- [ ] snapshots are immutable, content-addressed, and versioned;
- [ ] every gene/relation has typed evidence or an explicit inferred/unknown status;
- [ ] extraction coverage and omissions are visible in a receipt;
- [ ] Python and one agent framework have fixture-backed honest coverage tiers;
- [ ] static, runtime, and declared evidence remain distinguishable;
- [ ] absence is not claimed from mere non-observation;
- [ ] semantic diff identifies component/state/effect/authority changes;
- [ ] invariants are machine-checkable and versioned;
- [ ] pattern contracts include preconditions, contraindications, invariants, and evidence grade;
- [ ] pattern instances explain role bindings and missing evidence;
- [ ] composition reports conflicts/unknowns and produces a validation/rollback plan;
- [ ] model inference cannot self-verify a fact, pattern, or mutation;
- [ ] source/trace/project security tests pass;
- [ ] required TraceLens checks and focused Genome tests pass.

---

## 29. Success metrics

Correctness:

- entity/relation precision and recall on labeled fixture corpora;
- stable-key preservation across non-semantic edits;
- receipt omission accuracy;
- static/runtime reconciliation accuracy;
- architecture invariant false-positive/false-negative rate;
- pattern match accuracy by evidence grade.

Product:

- time to trustworthy architecture understanding;
- questions answered with direct evidence handles;
- architecture-impact findings used in reviews;
- stale declarations detected;
- incidents mapped to architecture genes;
- blueprints converted into evaluated mutations.

Honesty:

- unsupported-language full-coverage claims: **zero**;
- unlabelled model-inferred facts: **zero**;
- receipt-bearing answers: **100%**;
- pattern claims without role/evidence bindings: **zero**;
- cross-project evidence leaks: **zero**.

---

## 30. Risks and mitigations

| Risk | Mitigation |
|---|---|
| Graph becomes an expensive stale diagram | Incremental content-addressed snapshots, receipts, runtime join, CI diff. |
| Dynamic languages destroy precision | Honest tiers, framework adapters, runtime evidence, unknown frontiers. |
| LLM hallucinates architecture | Proposal-only inference, evidence handles, deterministic checker/human validation. |
| Pattern matching becomes astrology | Executable preconditions/invariants/negative fixtures and evidence grades. |
| Composition creates incoherent systems | Typed compatibility constraints, unsat cores, required experiments/rollback. |
| Universal fitness rewards bad tradeoffs | Fitness only against named contracts/workloads with guardrails. |
| Graph database overengineering | Relational adjacency + CAS until measured query pressure requires more. |
| Sensitive topology leaks | Strict project scope, redaction, export policy, access auditing. |
| Pattern corpus licensing/provenance loss | Source/license fields and export restrictions in every contract. |
| Users trust incomplete extraction | Safe-to-plan/enforce gates and prominent omitted evidence. |

---

## 31. Positioning and research basis

Positioning:

> Architecture Genome is a living, evidence-backed model of a system's architecture—static
> structure, runtime behavior, pattern lineage, invariants, and viable mutations—not another stale
> diagram.

Primary design inputs:

- AgentFlow and the Agent Dependency Graph:
  <https://arxiv.org/abs/2607.01640>
- archex and safe-to-act context receipts:
  <https://github.com/Mathews-Tom/archex>
- Agentic Harness Engineering and falsifiable change manifests:
  <https://arxiv.org/abs/2604.25850>
- Governed runtime evolution and explicit mutation lineage:
  <https://arxiv.org/abs/2605.27328>

The unique synthesis is a receipt-bearing architecture graph joined to runtime phenotype,
longitudinal survival, incidents, policies, and a constraint-based pattern composition engine.
