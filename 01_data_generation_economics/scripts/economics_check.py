
#!/usr/bin/env python3
"""
economics_check.py - design-time gate for config.yaml.

Usage:
    python economics_check.py [--config config.yaml] [--profile development|main]

Exit code:
    0 = no FAIL (WARN/INFO allowed)
    1 = at least one FAIL

SCOPE
-----
This checker evaluates closed-form expectations under the segment-level Gamma
archetype model. It does NOT model:
    - latent customer affinity or price-sensitivity heterogeneity;
    - seasonality and Tet/payday multipliers;
    - dynamic observed segments at campaign snapshots;
    - the actual VIP propensity distribution or IPW estimator;
    - post-VIP customer state or long-term effects.

VIP expected assignment uses vip_assignment.target_mean_pi as a planning
approximation. The conservative upper bound assumes every target customer
has propensity equal to propensity_clip.max.

Use economics_sim.py for simulation with affinity + seasonality.
Use calibrate_design.py for VIP observational-design calibration.
Use the main data generator for final campaign-level numbers.

All assumptions and outputs are synthetic, not Ahamove or industry data.

Power calculations use a normal approximation with arm-specific Bernoulli
variances. MDE is solved by bisection under that approximation; it is not an
exact finite-sample power calculation.
"""

import argparse
import math
import sys
from datetime import date, timedelta
from statistics import NormalDist

import yaml


SEGMENTS = [
    "new_infrequent",
    "regular",
    "high_value",
    "at_risk",
    "dormant",
]

LABEL = {
    "new_infrequent": "New & Infrequent",
    "regular": "Regular",
    "high_value": "High-Value / VIP",
    "at_risk": "At-Risk",
    "dormant": "Dormant",
}

NO_VARIATION = 1e9
LOW_UTIL, HIGH_UTIL = 0.10, 1.00
ND = NormalDist()
EPS = 1e-9


# =============================================================================
# REPORTING
# =============================================================================

class Report:
    def __init__(self):
        self.counts = {
            "PASS": 0,
            "INFO": 0,
            "WARN": 0,
            "FAIL": 0,
        }

    def add(self, level, name, detail=""):
        self.counts[level] += 1
        suffix = f" - {detail}" if detail else ""
        print(f"[{level:<4}] {name}{suffix}")


def section(title):
    print(f"\n=== {title} ===")


def vnd(x):
    return f"{x:,.0f}"


def close(x, y=1.0, tol=1e-9):
    return abs(x - y) <= tol


# =============================================================================
# MODEL MATHS
# =============================================================================

def as_date(x):
    return x if isinstance(x, date) else date.fromisoformat(str(x))


def cm_per_order(econ, seg):
    rev = econ["revenue"]
    cost = econ["variable_cost"]

    return (
        rev["delivery_fee_per_order"]
        + rev["merchant_commission_rate"] * econ["aov_by_segment"][seg]
        - cost["fulfillment_per_order"]
        - cost["payment_and_support_per_order"]
    )


def laplace(s_months, lam_mean, shape):
    """E[exp(-s * lambda)] for lambda ~ Gamma(shape, mean=lam_mean)."""
    return (1.0 + s_months * lam_mean / shape) ** (-shape)


def segment_stats(cfg, window_days):
    """
    Archetype-level expectations under Gamma-distributed customer lambda.

    p0_plug:
        Baseline order probability using segment mean lambda directly.

    p0_mix:
        Baseline order probability integrating over customer-level Gamma
        heterogeneity.

    p_active:
        Probability of at least one order in the historical lookback window.

    p0_active:
        Probability of at least one order in the campaign window conditional
        on at least one order in the preceding lookback window.
    """
    cust = cfg["customer"]
    variation = cust.get("monthly_lambda_customer_variation", {})

    if variation.get("distribution") == "gamma":
        shape = float(variation["shape"])
    else:
        shape = NO_VARIATION

    a = window_days / 30.0
    b = cust["segment_lookback_days"] / 30.0

    out = {}

    for seg in SEGMENTS:
        lam = float(cust["monthly_order_lambda"][seg])

        la, lb, lab = (
            laplace(x, lam, shape)
            for x in (a, b, a + b)
        )

        p_active = 1.0 - lb

        p0_active = (
            (1.0 - la - lb + lab) / p_active
            if p_active > 0
            else 0.0
        )

        out[seg] = {
            "lam": lam,
            "cm": cm_per_order(cfg["economics"], seg),
            "p0_plug": 1.0 - math.exp(-lam * a),
            "p0_mix": 1.0 - la,
            "p_active": p_active,
            "p0_active": p0_active,
        }

    return out


def kappa_ref(po):
    """Support current config name and older v3.1.1 fallback."""
    value = po.get("kappa_reference", po.get("kappa_default"))

    if value is None:
        raise KeyError(
            "Missing treatment.potential_outcomes.kappa_reference "
            "(or legacy kappa_default)"
        )

    return float(value)


def kappa_at(cfg, discount, fixed=False):
    po = cfg["treatment"]["potential_outcomes"]
    dose_response = po.get("dose_response", {})

    if dose_response.get("enabled") and not fixed:
        k_max = dose_response["kappa_max"]
        half_saturation = dose_response["half_saturation_vnd"]

        return k_max * discount / (discount + half_saturation)

    return kappa_ref(po)


def net_per_exposed(cm, p0, kappa, rho, discount):
    """
    Expected incremental contribution per exposed customer.

    Incremental orders:
        dp = kappa * (1 - p0)

    Expected redeemed vouchers:
        dp + rho * p0

    Net:
        dp * CM - discount * (dp + rho * p0)
    """
    dp = kappa * (1.0 - p0)
    return dp * cm - discount * (dp + rho * p0)


def required_kappa(cm, p0, rho, discount):
    """Minimum fixed kappa required for in-window break-even."""
    if discount >= cm:
        return None

    return (
        discount * rho * p0
        / ((1.0 - p0) * (cm - discount))
    )


def two_sided_power_normal(effect, se, critical_value):
    """Two-sided normal-approximation power."""
    if se <= 0:
        return 1.0 if effect != 0 else 0.0

    z = effect / se

    return (
        1.0 - ND.cdf(critical_value - z)
        + ND.cdf(-critical_value - z)
    )


def arm_se(p_control, effect, n_treatment, n_control):
    """
    SE of difference in independent arm means.

    Uses arm-specific Bernoulli variances:
        p_treatment = p_control + effect
    """
    if n_treatment <= 0 or n_control <= 0:
        return float("inf")

    p_treatment = p_control + effect

    if not (0 <= p_control <= 1 and 0 <= p_treatment <= 1):
        return float("inf")

    return math.sqrt(
        p_treatment * (1.0 - p_treatment) / n_treatment
        + p_control * (1.0 - p_control) / n_control
    )


def mde_normal_approx(p_control, n_treatment, n_control, alpha, target):
    """Solve for the smallest positive effect whose normal-approximation power reaches target."""
    critical_value = ND.inv_cdf(1.0 - alpha / 2.0)

    upper = max(1e-6, 1.0 - p_control - 1e-9)
    lo, hi = 0.0, upper

    for _ in range(100):
        mid = (lo + hi) / 2.0
        se = arm_se(p_control, mid, n_treatment, n_control)

        power = two_sided_power_normal(
            mid,
            se,
            critical_value,
        )

        if power >= target:
            hi = mid
        else:
            lo = mid

    return hi


def month_split(start, days):
    """Fraction of the campaign window falling in each calendar month."""
    out = {}

    for i in range(days):
        month = (start + timedelta(days=i)).strftime("%Y-%m")
        out[month] = out.get(month, 0.0) + 1.0 / days

    return out


# =============================================================================
# CONFIGURATION VALIDATION
# =============================================================================

def check_structure(cfg, rep):
    section("1. Structure and parameter sanity")

    cust = cfg["customer"]
    econ = cfg["economics"]
    treatment = cfg["treatment"]

    for name, values in [
        ("segment_weights", cust["segment_weights"]),
        ("customer_city_weights", cfg["data"]["customer_city_weights"]),
    ]:
        total = sum(values.values())

        if close(total):
            rep.add("PASS", f"{name} sum to 1")
        else:
            rep.add("FAIL", f"{name} sum to {total:.4f}, expected 1")

        if any(v < 0 for v in values.values()):
            rep.add("FAIL", f"{name} contains negative weights")

    key_sets = [
        set(cust["segment_weights"]),
        set(cust["monthly_order_lambda"]),
        set(econ["aov_by_segment"]),
    ]

    if all(keys == set(SEGMENTS) for keys in key_sets):
        rep.add(
            "PASS",
            "segment keys consistent across weights / lambda / AOV",
        )
    else:
        rep.add(
            "FAIL",
            "segment keys differ from the required segment definitions",
        )
        return False

    if any(v < 0 for v in cust["monthly_order_lambda"].values()):
        rep.add("FAIL", "monthly_order_lambda contains negative values")

    negative_cm = [
        seg for seg in SEGMENTS
        if cm_per_order(econ, seg) <= 0
    ]

    if not negative_cm:
        rep.add("PASS", "CM per order > 0 in every segment")
    else:
        rep.add("FAIL", f"CM <= 0 for {negative_cm}")

    budget = econ["campaign_budget"]
    allocation = budget.get("campaign_allocation", {})
    shares = allocation.get("planning_shares")

    if shares is None:
        rep.add(
            "INFO",
            "no campaign allocation defined",
            "report utilisation against the monthly cap only",
        )
    else:
        total = sum(shares.values())

        if total <= 1.0 + EPS:
            rep.add(
                "PASS",
                f"planning allocation sums to {total:.2f} (<= 1)",
            )
        else:
            rep.add(
                "FAIL",
                f"planning allocation sums to {total:.2f} > 1",
            )

        if allocation.get("enabled", False) is False:
            rep.add(
                "INFO",
                "campaign allocation is disabled",
                "planning shares are not an operational budget split",
            )

    payday = cfg["campaigns"]["payday_randomized"]

    if close(payday["treatment_share"] + payday["control_share"]):
        rep.add("PASS", "treatment + control share = 1")
    else:
        rep.add("FAIL", "treatment + control share != 1")

    clip = treatment["assignment"]["propensity_clip"]

    if 0 < clip["min"] < clip["max"] < 1:
        rep.add(
            "PASS",
            f"propensity clip [{clip['min']}, {clip['max']}] valid",
        )
    else:
        rep.add(
            "FAIL",
            "propensity clip must satisfy 0 < min < max < 1",
        )

    for profile in ("development", "main"):
        if profile not in cfg["data"]:
            rep.add("FAIL", f"missing data profile: {profile}")
            continue

        if cfg["data"][profile]["n_customers"] <= 0:
            rep.add("FAIL", f"{profile}.n_customers must be positive")

    return True


def check_observed_segments(cfg, rep):
    section("1a. Observed customer segmentation")

    rules = cfg.get("observed_segment_rules")

    if rules is None:
        rep.add(
            "WARN",
            "observed_segment_rules not found",
            "add explicit thresholds before treating observed segments as final",
        )
        return

    lookback = rules.get(
        "lookback_days",
        cfg["customer"]["segment_lookback_days"],
    )

    vip_min = rules.get("vip_min_orders_90d")
    regular_min = rules.get("regular_min_orders_90d")
    at_risk_recency = rules.get("at_risk_min_recency_days")

    valid = (
        isinstance(lookback, int)
        and lookback > 0
        and isinstance(vip_min, int)
        and isinstance(regular_min, int)
        and vip_min > regular_min >= 1
        and isinstance(at_risk_recency, int)
        and at_risk_recency > 0
    )

    if valid:
        rep.add(
            "PASS",
            "observed segment thresholds are internally valid",
            f"VIP >= {vip_min} orders; Regular >= {regular_min}; "
            f"At-risk recency threshold = {at_risk_recency} days",
        )
    else:
        rep.add(
            "FAIL",
            "observed segment thresholds are invalid or inconsistent",
        )

    expected_priority = [
        "dormant",
        "at_risk",
        "high_value",
        "regular",
        "new_infrequent",
    ]

    priority = rules.get("classification_priority")

    if priority is None:
        rep.add(
            "INFO",
            "classification_priority not explicitly configured",
            "ensure generator and calibration use the same rule precedence",
        )
    elif priority == expected_priority:
        rep.add("PASS", "observed segment classification priority is explicit")
    else:
        rep.add(
            "WARN",
            "classification priority differs from documented priority",
        )

    recency_definition = rules.get("recency_definition")

    if (
        recency_definition is not None
        and recency_definition != "days_since_last_order_at_snapshot"
    ):
        rep.add(
            "WARN",
            "recency_definition differs from snapshot-based recency",
        )

    if lookback != cfg["customer"]["segment_lookback_days"]:
        rep.add(
            "FAIL",
            "observed segment lookback differs from customer.segment_lookback_days",
        )


def check_vip_assignment_config(cfg, rep):
    section("1b. VIP observational assignment configuration")

    assignment = cfg.get("vip_assignment")

    if assignment is None:
        rep.add(
            "WARN",
            "vip_assignment block not found",
            "VIP planning will fall back to clipping midpoint",
        )
        return

    target_pi = assignment.get("target_mean_pi")
    clip = cfg["treatment"]["assignment"]["propensity_clip"]

    if target_pi is None:
        rep.add(
            "WARN",
            "vip_assignment.target_mean_pi not found",
            "VIP planning will fall back to clipping midpoint",
        )
    elif not isinstance(target_pi, (int, float)) or not (
        0 < target_pi < 1
    ):
        rep.add(
            "FAIL",
            "vip_assignment.target_mean_pi must be between 0 and 1",
        )
    elif not (clip["min"] <= target_pi <= clip["max"]):
        rep.add(
            "FAIL",
            f"target_mean_pi {target_pi:.3f} is outside propensity "
            f"clip [{clip['min']}, {clip['max']}]",
        )
    else:
        rep.add(
            "PASS",
            f"VIP target mean propensity = {target_pi:.2f}, "
            "within clipping bounds",
        )

    for key in ("b_orders", "b_recency", "b_affinity"):
        value = assignment.get(key)

        if value is not None and not isinstance(value, (int, float)):
            rep.add("FAIL", f"vip_assignment.{key} must be numeric")

    b_orders = assignment.get("b_orders")
    b_recency = assignment.get("b_recency")

    if b_orders is not None and b_recency is not None:
        rep.add(
            "INFO",
            f"VIP assignment baseline coefficients: "
            f"orders={b_orders}, recency={b_recency}",
            "synthetic assignment-model assumptions",
        )

    b3_grid = assignment.get(
        "calibration_b3_grid",
        assignment.get(
            "b_affinity_grid",
            assignment.get("calibration", {}).get("b_affinity_grid"),
        ),
    )

    benchmark_b3 = assignment.get(
        "benchmark_b3",
        assignment.get(
            "b_affinity",
            assignment.get("calibration", {}).get("selected_b_affinity"),
        ),
    )

    if b3_grid is not None:
        if (
            not isinstance(b3_grid, list)
            or not b3_grid
            or any(not isinstance(x, (int, float)) for x in b3_grid)
        ):
            rep.add(
                "FAIL",
                "VIP calibration affinity-coefficient grid "
                "must be a non-empty numeric list",
            )
        elif benchmark_b3 is not None and benchmark_b3 not in b3_grid:
            rep.add(
                "WARN",
                "VIP benchmark affinity coefficient is not in calibration grid",
            )
        elif benchmark_b3 is not None:
            rep.add(
                "PASS",
                f"VIP benchmark affinity coefficient {benchmark_b3} "
                "is included in calibration grid",
            )

    benchmark_gamma = assignment.get(
        "benchmark_gamma",
        assignment.get(
            "selected_gamma",
            assignment.get("calibration", {}).get("selected_gamma"),
        ),
    )

    if benchmark_gamma is not None:
        if not isinstance(benchmark_gamma, (int, float)) or benchmark_gamma < 0:
            rep.add("FAIL", "VIP benchmark gamma must be non-negative")
        else:
            rep.add(
                "INFO",
                f"VIP benchmark gamma = {benchmark_gamma}",
                "synthetic latent-affinity effect assumption",
            )

    calibration = assignment.get("calibration", {})
    seeds = calibration.get("seeds_per_cell")

    if seeds is not None:
        if not isinstance(seeds, int) or seeds <= 0:
            rep.add("FAIL", "calibration.seeds_per_cell must be a positive integer")
        else:
            rep.add("PASS", f"VIP calibration seeds per cell = {seeds}")

    rep.add(
        "INFO",
        "VIP assignment coefficients and benchmark are synthetic DGP assumptions",
        "they are not estimated from Ahamove data",
    )


def check_mechanics(cfg, rep):
    """Validate the voucher mechanism assumed by the closed-form formulas."""
    section("1c. Voucher mechanics assumed by the formulas")

    treatment = cfg["treatment"]
    po = treatment["potential_outcomes"]
    redemption = treatment["redemption"]
    voucher = treatment.get("voucher_rule", {})

    exposure = treatment["exposure"]["probability_after_issuance"]
    rho = redemption["always_buyer_redeem_prob"]

    def need(condition, success, failure):
        if condition:
            rep.add("PASS", success)
        else:
            rep.add("FAIL", failure)

    need(
        voucher.get("single_use_per_customer") is True,
        "voucher is single-use",
        "single_use_per_customer must be true in the MVP",
    )

    need(
        voucher.get("incremental_orders_per_persuadable") == 1,
        "1 incremental order per persuadable",
        "incremental_orders_per_persuadable must be 1 in the MVP",
    )

    need(
        redemption.get("incremental_customers_always_redeem") is True,
        "persuadables always redeem",
        "incremental_customers_always_redeem must be true",
    )

    need(
        0 < exposure <= 1 and 0 <= rho <= 1,
        f"exposure e = {exposure}, rho = {rho} in range",
        "exposure must be in (0,1], rho in [0,1]",
    )

    dose_response = po.get("dose_response", {})

    if dose_response.get("enabled"):
        k_max = dose_response["kappa_max"]
        half_saturation = dose_response["half_saturation_vnd"]

        need(
            0 < k_max < 1,
            f"kappa_max = {k_max} in (0,1)",
            "kappa_max must be in (0,1)",
        )

        need(
            half_saturation > 0,
            "half_saturation_vnd > 0",
            "half_saturation_vnd must be > 0",
        )

        k3 = kappa_at(cfg, 3000)
        reference = kappa_ref(po)

        if abs(k3 - reference) <= 0.01:
            rep.add(
                "PASS",
                f"kappa(3,000) = {k3:.3f} matches reference {reference:.3f}",
            )
        else:
            rep.add(
                "WARN",
                f"kappa(3,000) = {k3:.3f} vs reference {reference:.3f}",
            )

    discounts = po["discount_sensitivity_vnd"]

    need(
        all(d >= 0 for d in discounts),
        "discount sensitivities non-negative",
        "negative discount in discount_sensitivity_vnd",
    )

    cm_min = min(
        cm_per_order(cfg["economics"], seg)
        for seg in SEGMENTS
    )

    for campaign in cfg["campaigns"].values():
        if campaign["discount_vnd"] >= cm_min:
            rep.add(
                "WARN",
                f"{campaign['campaign_id']} discount "
                f"{vnd(campaign['discount_vnd'])} >= smallest CM "
                f"{vnd(cm_min)}",
                "no kappa can break even in-window for that segment",
            )

    if (
        cfg.get("seasonality", {}).get("enabled")
        or "latent_customer" in cfg
    ):
        rep.add(
            "INFO",
            "config has seasonality / latent_customer, which this checker ignores",
            "results are archetype-level expectations; see economics_sim.py",
        )

    rep.add(
        "INFO",
        "redemption lower bound holds by construction",
        "assert realised redemption probability in the main generator",
    )


# =============================================================================
# CALENDAR AND BUDGET
# =============================================================================

def check_dates(cfg, rep):
    section("2. Calendar, warm-up and campaign windows")

    data = cfg["data"]

    historical_start = as_date(data["historical_start"])
    analysis_start = as_date(data["analysis_start"])
    analysis_end = as_date(data["analysis_end"])

    warmup_days = (analysis_start - historical_start).days

    if warmup_days == data["warmup_days"]:
        rep.add(
            "PASS",
            f"warmup_days = {warmup_days} matches calendar",
        )
    else:
        rep.add(
            "FAIL",
            f"warmup_days {data['warmup_days']} but calendar gives {warmup_days}",
        )

    lookback = cfg["customer"]["segment_lookback_days"]
    observed_rules = cfg.get("observed_segment_rules", {})

    if observed_rules:
        observed_lookback = observed_rules.get(
            "lookback_days",
            lookback,
        )

        if observed_lookback != lookback:
            rep.add(
                "FAIL",
                f"observed segment lookback {observed_lookback} "
                f"differs from customer.segment_lookback_days {lookback}",
            )
        else:
            rep.add(
                "PASS",
                f"observed segmentation and customer lookback both use {lookback} days",
            )

    campaigns = sorted(
        [
            (
                campaign["campaign_id"],
                campaign,
                as_date(campaign["start_date"]),
            )
            for campaign in cfg["campaigns"].values()
        ],
        key=lambda item: item[2],
    )

    ends = []

    for campaign_id, campaign, start in campaigns:
        observation_end = start + timedelta(
            days=campaign["observation_window_days"]
        )

        followup_end = start + timedelta(
            days=campaign["followup_window_days"]
        )

        ends.append(followup_end)

        print(
            f"       {campaign_id}: start {start} ({start.strftime('%a')}), "
            f"observation ends {observation_end}, "
            f"follow-up ends {followup_end}"
        )

        if analysis_start <= start and followup_end <= analysis_end:
            rep.add("PASS", f"{campaign_id} inside analysis period")
        else:
            rep.add(
                "FAIL",
                f"{campaign_id} ends {followup_end}, "
                f"analysis period is {analysis_start} to {analysis_end}",
            )

        first_history_date = start - timedelta(days=lookback)

        if first_history_date >= historical_start:
            rep.add(
                "PASS",
                f"{campaign_id} {lookback}d lookback starts "
                f"{first_history_date} (>= historical_start)",
            )
        else:
            rep.add(
                "FAIL",
                f"{campaign_id} lookback starts {first_history_date} "
                f"before historical_start {historical_start}",
            )

    for first, first_end, second in zip(
        campaigns,
        ends,
        campaigns[1:],
    ):
        second_id = second[0]
        gap = (second[2] - first_end).days

        if gap > 0:
            rep.add(
                "PASS",
                f"{first[0]} -> {second_id}: {gap} days "
                "between follow-up end and next start",
            )
        else:
            rep.add(
                "FAIL",
                f"{first[0]} follow-up overlaps {second_id} "
                f"by {-gap} days",
            )


def volume_and_budget(cfg, n):
    """
    Initial archetype-level monthly volume.

    Intentionally excludes seasonality and dynamic observed-segment changes.
    """
    section(
        f"3. Baseline volume and monthly cap "
        f"({n:,} customers, no seasonality)"
    )

    customer = cfg["customer"]
    economics = cfg["economics"]

    orders = 0.0
    gmv = 0.0
    contribution = 0.0

    for seg in SEGMENTS:
        count = n * customer["segment_weights"][seg]
        lam = customer["monthly_order_lambda"][seg]

        segment_orders = count * lam

        orders += segment_orders
        gmv += segment_orders * economics["aov_by_segment"][seg]
        contribution += segment_orders * cm_per_order(economics, seg)

    cap = economics["campaign_budget"]["monthly_cap_pct_of_gmv"] * gmv

    print(
        f"       orders/month {orders:,.1f} "
        f"(~{orders * 12:,.0f}/yr), "
        f"weighted AOV {vnd(gmv / orders)} VND"
    )

    print(
        f"       GMV/month {vnd(gmv)} VND, "
        f"pre-promo contribution/month {vnd(contribution)} VND"
    )

    print(
        f"       promotion cap/month {vnd(cap)} VND "
        f"= {cap / contribution:.1%} of pre-promo contribution"
    )

    return cap


# =============================================================================
# BREAK-EVEN ANALYSIS
# =============================================================================

def breakeven_tables(cfg, rep):
    section(
        "4a. Break-even under FIXED kappa = reference "
        "(not dose-response; 14d window)"
    )

    po = cfg["treatment"]["potential_outcomes"]
    kappa = kappa_ref(po)

    rho = cfg["treatment"]["redemption"]["always_buyer_redeem_prob"]

    window = cfg["campaigns"]["payday_randomized"]["observation_window_days"]
    stats = segment_stats(cfg, window)

    print(
        f"       {'Segment':<18}"
        f"{'CM':>7}"
        f"{'p0 plug':>9}"
        f"{'p0 mix':>8}"
        f"{'D* plug':>9}"
        f"{'D* mix':>8}"
        f"{'D** rho':>9}"
    )

    for seg in SEGMENTS:
        x = stats[seg]

        fixed_break_even = [
            x["cm"] * kappa * (1 - p0)
            / (p0 + kappa * (1 - p0))
            for p0 in (x["p0_plug"], x["p0_mix"])
        ]

        dp = kappa * (1 - x["p0_mix"])
        d_rho = x["cm"] * dp / (dp + rho * x["p0_mix"])

        print(
            f"       {LABEL[seg]:<18}"
            f"{x['cm']:>7,.0f}"
            f"{x['p0_plug']:>9.1%}"
            f"{x['p0_mix']:>8.1%}"
            f"{fixed_break_even[0]:>9,.0f}"
            f"{fixed_break_even[1]:>8,.0f}"
            f"{d_rho:>9,.0f}"
        )

    print(
        "       plug = fixed segment lambda; mix = Gamma customer-level "
        "heterogeneity (ratio of expectations)"
    )
    print(
        f"       D** uses rho = {rho}. It is not the optimal discount "
        "when kappa changes with discount."
    )

    discounts = po["discount_sensitivity_vnd"]

    print(
        "\n       Minimum fixed kappa for in-window break-even "
        f"(rho = {rho}); '+' = configured dose-response kappa(D) is sufficient"
    )
    print(
        f"       {'Segment':<18}"
        + "".join(f"{vnd(d):>9}" for d in discounts)
    )
    print(
        f"       {'assumed kappa(D)':<18}"
        + "".join(f"{kappa_at(cfg, d):>9.2f}" for d in discounts)
    )

    for seg in SEGMENTS:
        cells = []

        for discount in discounts:
            required = required_kappa(
                stats[seg]["cm"],
                stats[seg]["p0_mix"],
                rho,
                discount,
            )

            if required is None:
                cells.append(f"{'n/a':>9}")
            elif required > 1:
                cells.append(f"{'>1':>9}")
            else:
                marker = "+" if kappa_at(cfg, discount) >= required else " "
                cells.append(f"{required:>8.2f}{marker}")

        print(f"       {LABEL[seg]:<18}" + "".join(cells))

    print("       n/a = discount >= CM; no feasible lift can recover it in-window")

    dose_response = po.get("dose_response", {})

    if not dose_response.get("enabled"):
        return

    section(
        "4b. Break-even under configured DOSE-RESPONSE "
        "(closed form, ratio of expectations)"
    )

    k_max = dose_response["kappa_max"]
    half_saturation = dose_response["half_saturation_vnd"]
    reference_discount = cfg["campaigns"]["vip_targeted"]["discount_vnd"]

    print(
        f"       kappa(D) = {k_max} * D / (D + {half_saturation}); "
        "price-sensitivity heterogeneity and affinity ignored"
    )
    print(
        f"       {'Segment':<18}"
        f"{'CM':>7}"
        f"{'D_upper':>9}"
        f"{'D_opt*':>9}"
        f"{'max net':>10}"
        f"{'net@VIP D':>11}"
    )

    for seg in SEGMENTS:
        x = stats[seg]
        a = 1.0 - x["p0_mix"]
        b = x["p0_mix"]
        cm = x["cm"]

        numerator = k_max * a * cm - rho * b * half_saturation
        denominator = k_max * a + rho * b

        d_upper = (
            numerator / denominator
            if numerator > 0 and denominator > 0
            else None
        )

        # Grid-based approximation, not an analytical optimum.
        discount_grid = [float(100 * i) for i in range(1, 401)]

        net_grid = [
            net_per_exposed(
                cm,
                x["p0_mix"],
                kappa_at(cfg, discount),
                rho,
                discount,
            )
            for discount in discount_grid
        ]

        best_index = max(range(len(discount_grid)), key=net_grid.__getitem__)

        d_opt = (
            discount_grid[best_index]
            if net_grid[best_index] > 0
            else None
        )

        max_net = net_grid[best_index] if d_opt is not None else None

        if d_upper is not None:
            assert abs(
                net_per_exposed(
                    cm,
                    x["p0_mix"],
                    kappa_at(cfg, d_upper),
                    rho,
                    d_upper,
                )
            ) < 1e-6 * cm

        net_at_reference = net_per_exposed(
            cm,
            x["p0_mix"],
            kappa_at(cfg, reference_discount),
            rho,
            reference_discount,
        )

        print(
            f"       {LABEL[seg]:<18}"
            f"{cm:>7,.0f}"
            f"{(vnd(d_upper) if d_upper is not None else 'none'):>9}"
            f"{(vnd(d_opt) if d_opt is not None else 'none'):>9}"
            f"{(vnd(max_net) if max_net is not None else '-'):>10}"
            f"{net_at_reference:>11,.0f}"
        )

    print("       D_upper = largest discount with non-negative net contribution.")
    print(
        "       D_opt* = best discount on a VND 100 grid; approximate, "
        "not a continuous analytical optimum."
    )


# =============================================================================
# BUDGET CHECK
# =============================================================================

def budget_check(rep, campaign, spend, monthly_cap, case_label="expected"):
    """
    Approximate monthly-cap utilisation.

    Spend is allocated uniformly by campaign-window calendar days.
    This is a design-time approximation, not transaction-level redemption
    date attribution.

    Low utilisation is INFO, not WARN: it is not a budget breach.
    """
    start = as_date(campaign["start_date"])

    split = month_split(
        start,
        campaign["observation_window_days"],
    )

    peak_month, peak_fraction = max(
        split.items(),
        key=lambda item: item[1],
    )

    peak_month_spend = spend * peak_fraction
    utilisation = peak_month_spend / monthly_cap if monthly_cap > 0 else float("inf")

    split_text = ", ".join(
        f"{month}: {fraction:.0%}"
        for month, fraction in split.items()
    )

    print(
        f"       {case_label} window split ({split_text}); "
        f"peak-month spend / monthly cap = {utilisation:.0%}"
    )

    if utilisation > HIGH_UTIL:
        rep.add(
            "WARN",
            f"{campaign['campaign_id']} {case_label} spend is "
            f"{utilisation:.0%} of {peak_month} cap",
            "budget breach alert should fire",
        )
    elif utilisation < LOW_UTIL:
        rep.add(
            "INFO",
            f"{campaign['campaign_id']} {case_label} spend is "
            f"{utilisation:.0%} of {peak_month} cap",
            "low utilisation is not a failure; use a separate stress scenario "
            "to test budget alerts",
        )
    else:
        rep.add(
            "PASS",
            f"{campaign['campaign_id']} {case_label} spend is "
            f"{utilisation:.0%} of {peak_month} cap",
        )

    return utilisation


# =============================================================================
# CAMPAIGN ECONOMICS AND POWER
# =============================================================================

def campaign_economics(cfg, rep, n, cap):
    section("5. Expected campaign economics (design-time archetype model)")

    treatment = cfg["treatment"]

    exposure = treatment["exposure"]["probability_after_issuance"]
    rho = treatment["redemption"]["always_buyer_redeem_prob"]
    clip = treatment["assignment"]["propensity_clip"]

    segment_n = {
        seg: n * cfg["customer"]["segment_weights"][seg]
        for seg in SEGMENTS
    }

    alpha = cfg["power"]["alpha"]
    target_power = cfg["power"]["target_power"]
    critical_value = ND.inv_cdf(1.0 - alpha / 2.0)

    # -------------------------------------------------------------------------
    # VIP TARGETED CAMPAIGN
    # -------------------------------------------------------------------------

    campaign = cfg["campaigns"]["vip_targeted"]
    discount = campaign["discount_vnd"]
    target_segment = campaign["target_segment"]

    stats = segment_stats(
        cfg,
        campaign["observation_window_days"],
    )[target_segment]

    kappa = kappa_at(cfg, discount)
    dp = kappa * (1.0 - stats["p0_mix"])

    vip_assignment = cfg.get("vip_assignment", {})

    # Planning approximation. It is not the realised assignment rate and
    # does not reconstruct the heterogeneous propensity distribution.
    target_mean_pi = vip_assignment.get(
        "target_mean_pi",
        (clip["min"] + clip["max"]) / 2.0,
    )

    if not isinstance(target_mean_pi, (int, float)) or not (
        clip["min"] <= target_mean_pi <= clip["max"]
    ):
        rep.add(
            "FAIL",
            "VIP target_mean_pi is invalid or outside propensity clipping bounds",
            f"{target_mean_pi} not in [{clip['min']}, {clip['max']}]",
        )
        return

    target_n = segment_n[target_segment]
    redemption_rate = dp + rho * stats["p0_mix"]

    # EXPECTED CASE: mean propensity as planning assignment share.
    expected_issued = target_n * target_mean_pi
    expected_not_issued = target_n - expected_issued
    expected_exposed = expected_issued * exposure
    expected_incremental_orders = expected_exposed * dp
    expected_spend = expected_exposed * redemption_rate * discount

    # CONSERVATIVE CASE: every target is assigned at the maximum clipped pi.
    conservative_pi = clip["max"]
    conservative_issued = target_n * conservative_pi
    conservative_exposed = conservative_issued * exposure
    conservative_incremental_orders = conservative_exposed * dp
    conservative_spend = (
        conservative_exposed * redemption_rate * discount
    )

    net_pc = net_per_exposed(
        stats["cm"],
        stats["p0_mix"],
        kappa,
        rho,
        discount,
    )

    fixed_break_even = (
        stats["cm"] * dp / redemption_rate
        if redemption_rate > 0
        else 0.0
    )

    print(
        f"  {campaign['campaign_id']} "
        f"(targeted, {LABEL[target_segment]}, "
        f"discount {vnd(discount)}, kappa {kappa:.3f})"
    )

    print(
        f"       target population = {target_n:,.0f}; "
        f"planning mean propensity = {target_mean_pi:.1%}; "
        f"propensity bounds = [{clip['min']:.2f}, {clip['max']:.2f}]"
    )

    print("       EXPECTED CASE (planning approximation)")
    print(
        f"         issued {expected_issued:,.0f}; "
        f"not issued {expected_not_issued:,.0f}; "
        f"exposed {expected_exposed:,.0f}"
    )
    print(
        f"         incremental orders ~ {expected_incremental_orders:,.0f}; "
        f"discount spend ~ {vnd(expected_spend)} VND"
    )

    print(
        f"       CONSERVATIVE CASE (all targets assigned at pi_max = "
        f"{conservative_pi:.2f})"
    )
    print(
        f"         issued {conservative_issued:,.0f}; "
        f"exposed {conservative_exposed:,.0f}; "
        f"incremental orders {conservative_incremental_orders:,.0f}; "
        f"discount spend {vnd(conservative_spend)} VND"
    )

    print(
        f"       net in-window contribution per exposed customer "
        f"{net_pc:,.0f} VND "
        f"(discount is {discount / fixed_break_even:.1f}x "
        f"fixed-kappa break-even D** = {vnd(fixed_break_even)})"
        if fixed_break_even > 0
        else f"       net in-window contribution per exposed customer {net_pc:,.0f} VND"
    )

    # IMPORTANT:
    # The expected case is the primary planning scenario and drives the
    # standard budget gate. Conservative case is reported separately.
    expected_utilisation = budget_check(
        rep,
        campaign,
        expected_spend,
        cap,
        case_label="expected",
    )

    conservative_utilisation = budget_check(
        rep,
        campaign,
        conservative_spend,
        cap,
        case_label="conservative",
    )

    print(
        f"       conservative / expected spend ratio = "
        f"{conservative_spend / expected_spend:.2f}x"
        if expected_spend > 0
        else "       conservative / expected spend ratio = n/a"
    )

    if net_pc < 0:
        rep.add(
            "INFO",
            f"{campaign['campaign_id']} loses money in-window "
            "under this archetype assumption",
            "recovery requires post-window value not included in the primary scenario",
        )

    # Issuance ITT planning precision. This is not IPW-ATT power.
    n_issued = expected_issued
    n_not_issued = expected_not_issued
    issuance_itt = exposure * dp

    se = arm_se(
        stats["p0_mix"],
        issuance_itt,
        n_issued,
        n_not_issued,
    )

    power = two_sided_power_normal(
        issuance_itt,
        se,
        critical_value,
    )

    mde = mde_normal_approx(
        stats["p0_mix"],
        n_issued,
        n_not_issued,
        alpha,
        target_power,
    )

    print(
        f"       issuance ITT planning: issued {n_issued:,.0f} "
        f"vs not issued {n_not_issued:,.0f}; "
        f"expected ITT {issuance_itt * 100:.2f} pp; "
        f"SE {se * 100:.2f} pp; "
        f"MDE {mde * 100:.2f} pp; power {power:.0%}"
    )

    rep.add(
        "INFO",
        f"{campaign['campaign_id']} power is a planning approximation",
        "not IPW-ATT power; assumes constant mean propensity and ignores "
        "propensity spread, weight variance, ESS and residual confounding",
    )

    if power < target_power:
        rep.add(
            "INFO",
            f"{campaign['campaign_id']} naive planning power "
            f"{power:.0%} < target {target_power:.0%}",
            "not a design failure by itself; assess adjusted estimators "
            "using Monte Carlo bias, RMSE and ESS",
        )

    # -------------------------------------------------------------------------
    # PAYDAY RANDOMIZED CAMPAIGN
    # -------------------------------------------------------------------------

    campaign = cfg["campaigns"]["payday_randomized"]
    discount = campaign["discount_vnd"]

    stats_by_segment = segment_stats(
        cfg,
        campaign["observation_window_days"],
    )

    kappa = kappa_at(cfg, discount)

    eligible = {
        seg: segment_n[seg] * stats_by_segment[seg]["p_active"]
        for seg in SEGMENTS
    }

    n_eligible = sum(eligible.values())

    if n_eligible <= 0:
        rep.add("FAIL", "Payday eligible population is zero")
        return

    n_treatment = n_eligible * campaign["treatment_share"]
    n_control = n_eligible * campaign["control_share"]

    def weighted_average(fn):
        return sum(
            eligible[seg] * fn(stats_by_segment[seg])
            for seg in SEGMENTS
        ) / n_eligible

    baseline = weighted_average(lambda x: x["p0_active"])

    dp_pool = weighted_average(
        lambda x: kappa * (1.0 - x["p0_active"])
    )

    redemption_rate = weighted_average(
        lambda x: (
            kappa * (1.0 - x["p0_active"])
            + rho * x["p0_active"]
        )
    )

    net_pool = weighted_average(
        lambda x: net_per_exposed(
            x["cm"],
            x["p0_active"],
            kappa,
            rho,
            discount,
        )
    )

    exposed_treatment = n_treatment * exposure
    spend = exposed_treatment * redemption_rate * discount

    # ITT: effect of randomized assignment, diluted by exposure probability.
    itt = exposure * dp_pool

    se = arm_se(
        baseline,
        itt,
        n_treatment,
        n_control,
    )

    power = two_sided_power_normal(
        itt,
        se,
        critical_value,
    )

    mde = mde_normal_approx(
        baseline,
        n_treatment,
        n_control,
        alpha,
        target_power,
    )

    print(
        f"  {campaign['campaign_id']} "
        f"(randomized {campaign['treatment_share']:.0%}/"
        f"{campaign['control_share']:.0%}, "
        f"discount {vnd(discount)}, kappa {kappa:.3f})"
    )

    print(
        f"       eligible (>=1 order in "
        f"{cfg['customer']['segment_lookback_days']}d) "
        f"~ {n_eligible:,.0f} of {n:,}; "
        f"treatment {n_treatment:,.0f}, control {n_control:,.0f} "
        "[initial archetype mix, not observed-segment mix]"
    )

    print(
        f"       baseline campaign-window order rate {baseline:.1%}; "
        f"expected ITT {itt * 100:.2f} pp "
        f"(exposure {exposure:.0%} x exposed lift {dp_pool * 100:.2f} pp)"
    )

    cost_per_incremental = (
        spend / (exposed_treatment * dp_pool)
        if exposed_treatment > 0 and dp_pool > 0
        else None
    )

    print(
        f"       discount spend ~ {vnd(spend)} VND; "
        f"cost per incremental order ~ "
        f"{vnd(cost_per_incremental) if cost_per_incremental is not None else 'n/a'} VND; "
        f"net per exposed customer {net_pool:,.0f} VND"
    )

    print(
        f"       two-sided normal-approximation power {power:.0%}; "
        f"SE {se * 100:.2f} pp; "
        f"MDE at {target_power:.0%} power {mde * 100:.2f} pp"
    )

    budget_check(
        rep,
        campaign,
        spend,
        cap,
        case_label="expected",
    )

    if power >= target_power:
        rep.add(
            "PASS",
            f"{campaign['campaign_id']} planning power "
            f"{power:.0%} >= target",
        )
    else:
        rep.add(
            "WARN",
            f"{campaign['campaign_id']} planning power "
            f"{power:.0%} < target {target_power:.0%}",
        )


# =============================================================================
# MAIN
# =============================================================================

def main():
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )

    parser.add_argument("--config", default="config.yaml")
    parser.add_argument("--profile", choices=["development", "main"])

    args = parser.parse_args()

    with open(args.config, encoding="utf-8") as file:
        cfg = yaml.safe_load(file)

    profile = args.profile or cfg["data"]["active_profile"]

    if profile not in ("development", "main"):
        raise ValueError(f"Unsupported profile: {profile}")

    n = cfg["data"][profile]["n_customers"]
    report = Report()

    print(
        f"Config {cfg['project']['version']} | "
        f"profile: {profile} | "
        f"currency: {cfg['project']['currency']}"
    )

    structure_ok = check_structure(cfg, report)

    check_observed_segments(cfg, report)
    check_vip_assignment_config(cfg, report)

    if structure_ok:
        check_mechanics(cfg, report)
        check_dates(cfg, report)

        monthly_cap = volume_and_budget(cfg, n)

        breakeven_tables(cfg, report)

        campaign_economics(
            cfg,
            report,
            n,
            monthly_cap,
        )

    counts = report.counts

    print(
        f"\nSUMMARY: "
        f"{counts['PASS']} pass, "
        f"{counts['INFO']} info, "
        f"{counts['WARN']} warn, "
        f"{counts['FAIL']} fail"
    )

    sys.exit(1 if counts["FAIL"] else 0)


if __name__ == "__main__":
    main()
