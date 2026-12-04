
from pathlib import Path

import numpy as np
import pandas as pd


# =========================================================
# 1. LOAD PROPENSITY SCORES
# =========================================================

BASE_DIR = Path(__file__).resolve().parents[1]
INPUT_DIR = BASE_DIR / "inputs"
OUTPUT_ROOT = BASE_DIR / "outputs"
INPUT_FILE = OUTPUT_ROOT / "vip_propensity_results" / "vip_propensity_scores.csv"
INPUT_FILE = (
    BASE_DIR
    / "vip_propensity_results"
    / "vip_propensity_scores.csv"
)

OUTPUT_DIR = OUTPUT_ROOT / "vip_matching_results"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

df = pd.read_csv(INPUT_FILE)

df["treatment"] = df["treatment"].astype(int)

# Logit propensity score
eps = 1e-6

ps = df["propensity_score"].clip(
    lower=eps,
    upper=1 - eps
)

df["logit_ps"] = np.log(ps / (1 - ps))


# =========================================================
# 2. DEFINE COMMON SUPPORT
# =========================================================

treated = df[df["treatment"] == 1].copy()
control = df[df["treatment"] == 0].copy()

lower = max(
    treated["propensity_score"].min(),
    control["propensity_score"].min()
)

upper = min(
    treated["propensity_score"].max(),
    control["propensity_score"].max()
)

treated_support = treated[
    treated["propensity_score"].between(lower, upper)
].copy()

control_support = control[
    control["propensity_score"].between(lower, upper)
].copy()

print("COMMON SUPPORT")
print(f"Lower: {lower:.4f}")
print(f"Upper: {upper:.4f}")
print(f"Treatment inside support: {len(treated_support)}")
print(f"Control inside support: {len(control_support)}")


# =========================================================
# 3. CALIPER
# =========================================================

caliper = 0.2 * df["logit_ps"].std(ddof=1)

print(f"\nCaliper: {caliper:.4f}")


# =========================================================
# 4. 1:1 NEAREST-NEIGHBOR MATCHING
#    Exact matching on city
#    Matching with replacement
# =========================================================

pairs = []
unmatched_treated = []

for _, t in treated_support.iterrows():

    candidates = control_support[
        control_support["city"] == t["city"]
    ].copy()

    if candidates.empty:
        unmatched_treated.append(t["customer_id"])
        continue

    candidates["distance"] = np.abs(
        candidates["logit_ps"] - t["logit_ps"]
    )

    best = candidates.loc[
        candidates["distance"].idxmin()
    ]

    if best["distance"] > caliper:
        unmatched_treated.append(t["customer_id"])
        continue

    pairs.append({
        "match_id": len(pairs) + 1,
        "treated_customer_id": t["customer_id"],
        "control_customer_id": best["customer_id"],
        "city": t["city"],
        "treated_ps": t["propensity_score"],
        "control_ps": best["propensity_score"],
        "logit_distance": best["distance"],
        "caliper": caliper,
        "orders_90d_t": t["orders_90d"],
        "orders_90d_c": best["orders_90d"],
        "recency_days_t": t["recency_days"],
        "recency_days_c": best["recency_days"],
    })


pairs_df = pd.DataFrame(pairs)

if pairs_df.empty:
    raise ValueError(
        "No matched pairs. Reassess the propensity model "
        "and matching specification."
    )

pairs_df.to_csv(
    OUTPUT_DIR / "vip_matched_pairs.csv",
    index=False
)


# =========================================================
# 5. BUILD MATCHED SAMPLE WEIGHTS
# =========================================================

matched_treated_ids = pairs_df[
    "treated_customer_id"
].tolist()

matched_control_weights = (
    pairs_df["control_customer_id"]
    .value_counts()
)

matched_treated = df[
    df["customer_id"].isin(matched_treated_ids)
].copy()

# One match per treated customer in this algorithm
matched_treated["match_weight"] = 1

matched_control = df[
    df["customer_id"].isin(
        matched_control_weights.index
    )
].copy()

matched_control["match_weight"] = (
    matched_control["customer_id"]
    .map(matched_control_weights)
)

matched_treated["matched_group"] = "Treatment"
matched_control["matched_group"] = "Control"

matched_sample = pd.concat(
    [matched_treated, matched_control],
    ignore_index=True
)

matched_sample.to_csv(
    OUTPUT_DIR / "vip_matched_sample.csv",
    index=False
)


# =========================================================
# 6. STANDARDIZED MEAN DIFFERENCES
# =========================================================

def weighted_mean(values, weights):
    return np.average(values, weights=weights)


def weighted_variance(values, weights):
    mean = weighted_mean(values, weights)
    return np.average(
        (values - mean) ** 2,
        weights=weights
    )


def calculate_smd(
    treatment_values,
    control_values,
    treatment_weights,
    control_weights
):
    mt = weighted_mean(
        treatment_values,
        treatment_weights
    )

    mc = weighted_mean(
        control_values,
        control_weights
    )

    vt = weighted_variance(
        treatment_values,
        treatment_weights
    )

    vc = weighted_variance(
        control_values,
        control_weights
    )

    pooled_sd = np.sqrt((vt + vc) / 2)

    if pooled_sd == 0:
        return 0.0

    return (mt - mc) / pooled_sd


def balance_table(t_df, c_df, tw, cw, stage):

    rows = []

    numeric_variables = [
        "orders_90d",
        "recency_days"
    ]

    for variable in numeric_variables:

        smd = calculate_smd(
            t_df[variable].to_numpy(),
            c_df[variable].to_numpy(),
            tw,
            cw
        )

        rows.append({
            "stage": stage,
            "variable": variable,
            "smd": smd,
            "abs_smd": abs(smd)
        })

    for city in sorted(df["city"].unique()):

        t_dummy = (
            t_df["city"] == city
        ).astype(float).to_numpy()

        c_dummy = (
            c_df["city"] == city
        ).astype(float).to_numpy()

        smd = calculate_smd(
            t_dummy,
            c_dummy,
            tw,
            cw
        )

        rows.append({
            "stage": stage,
            "variable": f"city_{city}",
            "smd": smd,
            "abs_smd": abs(smd)
        })

    return rows


# Before matching: common-support population
before_rows = balance_table(
    treated_support,
    control_support,
    np.ones(len(treated_support)),
    np.ones(len(control_support)),
    "Before matching - common support"
)

# After matching: matched sample
after_rows = balance_table(
    matched_treated,
    matched_control,
    matched_treated["match_weight"].to_numpy(),
    matched_control["match_weight"].to_numpy(),
    "After matching"
)

balance_df = pd.DataFrame(
    before_rows + after_rows
)

balance_df.to_csv(
    OUTPUT_DIR / "vip_matching_balance.csv",
    index=False
)


# =========================================================
# 7. MATCHING SUMMARY
# =========================================================

summary = pd.DataFrame([{
    "treatment_inside_common_support": len(treated_support),
    "control_inside_common_support": len(control_support),
    "matched_treatment": len(pairs_df),
    "unmatched_treatment": len(unmatched_treated),
    "matching_rate_pct": (
        len(pairs_df) / len(treated_support) * 100
    ),
    "unique_controls_used": (
        pairs_df["control_customer_id"].nunique()
    ),
    "caliper": caliper,
}])

summary.to_csv(
    OUTPUT_DIR / "vip_matching_summary.csv",
    index=False
)

print("\nMATCHING SUMMARY")
print(summary.to_string(index=False))

print("\nCOVARIATE BALANCE")
print(
    balance_df.to_string(index=False)
)

print("\nOutput folder:")
print(OUTPUT_DIR)
