<!-- TraceLens Master Spec v3.0 · TLP/2 · This file is one part of the spec set; start at MASTER_SPEC.md for the index, conventions, and supersession notes. On conflict, SPEC_2_EVENT_MODEL.md wins for schema questions. -->

# Part VII — Commercial

## 23. Cloud / Pro

**Tenancy:** org → projects → traces; `org_members(owner|admin|member|viewer)`; `org_id` on every row; no cross-tenant query path exists.
**Signup/billing:** email+argon2id and Google/GitHub OAuth; email verification before ingest keys. Stripe: Free-cloud (1 project, 50k events/mo, 7-day retention, 1 seat) · Pro $49/seat/mo (unlimited projects, 5M events/mo pooled, 30-day retention, alerts, CI, shares) · Enterprise custom. Overage $1/100k events. **Pricing rules [DECISION, permanent]:** record-mode events never cost more per event than observe-mode; bundles/replays priced into seats, not metered — never tax the moat. Webhook-synced `subscriptions`; payment failure → 14-day grace → soft-limit `429 TLP-4029`.
**Collaboration:** email invitations (72h); annotations (markdown, span-anchored, collaborative); share links (revocable tokens, optional expiry, optional redacted mode); `tracelens push` = the OSS→paid bridge.
**Alerts:** `{name, tql, threshold {metric: error_rate|count|cost_usd|p95_ms, op, value, window 5|15|60m}, channels [email, slack_webhook, webhook], cooldown}`; evaluator tails ingest stream with Redis sliding windows; Slack message includes TQL link + top trace; 3× delivery retry.
**CI:** GitHub Action `tracelens/check-action`: run tests with `TRACELENS_ENV=ci TRACELENS_TAG=pr-N`, fail check on TQL match, PR comment with diff link vs base-branch baseline (matched by workflow_name). Plus `tracelens ci check` for any CI. A "replay regression" mode re-runs golden bundles in verify mode against the PR's code — catching behavior drift before merge.

## 24. Enterprise (`ee/`)

**SSO:** OIDC (authlib; per-org connections, domain-capture with enforce flag); SAML 2.0 (python3-saml, SP metadata per org); SCIM 2.0 provisioning (v1.1).
**RBAC:** org roles + per-project `project_roles`; single enforcement point `auth/permissions.py` (`require(perm)` on every route):

| Permission | viewer | member | admin | owner |
|---|---|---|---|---|
| read traces/search/diff/RCA/explain/profile/health | ✓ | ✓ | ✓ | ✓ |
| annotate, run trace-only replays | | ✓ | ✓ | ✓ |
| **freeze bundles / download ESBs** | | ✓* | ✓ | ✓ |
| delete traces, retention, keys, alerts, members | | | ✓ | ✓ |
| billing, SSO, org delete | | | | ✓ |

*member freeze is org-configurable off (default on).
**Audit log:** append-only `(id, org, actor, actor_type user|api_key|system, action, resource, ip, ua, ts, details)`; logged: auth, role/key changes, trace delete/export/**freeze/bundle-download**, replays, retention, SSO config, explain questions. CSV/JSON export + SIEM webhook. No update/delete grants.
**Compliance:** server-side PII redaction rules per project (regex + built-in detectors: email/phone/SSN/card) applied at ingest, irreversible; `capture_content=false` structure-only mode; region pinning (us/eu stacks); org export; erasure jobs by session_id/attribute (GDPR). On-prem: Helm with external PG/CH/Redis/S3 options; air-gap mode (no external calls; explain requires customer LLM endpoint); offline-verified license key (signed JWT: features, seats).

## 25. Security

Trace data is hostile input everywhere (UI §21.9, explain §19). Secrets: provider keys Fernet-encrypted (KMS in cloud), never returned after write, never logged, never in bundles (names only). Local server binds 127.0.0.1; `--host 0.0.0.0` warns + requires `--auth`. SQL parameterized everywhere; TQL compiles to parameters over whitelisted fields. CAS paths derived from digests only. Bundle signing (ed25519); sandbox refuses unsigned/tampered/expired; WRITE/EXTERNAL boundaries never re-execute without explicit `--live`. Socket guard default-on in sandbox. Supply chain: dependabot, pip-audit/npm audit, CodeQL; distroless non-root images. Cloud: TLS/HSTS, httpOnly SameSite=Lax cookies, CSRF tokens, per-org rate limits.

## 26. Performance Targets (acceptance criteria)

| Metric | Target |
|---|---|
| SDK emit overhead | <50 µs; zero caller-thread I/O |
| Record-mode overhead vs observe | ≤2× CPU, ≤ +5 ms p99 per boundary (COFR+CAS async) |
| SDK memory | ≤64 MiB observe; ≤256 MiB + rolling buffer record |
| Local ingest (SQLite) | ≥20k events/s batched |
| Trace detail API (500 spans) | <150 ms p95 local |
| Timeline/flame render (10k spans) | 60 fps; first paint <500 ms |
| TQL over 1M traces (CH) | <1 s p95 |
| Cloud gateway | 50k events/s/replica |
| Freeze (10k-event trace) | <60 s including closure check |
| Ledger load + harness attach | <5 s |
| Verify overhead vs plain run | <10% wall time |

## 27. Testing Strategy

1. **Schema/canonicalization:** every body type round-trips proto↔JSON↔store byte-stable; JCS + digest stability property tests (hypothesis); codegen drift check in CI.
2. **Golden bundles** (the canonical fixture): each `examples/` app runs against vcrpy cassettes → recorded ESB checked in; CI asserts event-sequence semantic equality (ids/ts ignored) AND `sandbox verify` passes. Golden bundles double as UI fixtures and `--demo` data. **The verify gate is never waived.**
3. **Nightly adapter canaries:** golden-bundle verification against framework `main` branches; failure files an issue same-day.
4. **Storage conformance:** one contract suite over all three backends (testcontainers).
5. **TQL:** grammar tests, §20 acceptance queries on all backends, parser fuzzing.
6. **RCA:** ≥3 fixtures per rule (positive/negative/edge) built by mutating golden bundles.
7. **Replay/sandbox:** divergence-injection suite (mutate a bundle, assert the right divergence + policy outcome); budget-abort; branch-divergence halt; edit-propagation convergence (no-op edit → zero downstream re-execution); COFR-miss policies.
8. **Redaction:** strict bundles scanned in CI — zero content bytes; standard-profile detector fixtures.
9. **UI:** vitest components; Playwright e2e (onboarding, list→timeline→freeze→replay→diff, share, score gating) on demo data; visual regression (both themes); XSS corpus in payload fixtures.
10. **Authz:** matrix tests, every route × role. **Load:** locust ingest, k6 API, nightly.

---

---

## Amendments — Cross-Model Review R2 (2026-07-02)

**A-R2.4 Explain egress control.** AI-explain sends trace content to an LLM
provider — that is data egress. Cloud/EE: (a) explain is DISABLED until an org
admin configures an approved provider endpoint; (b) permission `explain_external`
(default: member+, org-configurable) is required when the provider is external to
the deployment — viewers get explain only against in-deployment providers (e.g.
ollama on-prem); (c) explain compaction applies the project's redaction rules
before egress; (d) audit log already records questions — it additionally records
the provider endpoint used.
