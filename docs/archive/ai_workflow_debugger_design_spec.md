# AI Workflow Debugger Design Spec

## Working Name

Project codename:
- TraceLens
- FlowScope
- Replay
- AgentScope
- DebugFlow

_Tagline: "Understand why your AI made that decision."_

## Problem Statement

Today's AI tooling is excellent at generating traces and logs, but poor at answering the questions developers actually have.

Developers don't want to inspect hundreds of log events. They want answers like:

- Why did it choose this model?
- Why did it ignore this tool?
- Why did retrieval fail?
- Why did this workflow cost $4?
- Why did this succeed yesterday but fail today?
- Why did the agent loop?
- Why did latency suddenly double?

The debugger should answer these questions—not merely display telemetry.

## Core Philosophy

Do **not** debug frameworks.

Debug execution.

Frameworks come and go. Execution primitives are much more stable.

Instead of understanding LangGraph, CrewAI, AutoGen, or any future framework, normalize everything into execution events:

- Model calls
- Tool calls
- Routing decisions
- Retrieval
- Validation
- Memory reads/writes
- Human approval
- Cache hits/misses
- State changes

Everything else is implementation detail.

## Core Abstraction

Represent every workflow as a stream of normalized events.

Example event types:

- WorkflowStarted
- WorkflowFinished
- ModelCallStarted
- ModelCallCompleted
- ToolStarted
- ToolCompleted
- RetrievalStarted
- RetrievalCompleted
- RouterDecision
- ValidationCompleted
- MemoryRead
- MemoryWrite
- CacheHit
- CacheMiss
- StateChanged
- ErrorRaised

Each event contains metadata such as timestamps, workflow IDs, parent event, duration, inputs, outputs, metrics, and arbitrary metadata.

## High-Level Architecture

```text
AI Workflow
    ↓
Instrumentation SDK
    ↓
Normalized Events
    ↓
Storage
    ↓
Replay Engine
    ↓
Debugger UI
    ↓
AI Explanation Engine
```

## Instrumentation

Keep the SDK tiny.

```python
with debugger.step("retrieval"):
    docs = retriever.search(query)
```

or

```python
debugger.emit(event)
```

Support adapters for LangGraph, MCP, LiteLLM, OpenAI Agents SDK, CrewAI, Ollama, vLLM, Anthropic, etc. Adapters simply translate framework-specific objects into normalized events.

## UI

Think **Chrome DevTools**, not Grafana.

Visual timeline:

Planner → Router → Retrieval → LLM → Tool → Validation → Final Output

Clicking any step reveals:

- Inputs
- Outputs
- Duration
- Cost
- Context
- Metadata

## Killer Features

### 1. Execution Replay

Replay a previous execution while changing:

- Model
- Prompt
- Temperature
- Retrieved documents
- Tool outputs
- Router thresholds
- Memory
- Validation rules

### 2. Run Diff

Compare two executions and highlight:

- Prompt differences
- Retrieved document differences
- Model changes
- Cost changes
- Latency changes
- Tool output changes

### 3. Root Cause Analysis

Instead of showing logs, answer questions.

Example:

> Why did retrieval fail?

Response:

- Top similarity score: 0.22
- Threshold: 0.40
- No documents passed reranking
- Likely embedding mismatch

### 4. AI-Powered Trace Explanation

Allow developers to ask:

> Why did this answer fail?

The debugger analyzes the trace and explains the execution path in plain language.

### 5. Trace Search

Examples:

- Show workflows where latency > 5 seconds
- Show workflows that switched models
- Show failed validations
- Show hallucination candidates

## Storage

- SQLite for local development
- PostgreSQL for hosted deployments
- ClickHouse for high-volume production

## Business Model

Open-core.

### Free

- Local UI
- SQLite
- Timeline
- Replay
- Trace inspection

### Pro

- Cloud storage
- Team collaboration
- Search
- Trace retention
- Alerts
- CI integrations

### Enterprise

- SSO
- RBAC
- Audit logs
- On-prem deployment
- Compliance features

## Design Principles

1. Framework agnostic
2. Protocol-based
3. Event normalized
4. Replayable
5. Explainable
6. Tiny SDK
7. Opinionated UI
8. AI answers questions instead of displaying logs

## Key Insight from the Conversation

The most important realization was to avoid coupling the debugger to AI frameworks. Instead, define a small, durable execution protocol based on normalized events. Every framework can adapt into that protocol.

This unlocks:

- Cross-framework compatibility
- Execution replay
- Visual trace diffs
- Root-cause analysis
- AI-assisted debugging

Rather than building 'yet another observability dashboard,' build the fastest way for developers to answer a single question:

**Why did my AI workflow behave this way?**

## Future Direction

Treat traces like Git commits.

Developers should be able to:

- Replay a trace
- Branch from a trace
- Compare traces
- Annotate traces
- Share traces
- Reproduce bugs from exact execution state

This evolves the product from a debugger into version control for AI executions.
