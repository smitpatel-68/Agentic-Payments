# Know Your Agent (KYA) — Compliance Framework
## Agent Identity, Authorization Chains, and Regulatory Audit Trails

**Author:** Smit Patel  
**Version:** 1.0

---

## Why KYA Matters

Traditional payments run on KYC — Know Your Customer. When a human initiates a wire transfer, the bank knows who they are, where the money came from, and where it's going. When an AI agent initiates a payout, regulators will ask the same questions — but about the agent:

1. **Who is this agent?** (Identity)
2. **Who authorized it to spend?** (Delegation)
3. **What are its limits?** (Controls)
4. **Who is liable if it commits fraud?** (Accountability)

Skyfire's KYA protocol (launched 2025) is the first production standard addressing these questions. This document designs how Tazapay would implement KYA for cross-border payouts, extending it with compliance requirements specific to multi-jurisdiction money movement.

---

## Agent Identity Model

### Identity Hierarchy

```
Human Principal (KYC-verified)
  └── Enterprise Account (KYB-verified)
       └── Agent Pool (department-level authorization)
            └── Individual Agent (KYA-verified)
                 └── Agent Sessions (time-limited, scope-limited)
```

### KYA Token Structure

Every agent payment carries a signed JWT containing:

```json
{
  "header": {
    "alg": "ES256",
    "typ": "JWT",
    "kid": "tazapay-kya-key-001"
  },
  "payload": {
    "agent_id": "agent_proc_001",
    "agent_name": "ProcurementBot-Alpha",
    "agent_type": "procurement",
    "agent_version": "2.1.0",
    
    "principal": {
      "type": "enterprise",
      "entity_id": "merch_globalmarket",
      "entity_name": "GlobalMarketplace Inc.",
      "kyb_status": "VERIFIED",
      "kyb_verified_at": "2025-11-15T00:00:00Z",
      "jurisdiction": "US"
    },
    
    "delegator": {
      "human_id": "user_cfo_jane",
      "human_name": "Jane Chen",
      "role": "CFO",
      "delegated_at": "2026-03-01T00:00:00Z",
      "delegation_scope": "procurement_payments"
    },
    
    "capabilities": {
      "max_single_payment_usd": 5000,
      "daily_limit_usd": 15000,
      "allowed_corridors": ["USD_INR", "USD_PHP", "USD_VND"],
      "allowed_payment_types": ["supplier_payment", "contractor_fee"],
      "blocked_beneficiary_patterns": ["0xSanctioned*"]
    },
    
    "session": {
      "session_id": "sess_abc123",
      "created_at": "2026-03-27T08:00:00Z",
      "expires_at": "2026-03-27T20:00:00Z",
      "protocol": "mpp"
    },
    
    "iat": 1711526400,
    "exp": 1711569600,
    "iss": "tazapay.com",
    "aud": "tazapay-payment-api"
  }
}
```

### Identity Verification Levels

| Level | Requirements | Max Daily Spend | Use Cases |
|---|---|---|---|
| Level 0 — Unverified | Agent wallet address only | $100/day | Testing, micro-payouts |
| Level 1 — Basic | Agent + principal enterprise (KYB light) | $5,000/day | Small business agents |
| Level 2 — Standard | Agent + KYB + human delegator identified | $50,000/day | Enterprise procurement |
| Level 3 — Full | Agent + KYB + delegator + SOC2 attestation of agent platform | $500,000/day | Large enterprise, regulated industries |

---

## Delegation Chain

### The Accountability Problem

When Agent proc_001 pays $4,200 to a wallet that turns out to be sanctioned, who is responsible?

**Answer: The delegation chain determines liability.**

```
Jane Chen (CFO, GlobalMarketplace Inc.)
  ↓ delegated spending authority to
Agent Pool: Procurement (5 agents, $80K/month budget)
  ↓ which includes
Agent proc_001 (ProcurementBot-Alpha)
  ↓ which initiated
Payout po_XYZ ($4,200 USDC to 0xSanctioned...)
  ↓ which was
BLOCKED by compliance engine (sanctions hit)
```

**Liability chain:** Jane Chen → GlobalMarketplace Inc. → Tazapay (as regulated payment provider)

### Delegation API

```
POST /v1/agents/delegate
{
  "delegator": {
    "human_id": "user_cfo_jane",
    "authentication": "oauth2_token",
    "mfa_verified": true
  },
  "delegate_to": {
    "agent_id": "agent_proc_001",
    "agent_pool": "procurement"
  },
  "scope": {
    "payment_types": ["supplier_payment"],
    "corridors": ["USD_INR", "USD_PHP"],
    "max_single_payment": 5000,
    "daily_limit": 15000,
    "valid_from": "2026-03-01T00:00:00Z",
    "valid_until": "2026-06-01T00:00:00Z"
  },
  "requires_human_approval_above": 3000,
  "revocable": true
}
```

**Response:**
```json
{
  "delegation_id": "del_001",
  "kya_token": "eyJhbGciOiJFUzI1NiIs...",
  "status": "ACTIVE",
  "audit_trail_url": "/v1/agents/delegations/del_001/audit"
}
```

### Delegation Revocation

A human can revoke agent authorization at any time:

```
POST /v1/agents/delegate/del_001/revoke
{
  "reason": "Agent spending anomaly detected",
  "revoked_by": "user_cfo_jane",
  "effective": "immediate"
}
```

**Effect:** All in-flight payments from this agent are held. No new payments accepted. Agent receives `AUTHORIZATION_REVOKED` error on next payment attempt.

---

## Regulatory Compliance Layer

### How KYA Maps to Existing Regulations

| Regulation | KYC Requirement | KYA Equivalent |
|---|---|---|
| FATF Rec. 16 (Travel Rule) | Identify originator and beneficiary | KYA token includes principal entity + human delegator |
| MiCA (EU) | VASP must identify the person initiating transfer | Delegation chain proves human authorization |
| MAS (Singapore) | Customer due diligence | Enterprise KYB + delegator identity |
| GENIUS Act (US) | Stablecoin issuer/user identification | Principal enterprise + agent identity in JWT |
| FINTRAC (Canada) | Large value transaction reporting | Agent payment audit trail with delegation proof |

### Compliance Audit Log

Every agent-initiated payment generates an immutable audit record:

```json
{
  "audit_id": "aud_789",
  "payout_id": "po_XYZ",
  "timestamp": "2026-03-27T10:22:33Z",
  
  "agent_identity": {
    "agent_id": "agent_proc_001",
    "kya_token_hash": "sha256:abc123...",
    "kya_level": 2,
    "kya_verified_at": "2026-03-27T08:00:00Z"
  },
  
  "delegation_chain": [
    {
      "level": "human",
      "identity": "Jane Chen, CFO",
      "entity": "GlobalMarketplace Inc.",
      "kyb_id": "kyb_merch_globalmarket",
      "delegated_at": "2026-03-01T00:00:00Z"
    },
    {
      "level": "pool",
      "name": "Procurement",
      "budget_at_time": 61580,
      "daily_remaining": 10800
    },
    {
      "level": "agent",
      "agent_id": "agent_proc_001",
      "session_id": "sess_abc123",
      "balance_at_time": 11800
    }
  ],
  
  "payment": {
    "amount_usd": 4200,
    "currency": "USDC",
    "beneficiary": "Manila Supplies Co",
    "corridor": "USD_PHP",
    "network": "polygon"
  },
  
  "compliance_decisions": {
    "sanctions": "PASS",
    "kyt_score": 8,
    "kyt_verdict": "LOW",
    "travel_rule": "ENHANCED_MONITORING",
    "spending_policy": "WITHIN_LIMITS",
    "dedup_check": "NO_CONFLICT"
  },
  
  "outcome": "COMPLETED",
  "settled_at": "2026-03-27T10:24:15Z"
}
```

**Retention:** 7 years (matches FATF and MiCA requirements)

---

## Agent Fraud Detection

### Patterns That Indicate Agent Compromise or Misuse

| Pattern | Description | Detection | Response |
|---|---|---|---|
| Rapid beneficiary rotation | Agent pays 10+ new beneficiaries in 1 hour | Velocity counter per agent | Auto-pause + alert |
| Just-under-threshold payments | Repeated payments of $2,950 (just below $3K approval threshold) | Structuring detector | Flag for compliance review |
| Off-hours activity | Payments at 3 AM in the agent's principal timezone | Time-based anomaly | Alert + optional auto-block |
| Corridor drift | Agent assigned to PHP/INR suddenly pays to NGN/BRL | Corridor mismatch detector | Block + human review |
| Session hijack indicators | Sudden change in payment patterns mid-session | Behavioral baseline comparison | Suspend session + alert |

### Incident Response

When fraud is detected:

1. **Immediate:** Suspend the agent's KYA token. All in-flight payments held.
2. **Within 15 minutes:** Alert the human delegator via SMS/email with details.
3. **Within 1 hour:** Compliance team reviews the audit trail.
4. **Within 24 hours:** File SAR (Suspicious Activity Report) if warranted.
5. **Within 48 hours:** Produce incident report for merchant with root cause analysis.

---

## Integration with Skyfire KYA

Tazapay's KYA implementation is designed to be interoperable with Skyfire's open KYA protocol:

| Skyfire KYA Feature | Tazapay Implementation |
|---|---|
| JWT-based identity tokens | Compatible — Tazapay validates Skyfire KYA JWTs |
| OAuth2/OIDC compatibility | Tazapay's agent auth uses standard OAuth2 flows |
| KYAPay protocol | Tazapay accepts KYAPay payment credentials for off-ramp |
| Agent reputation tracking | Tazapay builds internal agent reputation from payment history |

**Interoperability scenario:** An agent verified by Skyfire's KYA wants to make a cross-border payout through Tazapay. The agent presents its Skyfire KYA token. Tazapay validates the JWT signature against Skyfire's JWKS endpoint, extracts the principal identity, maps it to an internal KYA level, and proceeds with the payout — applying its own compliance screening on top of Skyfire's identity verification.

This means agents don't need separate onboarding for Tazapay if they're already Skyfire-verified. Reduces friction, increases adoption.
