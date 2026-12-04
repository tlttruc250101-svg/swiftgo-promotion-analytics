
from pathlib import Path

import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import statsmodels.formula.api as smf


# =========================================================
# 1. LOAD AND VALIDATE DATA
# =========================================================

BASE_DIR = Path(__file__).resolve().parents[1]
INPUT_DIR = BASE_DIR / "inputs"
OUTPUT_ROOT = BASE_DIR / "outputs"
INPUT_FILE = INPUT_DIR / "vip_propensity_input.csv"
INPUT_FILE = BASE_DIR / "vip_propensity_input.csv"
OUTPUT_DIR = OUTPUT_ROOT / "vip_propensity_results"

OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

df = pd.read_csv(INPUT_FILE)

required_columns = [
    "customer_id",
    "campaign_id",
    "treatment",
    "city",
    "orders_90d",
    "recency_days",
]

missing_columns = [
    col for col in required_columns if col not in df.columns
]

if missing_columns:
    raise ValueError(f"Missing columns: {missing_columns}")

df = df[required_columns].copy()

df["treatment"] = pd.to_numeric(
    df["treatment"], errors="raise"
).astype(int)

df["orders_90d"] = pd.to_numeric(
    df["orders_90d"], errors="raise"
)

df["recency_days"] = pd.to_numeric(
    df["recency_days"], errors="raise"
)

df["city"] = df["city"].astype(str).str.strip()

if len(df) != 496:
    raise ValueError(f"Expected 496 rows, found {len(df)}")

if set(df["treatment"].unique()) != {0, 1}:
    raise ValueError("Treatment must contain both 0 and 1")

if df["treatment"].value_counts().to_dict() != {1: 263, 0: 233}:
    raise ValueError("Treatment/control counts do not match expected counts")

if df[required_columns].isnull().any().any():
    raise ValueError("Missing values detected")

if df["customer_id"].duplicated().any():
    raise ValueError("Duplicate customer_id detected")

print("Data validation passed.")
print(df["treatment"].value_counts().sort_index())


# =========================================================
# 2. STANDARDIZE CONTINUOUS COVARIATES
# =========================================================

for col in ["orders_90d", "recency_days"]:
    mean_value = df[col].mean()
    std_value = df[col].std(ddof=0)

    df[f"{col}_z"] = (
        df[col] - mean_value
    ) / std_value


# =========================================================
# 3. FIT PROPENSITY SCORE MODEL
# =========================================================

formula = (
    "treatment ~ "
    "orders_90d_z "
    "+ recency_days_z "
    "+ C(city)"
)

model = smf.logit(
    formula=formula,
    data=df
).fit(disp=False, maxiter=200)

df["propensity_score"] = model.predict(df)


# =========================================================
# 4. MODEL OUTPUT
# =========================================================

with open(
    OUTPUT_DIR / "logistic_model_summary.txt",
    "w",
    encoding="utf-8"
) as f:
    f.write(model.summary().as_text())

print("\nPROPENSITY SCORE MODEL")
print(model.summary())


# =========================================================
# 5. PROPENSITY SCORE DISTRIBUTION
# =========================================================

summary = (
    df.groupby("treatment")["propensity_score"]
    .agg(
        count="count",
        mean="mean",
        std="std",
        min="min",
        p01=lambda x: x.quantile(0.01),
        p05=lambda x: x.quantile(0.05),
        median="median",
        p95=lambda x: x.quantile(0.95),
        p99=lambda x: x.quantile(0.99),
        max="max",
    )
    .reset_index()
)

summary["group"] = summary["treatment"].map({
    0: "Control",
    1: "Treatment"
})

summary.to_csv(
    OUTPUT_DIR / "propensity_score_summary.csv",
    index=False
)

print("\nPROPENSITY SCORE DISTRIBUTION")
print(summary.to_string(index=False))


# =========================================================
# 6. COMMON SUPPORT: RANGE CHECK
# =========================================================

treatment_scores = df.loc[
    df["treatment"] == 1, "propensity_score"
]

control_scores = df.loc[
    df["treatment"] == 0, "propensity_score"
]

common_lower = max(
    treatment_scores.min(),
    control_scores.min()
)

common_upper = min(
    treatment_scores.max(),
    control_scores.max()
)

if common_lower <= common_upper:

    outside_support = (
        (df["propensity_score"] < common_lower)
        | (df["propensity_score"] > common_upper)
    )

    overlap_report = []

    for group_value, group_name in [
        (1, "Treatment"),
        (0, "Control")
    ]:
        group = df[df["treatment"] == group_value]

        outside_count = int(
            outside_support.loc[group.index].sum()
        )

        overlap_report.append({
            "group": group_name,
            "total_customers": len(group),
            "outside_range": outside_count,
            "inside_range": len(group) - outside_count,
            "outside_pct": (
                outside_count / len(group) * 100
            )
        })

else:
    overlap_report = []
    print("WARNING: No intersection between score ranges.")


overlap_df = pd.DataFrame(overlap_report)

overlap_df.to_csv(
    OUTPUT_DIR / "common_support_range_check.csv",
    index=False
)

print("\nCOMMON SUPPORT RANGE")
print(f"Lower bound: {common_lower:.4f}")
print(f"Upper bound: {common_upper:.4f}")
print(overlap_df.to_string(index=False))


# =========================================================
# 7. SAVE CUSTOMER-LEVEL PROPENSITY SCORES
# =========================================================

df.to_csv(
    OUTPUT_DIR / "vip_propensity_scores.csv",
    index=False
)


# =========================================================
# 8. PLOT DISTRIBUTION
# =========================================================

plt.figure(figsize=(9, 5))

plt.hist(
    control_scores,
    bins=20,
    alpha=0.55,
    density=True,
    label="Control"
)

plt.hist(
    treatment_scores,
    bins=20,
    alpha=0.55,
    density=True,
    label="Treatment"
)

plt.axvline(
    common_lower,
    linestyle="--",
    label="Common support lower"
)

plt.axvline(
    common_upper,
    linestyle="--",
    label="Common support upper"
)

plt.xlabel("Propensity Score")
plt.ylabel("Density")
plt.title("VIP Campaign - Propensity Score Distribution")
plt.legend()
plt.tight_layout()

plt.savefig(
    OUTPUT_DIR / "propensity_score_distribution.png",
    dpi=150
)

plt.close()


# =========================================================
# 9. FINISH
# =========================================================

print("\nAnalysis completed.")
print(f"Output folder: {OUTPUT_DIR}")
