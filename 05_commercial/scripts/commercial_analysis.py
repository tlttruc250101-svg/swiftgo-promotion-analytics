
import csv
import math
from pathlib import Path
from statistics import stdev
from statistics import NormalDist

BASE_DIR = Path(__file__).resolve().parents[1]
OUTPUT_DIR = BASE_DIR / "outputs"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


def save_csv(filename, headers, rows):
    path = OUTPUT_DIR / filename

    with path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=headers)
        writer.writeheader()
        writer.writerows(rows)

    print(f"\nCreated: {path}")
    print(f"Records: {len(rows)}")
    return path


# =========================================================
# 1. COMMERCIAL DECISION LOG
# =========================================================

def create_decision_log():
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
            "evidence": "ITT +0.0746 orders/customer; 95% CI [0.0073, 0.1418].",
            "evidence_strength": "Positive statistical evidence",
            "current_decision": "Positive incremental order volume signal; profitability is not established.",
            "next_test": "Repeat randomized test with city and segment stratification.",
            "primary_success_kpi": "Incremental orders per assigned customer",
            "guardrail_metrics": "Net contribution/customer; discount spend; budget utilization",
            "interpretation_notes": "Synthetic data; ITT includes all assigned customers.",
        },
        {
            "campaign": "PAYDAY_2025_05",
            "business_question": "Did incremental orders translate into positive contribution?",
            "evidence": "ITT net contribution -64.25 VND/customer; 95% CI [-551.06, 422.55].",
            "evidence_strength": "Inconclusive; CI includes zero",
            "current_decision": "No clear evidence of positive or negative incremental net contribution.",
            "next_test": "Test alternative discount levels or eligibility rules.",
            "primary_success_kpi": "Incremental net contribution per assigned customer",
            "guardrail_metrics": "Incremental orders; discount spend; budget utilization",
            "interpretation_notes": "Incremental pre-promotion contribution was about 591.84 VND/customer versus 656.09 VND incremental discount.",
        },
        {
            "campaign": "PAYDAY_2025_05",
            "business_question": "Does campaign performance differ by customer segment?",
            "evidence": "High-value net contribution estimate +2,136.56 VND/customer; joint interaction p=0.185.",
            "evidence_strength": "Insufficient evidence of heterogeneity",
            "current_decision": "Do not conclude high-value customers respond significantly better.",
            "next_test": "Pre-specify segment-level effects and power the interaction test.",
            "primary_success_kpi": "Segment-level incremental net contribution/customer",
            "guardrail_metrics": "Overall net contribution; discount spend by segment",
            "interpretation_notes": "Exploratory segment estimates; account for multiple comparisons.",
        },
        {
            "campaign": "VIP_2025_02",
            "business_question": "Did VIP promotion generate incremental orders?",
            "evidence": "AIPW ATT -0.1131 orders/customer; bootstrap 95% CI [-0.3781, 0.1362].",
            "evidence_strength": "Inconclusive observational estimate",
            "current_decision": "No evidence of positive order uplift; negative point estimate is not proof of harm.",
            "next_test": "Run randomized holdout among eligible VIP customers.",
            "primary_success_kpi": "Incremental orders per assigned customer",
            "guardrail_metrics": "Net contribution; discount spend; retention",
            "interpretation_notes": "Common-support population: 243 treated customers, not all 263.",
        },
        {
            "campaign": "VIP_2025_02",
            "business_question": "Did VIP promotion improve incremental net contribution?",
            "evidence": "AIPW ATT -1,973.68 VND/customer; bootstrap 95% CI [-4,215.48, 120.58].",
            "evidence_strength": "Inconclusive observational estimate",
            "current_decision": "Positive incremental contribution has not been established.",
            "next_test": "Compare no-promotion holdout with voucher treatment using random assignment.",
            "primary_success_kpi": "Incremental net contribution per assigned customer",
            "guardrail_metrics": "Orders/customer; discount spend; budget utilization",
            "interpretation_notes": "Observational ATT; unmeasured confounding may remain.",
        },
        {
            "campaign": "VIP_2025_02",
            "business_question": "Is incremental promotion cost justified?",
            "evidence": "AIPW incremental discount spend about +1,012.35 VND/customer; bootstrap 95% CI [827.16, 1,185.19].",
            "evidence_strength": "Evidence of higher promotion cost",
            "current_decision": "Promotion incurs additional discount cost; offsetting value is not established.",
            "next_test": "Test alternative voucher values and eligibility thresholds.",
            "primary_success_kpi": "Incremental net contribution per assigned customer",
            "guardrail_metrics": "Incremental discount spend; contribution-to-discount ratio; budget",
            "interpretation_notes": "Control customers had zero discount spend.",
        },
    ]

    save_csv("commercial_decision_log.csv", headers, rows)


# =========================================================
# 2. PAYDAY TEST PLAN
# =========================================================

def create_payday_test_plan():
    headers = [
        "section",
        "item",
        "recommended_design",
        "business_rationale",
        "implementation_notes",
    ]

    items = [
        ("Objective", "Experiment objective",
         "Determine whether Payday promotion generates positive incremental net contribution.",
         "Previous test showed order uplift but did not establish positive incremental net contribution.",
         "Treat this as a new randomized experiment."),

        ("Hypothesis", "Primary hypothesis",
         "A 3,000 VND voucher increases net contribution per assigned eligible customer versus no voucher.",
         "Order growth alone is insufficient if discount costs exceed incremental contribution.",
         "Pre-register the hypothesis and analysis plan."),

        ("Population", "Eligible population",
         "Customers satisfying campaign eligibility rules before random assignment.",
         "Eligibility must be determined before assignment.",
         "Freeze eligibility rules and customer list before randomization."),

        ("Randomization", "Assignment method",
         "Random assignment stratified by city and pre-campaign customer segment.",
         "Stratification improves comparability across important groups.",
         "Use city x segment strata and verify both arms exist in each stratum."),

        ("Randomization", "Treatment allocation",
         "Start with 50% treatment and 50% control.",
         "Balanced allocation is generally efficient for a two-arm comparison.",
         "Confirm allocation after sample-size and budget calculations."),

        ("Treatment", "Treatment group",
         "Eligible customers receive a 3,000 VND voucher.",
         "Test the existing incentive before adding more treatment variations.",
         "Keep voucher rules consistent."),

        ("Treatment", "Control group",
         "Eligible customers receive no Payday voucher during the test.",
         "Provides a counterfactual for the promotion.",
         "Prevent control customers from receiving the test voucher through other channels."),

        ("Measurement", "Primary KPI",
         "ITT incremental net contribution per assigned eligible customer.",
         "Includes discount costs and non-redeemers.",
         "Treatment mean minus control mean; include every assigned customer."),

        ("Measurement", "Secondary KPIs",
         "Incremental orders; gross contribution; discount spend; exposure; redemption.",
         "Explains the mechanisms behind the primary financial outcome.",
         "Exposure and redemption are diagnostic, not substitutes for ITT."),

        ("Measurement", "Observation window",
         "14-day primary observation and separate 60-day follow-up.",
         "Separates immediate campaign impact from longer-term activity.",
         "Define exact dates before launch."),

        ("Analysis", "Primary analysis",
         "ITT treatment-control difference with 95% confidence interval.",
         "Preserves the benefits of random assignment.",
         "Do not condition the primary analysis on exposure or redemption."),

        ("Analysis", "Pre-treatment covariates",
         "orders_90d, recency_days, city, and pre-campaign segment.",
         "Can improve precision and support balance checks.",
         "Do not use baseline_order_count from the campaign observation window."),

        ("Sample Size", "Power calculation",
         "Calculate sample size using customer-level outcome SD and business MDE.",
         "Ensures sufficient power to detect a commercially meaningful effect.",
         "Planning defaults: alpha 0.05 and power 0.80."),

        ("Guardrails", "Financial guardrails",
         "Set maximum discount budget and monitor spend and utilization.",
         "Limits financial exposure.",
         "Budget cap must be approved by the business owner."),

        ("Guardrails", "Operational guardrails",
         "Monitor voucher abuse, complaints, cancellations, and operational capacity.",
         "Protects customer experience and operations.",
         "Agree thresholds with relevant owners before launch."),

        ("Decision Rules", "Scale",
         "Consider scaling if incremental net contribution is positive, its 95% CI excludes zero, and guardrails are met.",
         "Requires evidence of financial value.",
         "Review budget capacity and pre-specified segment results."),

        ("Decision Rules", "Optimize or retest",
         "If results are inconclusive, refine incentive or targeting and test again.",
         "An inconclusive result is not proof of no value.",
         "Use a separately powered experiment for new treatment variants."),

        ("Decision Rules", "Stop or redesign",
         "Stop or redesign if financial loss or operational guardrails breach pre-agreed thresholds.",
         "Protects budget and customer experience.",
         "Define monitoring and stopping rules before launch."),
    ]

    rows = [
        dict(zip(headers, (section, item, design, rationale, notes)))
        for section, item, design, rationale, notes in items
    ]

    save_csv("payday_test_plan.csv", headers, rows)


# =========================================================
# 3. SAMPLE SIZE CALCULATOR
# =========================================================

def get_number(prompt, minimum=None, maximum=None):
    while True:
        try:
            value = float(input(prompt).strip())

            if minimum is not None and value < minimum:
                print(f"Value must be >= {minimum}")
                continue

            if maximum is not None and value > maximum:
                print(f"Value must be <= {maximum}")
                continue

            return value

        except ValueError:
            print("Please enter a valid number.")


def calculate_n(sd, mde, alpha, power, attrition):
    import math
    from statistics import NormalDist

    normal = NormalDist()

    z_alpha = normal.inv_cdf(1 - alpha / 2)
    z_power = normal.inv_cdf(power)

    # Required sample size per arm before attrition adjustment
    raw_n = math.ceil(
        2 * ((z_alpha + z_power) ** 2) * (sd ** 2) / (mde ** 2)
    )

    # Adjust for expected unusable/missing outcome records
    adjusted_n = math.ceil(raw_n / (1 - attrition))

    return raw_n, adjusted_n


def get_payday_reference_sd():
    import csv
    from statistics import stdev
    from pathlib import Path

    data_file = (
        BASE_DIR.parent
        / "01_data_generation_economics"
        / "outputs"
        / "main_data_generator_out_development"
        / "campaign_outcomes.csv"
    )

    if not data_file.exists():
        raise FileNotFoundError(f"File not found: {data_file}")

    outcomes = {0: [], 1: []}

    with data_file.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)

        required = {
            "campaign_id",
            "treatment",
            "observed_orders_in_window",
            "contribution_margin_per_order_vnd",
            "discount_spend_vnd",
        }

        missing = required - set(reader.fieldnames or [])

        if missing:
            raise ValueError(f"Missing columns: {sorted(missing)}")

        for row in reader:
            if row["campaign_id"] != "PAYDAY_2025_05":
                continue

            treatment = int(row["treatment"])

            if treatment not in (0, 1):
                raise ValueError("Unexpected treatment value.")

            orders = float(row["observed_orders_in_window"])
            margin = float(row["contribution_margin_per_order_vnd"])
            discount = float(row["discount_spend_vnd"])

            net_contribution = orders * margin - discount
            outcomes[treatment].append(net_contribution)

    control = outcomes[0]
    treatment = outcomes[1]

    if len(control) < 2 or len(treatment) < 2:
        raise ValueError("Insufficient observations in one or both groups.")

    # Pooled within-group standard deviation
    pooled_sd = math.sqrt(
        (
            (len(control) - 1) * stdev(control) ** 2
            + (len(treatment) - 1) * stdev(treatment) ** 2
        )
        / (len(control) + len(treatment) - 2)
    )

    print("\nPAYDAY REFERENCE DATA")
    print("-" * 55)
    print(f"Source: {data_file}")
    print(f"Control customers: {len(control):,}")
    print(f"Treatment customers: {len(treatment):,}")
    print(f"Control SD: {stdev(control):,.2f} VND")
    print(f"Treatment SD: {stdev(treatment):,.2f} VND")
    print(f"Pooled SD: {pooled_sd:,.2f} VND")
    print("-" * 55)

    return pooled_sd


def run_sample_size():
    print("\nPAYDAY SAMPLE SIZE CALCULATOR")
    print("Reference SD will be calculated automatically.")

    sd = get_payday_reference_sd()

    print("\nDefine the business minimum detectable effect (MDE).")
    print("Example: 500 means an improvement of 500 VND/customer.")
    mde = get_number(
        "Enter MDE (VND/customer): ",
        0.000001
    )

    alpha = get_number(
        "Significance level (default 0.05): ",
        0.000001,
        0.999999
    )

    power = get_number(
        "Desired statistical power (default 0.80): ",
        0.500001,
        0.999999
    )

    attrition = get_number(
        "Expected attrition rate (default 0.05): ",
        0,
        0.99
    )

    n, adjusted = calculate_n(
        sd=sd,
        mde=mde,
        alpha=alpha,
        power=power,
        attrition=attrition
    )

    print("\n" + "=" * 55)
    print("SAMPLE SIZE RESULT")
    print("=" * 55)
    print(f"Reference SD:       {sd:,.2f} VND")
    print(f"MDE:                {mde:,.2f} VND/customer")
    print(f"Alpha:              {alpha:.3f}")
    print(f"Power:              {power:.3f}")
    print(f"Attrition:          {attrition:.1%}")
    print("-" * 55)
    print(f"Treatment:          {adjusted:,}")
    print(f"Control:            {adjusted:,}")
    print(f"TOTAL REQUIRED:     {2 * adjusted:,}")
    print("=" * 55)

    scenarios = [
        ("Smaller effect", 0.75 * mde),
        ("Base MDE", mde),
        ("Larger effect", 1.25 * mde),
    ]

    headers = [
        "scenario",
        "reference_sd_vnd",
        "mde_vnd_per_customer",
        "alpha",
        "power",
        "attrition_rate",
        "treatment_n",
        "control_n",
        "total_n",
    ]

    rows = []

    for name, scenario_mde in scenarios:
        raw_n, adjusted_n = calculate_n(
            sd,
            scenario_mde,
            alpha,
            power,
            attrition
        )

        rows.append({
            "scenario": name,
            "reference_sd_vnd": round(sd, 2),
            "mde_vnd_per_customer": round(scenario_mde, 2),
            "alpha": alpha,
            "power": power,
            "attrition_rate": attrition,
            "treatment_n": adjusted_n,
            "control_n": adjusted_n,
            "total_n": 2 * adjusted_n,
        })

    save_csv(
        "payday_sample_size_results.csv",
        headers,
        rows
    )



# =========================================================
# MAIN MENU
# =========================================================

def main():
    while True:
        print("\n" + "=" * 55)
        print("SWIFTGO - COMMERCIAL ANALYSIS")
        print("=" * 55)
        print("1. Create Commercial Decision Log")
        print("2. Create Payday Test Plan")
        print("3. Calculate Payday Sample Size")
        print("0. Exit")
        print("=" * 55)

        choice = input("Select function: ").strip()

        try:
            if choice == "1":
                create_decision_log()

            elif choice == "2":
                create_payday_test_plan()

            elif choice == "3":
                run_sample_size()

            elif choice == "0":
                print("Exiting Commercial Analysis.")
                break

            else:
                print("Invalid selection.")

        except Exception as error:
            print(f"\nERROR: {error}")

        input("\nPress Enter to continue...")


if __name__ == "__main__":
    main()

