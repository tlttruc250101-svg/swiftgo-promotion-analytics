
import csv
from pathlib import Path

OUTPUT_FILE = Path(__file__).resolve().parent / "commercial_decision_log.csv"

headers = [
    "campaign",
    "business_question",
    "evidence",
    "evidence_strength",
    "current_decision",
    "next_test",
    "primary_success_kpi",
    "guardrail_metrics",
    "interpretation_notes",
]

rows = [
    {
        "campaign": "PAYDAY_2025_05",
        "business_question": "Did the campaign generate incremental order volume?",
        "evidence": (
            "Stratified randomized ITT: +0.0746 orders/customer; "
            "95% CI [0.0073, 0.1418]."
        ),
        "evidence_strength": "Positive statistical evidence",
        "current_decision": (
            "The simulated campaign shows evidence of positive incremental "
            "order volume. Do not infer profitability from order uplift alone."
        ),
        "next_test": (
            "Repeat a randomized test with a pre-specified treatment and control "
            "allocation, preserving city and customer-segment strata."
        ),
        "primary_success_kpi": "Incremental orders per assigned customer",
        "guardrail_metrics": (
            "Incremental net contribution/customer; discount spend; "
            "budget utilization; customer complaints"
        ),
        "interpretation_notes": (
            "ITT includes customers assigned to treatment regardless of exposure. "
            "Result is based on synthetic data."
        ),
    },
    {
        "campaign": "PAYDAY_2025_05",
        "business_question": "Did incremental orders translate into positive contribution?",
        "evidence": (
            "ITT net contribution: -64.25 VND/customer; "
            "95% CI [-551.06, 422.55]."
        ),
        "evidence_strength": "Inconclusive; confidence interval includes zero",
        "current_decision": (
            "The available evidence does not establish positive or negative "
            "incremental net contribution."
        ),
        "next_test": (
            "Test alternative discount levels or eligibility rules while "
            "maintaining a randomized control group."
        ),
        "primary_success_kpi": "Incremental net contribution per assigned customer",
        "guardrail_metrics": (
            "Incremental orders/customer; discount spend/customer; "
            "total promotion budget utilization"
        ),
        "interpretation_notes": (
            "Estimated incremental contribution before promotion cost was "
            "approximately 591.84 VND/customer, while incremental discount "
            "spend was approximately 656.09 VND/customer."
        ),
    },
    {
        "campaign": "PAYDAY_2025_05",
        "business_question": "Does the campaign perform differently across customer segments?",
        "evidence": (
            "High-value segment had the strongest estimated net contribution "
            "effect (+2,136.56 VND/customer), but the joint treatment-by-segment "
            "interaction test was not significant (p=0.185)."
        ),
        "evidence_strength": "Insufficient evidence of treatment-effect heterogeneity",
        "current_decision": (
            "Do not conclude that high-value customers respond significantly "
            "better. Treat this result as a hypothesis for further testing."
        ),
        "next_test": (
            "Pre-specify segment-level treatment effects and ensure adequate "
            "sample size for the treatment-by-segment interaction."
        ),
        "primary_success_kpi": "Segment-level incremental net contribution/customer",
        "guardrail_metrics": (
            "Overall incremental net contribution; discount spend by segment; "
            "sample size and confidence interval by segment"
        ),
        "interpretation_notes": (
            "Segment-specific point estimates are exploratory. "
            "Multiple comparisons require adjustment."
        ),
    },
    {
        "campaign": "VIP_2025_02",
        "business_question": "Did the VIP promotion generate incremental orders?",
        "evidence": (
            "ATT-AIPW on the common-support population: "
            "-0.1131 orders/customer; bootstrap 95% CI [-0.3781, 0.1362]."
        ),
        "evidence_strength": "Inconclusive observational estimate",
        "current_decision": (
            "There is insufficient evidence of positive incremental order volume. "
            "Do not interpret the negative point estimate as proof of harm."
        ),
        "next_test": (
            "Run a randomized holdout among eligible VIP customers, stratifying "
            "by city and pre-treatment order history."
        ),
        "primary_success_kpi": "Incremental orders per eligible assigned customer",
        "guardrail_metrics": (
            "Incremental net contribution/customer; discount spend/customer; "
            "customer retention"
        ),
        "interpretation_notes": (
            "Observational ATT depends on no important unmeasured confounding. "
            "The estimate covers 243 treated customers in common support, "
            "not all 263 treated customers."
        ),
    },
    {
        "campaign": "VIP_2025_02",
        "business_question": "Did the VIP promotion improve incremental net contribution?",
        "evidence": (
            "ATT-AIPW: -1,973.68 VND/customer; "
            "bootstrap 95% CI [-4,215.48, 120.58]."
        ),
        "evidence_strength": "Inconclusive observational estimate",
        "current_decision": (
            "The analysis does not establish a positive incremental "
            "contribution effect. Further randomized validation is needed."
        ),
        "next_test": (
            "Compare a no-promotion holdout with one or more voucher treatments "
            "using randomized assignment."
        ),
        "primary_success_kpi": "Incremental net contribution per assigned customer",
        "guardrail_metrics": (
            "Incremental orders/customer; discount spend/customer; "
            "budget utilization; retention"
        ),
        "interpretation_notes": (
            "This is an observational estimate, not a randomized causal result. "
            "Unmeasured confounding may remain."
        ),
    },
    {
        "campaign": "VIP_2025_02",
        "business_question": "Is the incremental promotion cost justified?",
        "evidence": (
            "ATT-AIPW estimated incremental discount spend at approximately "
            "+1,012.35 VND/customer; bootstrap 95% CI [827.16, 1,185.19]."
        ),
        "evidence_strength": "Clear evidence of higher promotion cost",
        "current_decision": (
            "The promotion incurs additional discount cost, but the available "
            "analysis does not show that this cost is offset by incremental value."
        ),
        "next_test": (
            "Test alternative voucher values and eligibility thresholds against "
            "a randomized no-promotion control."
        ),
        "primary_success_kpi": (
            "Incremental net contribution per assigned customer"
        ),
        "guardrail_metrics": (
            "Incremental discount spend; contribution-to-discount ratio; "
            "budget utilization"
        ),
        "interpretation_notes": (
            "The estimated discount effect reflects the treatment-control "
            "difference; control customers had zero discount spend."
        ),
    },
]

with OUTPUT_FILE.open("w", newline="", encoding="utf-8-sig") as file:
    writer = csv.DictWriter(file, fieldnames=headers)
    writer.writeheader()
    writer.writerows(rows)

print("=" * 65)
print("COMMERCIAL DECISION LOG CREATED")
print("=" * 65)
print(f"File: {OUTPUT_FILE}")
print(f"Number of records: {len(rows)}")
print(f"Number of columns: {len(headers)}")
print("Encoding: UTF-8 with BOM (Excel compatible)")
print("=" * 65)
