# Multi-Agent Orchestration
## Conflict Resolution, Aggregate Limits, and Priority Queuing

**Author:** Smit Patel  
**Version:** 1.0

---

## Overview

When 10+ AI agents operate simultaneously on a merchant's payment infrastructure, new coordination problems emerge that don't exist in single-agent or human-initiated payment flows. This document addresses three: duplicate payment conflicts, aggregate spending control, and priority queuing under budget constraints.

---

## Problem 1: Duplicate Payment Conflicts

### Scenario
Two procurement agents independently discover the same supplier invoice and both attempt to pay it.

```
Agent proc_001 (Procurement Bot Alpha):
  → Discovers Invoice #INV-4421 from Manila Supplies Co
  → Initiates payout: $4,200 USDC to 0xManila...
  → Submits to execution engine

Agent proc_003 (Procurement Bot Gamma):
  → Discovers same Invoice #INV-4421 from Manila Supplies Co
  → Initiates payout: $4,200 USDC to 0xManila...
  → Submits to execution engine

Result without dedup: Supplier gets paid $8,400 instead of $4,200
```

### Solution: Payment Deduplication Layer

Every payment intent is checked against a dedup index before execution:

**Dedup key composition:**
```
dedup_key = hash(beneficiary_wallet + amount + currency + merchant_id + reference_id)
```

**Dedup window:** 24 hours (configurable per merchant)

**Flow:**
```
Agent submits payout
  │
  ▼
Dedup check: does this key exist in the last 24hrs?
  │
  ├── NO → Proceed to compliance screening
  │         Store dedup_key with payout_id and timestamp
  │
  └── YES → Check status of existing payout
              │
              ├── COMPLETED → Reject with DUPLICATE_PAYMENT error
              │                Return original payout_id for reference
              │
              ├── IN_PROGRESS → Reject with PAYMENT_IN_FLIGHT error
              │                  Return original payout_id
              │
              └── FAILED → Allow retry (same dedup_key, new payout_id)
```

**Agent notification:**
```json
{
  "error": "DUPLICATE_PAYMENT",
  "message": "A payment matching this beneficiary, amount, and reference was already completed.",
  "original_payout_id": "po_ABCD1234",
  "original_status": "COMPLETED",
  "original_settled_at": "2026-03-27T08:15:00Z"
}
```

### Edge Cases

| Scenario | Handling |
|---|---|
| Same beneficiary, different amounts | Not a duplicate — different dedup keys |
| Same beneficiary, same amount, different reference | Not a duplicate — reference_id differs |
| Same everything but 25 hours apart | Not a duplicate — outside dedup window |
| Agent retries after a FAILED payment | Allowed — failed payments don't block retries |
| Two agents, one has a $0.01 rounding difference | Different amounts → different keys → both proceed. Merchant should standardize invoice amounts upstream. |

---

## Problem 2: Aggregate Spending Control

### Scenario
Five procurement agents each have a $5,000 daily limit. Individually they're within policy. But collectively they spend $22,000 in 2 hours — more than the merchant's finance team expected.

### Solution: Pool-Level Aggregate Limits

In addition to per-agent limits, the spending policy engine enforces pool-level constraints:

```
Agent payment request
  │
  ▼
Per-agent checks:
  ├── Per-tx limit?          $4,200 < $5,000 ✓
  ├── Daily agent spend?     $4,200 + $800 prior = $5,000 (at limit)
  │
  ▼
Pool-level checks:
  ├── Pool daily spend?      $18,420 + $4,200 = $22,620
  │                          Pool daily limit: $25,000 ✓
  ├── Pool hourly velocity?  $8,400 in last hour
  │                          Hourly cap: $10,000 ✓
  ├── Corridor concentration? USD_PHP: $14,200 (56% of pool spend)
  │                           Max corridor share: 60% ✓
  │
  ▼
Master treasury check:
  ├── Master daily drawdown?  $34,218 + $4,200 = $38,418
  │                           Master daily limit: $50,000 ✓
  │
  ▼
APPROVED → Proceed to compliance
```

### Velocity Alerts

Beyond hard limits, the system monitors spending velocity and alerts the merchant:

| Alert | Trigger | Action |
|---|---|---|
| Hourly spike | Any pool exceeds 50% of daily budget in 1 hour | Slack/email alert to finance team |
| Concentration warning | Single corridor exceeds 70% of pool spend | Alert + optional auto-pause |
| Unusual timing | Payments outside normal business hours for the corridor | Flag for review |
| New beneficiary burst | Agent pays 5+ new beneficiaries in 1 hour | Enhanced monitoring |

---

## Problem 3: Priority Queuing Under Budget Constraints

### Scenario
It's 4 PM. The procurement pool has $3,000 remaining for the day. Three agents submit payouts simultaneously:
- Agent 1: $2,500 (urgent supplier — production depends on it)
- Agent 2: $1,800 (routine restock)
- Agent 3: $800 (low-priority samples order)

Only $3,000 available. How do you decide?

### Solution: Priority-Based Payment Queue

Each payment has a priority score calculated from:

```
priority_score = base_priority × urgency_multiplier × amount_weight

Where:
  base_priority:
    CRITICAL = 100  (production-blocking)
    HIGH     = 75   (time-sensitive)
    NORMAL   = 50   (routine)
    LOW      = 25   (deferrable)

  urgency_multiplier:
    Due today        = 2.0
    Due within 3 days = 1.5
    Due within 7 days = 1.0
    No deadline       = 0.5

  amount_weight:
    Small (<$500)     = 1.2  (favor clearing small payments)
    Medium ($500-5K)   = 1.0
    Large (>$5K)       = 0.8  (large payments may need human review anyway)
```

### Queue Resolution

```
Available budget: $3,000

Payment queue (sorted by priority_score):
  1. Agent 1: $2,500 (score: 100 × 2.0 × 1.0 = 200) → APPROVED ($500 remaining)
  2. Agent 3: $800   (score: 25 × 0.5 × 1.2 = 15)   → APPROVED ($0 remaining... 
                                                          wait, $500 < $800)
  3. Agent 2: $1,800 (score: 50 × 1.5 × 1.0 = 75)    → QUEUED (insufficient budget)

Revised resolution:
  1. Agent 1: $2,500 → APPROVED ($500 remaining)
  2. Agent 3: $800   → QUEUED (insufficient — $500 remaining)
  3. Agent 2: $1,800 → QUEUED (insufficient)

  Agent 3 and Agent 2 queued for next budget cycle (midnight reset)
  or auto-approved if auto-top-up triggers
```

### Merchant Controls

| Control | Description |
|---|---|
| Override queue | Finance team can manually approve a queued payment, bypassing budget limits |
| Defer vs reject | Merchant chooses whether budget-exceeded payments are queued (retried tomorrow) or rejected |
| Priority rules | Merchant defines which agent types get which base priority |
| Emergency override | Designated agent (e.g., "Payroll Bot") can exceed pool limits with instant human notification |

---

## Multi-Agent Coordination API

```
GET  /v1/agents/pools/{pool_id}/status
  → Returns: total budget, spent, remaining, per-agent breakdown, queue depth

GET  /v1/agents/pools/{pool_id}/queue
  → Returns: queued payments sorted by priority, estimated approval time

POST /v1/agents/pools/{pool_id}/queue/{payout_id}/approve
  → Manual override: approve a queued payment

POST /v1/agents/pools/{pool_id}/queue/{payout_id}/reject
  → Reject a queued payment, notify agent

GET  /v1/agents/conflicts
  → Returns: recent duplicate detections, near-duplicates, and conflict resolutions

POST /v1/agents/{agent_id}/priority
  → Override an agent's base priority level
```

---

## Observability

### Dashboard: Multi-Agent Operations View

The merchant's operations dashboard shows:

- **Live agent map**: Which agents are active, their current balance, last payment time
- **Conflict log**: Duplicate detections with resolution (blocked vs allowed)
- **Queue visualization**: Pending payments by priority, estimated clear time
- **Spending heatmap**: Which corridors are getting the most agent traffic, by hour
- **Anomaly timeline**: Flagged velocity spikes, unusual patterns, policy breaches

### Metrics

| Metric | Target |
|---|---|
| Duplicate detection rate | >99% (no double payments) |
| Queue resolution time | <4 hours for normal priority |
| False positive conflicts | <2% (legitimate different payments incorrectly flagged) |
| Pool budget utilization | 80-95% (too low = over-budgeted, too high = agents constrained) |
