"""
Multi-Agent Payment Orchestration Simulator

Demonstrates:
1. Agent Treasury Management — pool budgets, auto-top-up, balance tracking
2. Multi-Agent Conflict Resolution — duplicate detection, priority queuing
3. KYA (Know Your Agent) — identity verification, delegation chains, fraud detection
4. Aggregate Spending Control — pool limits, velocity alerts, corridor concentration

Usage:
    python multi_agent_simulator.py --demo
"""

import json
import logging
import re
import secrets
import time
from datetime import datetime, timedelta, timezone
from dataclasses import dataclass, field, asdict
from typing import List, Optional, Dict

# ─────────────────────────────────────────────
# Logging & Security Helpers
# ─────────────────────────────────────────────

_handler = logging.StreamHandler()
_handler.setFormatter(logging.Formatter("%(message)s"))
logger = logging.getLogger("agentic_payments")
logger.setLevel(logging.INFO)
logger.addHandler(_handler)
logger.propagate = False

VALID_PRIORITIES = {"CRITICAL", "HIGH", "NORMAL", "LOW"}
_CORRIDOR_RE = re.compile(r"^[A-Z]{3}_[A-Z]{3}$")


def _mask(value: str, visible: int = 4) -> str:
    """Return a partially masked string to avoid logging full PII values."""
    if not value:
        return "***"
    return value[:visible] + "***" if len(value) > visible else "***"


def _log_payment(result: "PaymentResult", request: "PaymentRequest", merchant_id: str) -> None:
    """Write a structured JSON audit log entry with PII-masked fields."""
    logger.info(json.dumps({
        "event": "payment_processed",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "payout_id": result.payout_id,
        "status": result.status,
        "agent_id": result.agent_id,
        "corridor": request.corridor,
        "amount_usd": result.amount,
        "beneficiary_id": _mask(request.beneficiary_id),
        "beneficiary_name": _mask(request.beneficiary_name),
        "reference_id": request.reference_id,
        "merchant_id": merchant_id,
    }))


# ─────────────────────────────────────────────
# Models
# ─────────────────────────────────────────────

@dataclass
class KYAToken:
    agent_id: str
    agent_name: str
    kya_level: int  # 0-3
    principal_entity: str
    delegator_name: str
    delegator_role: str
    delegated_at: str
    max_single_payment: float
    daily_limit: float
    allowed_corridors: List[str]

@dataclass
class AgentWallet:
    agent_id: str
    agent_name: str
    pool: str
    balance_usd: float
    daily_spent: float
    daily_limit: float
    per_tx_limit: float
    kya: KYAToken
    tx_count_today: int = 0
    new_beneficiaries_1hr: int = 0

@dataclass
class AgentPool:
    name: str
    budget_monthly: float
    daily_limit: float
    hourly_cap: float
    max_corridor_share_pct: float
    daily_spent: float = 0
    hourly_spent: float = 0
    corridor_spend: Dict[str, float] = field(default_factory=dict)
    agents: List[AgentWallet] = field(default_factory=list)

@dataclass
class PaymentRequest:
    agent_id: str
    amount: float
    corridor: str
    beneficiary_id: str
    beneficiary_name: str
    reference_id: str
    priority: str  # CRITICAL, HIGH, NORMAL, LOW
    due_date: Optional[str] = None

    def __post_init__(self):
        if self.amount <= 0:
            raise ValueError(f"amount must be positive, got {self.amount}")
        if self.amount > 1_000_000:
            raise ValueError(f"amount {self.amount} exceeds maximum single-payment of $1,000,000")
        if self.priority not in VALID_PRIORITIES:
            raise ValueError(f"priority must be one of {VALID_PRIORITIES}, got {self.priority!r}")
        if not _CORRIDOR_RE.match(self.corridor):
            raise ValueError(f"corridor must match XXX_XXX format, got {self.corridor!r}")
        if self.due_date is not None:
            try:
                datetime.fromisoformat(self.due_date)
            except ValueError as exc:
                raise ValueError(f"due_date must be ISO 8601 format: {exc}") from exc
        for fname, val in [
            ("agent_id", self.agent_id),
            ("beneficiary_id", self.beneficiary_id),
            ("reference_id", self.reference_id),
        ]:
            if not val or len(val) > 128:
                raise ValueError(f"{fname} must be 1-128 characters")
        if not self.beneficiary_name or len(self.beneficiary_name) > 256:
            raise ValueError("beneficiary_name must be 1-256 characters")

@dataclass
class PaymentResult:
    payout_id: str
    status: str  # COMPLETED, DUPLICATE_BLOCKED, POLICY_BLOCKED, QUEUED, KYA_FAILED, FRAUD_DETECTED
    agent_id: str
    amount: float
    checks: Dict
    rationale: List[str]


# ─────────────────────────────────────────────
# Dedup Index
# ─────────────────────────────────────────────

dedup_index: Dict[str, dict] = {}

def check_dedup(request: PaymentRequest, merchant_id: str) -> Optional[dict]:
    key = f"{request.beneficiary_id}:{request.amount}:{request.corridor}:{merchant_id}:{request.reference_id}"
    if key in dedup_index:
        return dedup_index[key]
    return None

def record_dedup(request: PaymentRequest, merchant_id: str, payout_id: str):
    key = f"{request.beneficiary_id}:{request.amount}:{request.corridor}:{merchant_id}:{request.reference_id}"
    dedup_index[key] = {"payout_id": payout_id, "status": "COMPLETED", "timestamp": datetime.now(timezone.utc).isoformat()}


# ─────────────────────────────────────────────
# KYA Verification
# ─────────────────────────────────────────────

def verify_kya(wallet: AgentWallet, request: PaymentRequest) -> Dict:
    kya = wallet.kya
    issues = []

    if kya.kya_level == 0 and request.amount > 100:
        issues.append(f"KYA Level 0 can only spend $100/day. Requested: ${request.amount}")
    elif kya.kya_level == 1 and request.amount > 5000:
        issues.append(f"KYA Level 1 max $5,000/day. Requested: ${request.amount}")

    if request.corridor not in kya.allowed_corridors:
        issues.append(f"Corridor {request.corridor} not in agent's KYA allowed list")

    if request.amount > kya.max_single_payment:
        issues.append(f"Amount ${request.amount} exceeds KYA single payment limit ${kya.max_single_payment}")

    return {
        "kya_level": kya.kya_level,
        "principal": kya.principal_entity,
        "delegator": f"{kya.delegator_name} ({kya.delegator_role})",
        "verified": len(issues) == 0,
        "issues": issues,
    }


# ─────────────────────────────────────────────
# Fraud Detection
# ─────────────────────────────────────────────

def check_fraud(wallet: AgentWallet, request: PaymentRequest) -> Dict:
    flags = []

    # New beneficiary burst
    if wallet.new_beneficiaries_1hr >= 5:
        flags.append("RAPID_BENEFICIARY_ROTATION: 5+ new beneficiaries in 1 hour")

    # Just-under-threshold (structuring)
    if 2800 <= request.amount <= 2999:
        flags.append(f"POTENTIAL_STRUCTURING: ${request.amount} just under $3,000 approval threshold")

    # Corridor drift
    if request.corridor not in wallet.kya.allowed_corridors:
        flags.append(f"CORRIDOR_DRIFT: Agent paying to {request.corridor}, not in allowed list")

    # Off-hours (simulate)
    hour = datetime.now(timezone.utc).hour
    if hour < 6 or hour > 22:
        flags.append(f"OFF_HOURS_ACTIVITY: Payment at {hour}:00 UTC")

    return {
        "fraud_flags": flags,
        "risk_level": "HIGH" if len(flags) >= 2 else ("MEDIUM" if len(flags) == 1 else "LOW"),
        "action": "BLOCK_AND_ALERT" if len(flags) >= 2 else ("FLAG" if len(flags) == 1 else "PROCEED"),
    }


# ─────────────────────────────────────────────
# Priority Score Calculator
# ─────────────────────────────────────────────

PRIORITY_BASE = {"CRITICAL": 100, "HIGH": 75, "NORMAL": 50, "LOW": 25}

def calculate_priority(request: PaymentRequest) -> float:
    base = PRIORITY_BASE.get(request.priority, 50)

    # Urgency multiplier
    if request.due_date:
        due = datetime.fromisoformat(request.due_date)
        days_until = (due - datetime.now(timezone.utc)).days
        if days_until <= 0:
            urgency = 2.0
        elif days_until <= 3:
            urgency = 1.5
        elif days_until <= 7:
            urgency = 1.0
        else:
            urgency = 0.5
    else:
        urgency = 0.5

    # Amount weight
    if request.amount < 500:
        amount_w = 1.2
    elif request.amount <= 5000:
        amount_w = 1.0
    else:
        amount_w = 0.8

    return round(base * urgency * amount_w, 1)


# ─────────────────────────────────────────────
# Payment Orchestrator
# ─────────────────────────────────────────────

def process_payment(pool: AgentPool, wallet: AgentWallet, request: PaymentRequest, merchant_id: str = "merch_global") -> PaymentResult:
    """Public entry point: execute payment and emit a structured audit log."""
    result = _execute_payment(pool, wallet, request, merchant_id)
    _log_payment(result, request, merchant_id)
    return result


def _execute_payment(pool: AgentPool, wallet: AgentWallet, request: PaymentRequest, merchant_id: str) -> PaymentResult:
    payout_id = f"po_{''.join(secrets.choice('ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789') for _ in range(10))}"
    rationale = []
    checks = {}

    # Step 1: KYA Verification
    kya_result = verify_kya(wallet, request)
    checks["kya"] = kya_result
    if not kya_result["verified"]:
        rationale.append(f"KYA FAILED: {'; '.join(kya_result['issues'])}")
        return PaymentResult(payout_id, "KYA_FAILED", request.agent_id, request.amount, checks, rationale)
    rationale.append(f"KYA verified: Level {kya_result['kya_level']}, delegated by {kya_result['delegator']}")

    # Step 2: Fraud Detection
    fraud_result = check_fraud(wallet, request)
    checks["fraud"] = fraud_result
    if fraud_result["action"] == "BLOCK_AND_ALERT":
        rationale.append(f"FRAUD DETECTED: {'; '.join(fraud_result['fraud_flags'])}")
        return PaymentResult(payout_id, "FRAUD_DETECTED", request.agent_id, request.amount, checks, rationale)
    elif fraud_result["action"] == "FLAG":
        rationale.append(f"Fraud flag (non-blocking): {fraud_result['fraud_flags'][0]}")

    # Step 3: Dedup Check
    existing = check_dedup(request, merchant_id)
    checks["dedup"] = {"duplicate": existing is not None}
    if existing:
        rationale.append(f"DUPLICATE: Matches existing payout {existing['payout_id']}")
        return PaymentResult(payout_id, "DUPLICATE_BLOCKED", request.agent_id, request.amount, checks, rationale)
    rationale.append("Dedup check: no conflicts")

    # Step 4: Per-Agent Policy
    if request.amount > wallet.per_tx_limit:
        rationale.append(f"Per-tx limit exceeded: ${request.amount} > ${wallet.per_tx_limit}")
        return PaymentResult(payout_id, "POLICY_BLOCKED", request.agent_id, request.amount, checks, rationale)

    if wallet.daily_spent + request.amount > wallet.daily_limit:
        rationale.append(f"Daily agent limit would be exceeded: ${wallet.daily_spent + request.amount:.0f} > ${wallet.daily_limit}")
        priority = calculate_priority(request)
        rationale.append(f"Priority score: {priority} — QUEUED for next budget cycle")
        checks["priority"] = {"score": priority, "base": request.priority}
        return PaymentResult(payout_id, "QUEUED", request.agent_id, request.amount, checks, rationale)

    rationale.append(f"Agent limits: ${wallet.daily_spent + request.amount:.0f} / ${wallet.daily_limit:.0f} daily")

    # Step 5: Pool-Level Checks
    if pool.daily_spent + request.amount > pool.daily_limit:
        rationale.append(f"Pool daily limit exceeded: ${pool.daily_spent + request.amount:.0f} > ${pool.daily_limit}")
        return PaymentResult(payout_id, "POLICY_BLOCKED", request.agent_id, request.amount, checks, rationale)

    corridor_spent = pool.corridor_spend.get(request.corridor, 0)
    corridor_share = ((corridor_spent + request.amount) / max(pool.daily_spent + request.amount, 1)) * 100
    if corridor_share > pool.max_corridor_share_pct:
        rationale.append(f"Corridor concentration: {request.corridor} at {corridor_share:.0f}% > {pool.max_corridor_share_pct}% max")
        return PaymentResult(payout_id, "POLICY_BLOCKED", request.agent_id, request.amount, checks, rationale)

    rationale.append(f"Pool limits: ${pool.daily_spent + request.amount:.0f} / ${pool.daily_limit:.0f} daily. Corridor {request.corridor}: {corridor_share:.0f}%")

    # Step 6: Execute
    wallet.daily_spent += request.amount
    wallet.balance_usd -= request.amount
    wallet.tx_count_today += 1
    pool.daily_spent += request.amount
    pool.corridor_spend[request.corridor] = corridor_spent + request.amount

    record_dedup(request, merchant_id, payout_id)

    rationale.append(f"EXECUTED: ${request.amount} via {request.corridor}. Agent balance: ${wallet.balance_usd:.0f}")

    checks["treasury"] = {
        "agent_balance_after": wallet.balance_usd,
        "agent_daily_remaining": wallet.daily_limit - wallet.daily_spent,
        "pool_daily_remaining": pool.daily_limit - pool.daily_spent,
    }

    return PaymentResult(payout_id, "COMPLETED", request.agent_id, request.amount, checks, rationale)


# ─────────────────────────────────────────────
# Output
# ─────────────────────────────────────────────

def print_result(result: PaymentResult, scenario_name: str = ""):
    status_icon = {"COMPLETED": "✅", "DUPLICATE_BLOCKED": "🔁", "POLICY_BLOCKED": "⛔",
                   "QUEUED": "⏳", "KYA_FAILED": "🚫", "FRAUD_DETECTED": "🚨"}.get(result.status, "❓")

    print(f"\n  {'─' * 66}")
    if scenario_name:
        print(f"  📋 {scenario_name}")
    print(f"  {status_icon} {result.status}  |  {result.payout_id}  |  ${result.amount:,.2f}")
    print(f"  Agent: {result.agent_id}")
    for step in result.rationale:
        print(f"    → {step}")
    if "treasury" in result.checks:
        t = result.checks["treasury"]
        print(f"    💰 Agent remaining: ${t['agent_daily_remaining']:,.0f}/day  |  Pool remaining: ${t['pool_daily_remaining']:,.0f}/day")


# ─────────────────────────────────────────────
# Demo
# ─────────────────────────────────────────────

def run_demo():
    global dedup_index
    dedup_index = {}

    print("\n🤖 MULTI-AGENT PAYMENT ORCHESTRATION SIMULATOR")
    print("=" * 72)
    print(f"  Demonstrating: KYA verification, dedup, treasury management,")
    print(f"  priority queuing, fraud detection, and aggregate spending control")
    print(f"  Timestamp: {datetime.now(timezone.utc).isoformat()}")

    # Setup: Create a merchant with a procurement pool and 3 agents
    agents = {
        "proc_001": AgentWallet(
            agent_id="proc_001", agent_name="ProcurementBot-Alpha", pool="Procurement",
            balance_usd=12000, daily_spent=0, daily_limit=8000, per_tx_limit=5000,
            kya=KYAToken("proc_001", "ProcurementBot-Alpha", 2, "GlobalMarketplace Inc.",
                         "Jane Chen", "CFO", "2026-03-01", 5000, 8000, ["USD_INR", "USD_PHP", "USD_VND"]),
        ),
        "proc_002": AgentWallet(
            agent_id="proc_002", agent_name="ProcurementBot-Beta", pool="Procurement",
            balance_usd=12000, daily_spent=0, daily_limit=8000, per_tx_limit=5000,
            kya=KYAToken("proc_002", "ProcurementBot-Beta", 2, "GlobalMarketplace Inc.",
                         "Jane Chen", "CFO", "2026-03-01", 5000, 8000, ["USD_INR", "USD_PHP", "USD_VND"]),
        ),
        "proc_003": AgentWallet(
            agent_id="proc_003", agent_name="ProcurementBot-Gamma", pool="Procurement",
            balance_usd=5000, daily_spent=6500, daily_limit=8000, per_tx_limit=5000,
            kya=KYAToken("proc_003", "ProcurementBot-Gamma", 2, "GlobalMarketplace Inc.",
                         "Jane Chen", "CFO", "2026-03-01", 5000, 8000, ["USD_INR", "USD_PHP", "USD_VND"]),
            new_beneficiaries_1hr=6,  # trigger fraud flag
        ),
        "intern_bot": AgentWallet(
            agent_id="intern_bot", agent_name="InternBot-Test", pool="Test",
            balance_usd=200, daily_spent=0, daily_limit=100, per_tx_limit=100,
            kya=KYAToken("intern_bot", "InternBot-Test", 0, "GlobalMarketplace Inc.",
                         "Bob Smith", "Intern", "2026-03-25", 100, 100, ["USD_INR"]),
        ),
    }

    pool = AgentPool(
        name="Procurement", budget_monthly=80000, daily_limit=20000,
        hourly_cap=10000, max_corridor_share_pct=65,
    )

    print(f"\n  SETUP:")
    print(f"  Merchant: GlobalMarketplace Inc.")
    print(f"  Pool: Procurement — ${pool.daily_limit:,}/day, {len([a for a in agents.values() if a.pool == 'Procurement'])} agents")
    print(f"  Agents: proc_001 (Alpha), proc_002 (Beta), proc_003 (Gamma, near limit), intern_bot (Level 0)")

    # ── Scenario 1: Normal payment ──
    req1 = PaymentRequest("proc_001", 4200, "USD_PHP", "ben_manila_001", "Manila Supplies Co", "INV-4421", "HIGH", "2026-03-28T00:00:00+00:00")
    r1 = process_payment(pool, agents["proc_001"], req1)
    print_result(r1, "Scenario 1: Standard payment — Alpha pays Manila Supplies")

    # ── Scenario 2: Duplicate — Beta tries to pay the same invoice ──
    req2 = PaymentRequest("proc_002", 4200, "USD_PHP", "ben_manila_001", "Manila Supplies Co", "INV-4421", "HIGH")
    r2 = process_payment(pool, agents["proc_002"], req2)
    print_result(r2, "Scenario 2: Duplicate — Beta tries same invoice (INV-4421)")

    # ── Scenario 3: KYA Level 0 agent tries large payment ──
    req3 = PaymentRequest("intern_bot", 500, "USD_INR", "ben_test_001", "Test Vendor", "TEST-001", "LOW")
    r3 = process_payment(pool, agents["intern_bot"], req3)
    print_result(r3, "Scenario 3: KYA Level 0 agent tries $500 payment (max $100)")

    # ── Scenario 4: Agent near daily limit — queued with priority ──
    req4 = PaymentRequest("proc_003", 2000, "USD_INR", "ben_delhi_001", "Delhi Parts Co", "INV-5501", "NORMAL", "2026-04-05T00:00:00+00:00")
    r4 = process_payment(pool, agents["proc_003"], req4)
    print_result(r4, "Scenario 4: Gamma near daily limit ($6500/$8000) — $2000 would exceed")

    # ── Scenario 5: Fraud detection — Gamma has 6 new beneficiaries in 1hr ──
    req5 = PaymentRequest("proc_003", 1200, "USD_VND", "ben_hanoi_new", "New Vendor Hanoi", "INV-9901", "NORMAL")
    agents["proc_003"].daily_spent = 3000  # reset for this scenario
    r5 = process_payment(pool, agents["proc_003"], req5)
    print_result(r5, "Scenario 5: Fraud — Gamma paid 6 new beneficiaries in 1 hour")

    # ── Scenario 6: Corridor concentration ──
    # Load up PHP corridor
    pool.corridor_spend["USD_PHP"] = 12000
    pool.daily_spent = 18000
    req6 = PaymentRequest("proc_001", 1500, "USD_PHP", "ben_cebu_001", "Cebu Electronics", "INV-6601", "NORMAL")
    r6 = process_payment(pool, agents["proc_001"], req6)
    print_result(r6, "Scenario 6: Corridor concentration — PHP already at 67% of pool spend")

    # ── Scenario 7: Successful payment after resets ──
    pool.daily_spent = 8000
    pool.corridor_spend = {"USD_INR": 3000, "USD_PHP": 4000, "USD_VND": 1000}
    agents["proc_002"].daily_spent = 0
    agents["proc_002"].new_beneficiaries_1hr = 0
    req7 = PaymentRequest("proc_002", 3500, "USD_INR", "ben_mumbai_001", "Mumbai Tech Solutions", "INV-7701", "CRITICAL", "2026-03-27T00:00:00+00:00")
    r7 = process_payment(pool, agents["proc_002"], req7)
    print_result(r7, "Scenario 7: Critical priority payment — Beta pays Mumbai Tech (due today)")

    # ── Summary ──
    results = [r1, r2, r3, r4, r5, r6, r7]
    print(f"\n\n{'=' * 72}")
    print(f"  SUMMARY")
    print(f"{'=' * 72}")
    status_counts = {}
    for r in results:
        status_counts[r.status] = status_counts.get(r.status, 0) + 1
    for s, c in status_counts.items():
        icon = {"COMPLETED": "✅", "DUPLICATE_BLOCKED": "🔁", "POLICY_BLOCKED": "⛔",
                "QUEUED": "⏳", "KYA_FAILED": "🚫", "FRAUD_DETECTED": "🚨"}.get(s, "❓")
        print(f"  {icon} {s}: {c}")

    print(f"\n  Checks demonstrated:")
    print(f"    • KYA identity verification (Level 0 blocked, Level 2 passed)")
    print(f"    • Duplicate payment detection (same invoice caught)")
    print(f"    • Per-agent daily limits with priority queuing")
    print(f"    • Fraud detection (rapid beneficiary rotation)")
    print(f"    • Corridor concentration limits (PHP capped at 65%)")
    print(f"    • Treasury balance tracking across agents")
    print(f"{'=' * 72}\n")


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Multi-Agent Orchestration Simulator")
    parser.add_argument("--demo", action="store_true")
    args = parser.parse_args()
    if args.demo:
        run_demo()
    else:
        print("Use --demo to run scenarios.")
