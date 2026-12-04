import pandas as pd
import numpy as np
import statsmodels.formula.api as smf
from scipy import stats
from pathlib import Path

# =========================================================
# 1. LOAD DATA
# =========================================================

INPUT = INPUT_DIR / "payday_interaction_analysis.csv"
OUTPUT = OUTPUT_ROOT / "payday_interaction_results"

OUTPUT.mkdir(parents=True, exist_ok=True)

df = pd.read_csv(INPUT)

print("=" * 65)
print("PAYDAY TREATMENT x SEGMENT INTERACTION ANALYSIS")
print("=" * 65)

# =========================================================
# 2. DATA VALIDATION
# =========================================================

required = [
    "customer_id",
    "assignment_stratum",
    "observed_segment",
    "treatment",
    "net_contribution_vnd",
]

missing = set(required) - set(df.columns)

if missing:
    raise ValueError(f"Missing columns: {missing}")

if df["customer_id"].duplicated().any():
    raise ValueError("Duplicate customer_id detected")

if df[required].isnull().any().any():
    raise ValueError("Null values detected in required columns")

# Robust Boolean parsing
def parse_bool(value):
    if isinstance(value, (bool, np.bool_)):
        return bool(value)

    value = str(value).strip().lower()

    if value in ("true", "1"):
        return True
    if value in ("false", "0"):
        return False

    raise ValueError(f"Unexpected boolean value: {value}")

df["treatment"] = df["treatment"].map(parse_bool).astype(int)

df["net_contribution_vnd"] = pd.to_numeric(
    df["net_contribution_vnd"],
    errors="raise"
)

segments = [
    "at_risk",
    "new_infrequent",
    "regular",
    "high_value",
]

if set(df["observed_segment"].unique()) != set(segments):
    raise ValueError("Unexpected segment categories")

if len(df) != 3480:
    raise ValueError(f"Expected 3480 rows, found {len(df)}")

if df["assignment_stratum"].nunique() != 16:
    raise ValueError("Expected 16 assignment strata")

print("\nDATA VALIDATION: PASS")
print("Rows:", len(df))
print("Customers:", df["customer_id"].nunique())
print("Strata:", df["assignment_stratum"].nunique())

print("\nTreatment distribution:")
print(df["treatment"].value_counts().sort_index())

print("\nSegment distribution:")
print(df["observed_segment"].value_counts())

# =========================================================
# 3. DESCRIPTIVE SEGMENT EFFECTS
# =========================================================

descriptive = (
    df.groupby(["observed_segment", "treatment"])
    ["net_contribution_vnd"]
    .agg(["count", "mean", "std"])
    .reset_index()
)

descriptive.to_csv(
    OUTPUT / "segment_descriptive.csv",
    index=False
)

# =========================================================
# 4. OLS INTERACTION MODEL
# =========================================================

# Reference segment: at_risk
# Assignment-stratum fixed effects:
# city x observed_segment

formula = (
    "net_contribution_vnd ~ "
    "treatment "
    "+ treatment:C(observed_segment, "
    "Treatment(reference='at_risk')) "
    "+ C(assignment_stratum)"
)

model = smf.ols(
    formula=formula,
    data=df
).fit(cov_type="HC3")

print("\n" + "=" * 65)
print("OLS INTERACTION MODEL - HC3 ROBUST STANDARD ERRORS")
print("=" * 65)

print(model.summary())

# =========================================================
# 5. JOINT INTERACTION TEST
# =========================================================

interaction_terms = [
    term for term in model.params.index
    if term.startswith("treatment:")
]

if len(interaction_terms) != 3:
    raise ValueError(
        f"Expected 3 interaction terms, found {interaction_terms}"
    )

R = np.zeros((len(interaction_terms), len(model.params)))

for i, term in enumerate(interaction_terms):
    R[i, model.params.index.get_loc(term)] = 1

joint_test = model.wald_test(R, use_f=False, scalar=True)

print("\n" + "=" * 65)
print("JOINT TREATMENT x SEGMENT INTERACTION TEST")
print("=" * 65)

print("Wald chi-square statistic:", joint_test.statistic)
print("p-value:", float(joint_test.pvalue))


# =========================================================
# 6. SEGMENT-SPECIFIC TREATMENT EFFECTS
#    + PAIRWISE TREATMENT EFFECT CONTRASTS
# =========================================================

from statsmodels.stats.multitest import multipletests

cov = model.cov_params()
params = model.params

# ---------------------------------------------------------
# 6.1 Segment-specific treatment effects
# ---------------------------------------------------------

def get_segment_vector(segment):
    """
    Linear combination representing the treatment effect
    for a given customer segment.
    """

    vector = pd.Series(0.0, index=params.index)
    vector["treatment"] = 1.0

    if segment != "at_risk":
        interaction = next(
            term for term in interaction_terms
            if f"[T.{segment}]" in term
        )
        vector[interaction] = 1.0

    return vector


effects = []

segment_vectors = {
    segment: get_segment_vector(segment)
    for segment in segments
}

for segment in segments:

    vector = segment_vectors[segment]

    estimate = float(vector @ params)
    variance = float(vector @ cov @ vector)
    se = np.sqrt(max(variance, 0))

    z_stat = estimate / se if se > 0 else np.nan
    p_value = (
        2 * stats.norm.sf(abs(z_stat))
        if se > 0 else np.nan
    )

    critical = stats.norm.ppf(0.975)

    effects.append({
        "segment": segment,
        "treatment_effect_vnd": estimate,
        "hc3_standard_error": se,
        "z_statistic": z_stat,
        "p_value": p_value,
        "ci_95_lower": estimate - critical * se,
        "ci_95_upper": estimate + critical * se,
    })

effects_df = pd.DataFrame(effects)

# Holm correction for four segment-specific tests
effects_df["p_value_holm"] = multipletests(
    effects_df["p_value"],
    method="holm"
)[1]

effects_df.to_csv(
    OUTPUT / "segment_treatment_effects.csv",
    index=False
)


# ---------------------------------------------------------
# 6.2 Pairwise treatment effect contrasts
# ---------------------------------------------------------

# Each contrast tests whether two segments have
# different treatment effects.

pairwise_comparisons = [
    ("high_value", "at_risk"),
    ("high_value", "new_infrequent"),
    ("high_value", "regular"),
    ("new_infrequent", "at_risk"),
    ("regular", "at_risk"),
    ("regular", "new_infrequent"),
]

pairwise_results = []

for segment_a, segment_b in pairwise_comparisons:

    contrast = (
        segment_vectors[segment_a]
        - segment_vectors[segment_b]
    )

    estimate = float(contrast @ params)

    variance = float(contrast @ cov @ contrast)
    se = np.sqrt(max(variance, 0))

    z_stat = estimate / se if se > 0 else np.nan

    p_value = (
        2 * stats.norm.sf(abs(z_stat))
        if se > 0 else np.nan
    )

    critical = stats.norm.ppf(0.975)

    pairwise_results.append({
        "segment_a": segment_a,
        "segment_b": segment_b,
        "treatment_effect_difference_vnd": estimate,
        "hc3_standard_error": se,
        "z_statistic": z_stat,
        "p_value": p_value,
        "ci_95_lower": estimate - critical * se,
        "ci_95_upper": estimate + critical * se,
    })

pairwise_df = pd.DataFrame(pairwise_results)

# Holm correction for all six pairwise comparisons
pairwise_df["p_value_holm"] = multipletests(
    pairwise_df["p_value"],
    method="holm"
)[1]

pairwise_df.to_csv(
    OUTPUT / "pairwise_interaction_contrasts.csv",
    index=False
)


# ---------------------------------------------------------
# 6.3 Display results
# ---------------------------------------------------------

print("\n" + "=" * 65)
print("SEGMENT-SPECIFIC TREATMENT EFFECTS")
print("=" * 65)

print(
    effects_df.round(4).to_string(index=False)
)

print("\n" + "=" * 65)
print("PAIRWISE TREATMENT EFFECT CONTRASTS")
print("=" * 65)

print(
    pairwise_df.round(4).to_string(index=False)
)

print("\nPAIRWISE TEST INTERPRETATION:")
print("Positive difference means segment_a has a higher")
print("treatment effect than segment_b.")
print("Use p_value_holm for multiplicity-adjusted inference.")


# =========================================================
# 7. INTERACTION COEFFICIENTS
# =========================================================

interaction_results = pd.DataFrame({
    "term": model.params.index,
    "coefficient": model.params.values,
    "hc3_standard_error": model.bse.values,
    "p_value": model.pvalues.values,
})

interaction_results.to_csv(
    OUTPUT / "model_coefficients.csv",
    index=False
)

# =========================================================
# 8. SUMMARY
# =========================================================

print("\n" + "=" * 65)
print("SEGMENT-SPECIFIC TREATMENT EFFECTS")
print("=" * 65)

print(
    effects_df.to_string(
        index=False,
        float_format=lambda x: f"{x:,.4f}"
    )
)

print("\nJoint interaction p-value:", joint_test.pvalue)

print("\nOUTPUT FILES:")
for path in sorted(OUTPUT.glob("*.csv")):
    print(path)

print("\nANALYSIS COMPLETED")

