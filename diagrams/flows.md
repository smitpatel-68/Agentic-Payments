# Agent Flow Diagrams

All diagrams below are written in [Mermaid](https://mermaid.js.org/) format.  
Render them at [mermaid.live](https://mermaid.live) or in any GitHub markdown preview.

---

## 1. Happy Path — Automated Payout

```mermaid
sequenceDiagram
    participant M as Merchant System
    participant API as Agentic Payments API
    participant C as Compliance Engine
    participant A as Agent Orchestrator
    participant G as Gas Oracle
    participant R as Rail (e.g. USDC/Polygon)
    participant L as Ledger / Reconciliation

    M->>API: POST /v1/agent/payments (payment intent)
    API-->>M: 202 Accepted {payment_intent_id}

    API->>C: Screen beneficiary (sanctions + AML)
    C-->>API: LOW_RISK ✓

    API->>G: Get current gas prices
    G-->>API: Polygon: 180 gwei ✓

    API->>A: Evaluate rail selection
    Note over A: Amount: $4,200 | SLA: 4hrs | Dest: PH
    Note over A: → Selected: USDC/Polygon
    A-->>API: Rail decision + rationale

    API->>R: Submit transaction (USDC, Polygon)
    R-->>API: tx_hash: 0xabc123...

    loop Poll for confirmation
        API->>R: Check tx status
        R-->>API: 1 confirmation... 2... 3 ✓
    end

    API->>L: Record settlement
    Note over L: Rail: Polygon | Fee: $0.12 | FX: 1.00 | Settled: T+2min

    API->>M: Webhook: COMPLETED
    Note over M: {tx_hash, fee, settled_at, rail_used}
```

---

## 2. Retry Flow — Rail Failure

```mermaid
flowchart TD
    A[Payment Intent Submitted] --> B[Compliance Check]
    B -->|PASS| C[Agent Selects Rail: USDC/Polygon]
    C --> D[Submit to Polygon]
    D -->|Success| E[Monitor Confirmations]
    E -->|3 Confirmations| F[Reconcile & Notify ✓]

    D -->|Failure: Network congestion| G[Wait 30s — Retry Attempt 2]
    G --> H[Retry: USDC/Polygon]
    H -->|Success| E
    H -->|Failure| I[Wait 2min — Switch Rail]
    I --> J[Fallback: USDT/Tron]
    J -->|Success| K[Reconcile with rail switch note]
    J -->|Failure| L[Dead Letter Queue]
    L --> M[Alert: Ops team + Merchant webhook]
    M --> N[Manual Resolution within 2hrs SLA]
```

---

## 3. Compliance Escalation Flow

```mermaid
flowchart TD
    A[Payment Intent] --> B{Sanctions Check}
    B -->|HIT| C[HARD BLOCK]
    C --> D[Compliance Alert — Immediate]
    C --> E[Merchant Webhook: BLOCKED]

    B -->|CLEAR| F{AML Score}
    F -->|HIGH RISK > 75| G[Block + Compliance Queue]
    G --> H[Compliance Review — 15min SLA]
    H -->|Rejected| E
    H -->|Approved| K[Proceed to Agent]

    F -->|MEDIUM 40-75| I[Flag + Delayed Execution]
    I --> J[Compliance Review — 4hr SLA]
    J -->|Rejected| E
    J -->|Approved| K

    F -->|LOW < 40| K[Proceed to Agent ✓]
    K --> L[Rail Selection + Execution]
```

---

## 4. System Architecture Overview

```mermaid
graph TB
    subgraph Merchant Layer
        ME[Merchant ERP / Platform]
        MH[Merchant Webhook Handler]
    end

    subgraph Agentic Payments Platform
        API[API Gateway]
        CE[Compliance Engine]
        AG[Agent Orchestrator]
        GO[Gas Oracle]
        EX[Execution Engine]
        RL[Retry Manager]
        RC[Reconciliation Engine]
        LE[Canonical Ledger]
    end

    subgraph Payment Rails
        SW[SWIFT MT103]
        SE[SEPA CT]
        UP[USDC - Polygon]
        UE[USDC - Ethereum]
        UT[USDT - Tron]
    end

    subgraph Compliance Services
        CH[Chainalysis KYT]
        OF[OFAC Sanctions API]
        IN[Internal AML Rules]
    end

    ME -->|POST /v1/agent/payments| API
    API --> CE
    CE --> CH
    CE --> OF
    CE --> IN
    CE -->|Cleared| AG
    AG --> GO
    AG -->|Rail Decision| EX
    EX --> SW
    EX --> SE
    EX --> UP
    EX --> UE
    EX --> UT
    EX -->|On failure| RL
    RL -->|Retry/Fallback| EX
    EX -->|Confirmed| RC
    RC --> LE
    RC -->|Webhook| MH
```
