
import csv
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
OUTPUT_DIR = BASE_DIR / "outputs"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
OUTPUT_FILE = OUTPUT_DIR / "payday_test_plan.csv"

headers = [
    "section",
    "item",
    "recommended_design",
    "business_rationale",
    "implementation_notes",
]

rows = [
    {
        "section": "Objective",
        "item": "Experiment objective",
        "recommended_design": (
            "Determine whether the Payday promotion generates positive "
            "incremental net contribution."
        ),
        "business_rationale": (
            "The previous experiment showed positive incremental order volume "
            "but did not establish positive incremental net contribution."
        ),
        "implementation_notes": (
            "Use a randomized controlled experiment. Treat this as a new test, "
            "not a continuation of the previous campaign."
        ),
    },
    {
        "section": "Hypothesis",
        "item": "Primary hypothesis",
        "recommended_design": (
            "The 3,000 VND voucher increases net contribution per assigned "
            "eligible customer compared with no voucher."
        ),
        "business_rationale": (
            "Order growth alone is insufficient if incremental discount costs "
            "exceed incremental contribution."
        ),
        "implementation_notes": (
            "Define the hypothesis and analysis plan before launching the test."
        ),
    },
    {
        "section": "Population",
        "item": "Eligible population",
        "recommended_design": (
            "Customers who satisfy the campaign eligibility rules before "
            "random assignment."
        ),
        "business_rationale": (
            "Eligibility must be determined before treatment assignment to "
            "avoid selection bias."
        ),
        "implementation_notes": (
            "Freeze eligibility rules and the eligible customer list before "
            "randomization."
        ),
    },
    {
        "section": "Randomization",
        "item": "Assignment method",
        "recommended_design": (
            "Randomly assign eligible customers to treatment or control, "
            "stratified by city and pre-campaign customer segment."
        ),
        "business_rationale": (
            "Stratification helps maintain comparable treatment and control "
            "groups across important customer groups and locations."
        ),
        "implementation_notes": (
            "Use city x observed_segment strata. Check that each stratum has "
            "customers in both groups."
        ),
    },
    {
        "section": "Randomization",
        "item": "Treatment allocation",
        "recommended_design": (
            "Use 50% treatment and 50% control as the initial design."
        ),
        "business_rationale": (
            "A balanced allocation is generally statistically efficient for "
            "comparing two groups with similar per-customer variance."
        ),
        "implementation_notes": (
            "Confirm the allocation after sample-size and budget calculations. "
            "If budget requires an unequal split, recalculate statistical power."
        ),
    },
    {
        "section": "Treatment",
        "item": "Treatment group",
        "recommended_design": (
            "Eligible customers receive a 3,000 VND Payday voucher under "
            "predefined redemption conditions."
        ),
        "business_rationale": (
            "Testing the existing incentive first isolates whether the current "
            "promotion creates positive incremental financial value."
        ),
        "implementation_notes": (
            "Keep voucher value, minimum order value, expiry, and usage rules "
            "consistent throughout the experiment."
        ),
    },
    {
        "section": "Treatment",
        "item": "Control group",
        "recommended_design": (
            "Eligible customers receive no Payday voucher during the test."
        ),
        "business_rationale": (
            "The control group estimates what customer activity would have "
            "looked like without the promotion."
        ),
        "implementation_notes": (
            "Avoid exposing control customers to the test voucher through "
            "other campaign channels."
        ),
    },
    {
        "section": "Measurement",
        "item": "Primary KPI",
        "recommended_design": (
            "ITT incremental net contribution per assigned eligible customer."
        ),
        "business_rationale": (
            "This captures the financial impact of assigning the promotion, "
            "including discount costs and customers who do not redeem."
        ),
        "implementation_notes": (
            "Calculate treatment mean minus control mean. Include every "
            "randomly assigned customer in the assigned group."
        ),
    },
    {
        "section": "Measurement",
        "item": "Secondary KPIs",
        "recommended_design": (
            "ITT incremental orders per assigned customer; incremental gross "
            "contribution per assigned customer; incremental discount spend "
            "per assigned customer; exposure rate; redemption rate."
        ),
        "business_rationale": (
            "These metrics explain the mechanisms behind the primary "
            "financial outcome."
        ),
        "implementation_notes": (
            "Use redemption and exposure as diagnostic metrics, not substitutes "
            "for the primary ITT outcome."
        ),
    },
    {
        "section": "Measurement",
        "item": "Observation window",
        "recommended_design": (
            "Use a 14-day primary campaign observation window and a separate "
            "60-day follow-up window."
        ),
        "business_rationale": (
            "The 14-day window measures immediate campaign outcomes; the "
            "follow-up can help assess longer-term customer activity."
        ),
        "implementation_notes": (
            "Define exact start and end dates before launch. Report immediate "
            "and follow-up outcomes separately."
        ),
    },
    {
        "section": "Analysis",
        "item": "Primary analysis",
        "recommended_design": (
            "Estimate the treatment-control difference using intention-to-treat "
            "analysis, with a 95% confidence interval."
        ),
        "business_rationale": (
            "ITT preserves the benefit of random assignment and avoids "
            "conditioning the main analysis on post-assignment exposure "
            "or voucher redemption."
        ),
        "implementation_notes": (
            "Consider adjustment for pre-treatment covariates and randomization "
            "strata. Do not adjust for post-treatment variables."
        ),
    },
    {
        "section": "Analysis",
        "item": "Pre-treatment covariates",
        "recommended_design": (
            "Use orders_90d, recency_days, city, and pre-campaign customer "
            "segment where appropriate."
        ),
        "business_rationale": (
            "Pre-treatment customer characteristics can improve precision "
            "and support balance checks."
        ),
        "implementation_notes": (
            "Do not use baseline_order_count from the campaign observation "
            "window as a pre-treatment covariate."
        ),
    },
    {
        "section": "Sample Size",
        "item": "Power calculation",
        "recommended_design": (
            "Calculate sample size before launch using outcome variance, "
            "minimum detectable effect, significance level, and desired power."
        ),
        "business_rationale": (
            "The experiment must be large enough to detect a commercially "
            "meaningful change in net contribution."
        ),
        "implementation_notes": (
            "Set alpha at 0.05 and target power at 0.80 as planning defaults. "
            "Obtain the standard deviation of customer-level net contribution "
            "and agree on the minimum worthwhile effect before calculating N."
        ),
    },
    {
        "section": "Guardrails",
        "item": "Financial guardrails",
        "recommended_design": (
            "Set a maximum total discount budget and monitor discount spend "
            "per assigned customer and budget utilization."
        ),
        "business_rationale": (
            "Prevent an experiment from exceeding its approved financial "
            "exposure while results are being collected."
        ),
        "implementation_notes": (
            "The actual budget cap must be approved by the business owner "
            "before launch; do not infer it from the synthetic dataset."
        ),
    },
    {
        "section": "Guardrails",
        "item": "Operational guardrails",
        "recommended_design": (
            "Monitor voucher abuse, customer complaints, order cancellations, "
            "and operational capacity."
        ),
        "business_rationale": (
            "A financially attractive promotion should not create unacceptable "
            "operational or customer experience costs."
        ),
        "implementation_notes": (
            "Define alert thresholds with the relevant business and operations "
            "owners before launch."
        ),
    },
    {
        "section": "Decision Rules",
        "item": "Scale decision",
        "recommended_design": (
            "Consider scaling when estimated incremental net contribution "
            "is positive, its 95% confidence interval excludes zero, and "
            "all financial and operational guardrails are met."
        ),
        "business_rationale": (
            "Scaling should require evidence of incremental financial value, "
            "not merely higher redemption or order volume."
        ),
        "implementation_notes": (
            "Review budget capacity and whether results are consistent across "
            "important pre-specified segments."
        ),
    },
    {
        "section": "Decision Rules",
        "item": "Optimize or retest decision",
        "recommended_design": (
            "If the estimate is promising but inconclusive, or guardrails "
            "are not met, optimize the incentive or targeting and run another "
            "appropriately powered test."
        ),
        "business_rationale": (
            "An inconclusive result is not proof that the promotion has no value."
        ),
        "implementation_notes": (
            "Potential follow-up: compare voucher levels or eligibility rules "
            "in a separately powered randomized experiment."
        ),
    },
    {
        "section": "Decision Rules",
        "item": "Stop decision",
        "recommended_design": (
            "Stop or redesign if the experiment shows unacceptable financial "
            "loss or breaches a pre-agreed operational guardrail."
        ),
        "business_rationale": (
            "Protect promotion budget and customer experience."
        ),
        "implementation_notes": (
            "Define stopping thresholds and monitoring frequency before launch. "
            "Avoid repeatedly checking significance and stopping opportunistically."
        ),
    },
]

with OUTPUT_FILE.open("w", newline="", encoding="utf-8-sig") as file:
    writer = csv.DictWriter(file, fieldnames=headers)
    writer.writeheader()
    writer.writerows(rows)

# Basic output validation
with OUTPUT_FILE.open("r", newline="", encoding="utf-8-sig") as file:
    reader = csv.DictReader(file)
    saved_rows = list(reader)

assert len(saved_rows) == len(rows), "Row count validation failed."
assert all(
    all(row.get(column, "").strip() for column in headers)
    for row in saved_rows
), "Empty field validation failed."

print("=" * 65)
print("PAYDAY TEST PLAN CREATED")
print("=" * 65)
print(f"File: {OUTPUT_FILE}")
print(f"Records: {len(saved_rows)}")
print(f"Columns: {len(headers)}")
print("Validation: PASSED")
print("Encoding: UTF-8 with BOM")
print("=" * 65)

