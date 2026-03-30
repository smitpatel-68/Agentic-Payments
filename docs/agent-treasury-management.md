# Agent Treasury Management
## Multi-Agent Budget Allocation, Funding, and FX Hedging

**Author:** Smit Patel  
**Version:** 1.0

---

## Overview

When an enterprise deploys 10-50 AI agents that spend money autonomously, the finance team needs a treasury layer that answers: How much can each agent spend? Where does the money come from? How do we prevent overspend? How do we hedge FX exposure across agents?

This document designs the treasury management system for Tazapay's agent wallet infrastructure.

---

## Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│                    AGENT TREASURY MANAGEMENT                         │
│                                                                      │
│  ┌─────────────────────────────────────────────────────────────┐    │
│  │                   MERCHANT TREASURY ACCOUNT                  │    │
│  │  Master balance: $250,000 USDC                               │    │
│  │  Funding source: Bank wire / Stablecoin deposit / Card       │    │
│  └─────────────────────────────────────────────────────────────┘    │
│                              │                                       │
│                     Budget Allocation Engine                         │
│                              │                                       │
│         ┌────────────────────┼────────────────────┐                 │
│         ▼                    ▼                    ▼                  │
│  ┌─────────────┐     ┌─────────────┐     ┌─────────────┐          │
│  │ Agent Pool   │     │ Agent Pool   │     │ Agent Pool   │          │
│  │ Procurement  │     │ Payroll      │     │ Expenses     │          │
│  │              │     │              │     │              │          │
│  │ Budget: $80K │     │ Budget: $120K│     │ Budget: $50K │          │
│  │ Agents: 5    │     │ Agents: 3    │     │ Agents: 2    │          │
│  └──────┬──────┘     └──────┬──────┘     └──────┬──────┘          │
│         │                    │                    │                  │
│    ┌────┴────┐         ┌────┴────┐         ┌────┴────┐             │
│    │Agent 1-5│         │Agent 6-8│         │Agent 9-10│            │
│    │$16K each│         │$40K each│         │$25K each │            │
│    └─────────┘         └─────────┘         └─────────┘             │
│                                                                      │
│  ┌─────────────────────────────────────────────────────────────┐    │
│  │                   REAL-TIME MONITORING                        │    │
│  │  • Per-agent balance tracking                                │    │
│  │  • Auto-top-up triggers                                      │    │
│  │  • FX exposure aggregation                                   │    │
│  │  • Daily treasury report                                     │    │
│  └─────────────────────────────────────────────────────────────┘    │
└─────────────────────────────────────────────────────────────────────┘
```

---

## Budget Allocation Model

### Hierarchy

```
Merchant Treasury Account (master)
  └── Agent Pool (department/function level)
       └── Individual Agent Wallet (per-agent)
```

### Allocation Rules

| Parameter | Description | Example |
|---|---|---|
| Pool budget | Total budget allocated to a group of agents | Procurement pool: $80,000/month |
| Per-agent limit | Maximum an individual agent can hold | $16,000 per procurement agent |
| Daily spend cap | Maximum an agent can spend in 24 hours | $5,000/day |
| Per-transaction limit | Maximum single payment | $3,000/tx |
| Corridor allocation | Budget earmarked for specific corridors | $30,000 for USD→PHP, $20,000 for USD→INR |

### API

```
POST /v1/treasury/pools
{
  "name": "Procurement",
  "monthly_budget_usd": 80000,
  "agent_count": 5,
  "per_agent_daily_limit": 5000,
  "per_agent_tx_limit": 3000,
  "allowed_corridors": ["USD_INR", "USD_PHP", "USD_VND"],
  "auto_topup": {
    "enabled": true,
    "trigger_balance_pct": 20,
    "topup_amount_usd": 10000,
    "funding_source": "master_treasury"
  }
}
```

---

## Auto-Top-Up System

When an agent wallet's balance drops below a threshold, the system automatically replenishes from the pool or master treasury.

### Trigger Logic

```
Every 5 minutes:
  For each agent wallet:
    current_balance = get_balance(agent_id)
    trigger_threshold = daily_limit * 0.20  (20% of daily cap)
    
    IF current_balance < trigger_threshold:
      top_up_amount = daily_limit - current_balance
      
      IF pool_balance >= top_up_amount:
        transfer(pool → agent, top_up_amount)
        log("Auto top-up: agent {id}, +${amount}")
      ELSE:
        IF master_auto_topup_enabled:
          transfer(master → pool, pool_topup_amount)
          transfer(pool → agent, top_up_amount)
        ELSE:
          alert("Pool {name} insufficient. Agent {id} may exhaust funds.")
```

### Guardrails

- Maximum auto-top-up frequency: 3 times per day per agent
- Top-up requires pool balance > 0 (never draws master below zero)
- All top-ups logged with timestamp, source, amount, and trigger reason
- Merchant can disable auto-top-up per pool or per agent

---

## FX Exposure Management

When agents pay across multiple corridors, the merchant accumulates FX exposure. The treasury layer aggregates this and provides hedging tools.

### Real-Time Exposure Tracking

```json
{
  "merchant_id": "merch_globalmarket",
  "timestamp": "2026-03-27T10:00:00Z",
  "total_exposure_usd": 45200,
  "by_corridor": {
    "USD_INR": { "pending_usd": 18000, "fx_rate_at_initiation": 83.42, "current_rate": 83.55, "unrealized_pnl_usd": -28.10 },
    "USD_PHP": { "pending_usd": 12000, "fx_rate_at_initiation": 55.80, "current_rate": 55.72, "unrealized_pnl_usd": 17.20 },
    "USD_VND": { "pending_usd": 15200, "fx_rate_at_initiation": 24850, "current_rate": 24870, "unrealized_pnl_usd": -12.23 }
  },
  "hedging": {
    "strategy": "natural_netting",
    "netted_exposure_usd": 32100,
    "unhedged_usd": 13100
  }
}
```

### Hedging Strategies

| Strategy | How it works | When to use |
|---|---|---|
| Natural netting | Offset INR payouts against INR collections within Tazapay | Merchants who both collect and pay in the same currency |
| Forward lock | Lock FX rate at payout initiation for execution within 24hrs | Large payouts where FX movement matters |
| Corridor caps | Set maximum daily exposure per corridor | Risk-averse merchants with volatile corridors |

---

## Daily Treasury Report

Auto-generated at end of each business day:

```
═══════════════════════════════════════════════════════
  DAILY TREASURY REPORT — GlobalMarketplace Inc.
  Date: 2026-03-27
═══════════════════════════════════════════════════════

  MASTER BALANCE
  Opening:          $250,000.00
  Total agent spend: -$34,218.50
  Auto top-ups:      $0 (no pool exhaustions)
  Closing:           $215,781.50

  AGENT ACTIVITY
  Total payouts:     147
  Completed:         144 (97.9%)
  Blocked:           2 (compliance)
  Pending approval:  1 (exceeded $3K threshold)

  BY POOL
  Procurement (5 agents):  $18,420.00 across 82 payouts
  Payroll (3 agents):      $12,650.00 across 45 payouts
  Expenses (2 agents):     $3,148.50  across 20 payouts

  TOP CORRIDORS
  1. USD → PHP:  $14,200 (41 payouts, avg $346)
  2. USD → INR:  $11,800 (52 payouts, avg $227)
  3. USD → VND:  $8,218  (34 payouts, avg $242)

  FX EXPOSURE
  Total unrealized P&L:  -$23.13
  Largest exposure:      USD_INR ($18,000 pending)

  COMPLIANCE
  Sanctions blocks:      1 (beneficiary flagged)
  Travel Rule triggered: 8 (all cleared)
  KYT flags:             1 (medium risk, under review)

  ALERTS
  ⚠ Agent proc_003 approaching daily limit (87% used)
  ⚠ USD_VND corridor FX moved 0.3% since morning
═══════════════════════════════════════════════════════
```

---

## Integration with Spending Policy Engine

The treasury layer feeds into the spending policy engine (see `docs/multi-agent-orchestration.md`):

- Budget exhaustion → agent payments blocked until top-up
- Pool-level limits prevent any single department from draining the master treasury
- Corridor allocations prevent over-concentration in volatile markets
- FX alerts trigger human review for large pending payouts in moving corridors
