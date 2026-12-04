
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.formula.api as smf


BASE_DIR = Path(__file__).resolve().parents[1]
INPUT_DIR = BASE_DIR / "inputs"
OUTPUT_ROOT = BASE_DIR / "outputs"
INPUT_FILE = INPUT_DIR / "vip_propensity_input.csv"
OUTCOME_FILE = INPUT_DIR / "vip_campaign_outcomes.csv"

INPUT_FILE = BASE_DIR / "vip_propensity_input.csv"
OUTCOME_FILE = BASE_DIR / "vip_campaign_outcomes.csv"

OUTPUT_DIR = OUTPUT_ROOT / "vip_aipw_support_sensitivity_results"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

OUTCOMES = [
    "observed_orders_in_window",
    "discount_spend_vnd",
    "net_contribution_vnd",
]

SPECS = {
    "linear": {
        "ps": (
            "treatment ~ orders_90d_z "
            "+ recency_days_z + C(city)"
        ),
        "outcome": (
            "outcome ~ orders_90d_z "
            "+ recency_days_z + C(city)"
        ),
    },
    "quadratic": {
        "ps": (
            "treatment ~ orders_90d_z "
            "+ recency_days_z "
            "+ I(orders_90d_z ** 2) "
            "+ I(recency_days_z ** 2) "
            "+ C(city)"
        ),
        "outcome": (
            "outcome ~ orders_90d_z "
            "+ recency_days_z "
            "+ I(orders_90d_z ** 2) "
            "+ I(recency_days_z ** 2) "
            "+ C(city)"
        ),
    },
}


# ------------------------------------------------------------
# 1. LOAD DATA
# ------------------------------------------------------------

x = pd.read_csv(INPUT_FILE)
y = pd.read_csv(OUTCOME_FILE)

df = x.merge(
    y,
    on=["customer_id", "campaign_id"],
    how="inner",
    suffixes=("_input", "_outcome"),
    validate="one_to_one",
)

if len(df) != len(x) or len(df) != len(y):
    raise ValueError("Input and outcome row counts do not match.")

if not (
    df["treatment_input"].astype(int)
    == df["treatment_outcome"].astype(int)
).all():
    raise ValueError("Treatment labels mismatch.")

df["treatment"] = df["treatment_input"].astype(int)

df["net_contribution_vnd"] = (
    df["observed_orders_in_window"]
    * df["contribution_margin_per_order_vnd"]
    - df["discount_spend_vnd"]
)

df["orders_90d_z"] = (
    df["orders_90d"] - df["orders_90d"].mean()
) / df["orders_90d"].std(ddof=0)

df["recency_days_z"] = (
    df["recency_days"] - df["recency_days"].mean()
) / df["recency_days"].std(ddof=0)


# ------------------------------------------------------------
# 2. AIPW FUNCTION
# ------------------------------------------------------------

def calculate_aipw(data, outcome, spec):

    treated = data.loc[data["treatment"] == 1].copy()
    control = data.loc[data["treatment"] == 0].copy()

    ps_model = smf.logit(
        spec["ps"],
        data=data,
    ).fit(disp=False, maxiter=200)

    if not ps_model.mle_retvals.get("converged", False):
        raise RuntimeError("Propensity model did not converge.")

    data = data.copy()
    data["ps"] = ps_model.predict(data)

    if ((data["ps"] <= 0) | (data["ps"] >= 1)).any():
        raise ValueError("Invalid propensity score.")

    treated = data.loc[data["treatment"] == 1].copy()
    control = data.loc[data["treatment"] == 0].copy()

    weights = control["ps"] / (1 - control["ps"])

    control_model_data = control.copy()
    control_model_data["outcome"] = control_model_data[outcome]

    outcome_model = smf.ols(
        spec["outcome"],
        data=control_model_data,
    ).fit()

    m0_t = outcome_model.predict(treated)
    m0_c = outcome_model.predict(control)

    residuals = (
        control[outcome].to_numpy(dtype=float)
        - m0_c.to_numpy(dtype=float)
    )

    correction = np.average(
        residuals,
        weights=weights.to_numpy(dtype=float),
    )

    estimated_y0 = m0_t.mean() + correction

    att = treated[outcome].mean() - estimated_y0

    ess = (
        weights.sum() ** 2
        / np.sum(weights.to_numpy(dtype=float) ** 2)
    )

    return float(att), float(ess), float(weights.max())


# ------------------------------------------------------------
# 3. MODEL-SPECIFIC COMMON SUPPORT
# ------------------------------------------------------------

rows = []
sample_rows = []

print("=" * 65)
print("VIP AIPW - COMMON SUPPORT SENSITIVITY")
print("=" * 65)

for spec_name, spec in SPECS.items():

    ps_model = smf.logit(
        spec["ps"],
        data=df,
    ).fit(disp=False, maxiter=200)

    if not ps_model.mle_retvals.get("converged", False):
        raise RuntimeError(
            f"{spec_name} propensity model did not converge."
        )

    scored = df.copy()
    scored["ps"] = ps_model.predict(scored)

    ps_t = scored.loc[
        scored["treatment"] == 1, "ps"
    ]

    ps_c = scored.loc[
        scored["treatment"] == 0, "ps"
    ]

    lower = max(ps_t.min(), ps_c.min())
    upper = min(ps_t.max(), ps_c.max())

    sample = scored.loc[
        scored["ps"].between(
            lower,
            upper,
            inclusive="both",
        )
    ].copy().reset_index(drop=True)

    n_t = int((sample["treatment"] == 1).sum())
    n_c = int((sample["treatment"] == 0).sum())

    print(f"\n{spec_name.upper()} COMMON SUPPORT")
    print(f"Range: [{lower:.6f}, {upper:.6f}]")
    print(f"Treatment retained: {n_t}")
    print(f"Control retained: {n_c}")

    if n_t == 0 or n_c == 0:
        raise ValueError("Empty group after common-support restriction.")

    sample_rows.append({
        "specification": spec_name,
        "support_lower": lower,
        "support_upper": upper,
        "treatment_retained": n_t,
        "control_retained": n_c,
        "treatment_excluded": 263 - n_t,
        "control_excluded": 233 - n_c,
    })

    for outcome in OUTCOMES:

        att, ess, max_weight = calculate_aipw(
            sample,
            outcome,
            spec,
        )

        rows.append({
            "specification": spec_name,
            "outcome": outcome,
            "ATT_AIPW": att,
            "control_ESS": ess,
            "max_control_weight": max_weight,
            "treatment_n": n_t,
            "control_n": n_c,
            "support_lower": lower,
            "support_upper": upper,
        })

        print(f"{outcome}: ATT = {att:,.4f}")

results = pd.DataFrame(rows)
samples = pd.DataFrame(sample_rows)

results.to_csv(
    OUTPUT_DIR / "vip_aipw_support_sensitivity.csv",
    index=False,
)

samples.to_csv(
    OUTPUT_DIR / "vip_aipw_support_samples.csv",
    index=False,
)

print("\nFINAL RESULTS")
print(results.to_string(index=False))

print("\nSAMPLE RETENTION")
print(samples.to_string(index=False))

print("\nExported to:")
print(OUTPUT_DIR.resolve())

