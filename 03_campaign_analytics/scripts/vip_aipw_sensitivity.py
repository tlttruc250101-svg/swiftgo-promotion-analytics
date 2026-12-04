
from pathlib import Path
import warnings

import numpy as np
import pandas as pd
import statsmodels.formula.api as smf


# ============================================================
# CONFIG
# ============================================================

BASE_DIR = Path(__file__).resolve().parents[1]
INPUT_DIR = BASE_DIR / "inputs"
OUTPUT_ROOT = BASE_DIR / "outputs"
INPUT_FILE = INPUT_DIR / "vip_propensity_input.csv"
OUTCOME_FILE = INPUT_DIR / "vip_campaign_outcomes.csv"
INPUT_FILE = BASE_DIR / "vip_propensity_input.csv"
OUTCOME_FILE = BASE_DIR / "vip_campaign_outcomes.csv"

OUTPUT_DIR = OUTPUT_ROOT / "vip_aipw_sensitivity_results"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

N_BOOTSTRAP = 2000
RANDOM_SEED = 20261204

OUTCOMES = [
    "observed_orders_in_window",
    "discount_spend_vnd",
    "net_contribution_vnd",
]

SPECS = {
    "linear": {
        "ps_formula": (
            "treatment ~ orders_90d_z "
            "+ recency_days_z + C(city)"
        ),
        "outcome_formula": (
            "outcome ~ orders_90d_z "
            "+ recency_days_z + C(city)"
        ),
    },
    "quadratic": {
        "ps_formula": (
            "treatment ~ orders_90d_z "
            "+ recency_days_z "
            "+ I(orders_90d_z ** 2) "
            "+ I(recency_days_z ** 2) "
            "+ C(city)"
        ),
        "outcome_formula": (
            "outcome ~ orders_90d_z "
            "+ recency_days_z "
            "+ I(orders_90d_z ** 2) "
            "+ I(recency_days_z ** 2) "
            "+ C(city)"
        ),
    },
}


# ============================================================
# 1. LOAD DATA
# ============================================================

print("=" * 65)
print("VIP AIPW - MODEL SPECIFICATION SENSITIVITY")
print("=" * 65)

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
    raise ValueError("Input/outcome row counts do not match.")

if not (
    df["treatment_input"].astype(int)
    == df["treatment_outcome"].astype(int)
).all():
    raise ValueError("Treatment labels do not match.")

df["treatment"] = df["treatment_input"].astype(int)

df["net_contribution_vnd"] = (
    df["observed_orders_in_window"]
    * df["contribution_margin_per_order_vnd"]
    - df["discount_spend_vnd"]
)

if df[OUTCOMES].isna().any().any():
    raise ValueError("Missing outcome values.")

if df[["orders_90d", "recency_days", "city"]].isna().any().any():
    raise ValueError("Missing covariates.")

# Standardize once using the full original sample.
df["orders_90d_z"] = (
    df["orders_90d"] - df["orders_90d"].mean()
) / df["orders_90d"].std(ddof=0)

df["recency_days_z"] = (
    df["recency_days"] - df["recency_days"].mean()
) / df["recency_days"].std(ddof=0)

print(f"Total rows: {len(df)}")


# ============================================================
# 2. DEFINE COMMON SUPPORT USING BASELINE LINEAR PS
# ============================================================

baseline_ps = smf.logit(
    SPECS["linear"]["ps_formula"],
    data=df,
).fit(disp=False, maxiter=200)

if not baseline_ps.mle_retvals.get("converged", False):
    raise RuntimeError("Baseline propensity model did not converge.")

df["baseline_ps"] = baseline_ps.predict(df)

ps_t = df.loc[
    df["treatment"] == 1, "baseline_ps"
]
ps_c = df.loc[
    df["treatment"] == 0, "baseline_ps"
]

support_lower = max(ps_t.min(), ps_c.min())
support_upper = min(ps_t.max(), ps_c.max())

analysis = df.loc[
    df["baseline_ps"].between(
        support_lower,
        support_upper,
        inclusive="both",
    )
].copy().reset_index(drop=True)

print("\nCOMMON SUPPORT")
print(f"Range: [{support_lower:.6f}, {support_upper:.6f}]")
print(
    "Treatment:",
    int((analysis["treatment"] == 1).sum())
)
print(
    "Control:",
    int((analysis["treatment"] == 0).sum())
)


# ============================================================
# 3. AIPW ATT FUNCTION
# ============================================================

def calculate_aipw(data, outcome, spec):
    data = data.copy()

    treated = data.loc[data["treatment"] == 1].copy()
    control = data.loc[data["treatment"] == 0].copy()

    if len(treated) == 0 or len(control) == 0:
        raise ValueError("Empty treatment or control group.")

    # Propensity model
    ps_model = smf.logit(
        spec["ps_formula"],
        data=data,
    ).fit(disp=False, maxiter=200)

    if not ps_model.mle_retvals.get("converged", False):
        raise RuntimeError("Propensity model did not converge.")

    data["ps"] = ps_model.predict(data)

    if ((data["ps"] <= 0) | (data["ps"] >= 1)).any():
        raise ValueError("Invalid propensity score.")

    treated = data.loc[data["treatment"] == 1].copy()
    control = data.loc[data["treatment"] == 0].copy()

    weights = control["ps"] / (1 - control["ps"])

    if not np.isfinite(weights).all():
        raise ValueError("Invalid ATT weights.")

    # Outcome model estimated among controls
    control_model_data = control.copy()
    control_model_data["outcome"] = control_model_data[outcome]

    outcome_model = smf.ols(
        spec["outcome_formula"],
        data=control_model_data,
    ).fit()

    m0_treated = outcome_model.predict(treated)
    m0_control = outcome_model.predict(control)

    residuals = (
        control[outcome].to_numpy(dtype=float)
        - m0_control.to_numpy(dtype=float)
    )

    correction = np.average(
        residuals,
        weights=weights.to_numpy(dtype=float),
    )

    estimated_y0 = m0_treated.mean() + correction
    observed_y1 = treated[outcome].mean()

    att = observed_y1 - estimated_y0

    ess = (
        weights.sum() ** 2
        / np.sum(weights.to_numpy(dtype=float) ** 2)
    )

    return float(att), {
        "treated_mean": float(observed_y1),
        "estimated_y0": float(estimated_y0),
        "control_ESS": float(ess),
        "max_control_weight": float(weights.max()),
    }


# ============================================================
# 4. POINT ESTIMATES
# ============================================================

point_rows = []
diagnostic_rows = []

for spec_name, spec in SPECS.items():
    print(f"\nEstimating {spec_name} specification...")

    for outcome in OUTCOMES:
        estimate, diag = calculate_aipw(
            analysis,
            outcome,
            spec,
        )

        point_rows.append({
            "specification": spec_name,
            "outcome": outcome,
            "ATT": estimate,
        })

        diagnostic_rows.append({
            "specification": spec_name,
            "outcome": outcome,
            **diag,
        })

point_df = pd.DataFrame(point_rows)
diagnostic_df = pd.DataFrame(diagnostic_rows)

print("\nPOINT ESTIMATES")
print(point_df.to_string(index=False))

print("\nDIAGNOSTICS")
print(diagnostic_df.to_string(index=False))


# ============================================================
# 5. STRATIFIED BOOTSTRAP
# ============================================================

print(f"\nBOOTSTRAP: {N_BOOTSTRAP:,} repetitions")

rng = np.random.default_rng(RANDOM_SEED)

treated_original = analysis.loc[
    analysis["treatment"] == 1
].reset_index(drop=True)

control_original = analysis.loc[
    analysis["treatment"] == 0
].reset_index(drop=True)

boot_values = {
    (spec_name, outcome): []
    for spec_name in SPECS
    for outcome in OUTCOMES
}

valid_reps = 0
failed_reps = 0

for b in range(N_BOOTSTRAP):

    idx_t = rng.integers(
        0,
        len(treated_original),
        size=len(treated_original),
    )

    idx_c = rng.integers(
        0,
        len(control_original),
        size=len(control_original),
    )

    boot = pd.concat([
        treated_original.iloc[idx_t],
        control_original.iloc[idx_c],
    ], ignore_index=True)

    try:
        current_results = {}

        for spec_name, spec in SPECS.items():
            for outcome in OUTCOMES:
                estimate, _ = calculate_aipw(
                    boot,
                    outcome,
                    spec,
                )
                current_results[(spec_name, outcome)] = estimate

        for key, estimate in current_results.items():
            boot_values[key].append(estimate)

        valid_reps += 1

    except Exception:
        failed_reps += 1

    if (b + 1) % 500 == 0:
        print(
            f"Completed {b + 1}/{N_BOOTSTRAP}; "
            f"valid={valid_reps}; failed={failed_reps}"
        )

print(f"\nValid repetitions: {valid_reps}")
print(f"Failed repetitions: {failed_reps}")

if valid_reps < 0.90 * N_BOOTSTRAP:
    raise RuntimeError("Too many failed bootstrap repetitions.")


# ============================================================
# 6. FINAL RESULTS
# ============================================================

final_rows = []

for _, row in point_df.iterrows():
    key = (row["specification"], row["outcome"])
    values = np.asarray(boot_values[key], dtype=float)

    final_rows.append({
        "specification": row["specification"],
        "outcome": row["outcome"],
        "ATT": row["ATT"],
        "bootstrap_SE": values.std(ddof=1),
        "CI_lower_95": np.quantile(values, 0.025),
        "CI_upper_95": np.quantile(values, 0.975),
        "valid_reps": len(values),
    })

final_df = pd.DataFrame(final_rows)

print("\nFINAL SENSITIVITY RESULTS")
print(final_df.to_string(index=False))


# ============================================================
# 7. EXPORT
# ============================================================

final_df.to_csv(
    OUTPUT_DIR / "vip_aipw_sensitivity_estimates.csv",
    index=False,
)

diagnostic_df.to_csv(
    OUTPUT_DIR / "vip_aipw_sensitivity_diagnostics.csv",
    index=False,
)

point_df.to_csv(
    OUTPUT_DIR / "vip_aipw_sensitivity_point_estimates.csv",
    index=False,
)

print("\nExported to:")
print(OUTPUT_DIR.resolve())

print("\nSensitivity analysis completed.")

