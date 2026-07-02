# Cross-Model Review Prompt (template)

Paste into a different model family (Codex/GPT, Gemini) with the spec index and
the riskiest 2–3 part-files attached.

---
You are reviewing an implementation specification you did not write, before a
team of coding agents builds it. Be adversarial and specific; do not summarize
the document back to me.

1. **Wrong or under-justified decisions:** list [DECISION] markers you'd challenge,
   with the concrete failure you expect and what you'd do instead.
2. **Missing failure modes:** what's absent from the risk register? For each:
   mechanism, earliest observable symptom, cheapest mitigation.
3. **Schema/API gaps:** fields, endpoints, or invariants the stated features need
   but the schema can't express. Name the feature and the missing element.
4. **Buildability:** anything a competent implementer would refuse to build as
   specified (ambiguous, contradictory, or impossible). Cite sections.
5. **The one thing:** if you could change a single decision to most improve this
   project's odds, what and why?

Rank all findings by severity. Flag anything you're uncertain about rather than
guessing.
---

Triage the response with the user: accepted → spec amendment or new [DECISION];
rejected → one-line rationale in docs/REVIEW_LOG.md. Never merge feedback silently.
