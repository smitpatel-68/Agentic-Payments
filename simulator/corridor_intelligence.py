"""
Corridor Intelligence Module — Payment Rail Comparison Engine

Compares SWIFT, local real-time systems, and stablecoin rails for any corridor.
Recommends the optimal rail based on amount, speed requirement, and cost sensitivity.

Usage:
    python corridor_intelligence.py --demo          # Run corridor comparisons
    python corridor_intelligence.py --corridor USD_INR --amount 5000
"""

import argparse
import logging
from dataclasses import dataclass
from typing import List, Optional
from datetime import datetime, timezone

logger = logging.getLogger("agentic_payments.corridor")

# ─────────────────────────────────────────────
# Corridor Data
# ─────────────────────────────────────────────

CORRIDORS = {
    "USD_INR": {
        "name": "United States → India",
        "volume_annual_b": 125,  # $125B annual remittance + B2B
        "rails": {
            "swift": {"fee_usd": 35, "fee_pct": 0, "settlement_hours": 48, "available": True, "notes": "SWIFT MT103 via correspondent banks. HDFC/ICICI as beneficiary banks."},
            "local_rtp": {"name": "UPI/IMPS", "fee_usd": 0.50, "fee_pct": 0.10, "settlement_hours": 0.05, "available": True, "notes": "Near-instant via NPCI. Requires INR funding (on-ramp needed)."},
            "usdc_polygon": {"fee_usd": 0.12, "fee_pct": 0, "settlement_hours": 0.03, "available": True, "off_ramp_hours": 2, "off_ramp_fee_pct": 0.30, "notes": "USDC on Polygon → off-ramp to INR via Tazapay/local partner."},
            "usdc_solana": {"fee_usd": 0.00025, "fee_pct": 0, "settlement_hours": 0.007, "available": True, "off_ramp_hours": 2, "off_ramp_fee_pct": 0.30, "notes": "Fastest settlement. Same off-ramp as Polygon."},
            "usdc_ethereum": {"fee_usd": 4.50, "fee_pct": 0, "settlement_hours": 0.05, "available": True, "off_ramp_hours": 2, "off_ramp_fee_pct": 0.30, "notes": "Highest security. Only for >$100K."},
        },
        "regulatory": {
            "stablecoin_status": "Gray area — RBI hasn't explicitly permitted stablecoin-to-INR as remittance. FIU-IND registration provides compliance cover.",
            "travel_rule": "Not yet mandatory for VASPs. Expected 2027.",
            "fx_controls": "INR is partially controlled. Outbound limits apply to individuals (LRS: $250K/year).",
        },
        "competition": ["Wise (2.5 days, ~$4-8)", "Remitly (1-3 days, ~$3)", "PayPal/Xoom (1-2 days, ~$5)"],
    },
    "USD_PHP": {
        "name": "United States → Philippines",
        "volume_annual_b": 38,
        "rails": {
            "swift": {"fee_usd": 40, "fee_pct": 0, "settlement_hours": 72, "available": True, "notes": "SWIFT via BDO/BPI. Slow due to correspondent chain."},
            "local_rtp": {"name": "InstaPay", "fee_usd": 0.30, "fee_pct": 0.05, "settlement_hours": 0.08, "available": True, "notes": "PHP 50K limit per transaction. Multiple txns needed for large amounts."},
            "usdc_polygon": {"fee_usd": 0.12, "fee_pct": 0, "settlement_hours": 0.03, "available": True, "off_ramp_hours": 4, "off_ramp_fee_pct": 0.35, "notes": "Off-ramp via Coins.ph or local partner."},
            "usdc_solana": {"fee_usd": 0.00025, "fee_pct": 0, "settlement_hours": 0.007, "available": True, "off_ramp_hours": 4, "off_ramp_fee_pct": 0.35, "notes": "Same off-ramp, faster on-chain."},
        },
        "regulatory": {
            "stablecoin_status": "BSP (Bangko Sentral) has VASP licensing framework. Stablecoin payments growing.",
            "travel_rule": "Mandatory for licensed VASPs. PHP 50K threshold.",
            "fx_controls": "Minimal. PHP is freely convertible for trade transactions.",
        },
        "competition": ["Wise (1-2 days, ~$5)", "Remitly (minutes via GCash, ~$4)", "Western Union (minutes, ~$8)"],
    },
    "USD_VND": {
        "name": "United States → Vietnam",
        "volume_annual_b": 18,
        "rails": {
            "swift": {"fee_usd": 45, "fee_pct": 0, "settlement_hours": 96, "available": True, "notes": "SWIFT via Vietcombank. Slow, often requires intermediary bank."},
            "local_rtp": {"name": "Napas", "fee_usd": 0.20, "fee_pct": 0.08, "settlement_hours": 0.10, "available": True, "notes": "Domestic only. VND funding required."},
            "usdc_polygon": {"fee_usd": 0.12, "fee_pct": 0, "settlement_hours": 0.03, "available": True, "off_ramp_hours": 6, "off_ramp_fee_pct": 0.40, "notes": "Off-ramp less mature. Fewer partners."},
        },
        "regulatory": {
            "stablecoin_status": "SBV (State Bank of Vietnam) has not legalized crypto payments. Gray market.",
            "travel_rule": "Not yet applicable.",
            "fx_controls": "VND is managed float. Strict capital controls on outflows.",
        },
        "competition": ["Wise (2-3 days, ~$6)", "Remitly (1-2 days, ~$5)"],
    },
    "EUR_NGN": {
        "name": "Europe → Nigeria",
        "volume_annual_b": 22,
        "rails": {
            "swift": {"fee_usd": 50, "fee_pct": 0, "settlement_hours": 120, "available": True, "notes": "SWIFT via GTBank/Zenith. Multiple correspondent banks. Slow."},
            "local_rtp": {"name": "NIP (NIBSS)", "fee_usd": 0.10, "fee_pct": 0, "settlement_hours": 0.02, "available": True, "notes": "Near-instant within Nigeria. NGN funding needed."},
            "usdc_polygon": {"fee_usd": 0.12, "fee_pct": 0, "settlement_hours": 0.03, "available": True, "off_ramp_hours": 8, "off_ramp_fee_pct": 0.50, "notes": "Off-ramp via local P2P or licensed exchange. Higher spread due to NGN volatility."},
        },
        "regulatory": {
            "stablecoin_status": "CBN lifted crypto ban in 2023. VASP licensing framework emerging. SEC Nigeria regulating.",
            "travel_rule": "Not yet mandatory. Expected with FATF mutual evaluation.",
            "fx_controls": "NGN has multiple exchange rates. Official vs parallel market spread can be 20-40%.",
        },
        "competition": ["Wise (limited NGN, 1-2 days)", "Chipper Cash (instant, ~$3)", "Flutterwave (business payouts)"],
    },
    "USD_MXN": {
        "name": "United States → Mexico",
        "volume_annual_b": 63,
        "rails": {
            "swift": {"fee_usd": 30, "fee_pct": 0, "settlement_hours": 24, "available": True, "notes": "SWIFT via BBVA/Banorte. Relatively fast for SWIFT."},
            "local_rtp": {"name": "SPEI", "fee_usd": 0.15, "fee_pct": 0, "settlement_hours": 0.05, "available": True, "notes": "Mexico's real-time system. Excellent. 24/7."},
            "usdc_polygon": {"fee_usd": 0.12, "fee_pct": 0, "settlement_hours": 0.03, "available": True, "off_ramp_hours": 2, "off_ramp_fee_pct": 0.25, "notes": "Strong off-ramp ecosystem. Bitso as major partner."},
            "usdc_solana": {"fee_usd": 0.00025, "fee_pct": 0, "settlement_hours": 0.007, "available": True, "off_ramp_hours": 2, "off_ramp_fee_pct": 0.25, "notes": "Fastest. Good USDC liquidity in Mexico."},
        },
        "regulatory": {
            "stablecoin_status": "Fintech Law (2018) regulates VASPs. Bitso licensed. Growing stablecoin adoption.",
            "travel_rule": "Mandatory for VASPs. Aligned with FATF standards.",
            "fx_controls": "MXN is freely floating. No capital controls.",
        },
        "competition": ["Wise (instant via SPEI, ~$4)", "Remitly (minutes, ~$3)", "Western Union (minutes, ~$5)"],
    },
    "USD_BRL": {
        "name": "United States → Brazil",
        "volume_annual_b": 4.5,
        "rails": {
            "swift": {"fee_usd": 35, "fee_pct": 0, "settlement_hours": 48, "available": True, "notes": "SWIFT via Itau/Bradesco. Standard latency."},
            "local_rtp": {"name": "PIX", "fee_usd": 0, "fee_pct": 0, "settlement_hours": 0.003, "available": True, "notes": "PIX is free and instant 24/7. Dominant in Brazil. BRL funding needed."},
            "usdc_polygon": {"fee_usd": 0.12, "fee_pct": 0, "settlement_hours": 0.03, "available": True, "off_ramp_hours": 3, "off_ramp_fee_pct": 0.30, "notes": "Off-ramp via Mercado Bitcoin or local partners."},
        },
        "regulatory": {
            "stablecoin_status": "BCB (Central Bank of Brazil) crypto framework effective 2025. Stablecoins regulated.",
            "travel_rule": "Expected to align with FATF. Not yet enforced for VASPs.",
            "fx_controls": "BRL has moderate controls. IOF tax (0.38-1.1%) on FX transactions.",
        },
        "competition": ["Wise (1 day, ~$5)", "Remessa Online (1-2 days, ~$4)", "Nubank (domestic PIX, free)"],
    },
}


# ─────────────────────────────────────────────
# Comparison Engine
# ─────────────────────────────────────────────

def compare_rails(corridor_key: str, amount_usd: float, speed_priority: str = "balanced"):
    """Compare all available rails for a corridor and recommend the best one."""

    corridor = CORRIDORS.get(corridor_key)
    if not corridor:
        logger.warning("unknown_corridor requested: %s", corridor_key)
        print(f"  ⛔ Corridor {corridor_key} not found.")
        return

    print(f"\n{'=' * 72}")
    print(f"  CORRIDOR INTELLIGENCE: {corridor['name']}")
    print(f"  Amount: ${amount_usd:,.2f}  |  Priority: {speed_priority}")
    print(f"  Annual volume: ${corridor['volume_annual_b']}B")
    print(f"{'=' * 72}")

    results = []
    for rail_key, rail in corridor["rails"].items():
        total_fee = rail.get("fee_usd", 0) + (amount_usd * rail.get("fee_pct", 0) / 100)
        off_ramp_fee = amount_usd * rail.get("off_ramp_fee_pct", 0) / 100
        off_ramp_hours = rail.get("off_ramp_hours", 0)
        total_fee += off_ramp_fee
        total_hours = rail["settlement_hours"] + off_ramp_hours
        fee_pct_of_amount = (total_fee / amount_usd) * 100

        results.append({
            "rail": rail_key,
            "name": rail.get("name", rail_key.upper()),
            "total_fee_usd": round(total_fee, 2),
            "fee_pct": round(fee_pct_of_amount, 3),
            "total_hours": round(total_hours, 2),
            "notes": rail["notes"],
        })

    # Sort by priority
    if speed_priority == "speed":
        results.sort(key=lambda x: x["total_hours"])
    elif speed_priority == "cost":
        results.sort(key=lambda x: x["total_fee_usd"])
    else:  # balanced
        results.sort(key=lambda x: x["total_fee_usd"] * 0.5 + x["total_hours"] * 0.5)

    print(f"\n  RAIL COMPARISON (sorted by {speed_priority}):\n")
    print(f"  {'Rail':<20} {'Total Fee':<14} {'% of Amount':<14} {'Total Time':<16} {'Notes'}")
    print(f"  {'─' * 20} {'─' * 14} {'─' * 14} {'─' * 16} {'─' * 30}")

    for i, r in enumerate(results):
        marker = "★ BEST" if i == 0 else ""
        time_str = format_time(r["total_hours"])
        print(f"  {r['rail']:<20} ${r['total_fee_usd']:<13,.2f} {r['fee_pct']:<13.3f}% {time_str:<16} {marker}")

    # Recommendation
    best = results[0]
    print(f"\n  ✅ RECOMMENDATION: {best['rail']}")
    print(f"     Fee: ${best['total_fee_usd']:.2f} ({best['fee_pct']:.3f}% of amount)")
    print(f"     Time: {format_time(best['total_hours'])}")
    print(f"     {best['notes']}")

    # SWIFT comparison
    swift = next((r for r in results if r["rail"] == "swift"), None)
    if swift and best["rail"] != "swift":
        fee_savings = swift["total_fee_usd"] - best["total_fee_usd"]
        time_savings = swift["total_hours"] - best["total_hours"]
        print(f"\n  💰 vs SWIFT: saves ${fee_savings:.2f}/tx and {format_time(time_savings)} per payment")

    # Regulatory note
    reg = corridor.get("regulatory", {})
    print(f"\n  ⚖️  REGULATORY CONTEXT:")
    for key, val in reg.items():
        print(f"     {key}: {val}")

    # Competition
    comp = corridor.get("competition", [])
    if comp:
        print(f"\n  🏁 COMPETITION: {', '.join(comp)}")

    print(f"{'=' * 72}")
    return results


def format_time(hours):
    if hours < 0.017:  # less than 1 minute
        return f"{hours * 3600:.0f}s"
    elif hours < 1:
        return f"{hours * 60:.0f} min"
    elif hours < 24:
        return f"{hours:.1f} hrs"
    else:
        return f"{hours / 24:.1f} days"


# ─────────────────────────────────────────────
# Demo
# ─────────────────────────────────────────────

def run_demo():
    print("\n🌐 CORRIDOR INTELLIGENCE ENGINE — Payment Rail Comparison")
    print("=" * 72)
    print(f"  Comparing SWIFT, local real-time, and stablecoin rails")
    print(f"  across 6 corridors with varying amounts and priorities")
    print(f"  Timestamp: {datetime.now(timezone.utc).isoformat()}")

    # Scenario 1: Standard B2B payment to India
    compare_rails("USD_INR", 5000, "balanced")

    # Scenario 2: Large enterprise wire to Philippines
    compare_rails("USD_PHP", 150000, "cost")

    # Scenario 3: Urgent small payment to Mexico
    compare_rails("USD_MXN", 250, "speed")

    # Scenario 4: Medium payment to Nigeria (challenging corridor)
    compare_rails("EUR_NGN", 8000, "balanced")

    # Scenario 5: Brazil — PIX comparison
    compare_rails("USD_BRL", 3000, "speed")

    # Scenario 6: Vietnam — limited off-ramp
    compare_rails("USD_VND", 12000, "cost")

    # Summary
    print(f"\n\n{'=' * 72}")
    print(f"  SUMMARY — STABLECOIN ADVANTAGE BY CORRIDOR")
    print(f"{'=' * 72}")
    print(f"\n  {'Corridor':<12} {'SWIFT Cost':<14} {'Best Stable':<14} {'Savings':<12} {'Time Saved'}")
    print(f"  {'─' * 12} {'─' * 14} {'─' * 14} {'─' * 12} {'─' * 14}")

    for key in ["USD_INR", "USD_PHP", "USD_MXN", "EUR_NGN", "USD_BRL", "USD_VND"]:
        corridor = CORRIDORS[key]
        swift = corridor["rails"]["swift"]
        # Find best stablecoin rail
        best_stable = None
        for rk, rv in corridor["rails"].items():
            if rk.startswith("usdc_"):
                total = rv["fee_usd"] + (5000 * rv.get("off_ramp_fee_pct", 0) / 100)
                if best_stable is None or total < best_stable[1]:
                    best_stable = (rk, total, rv["settlement_hours"] + rv.get("off_ramp_hours", 0))

        if best_stable:
            savings = swift["fee_usd"] - best_stable[1]
            time_saved = swift["settlement_hours"] - best_stable[2]
            print(f"  {key:<12} ${swift['fee_usd']:<13} ${best_stable[1]:<13.2f} ${savings:<11.2f} {format_time(time_saved)}")

    print(f"\n  Note: Stablecoin costs include off-ramp fees for a $5,000 payment.")
    print(f"{'=' * 72}\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Corridor Intelligence Engine")
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("--corridor", type=str, help="Corridor code e.g. USD_INR")
    parser.add_argument("--amount", type=float, default=5000)
    parser.add_argument("--priority", type=str, default="balanced", choices=["speed", "cost", "balanced"])
    args = parser.parse_args()

    if args.demo:
        run_demo()
    elif args.corridor:
        compare_rails(args.corridor, args.amount, args.priority)
    else:
        print("Use --demo or --corridor USD_INR --amount 5000")
