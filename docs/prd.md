# Product Requirements Document
## Agentic Payments — Autonomous Payment Orchestration

**Version:** 1.0  
**Status:** Draft → Review  
**Author:** Smit Patel, Product  
**Last Updated:** Q1 2025

---

## 1. Background & Motivation

Cross-border B2B payments today require significant manual coordination. Finance and operations teams must:
- Decide which payment rail to use for each transaction
- Monitor for failures and manually retry
- Reconcile across multiple platforms (bank portals, crypto dashboards, ERPs)

As stablecoin payment rails mature and AI orchestration becomes viable, we have an opportunity to automate this entire workflow — creating a "set-and-forget" payment system for enterprise customers.

---

## 2. Goals

### Primary Goals
- **Automate rail selection** — eliminate manual decision-making for 80%+ of transactions
- **Reduce settlement time** — from 2+ days to under 6 hours for standard payouts
- **Increase STP rate** — straight-through processing from ~60% to 85%+

### Non-Goals (v1)
- Real-time retail consumer payments
- Full autonomous treasury management
- On-chain DeFi yield strategies

---

## 3. User Stories

### Enterprise Finance Team
> "As a finance manager, I want payouts to go out automatically when invoices are due, so I don't have to manually trigger each one."

> "As a CFO, I want the system to choose the cheapest rail without sacrificing settlement certainty, so I can reduce our payment operations cost."

### Operations Team
> "As an ops analyst, I want to be notified only when a payment needs human review, not for every routine transaction."

### Developer / Platform Integrator
> "As a developer, I want a single API endpoint to submit a payment intent and let the agent handle routing — I don't want to build rail-specific logic."

---

## 4. Functional Requirements

### 4.1 Trigger Engine
- Accept payment intents via API or schedule (cron-based, event-based)
- Support triggers: invoice due date, liquidity threshold breach, FX rate window, manual override
- Idempotency keys required on all submissions

### 4.2 Agent Decision Layer
- Evaluate: destination country, amount, currency, speed SLA, cost cap
- Select rail from: SWIFT, SEPA, USDC/Polygon, USDC/Ethereum, USDT/Tron
- Apply merchant-level preferences and overrides
- Log decision rationale for every transaction (auditable)

### 4.3 Compliance Guardrails (Pre-Execution)
- Screen beneficiary against OFAC, UN, EU sanctions lists
- Run AML risk scoring on wallet addresses (Chainalysis KYT for crypto)
- Block high-risk; flag medium-risk for review; auto-approve low-risk
- Store compliance decision + timestamp per transaction

### 4.4 Execution Engine
- Submit to selected rail
- Poll for confirmation (blockchain: 3 confirmations; SWIFT: ACK message)
- Retry logic: exponential backoff, max 3 retries, alternate rail on 3rd failure
- Dead-letter queue for unresolvable failures

### 4.5 Reconciliation
- Match confirmed transactions to payment intents
- Update canonical ledger with: rail used, fees, FX rate at execution, settlement timestamp
- Push webhook to merchant on final status
- Generate daily reconciliation report

---

## 5. Non-Functional Requirements

| Requirement | Target |
|---|---|
| API response time (intent submission) | <300ms p99 |
| Agent decision latency | <2s |
| System uptime | 99.95% |
| Compliance screening latency | <5s |
| Audit log retention | 7 years |

---

## 6. Success Metrics

### North Star
- **Straight-Through Processing (STP) Rate** — % of payments that complete without human intervention

### Supporting Metrics
- Avg settlement time by rail
- Ops escalations per 1000 transactions
- Cost per transaction (blended, across rails)
- Compliance screening false positive rate
- API error rate / retry rate

---

## 7. Risks & Mitigations

| Risk | Likelihood | Mitigation |
|---|---|---|
| Agent selects wrong rail (cost/speed tradeoff) | Medium | Merchant can override; agent logs rationale; feedback loop to retrain rules |
| Stablecoin depeg event | Low | Monitor peg health; fallback to fiat if USDC/USDT deviates >0.5% |
| Sanctions list latency | Low | Cache lists with 4hr refresh; hard-block on cache miss |
| Gas spike makes crypto more expensive than SWIFT | Medium | Real-time gas oracle integration; threshold-based rail switch |

---

## 8. Launch Plan

### Phase 1 — Closed Beta (Week 1–6)
- 3 enterprise merchants, fiat rails only (SWIFT + SEPA)
- Manual compliance review for all transactions
- Focus: validate agent decision logic + API integration

### Phase 2 — Stablecoin Expansion (Week 7–14)
- Enable USDC/Polygon for qualifying merchants
- Automated compliance screening live
- Retry logic + dead-letter queue

### Phase 3 — GA (Week 15+)
- All rails live
- Self-serve merchant configuration
- Dashboard + reconciliation reports
