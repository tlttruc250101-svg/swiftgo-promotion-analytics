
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

OUTPUT_DIR = OUTPUT_ROOT / "vip_att_ipw_results"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

N_BOOTSTRAP = 2000
RANDOM_SEED = 20261203

PS_FORMULA = (
    "treatment ~ orders_90d_z "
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
print("VIP ATT - INVERSE PROBABILITY WEIGHTING")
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

missing_input = required_input - set(df_input.columns)
missing_outcome = required_outcome - set(df_outcome.columns)

if missing_input:
    raise ValueError(f"Missing input columns: {missing_input}")

if missing_outcome:
    raise ValueError(f"Missing outcome columns: {missing_outcome}")

if df_input["customer_id"].duplicated().any():
    raise ValueError("Duplicate customer_id in propensity input.")

if df_outcome["customer_id"].duplicated().any():
    raise ValueError("Duplicate customer_id in outcome file.")

df = df_input.merge(
    df_outcome,
    on=["customer_id", "campaign_id"],
    how="inner",
    suffixes=("_input", "_outcome"),
    validate="one_to_one",
)

if len(df) != len(df_input) or len(df) != len(df_outcome):
    raise ValueError(
        "Input/outcome row counts do not match after merge. "
        "Check customer and campaign IDs."
    )

if not (
    df["treatment_input"].astype(int)
    == df["treatment_outcome"].astype(int)
).all():
    raise ValueError("Treatment labels mismatch between input and outcome.")

df["treatment"] = df["treatment_input"].astype(int)

if not set(df["treatment"].unique()).issubset({0, 1}):
    raise ValueError("Treatment must contain only 0 and 1.")

df["net_contribution_vnd"] = (
    df["observed_orders_in_window"]
    * df["contribution_margin_per_order_vnd"]
    - df["discount_spend_vnd"]
)

if df[OUTCOMES].isna().any().any():
    raise ValueError("Missing outcome values detected.")

if df["orders_90d"].isna().any() or df["recency_days"].isna().any():
    raise ValueError("Missing propensity covariates detected.")

print(f"Rows after merge: {len(df):,}")
print("\nTreatment distribution:")
print(df["treatment"].value_counts().sort_index())


# ============================================================
# 2. ESTIMATE PROPENSITY SCORES
# ============================================================

df["orders_90d_z"] = (
    df["orders_90d"] - df["orders_90d"].mean()
) / df["orders_90d"].std(ddof=0)

df["recency_days_z"] = (
    df["recency_days"] - df["recency_days"].mean()
) / df["recency_days"].std(ddof=0)

ps_model = smf.logit(
    PS_FORMULA,
    data=df,
).fit(disp=False, maxiter=200)

if not ps_model.mle_retvals.get("converged", False):
    raise RuntimeError("Propensity score model did not converge.")

df["propensity_score"] = ps_model.predict(df)

if (
    (df["propensity_score"] <= 0)
    | (df["propensity_score"] >= 1)
).any():
    raise ValueError("Invalid propensity scores detected.")

print("\nPropensity score model:")
print(ps_model.summary())


# ============================================================
# 3. COMMON SUPPORT
# ============================================================

ps_t = df.loc[df["treatment"] == 1, "propensity_score"]
ps_c = df.loc[df["treatment"] == 0, "propensity_score"]

support_lower = max(ps_t.min(), ps_c.min())
support_upper = min(ps_t.max(), ps_c.max())

df["in_common_support"] = df["propensity_score"].between(
    support_lower,
    support_upper,
    inclusive="both",
)

analysis = df.loc[df["in_common_support"]].copy()

n_treatment = int((analysis["treatment"] == 1).sum())
n_control = int((analysis["treatment"] == 0).sum())

if n_treatment == 0 or n_control == 0:
    raise ValueError("No treatment/control observations in common support.")

print("\nCOMMON SUPPORT")
print(f"Range: [{support_lower:.6f}, {support_upper:.6f}]")
print(f"Treatment retained: {n_treatment}")
print(f"Control retained: {n_control}")

# ATT weights:
# Treatment = 1
# Control = e(X) / (1 - e(X))

analysis["att_weight"] = np.where(
    analysis["treatment"] == 1,
    1.0,
    analysis["propensity_score"]
    / (1.0 - analysis["propensity_score"]),
)

if not np.isfinite(analysis["att_weight"]).all():
    raise ValueError("Invalid ATT weights.")

if (analysis["att_weight"] <= 0).any():
    raise ValueError("Non-positive ATT weights detected.")


# ============================================================
# 4. ATT-IPW POINT ESTIMATES
# ============================================================

def weighted_mean(values, weights):
    return np.sum(values * weights) / np.sum(weights)


def calculate_att(data):
    treated = data.loc[data["treatment"] == 1]
    control = data.loc[data["treatment"] == 0]

    results = {}

    for outcome in OUTCOMES:
        treated_mean = treated[outcome].mean()

        control_mean = weighted_mean(
            control[outcome].to_numpy(dtype=float),
            control["att_weight"].to_numpy(dtype=float),
        )

        results[outcome] = treated_mean - control_mean

    return results


att_results = calculate_att(analysis)

control = analysis.loc[analysis["treatment"] == 0]
control_weights = control["att_weight"].to_numpy(dtype=float)

effective_sample_size = (
    control_weights.sum() ** 2
    / np.sum(control_weights ** 2)
)

weight_summary = {
    "control_weight_sum": control_weights.sum(),
    "control_weight_mean": control_weights.mean(),
    "control_weight_max": control_weights.max(),
    "control_weight_p99": np.quantile(control_weights, 0.99),
    "control_effective_sample_size": effective_sample_size,
}

print("\nATT-IPW POINT ESTIMATES")
for outcome, estimate in att_results.items():
    print(f"{outcome}: {estimate:,.4f}")

print("\nCONTROL WEIGHT DIAGNOSTICS")
for key, value in weight_summary.items():
    print(f"{key}: {value:,.4f}")


# ============================================================
# 5. WEIGHTED COVARIATE BALANCE
# ============================================================

def weighted_mean_and_var(x, w):
    mean = np.sum(w * x) / np.sum(w)
    variance = np.sum(w * (x - mean) ** 2) / np.sum(w)
    return mean, variance


def calculate_smd(data, variable):
    treated = data.loc[data["treatment"] == 1]
    control = data.loc[data["treatment"] == 0]

    x_t = treated[variable].to_numpy(dtype=float)
    x_c = control[variable].to_numpy(dtype=float)

    w_t = treated["att_weight"].to_numpy(dtype=float)
    w_c = control["att_weight"].to_numpy(dtype=float)

    mean_t, var_t = weighted_mean_and_var(x_t, w_t)
    mean_c, var_c = weighted_mean_and_var(x_c, w_c)

    pooled_sd = np.sqrt((var_t + var_c) / 2)

    if pooled_sd == 0:
        return 0.0

    return (mean_t - mean_c) / pooled_sd


balance_variables = [
    "orders_90d",
    "recency_days",
]

for city in sorted(analysis["city"].unique()):
    city_col = f"city_{city}"
    analysis[city_col] = (
        analysis["city"] == city
    ).astype(int)
    balance_variables.append(city_col)

balance_rows = []

for variable in balance_variables:
    # Unweighted balance
    unweighted = analysis.copy()
    unweighted["att_weight"] = 1.0

    smd_before = calculate_smd(unweighted, variable)
    smd_after = calculate_smd(analysis, variable)

    balance_rows.append({
        "variable": variable,
        "SMD_before": smd_before,
        "SMD_after": smd_after,
        "absolute_SMD_after": abs(smd_after),
    })

balance_df = pd.DataFrame(balance_rows)

print("\nWEIGHTED COVARIATE BALANCE")
print(balance_df.to_string(index=False))


# ============================================================
# 6. BOOTSTRAP WITH PROPENSITY MODEL RE-ESTIMATION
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

    # Stratified resampling: preserve original group sizes.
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
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")

            boot_model = smf.logit(
                PS_FORMULA,
                data=boot,
            ).fit(disp=False, maxiter=200)

        if not boot_model.mle_retvals.get("converged", False):
            failed_reps += 1
            continue

        boot["propensity_score"] = boot_model.predict(boot)

        if (
            (boot["propensity_score"] <= 0)
            | (boot["propensity_score"] >= 1)
        ).any():
            failed_reps += 1
            continue

        boot["att_weight"] = np.where(
            boot["treatment"] == 1,
            1.0,
            boot["propensity_score"]
            / (1.0 - boot["propensity_score"]),
        )

        if not np.isfinite(boot["att_weight"]).all():
            failed_reps += 1
            continue

        if (boot["att_weight"] <= 0).any():
            failed_reps += 1
            continue

        boot_att = calculate_att(boot)

        for outcome in OUTCOMES:
            bootstrap_results[outcome].append(
                boot_att[outcome]
            )

        valid_reps += 1

    except Exception:
        failed_reps += 1

    if (b + 1) % 500 == 0:
        print(
            f"Completed {b + 1}/{N_BOOTSTRAP}; "
            f"valid={valid_reps}; failed={failed_reps}"
        )

print(f"\nValid bootstrap repetitions: {valid_reps}")
print(f"Failed repetitions: {failed_reps}")

if valid_reps < 0.90 * N_BOOTSTRAP:
    raise RuntimeError(
        "Too many failed bootstrap repetitions. "
        "Inspect model stability before interpreting results."
    )


# ============================================================
# 7. FINAL RESULTS
# ============================================================

final_rows = []

for outcome in OUTCOMES:
    values = np.asarray(
        bootstrap_results[outcome],
        dtype=float,
    )

    final_rows.append({
        "outcome": outcome,
        "ATT_IPW": att_results[outcome],
        "bootstrap_SE": values.std(ddof=1),
        "CI_lower_95": np.quantile(values, 0.025),
        "CI_upper_95": np.quantile(values, 0.975),
        "valid_bootstrap_reps": len(values),
    })

final_df = pd.DataFrame(final_rows)

print("\nFINAL ATT-IPW RESULTS")
print(final_df.to_string(index=False))

# ============================================================
# 8. EXPORT
# ============================================================

final_df.to_csv(
    OUTPUT_DIR / "vip_att_ipw_estimates.csv",
    index=False,
)

balance_df.to_csv(
    OUTPUT_DIR / "vip_att_ipw_balance.csv",
    index=False,
)

analysis.to_csv(
    OUTPUT_DIR / "vip_att_ipw_analysis_sample.csv",
    index=False,
)

pd.DataFrame([weight_summary]).to_csv(
    OUTPUT_DIR / "vip_att_ipw_weight_diagnostics.csv",
    index=False,
)

print("\nFiles exported to:")
print(OUTPUT_DIR.resolve())

print("\nATT-IPW analysis completed.")

