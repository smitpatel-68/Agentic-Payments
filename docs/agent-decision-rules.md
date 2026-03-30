# Agent Decision Rules
## Rail Selection, Escalation & Retry Logic

---

## Rail Selection Matrix

The agent evaluates every payment intent against the following priority matrix:

```
INPUT: Payment Intent
  ├── amount (USD equivalent)
  ├── destination_country
  ├── required_settlement_sla (hours)
  ├── merchant_cost_cap (USD)
  └── merchant_rail_preferences (optional override)

DECISION TREE:
───────────────────────────────────────────────────
1. Is destination sanctioned country?
   → YES: BLOCK. Escalate to compliance.
   → NO: Continue ↓

2. Does beneficiary wallet/account pass AML screen?
   → HIGH RISK: BLOCK. Escalate to compliance.
   → MEDIUM RISK: FLAG. Queue for manual review.
   → LOW RISK: Continue ↓

3. Is amount > $500,000 USD?
   → YES: Require human approval before execution.
   → NO: Continue ↓

4. Is destination a weak-banking-rail market?
   (SEA: PH, ID, VN | LatAm: MX, CO, PE | Africa: NG, KE)
   → YES: Default to USDC/Polygon unless merchant override.
   → NO: Continue ↓

5. What is required_settlement_sla?
   → < 2 hours:  USDC/Polygon (fastest, ~2min finality)
   → 2–12 hours: USDT/Tron OR SEPA Instant
   → 12–48 hours: SWIFT MT103
   → > 48 hours:  Scheduled SWIFT (cheapest)

6. What is the amount?
   → < $500:      USDT/Tron (near-zero fees ~$0.10)
   → $500–$10K:   USDC/Polygon OR SEPA
   → $10K–$50K:   SEPA OR USDC/Ethereum
   → > $50K:      SWIFT (settlement certainty + compliance trail)

7. What is current gas price (crypto rails)?
   → If Ethereum gas > 80 gwei: prefer Polygon or Tron
   → If Polygon gas > 500 gwei: fall back to Tron
   → Gas oracle checked in real-time at decision time

OUTPUT: Selected rail + rationale string (logged to audit trail)
```

---

## Escalation Triggers

| Trigger | Action | Team Notified |
|---|---|---|
| Sanctions hit | Hard block, no retry | Compliance (immediate) |
| AML score HIGH | Block, queue review | Compliance (15min SLA) |
| AML score MEDIUM | Flag, delayed execution | Compliance (4hr SLA) |
| Amount > $500K | Pause, require approval | Finance + Compliance |
| New beneficiary wallet (first transaction) | Manual verification step | Ops |
| 3 consecutive rail failures | Dead-letter, notify | Ops + Engineering |
| Stablecoin peg deviation > 0.5% | Fallback to fiat | Auto (no human needed) |

---

## Retry Logic

```
Attempt 1: Submit to selected rail
  ├── SUCCESS → Proceed to reconciliation
  └── FAILURE →
        Wait: 30 seconds (exponential backoff)
        
Attempt 2: Retry same rail
  ├── SUCCESS → Proceed to reconciliation
  └── FAILURE →
        Wait: 2 minutes
        
Attempt 3: Switch to fallback rail
  Rail fallback map:
    USDC/Polygon → USDT/Tron
    USDT/Tron    → USDC/Polygon
    SEPA         → SWIFT
    SWIFT        → Flag for ops (no auto-fallback)
    
  ├── SUCCESS → Proceed (log rail switch for audit)
  └── FAILURE → Dead-letter queue
                 Alert: ops@company + merchant webhook
                 SLA: ops response within 2 hours
```

---

## Decision Audit Log Format

Every agent decision is logged immutably:

```json
{
  "payment_intent_id": "pi_01HXYZ...",
  "decision_timestamp": "2025-03-15T10:22:33Z",
  "input": {
    "amount_usd": 4200.00,
    "destination_country": "PH",
    "sla_hours": 4,
    "merchant_id": "merch_abc123"
  },
  "compliance": {
    "sanctions_check": "PASS",
    "aml_score": 12,
    "aml_verdict": "LOW_RISK"
  },
  "rail_selected": "USDC_POLYGON",
  "rationale": "Destination PH classified as weak-banking market. SLA 4hrs satisfied by Polygon finality (~2min). Amount $4,200 within Polygon cost-efficiency range. Gas at 180 gwei (within threshold).",
  "fallback_rail": "USDT_TRON",
  "agent_version": "v1.2.0"
}
```
