
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.api as sm


BASE_DIR = Path(__file__).resolve().parents[1]
INPUT_DIR = BASE_DIR / "inputs"
OUTPUT_ROOT = BASE_DIR / "outputs"
INPUT_FILE = OUTPUT_ROOT / "vip_att_results" / "vip_att_matched_pair_differences.csv"

INPUT_FILE = (
    BASE_DIR
    / "vip_att_results"
    / "vip_att_matched_pair_differences.csv"
)

OUTPUT_DIR = OUTPUT_ROOT / "vip_att_results"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

pairs = pd.read_csv(INPUT_FILE)

required = [
    "control_customer_id",
    "diff_orders",
    "diff_discount",
    "diff_net_contribution",
]

missing = [c for c in required if c not in pairs.columns]

if missing:
    raise ValueError(f"Missing columns: {missing}")

if pairs[required].isnull().any().any():
    raise ValueError("Missing values detected")

outcomes = {
    "orders": "diff_orders",
    "discount_spend_vnd": "diff_discount",
    "net_contribution_vnd": "diff_net_contribution",
}

results = []

for outcome_name, diff_col in outcomes.items():

    y = pairs[diff_col].astype(float)

    X = pd.DataFrame({
        "Intercept": np.ones(len(pairs))
    })

    model = sm.OLS(y, X).fit(
        cov_type="cluster",
        cov_kwds={
            "groups": pairs["control_customer_id"],
            "use_correction": True,
            "df_correction": True,
        },
        use_t=True,
    )

    estimate = model.params["Intercept"]
    se = model.bse["Intercept"]
    p_value = model.pvalues["Intercept"]

    ci = model.conf_int().loc["Intercept"]

    results.append({
        "outcome": outcome_name,
        "matched_pairs": len(pairs),
        "unique_control_clusters": (
            pairs["control_customer_id"].nunique()
        ),
        "ATT": estimate,
        "cluster_robust_SE": se,
        "t_statistic": model.tvalues["Intercept"],
        "p_value": p_value,
        "CI_lower": ci.iloc[0],
        "CI_upper": ci.iloc[1],
    })

results_df = pd.DataFrame(results)

results_df.to_csv(
    OUTPUT_DIR / "vip_att_cluster_robust_results.csv",
    index=False
)

print("\nVIP ATT - CLUSTER ROBUST INFERENCE")
print(results_df.to_string(index=False))

print("\nNote:")
print(
    "SE clustered by control_customer_id. "
    "Inference is conditional on the matched pairs "
    "and does not fully account for propensity-score "
    "estimation or matching selection."
)

