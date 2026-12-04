
from pathlib import Path

import numpy as np
import pandas as pd


# =========================================================
# 1. PATHS AND CONFIGURATION
# =========================================================

BASE_DIR = Path(__file__).resolve().parents[1]
INPUT_DIR = BASE_DIR / "inputs"
OUTPUT_ROOT = BASE_DIR / "outputs"
PAIRS_FILE = OUTPUT_ROOT / "vip_matching_results" / "vip_matched_pairs.csv"
OUTCOMES_FILE = INPUT_DIR / "vip_campaign_outcomes.csv"

PAIRS_FILE = (
    BASE_DIR
    / "vip_matching_results"
    / "vip_matched_pairs.csv"
)

OUTCOMES_FILE = BASE_DIR / "vip_campaign_outcomes.csv"

OUTPUT_DIR = OUTPUT_ROOT / "vip_att_results"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

N_BOOTSTRAP = 2000
RANDOM_SEED = 20261203


# =========================================================
# 2. LOAD DATA
# =========================================================

pairs = pd.read_csv(PAIRS_FILE)
outcomes = pd.read_csv(OUTCOMES_FILE)

required_pair_columns = [
    "match_id",
    "treated_customer_id",
    "control_customer_id",
]

required_outcome_columns = [
    "customer_id",
    "treatment",
    "observed_orders_in_window",
    "discount_spend_vnd",
    "contribution_margin_per_order_vnd",
]

for col in required_pair_columns:
    if col not in pairs.columns:
        raise ValueError(f"Missing pair column: {col}")

for col in required_outcome_columns:
    if col not in outcomes.columns:
        raise ValueError(f"Missing outcome column: {col}")

if pairs["match_id"].duplicated().any():
    raise ValueError("Duplicate match_id detected")

if outcomes["customer_id"].duplicated().any():
    raise ValueError("Duplicate customer_id in outcomes")

if outcomes["customer_id"].isnull().any():
    raise ValueError("Missing customer_id in outcomes")


# =========================================================
# 3. VALIDATE MATCHING STRUCTURE
# =========================================================

if len(pairs) != 237:
    raise ValueError(
        f"Expected 237 matched pairs, found {len(pairs)}"
    )

treated_ids = set(pairs["treated_customer_id"])
control_ids = set(pairs["control_customer_id"])

outcome_ids = set(outcomes["customer_id"])

missing_treated = treated_ids - outcome_ids
missing_control = control_ids - outcome_ids

if missing_treated:
    raise ValueError(
        f"Missing treated outcomes: {len(missing_treated)}"
    )

if missing_control:
    raise ValueError(
        f"Missing control outcomes: {len(missing_control)}"
    )

outcomes["treatment"] = pd.to_numeric(
    outcomes["treatment"], errors="raise"
).astype(int)

if not set(outcomes["treatment"].unique()).issubset({0, 1}):
    raise ValueError("Invalid treatment values")

if (outcomes["observed_orders_in_window"] < 0).any():
    raise ValueError("Negative observed orders detected")

if (outcomes["discount_spend_vnd"] < 0).any():
    raise ValueError("Negative discount spend detected")


# =========================================================
# 4. BUILD CUSTOMER-LEVEL OUTCOMES
# =========================================================

numeric_columns = [
    "observed_orders_in_window",
    "discount_spend_vnd",
    "contribution_margin_per_order_vnd",
]

for col in numeric_columns:
    outcomes[col] = pd.to_numeric(
        outcomes[col], errors="raise"
    )

if outcomes[numeric_columns].isnull().any().any():
    raise ValueError("Missing outcome values detected")

outcomes["net_contribution_vnd"] = (
    outcomes["observed_orders_in_window"]
    * outcomes["contribution_margin_per_order_vnd"]
    - outcomes["discount_spend_vnd"]
)

outcome_lookup = outcomes.set_index("customer_id")


# =========================================================
# 5. BUILD MATCHED PAIR DIFFERENCES
# =========================================================

pairs["treated_orders"] = pairs[
    "treated_customer_id"
].map(
    outcome_lookup["observed_orders_in_window"]
)

pairs["control_orders"] = pairs[
    "control_customer_id"
].map(
    outcome_lookup["observed_orders_in_window"]
)

pairs["treated_discount"] = pairs[
    "treated_customer_id"
].map(
    outcome_lookup["discount_spend_vnd"]
)

pairs["control_discount"] = pairs[
    "control_customer_id"
].map(
    outcome_lookup["discount_spend_vnd"]
)

pairs["treated_net_contribution"] = pairs[
    "treated_customer_id"
].map(
    outcome_lookup["net_contribution_vnd"]
)

pairs["control_net_contribution"] = pairs[
    "control_customer_id"
].map(
    outcome_lookup["net_contribution_vnd"]
)


# Validate treatment labels against pair IDs
treated_labels = pairs["treated_customer_id"].map(
    outcome_lookup["treatment"]
)

control_labels = pairs["control_customer_id"].map(
    outcome_lookup["treatment"]
)

if not (treated_labels == 1).all():
    raise ValueError("Treated ID has non-treatment outcome")

if not (control_labels == 0).all():
    raise ValueError("Control ID has non-control outcome")


# Pair-level differences
pairs["diff_orders"] = (
    pairs["treated_orders"] - pairs["control_orders"]
)

pairs["diff_discount"] = (
    pairs["treated_discount"] - pairs["control_discount"]
)

pairs["diff_net_contribution"] = (
    pairs["treated_net_contribution"]
    - pairs["control_net_contribution"]
)

pairs.to_csv(
    OUTPUT_DIR / "vip_att_matched_pair_differences.csv",
    index=False
)


# =========================================================
# 6. CONTROL REUSE DIAGNOSTICS
# =========================================================

control_reuse = (
    pairs["control_customer_id"]
    .value_counts()
    .rename_axis("control_customer_id")
    .reset_index(name="times_matched")
)

reuse_summary = pd.DataFrame([{
    "matched_pairs": len(pairs),
    "unique_treated": pairs["treated_customer_id"].nunique(),
    "unique_controls": pairs["control_customer_id"].nunique(),
    "controls_reused": int(
        (control_reuse["times_matched"] > 1).sum()
    ),
    "maximum_reuse": int(
        control_reuse["times_matched"].max()
    ),
}])

control_reuse.to_csv(
    OUTPUT_DIR / "control_reuse_frequency.csv",
    index=False
)

reuse_summary.to_csv(
    OUTPUT_DIR / "control_reuse_summary.csv",
    index=False
)


# =========================================================
# 7. POINT ESTIMATES
# =========================================================

outcome_map = {
    "orders": "diff_orders",
    "discount_spend_vnd": "diff_discount",
    "net_contribution_vnd": "diff_net_contribution",
}

att_rows = []

for outcome_name, diff_col in outcome_map.items():

    differences = pairs[diff_col].to_numpy(dtype=float)

    att_rows.append({
        "outcome": outcome_name,
        "matched_pairs": len(differences),
        "ATT": differences.mean(),
        "SD_pair_difference": differences.std(ddof=1),
        "SE_naive_pair": (
            differences.std(ddof=1)
            / np.sqrt(len(differences))
        ),
    })

att_table = pd.DataFrame(att_rows)


# =========================================================
# 8. BOOTSTRAP AT ORIGINAL CUSTOMER LEVEL
# =========================================================

# Resample original customers within treatment groups.
# Rebuild the matched-pair mean using multiplicity weights.
#
# This preserves the original pair mapping and accounts
# for repeated use of control IDs through customer weights.
#
# It is an approximate sensitivity procedure, not an
# exact design-based variance estimator for PSM.

rng = np.random.default_rng(RANDOM_SEED)

treated_unique = pairs[
    "treated_customer_id"
].drop_duplicates().to_numpy()

control_unique = pairs[
    "control_customer_id"
].drop_duplicates().to_numpy()

treated_pair_ids = pairs[
    "treated_customer_id"
].to_numpy()

control_pair_ids = pairs[
    "control_customer_id"
].to_numpy()

bootstrap_results = {
    name: [] for name in outcome_map
}

treated_outcomes = outcome_lookup
control_outcomes = outcome_lookup

for b in range(N_BOOTSTRAP):

    sampled_treated = rng.choice(
        treated_unique,
        size=len(treated_unique),
        replace=True
    )

    sampled_control = rng.choice(
        control_unique,
        size=len(control_unique),
        replace=True
    )

    treated_counts = pd.Series(
        sampled_treated
    ).value_counts()

    control_counts = pd.Series(
        sampled_control
    ).value_counts()

    treated_weights = pd.Series(
        treated_pair_ids
    ).map(treated_counts).fillna(0).to_numpy()

    control_weights = pd.Series(
        control_pair_ids
    ).map(control_counts).fillna(0).to_numpy()

    pair_weights = treated_weights * control_weights

    if pair_weights.sum() == 0:
        continue

    for name, diff_col in outcome_map.items():

        differences = pairs[
            diff_col
        ].to_numpy(dtype=float)

        estimate = np.average(
            differences,
            weights=pair_weights
        )

        bootstrap_results[name].append(estimate)


# =========================================================
# 9. BOOTSTRAP INTERVALS
# =========================================================

for name in outcome_map:

    values = np.asarray(
        bootstrap_results[name],
        dtype=float
    )

    if len(values) < 500:
        raise ValueError(
            f"Insufficient bootstrap replications for {name}: "
            f"{len(values)}"
        )

    mask = att_table["outcome"] == name

    att_table.loc[mask, "bootstrap_reps_valid"] = len(values)

    att_table.loc[mask, "bootstrap_SE"] = values.std(ddof=1)

    att_table.loc[mask, "bootstrap_CI_lower"] = np.quantile(
        values, 0.025
    )

    att_table.loc[mask, "bootstrap_CI_upper"] = np.quantile(
        values, 0.975
    )


# =========================================================
# 10. SAVE RESULTS
# =========================================================

att_table.to_csv(
    OUTPUT_DIR / "vip_att_estimates.csv",
    index=False
)

# Customer-level matched outcome summary
matched_treated_ids = pairs[
    "treated_customer_id"
].drop_duplicates()

matched_control_weights = (
    pairs["control_customer_id"]
    .value_counts()
)

matched_treated_outcomes = outcomes[
    outcomes["customer_id"].isin(matched_treated_ids)
].copy()

matched_control_outcomes = outcomes[
    outcomes["customer_id"].isin(matched_control_weights.index)
].copy()

matched_control_outcomes["match_weight"] = (
    matched_control_outcomes["customer_id"]
    .map(matched_control_weights)
)

matched_treated_outcomes.to_csv(
    OUTPUT_DIR / "matched_treated_outcomes.csv",
    index=False
)

matched_control_outcomes.to_csv(
    OUTPUT_DIR / "matched_control_weighted_outcomes.csv",
    index=False
)


# =========================================================
# 11. PRINT REPORT
# =========================================================

print("\nDATA VALIDATION: PASS")
print(f"Matched pairs: {len(pairs)}")
print(
    "Unique treated:",
    pairs["treated_customer_id"].nunique()
)
print(
    "Unique controls:",
    pairs["control_customer_id"].nunique()
)

print("\nCONTROL REUSE SUMMARY")
print(reuse_summary.to_string(index=False))

print("\nVIP ATT ESTIMATES")
print(att_table.to_string(index=False))

print("\nBOOTSTRAP VALID REPLICATIONS")
for name, values in bootstrap_results.items():
    print(f"{name}: {len(values)}")

print("\nOutput folder:")
print(OUTPUT_DIR)

