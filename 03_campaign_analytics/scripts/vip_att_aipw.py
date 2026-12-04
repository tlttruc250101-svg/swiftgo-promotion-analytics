
from pathlib import Path
import warnings

import numpy as np
import pandas as pd
import statsmodels.formula.api as smf


# ============================================================
# CONFIGURATION
# ============================================================

BASE_DIR = Path(__file__).resolve().parents[1]
INPUT_DIR = BASE_DIR / "inputs"
OUTPUT_ROOT = BASE_DIR / "outputs"
INPUT_FILE = INPUT_DIR / "vip_propensity_input.csv"
OUTCOME_FILE = INPUT_DIR / "vip_campaign_outcomes.csv"

INPUT_FILE = BASE_DIR / "vip_propensity_input.csv"
OUTCOME_FILE = BASE_DIR / "vip_campaign_outcomes.csv"

OUTPUT_DIR = OUTPUT_ROOT / "vip_att_aipw_results"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

N_BOOTSTRAP = 2000
RANDOM_SEED = 20261203

PS_FORMULA = (
    "treatment ~ orders_90d_z "
    "+ recency_days_z "
    "+ C(city)"
)

# Outcome model is fitted on CONTROL customers only.
OUTCOME_FORMULA = (
    "outcome ~ orders_90d_z "
    "+ recency_days_z "
    "+ C(city)"
)

OUTCOMES = [
    "observed_orders_in_window",
    "discount_spend_vnd",
    "net_contribution_vnd",
]


# ============================================================
# 1. LOAD AND VALIDATE DATA
# ============================================================

print("=" * 65)
print("VIP ATT - AUGMENTED INVERSE PROBABILITY WEIGHTING")
print("=" * 65)

df_input = pd.read_csv(INPUT_FILE)
df_outcome = pd.read_csv(OUTCOME_FILE)

required_input = {
    "customer_id",
    "campaign_id",
    "treatment",
    "city",
    "orders_90d",
    "recency_days",
}

required_outcome = {
    "customer_id",
    "campaign_id",
    "treatment",
    "observed_orders_in_window",
    "discount_spend_vnd",
    "contribution_margin_per_order_vnd",
}

if required_input - set(df_input.columns):
    raise ValueError(
        f"Missing input columns: {required_input - set(df_input.columns)}"
    )

if required_outcome - set(df_outcome.columns):
    raise ValueError(
        f"Missing outcome columns: {required_outcome - set(df_outcome.columns)}"
    )

if df_input["customer_id"].duplicated().any():
    raise ValueError("Duplicate customer_id in input.")

if df_outcome["customer_id"].duplicated().any():
    raise ValueError("Duplicate customer_id in outcomes.")

df = df_input.merge(
    df_outcome,
    on=["customer_id", "campaign_id"],
    how="inner",
    suffixes=("_input", "_outcome"),
    validate="one_to_one",
)

if len(df) != len(df_input) or len(df) != len(df_outcome):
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

if df[OUTCOMES].isna().any().any():
    raise ValueError("Missing outcome values.")

if df[["orders_90d", "recency_days"]].isna().any().any():
    raise ValueError("Missing covariates.")

print(f"Total merged rows: {len(df)}")


# ============================================================
# 2. PREPARE COVARIATES AND ORIGINAL COMMON SUPPORT
# ============================================================

df["orders_90d_z"] = (
    df["orders_90d"] - df["orders_90d"].mean()
) / df["orders_90d"].std(ddof=0)

df["recency_days_z"] = (
    df["recency_days"] - df["recency_days"].mean()
) / df["recency_days"].std(ddof=0)

# Estimate original propensity scores.
ps_model = smf.logit(
    PS_FORMULA,
    data=df,
).fit(disp=False, maxiter=200)

if not ps_model.mle_retvals.get("converged", False):
    raise RuntimeError("Original propensity model did not converge.")

df["propensity_score"] = ps_model.predict(df)

ps_t = df.loc[df["treatment"] == 1, "propensity_score"]
ps_c = df.loc[df["treatment"] == 0, "propensity_score"]

support_lower = max(ps_t.min(), ps_c.min())
support_upper = min(ps_t.max(), ps_c.max())

analysis = df.loc[
    df["propensity_score"].between(
        support_lower,
        support_upper,
        inclusive="both",
    )
].copy()

analysis.reset_index(drop=True, inplace=True)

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

if (
    (analysis["treatment"] == 1).sum() == 0
    or (analysis["treatment"] == 0).sum() == 0
):
    raise ValueError("No treatment/control observations in support.")


# ============================================================
# 3. AIPW ATT ESTIMATOR
# ============================================================

def calculate_aipw(data, outcome):
    """
    ATT doubly robust estimator.

    1. Fit propensity model on the analysis sample.
    2. Fit control outcome regression.
    3. Estimate treated counterfactual Y0 using:
       mean(m0 among treated)
       + weighted mean control residual.

    ATT = mean(Y1 observed among treated)
          - estimated mean(Y0 | treated).
    """

    treated = data.loc[data["treatment"] == 1].copy()
    control = data.loc[data["treatment"] == 0].copy()

    # Propensity score model
    ps_fit = smf.logit(
        PS_FORMULA,
        data=data,
    ).fit(disp=False, maxiter=200)

    if not ps_fit.mle_retvals.get("converged", False):
        raise RuntimeError("Propensity model did not converge.")

    e = ps_fit.predict(data)

    if ((e <= 0) | (e >= 1)).any():
        raise ValueError("Invalid propensity scores.")

    data = data.copy()
    data["ps_aipw"] = e

    treated = data.loc[data["treatment"] == 1].copy()
    control = data.loc[data["treatment"] == 0].copy()

    # ATT propensity weights for controls
    control_weights = (
        control["ps_aipw"] / (1 - control["ps_aipw"])
    )

    if not np.isfinite(control_weights).all():
        raise ValueError("Invalid control weights.")

    # Control outcome regression for each outcome
    control_model_data = control.copy()
    control_model_data["outcome"] = control_model_data[outcome]

    outcome_model = smf.ols(
        OUTCOME_FORMULA,
        data=control_model_data,
    ).fit()

    # Predict untreated potential outcome for treated customers
    treated_prediction_data = treated.copy()

    m0_treated = outcome_model.predict(
        treated_prediction_data
    )

    # Predict untreated potential outcome for control customers
    m0_control = outcome_model.predict(
        control
    )

    # Residuals among controls
    control_residuals = (
        control[outcome].to_numpy(dtype=float)
        - m0_control.to_numpy(dtype=float)
    )

    # Weighted correction term
    weighted_residual_mean = np.average(
        control_residuals,
        weights=control_weights.to_numpy(dtype=float),
    )

    # Estimated counterfactual mean among treated
    estimated_y0_treated = (
        m0_treated.mean()
        + weighted_residual_mean
    )

    observed_y1_treated = treated[outcome].mean()

    att = observed_y1_treated - estimated_y0_treated

    diagnostics = {
        "treated_observed_mean": observed_y1_treated,
        "treated_estimated_y0_mean": estimated_y0_treated,
        "control_effective_sample_size": (
            control_weights.sum() ** 2
            / np.sum(control_weights.to_numpy() ** 2)
        ),
        "max_control_weight": control_weights.max(),
    }

    return float(att), diagnostics


# ============================================================
# 4. POINT ESTIMATES
# ============================================================

point_rows = []
diagnostic_rows = []

for outcome in OUTCOMES:
    estimate, diagnostics = calculate_aipw(
        analysis,
        outcome,
    )

    point_rows.append({
        "outcome": outcome,
        "ATT_AIPW": estimate,
    })

    diagnostic_rows.append({
        "outcome": outcome,
        **diagnostics,
    })

point_df = pd.DataFrame(point_rows)
diagnostic_df = pd.DataFrame(diagnostic_rows)

print("\nAIPW POINT ESTIMATES")
print(point_df.to_string(index=False))

print("\nOUTCOME MODEL DIAGNOSTICS")
print(diagnostic_df.to_string(index=False))


# ============================================================
# 5. BOOTSTRAP WITH MODEL RE-ESTIMATION
# ============================================================

print(f"\nBOOTSTRAP: {N_BOOTSTRAP:,} repetitions")

rng = np.random.default_rng(RANDOM_SEED)

treated_original = analysis.loc[
    analysis["treatment"] == 1
].reset_index(drop=True)

control_original = analysis.loc[
    analysis["treatment"] == 0
].reset_index(drop=True)

bootstrap_results = {
    outcome: [] for outcome in OUTCOMES
}

valid_reps = 0
failed_reps = 0

for b in range(N_BOOTSTRAP):

    # Stratified resampling preserves group sizes.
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

    boot_t = treated_original.iloc[idx_t].copy()
    boot_c = control_original.iloc[idx_c].copy()

    boot = pd.concat(
        [boot_t, boot_c],
        ignore_index=True,
    )

    try:
        for outcome in OUTCOMES:
            estimate, _ = calculate_aipw(
                boot,
                outcome,
            )

            bootstrap_results[outcome].append(
                estimate
            )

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
    raise RuntimeError(
        "Too many failed bootstrap repetitions. "
        "Inspect model stability."
    )


# ============================================================
# 6. FINAL RESULTS
# ============================================================

final_rows = []

for outcome in OUTCOMES:
    values = np.asarray(
        bootstrap_results[outcome],
        dtype=float,
    )

    final_rows.append({
        "outcome": outcome,
        "ATT_AIPW": dict(
            zip(point_df["outcome"], point_df["ATT_AIPW"])
        )[outcome],
        "bootstrap_SE": values.std(ddof=1),
        "CI_lower_95": np.quantile(values, 0.025),
        "CI_upper_95": np.quantile(values, 0.975),
        "valid_bootstrap_reps": len(values),
    })

final_df = pd.DataFrame(final_rows)

print("\nFINAL AIPW RESULTS")
print(final_df.to_string(index=False))


# ============================================================
# 7. EXPORT
# ============================================================

final_df.to_csv(
    OUTPUT_DIR / "vip_att_aipw_estimates.csv",
    index=False,
)

diagnostic_df.to_csv(
    OUTPUT_DIR / "vip_att_aipw_diagnostics.csv",
    index=False,
)

analysis.to_csv(
    OUTPUT_DIR / "vip_att_aipw_analysis_sample.csv",
    index=False,
)

print("\nFiles exported to:")
print(OUTPUT_DIR.resolve())

print("\nAIPW analysis completed.")

