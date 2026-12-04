
#!/usr/bin/env python3
"""
main_data_generator.py
SwiftGo Promotion Incrementality & Commercial Analytics
Version: 4.0.0

Reads business assumptions and synthetic DGP parameters from config.yaml.

Dependencies:
    pip install numpy pandas pyyaml

Run:
    python main_data_generator.py --config config.yaml
    python main_data_generator.py --config config.yaml --profile development
    python main_data_generator.py --config config.yaml --profile main --output-dir output/main

Core design:
    1. Generate baseline orders using a non-homogeneous Poisson process.
    2. Derive campaign baseline outcomes from actual baseline transactions.
    3. Generate incremental orders only for exposed persuadable customers.
    4. Link voucher redemptions to actual order IDs.
    5. Keep latent variables and potential outcomes outside analytics tables.
    6. Reconcile campaign outcomes, transactions, redemptions and monthly budget.

All data and modelling assumptions are synthetic.
They are not Ahamove data or empirical industry estimates.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import yaml


# =========================================================================
# 1. CONFIGURATION
# =========================================================================

def load_config(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as file:
        cfg = yaml.safe_load(file)

    if not isinstance(cfg, dict):
        raise ValueError("Configuration must be a YAML mapping.")

    required = [
        "project",
        "data",
        "customer",
        "observed_segment_rules",
        "latent_customer",
        "vip_assignment",
        "seasonality",
        "economics",
        "treatment",
        "campaigns",
        "output",
    ]

    missing = [key for key in required if key not in cfg]

    if missing:
        raise ValueError(
            f"Missing required YAML sections: {missing}"
        )

    return cfg


def validate_config(cfg: dict, profile: str) -> None:
    if profile not in ("development", "main"):
        raise ValueError(f"Unsupported profile: {profile}")

    if profile not in cfg["data"]:
        raise ValueError(f"Profile not found in config: {profile}")

    # Customer segment weights.
    segment_weights = cfg["customer"]["segment_weights"]

    if not math.isclose(
        sum(map(float, segment_weights.values())),
        1.0,
        abs_tol=1e-9,
    ):
        raise ValueError(
            "customer.segment_weights must sum to 1."
        )

    # City weights.
    city_weights = cfg["data"]["customer_city_weights"]

    if not math.isclose(
        sum(map(float, city_weights.values())),
        1.0,
        abs_tol=1e-9,
    ):
        raise ValueError(
            "customer_city_weights must sum to 1."
        )

    # Customer-level gamma distribution.
    shape = float(
        cfg["customer"]["monthly_lambda_customer_variation"]["shape"]
    )

    if shape <= 0:
        raise ValueError("Gamma shape must be positive.")

    # Latent affinity.
    affinity_sd = float(
        cfg["latent_customer"]["affinity"]["sd"]
    )

    if affinity_sd < 0:
        raise ValueError("Affinity standard deviation cannot be negative.")

    # Price sensitivity correlation.
    price_corr = float(
        cfg["latent_customer"]["price_sensitivity"]["corr_with_affinity"]
    )

    if not -1 <= price_corr <= 1:
        raise ValueError("Price sensitivity correlation must be in [-1, 1].")

    # Propensity clipping.
    clip = cfg["treatment"]["assignment"]["propensity_clip"]

    clip_min = float(clip["min"])
    clip_max = float(clip["max"])

    if not 0 < clip_min < clip_max < 1:
        raise ValueError("Invalid propensity clipping bounds.")

    vip_cfg = cfg["vip_assignment"]

    target_mean = float(vip_cfg["target_mean_pi"])

    if not clip_min <= target_mean <= clip_max:
        raise ValueError(
            "VIP target_mean_pi must lie within propensity clipping bounds."
        )

    # VIP benchmark.
    if float(vip_cfg["benchmark_b3"]) < 0:
        raise ValueError("VIP benchmark_b3 must be non-negative.")

    # Payday randomization.
    payday = cfg["campaigns"]["payday_randomized"]

    treatment_share = float(payday["treatment_share"])
    control_share = float(payday["control_share"])

    if not math.isclose(
        treatment_share + control_share,
        1.0,
        abs_tol=1e-9,
    ):
        raise ValueError(
            "Payday treatment_share + control_share must equal 1."
        )

    if not 0 < treatment_share < 1:
        raise ValueError("Payday treatment share must be between 0 and 1.")

    # Exposure and redemption probabilities.
    exposure = float(
        cfg["treatment"]["exposure"]["probability_after_issuance"]
    )

    rho = float(
        cfg["treatment"]["redemption"]["always_buyer_redeem_prob"]
    )

    if not 0 <= exposure <= 1:
        raise ValueError("Exposure probability must be between 0 and 1.")

    if not 0 <= rho <= 1:
        raise ValueError("Redemption probability must be between 0 and 1.")

    # Campaign dates must be inside generated data period.
    data_start = pd.Timestamp(cfg["data"]["historical_start"])
    data_end = pd.Timestamp(cfg["data"]["analysis_end"])

    for key, campaign in cfg["campaigns"].items():
        start = pd.Timestamp(campaign["start_date"])
        obs_days = int(campaign["observation_window_days"])

        end = start + pd.Timedelta(days=obs_days - 1)

        if start < data_start or end > data_end:
            raise ValueError(
                f"Campaign {key} observation window falls outside "
                "the configured data period."
            )

        if obs_days <= 0:
            raise ValueError(
                f"Campaign {key} observation_window_days must be positive."
            )

    if cfg["output"]["sql_dialect"].lower() != "bigquery":
        raise ValueError(
            "This generator currently targets BigQuery SQL."
        )

    if cfg["economics"]["campaign_budget"]["cap_scope"] != (
        "total_promo_spend_per_calendar_month"
    ):
        raise ValueError(
            "Unsupported campaign budget cap scope."
        )


# =========================================================================
# 2. DATE AND SEASONALITY
# =========================================================================

def date_range(cfg: dict) -> pd.DatetimeIndex:
    start = pd.Timestamp(cfg["data"]["historical_start"])
    end = pd.Timestamp(cfg["data"]["analysis_end"])

    return pd.date_range(start, end, freq="D")


def build_seasonality(
    cfg: dict,
    dates: pd.DatetimeIndex,
) -> pd.Series:
    season_cfg = cfg["seasonality"]

    values = pd.Series(
        1.0,
        index=dates,
        dtype=float,
    )

    if not season_cfg.get("enabled", True):
        return values

    # Monthly seasonality.
    monthly = season_cfg["monthly_multipliers"]

    values *= np.array([
        float(monthly.get(int(date.month), 1.0))
        for date in dates
    ])

    # Tet effects.
    tet = season_cfg["tet"]

    pre_mask = (
        (dates >= pd.Timestamp(tet["pre_tet_start"]))
        & (dates <= pd.Timestamp(tet["pre_tet_end"]))
    )

    holiday_mask = (
        (dates >= pd.Timestamp(tet["holiday_start"]))
        & (dates <= pd.Timestamp(tet["holiday_end"]))
    )

    values.loc[pre_mask] *= float(
        tet["pre_tet_multiplier"]
    )

    values.loc[holiday_mask] *= float(
        tet["holiday_multiplier"]
    )

    # Tet recovery.
    recovery_start = pd.Timestamp(tet["recovery_start"])
    recovery_end = pd.Timestamp(tet["recovery_end"])

    recovery_mask = (
        (dates >= recovery_start)
        & (dates <= recovery_end)
    )

    if recovery_mask.any():
        recovery_dates = dates[recovery_mask]

        start_mult = float(
            tet["recovery_start_multiplier"]
        )

        end_mult = float(
            tet["recovery_end_multiplier"]
        )

        if len(recovery_dates) == 1:
            recovery_values = np.array([start_mult])
        else:
            recovery_values = np.linspace(
                start_mult,
                end_mult,
                len(recovery_dates),
            )

        values.loc[recovery_mask] *= recovery_values

    # Payday seasonality: 25th through month-end and 1st through 3rd.
    payday = season_cfg["payday"]

    first_day = int(payday["first_day_of_month"])
    last_day = int(payday["last_day_of_next_month"])

    payday_mask = np.array([
        date.day >= first_day or date.day <= last_day
        for date in dates
    ])

    values.iloc[np.where(payday_mask)[0]] *= float(
        payday["multiplier"]
    )

    # Normalize the full period to mean one.
    if season_cfg.get("normalize_to_mean_one", False):
        mean_value = float(values.mean())

        if mean_value <= 0:
            raise ValueError("Invalid seasonality normalization mean.")

        values /= mean_value

    return values


# =========================================================================
# 3. CUSTOMER GENERATION
# =========================================================================

def draw_customers(
    cfg: dict,
    n: int,
    rng: np.random.Generator,
) -> tuple[pd.DataFrame, pd.DataFrame]:

    customer_cfg = cfg["customer"]
    latent_cfg = cfg["latent_customer"]

    segment_names = list(
        customer_cfg["segment_weights"].keys()
    )

    segment_probabilities = np.array([
        float(customer_cfg["segment_weights"][segment])
        for segment in segment_names
    ])

    latent_segment = rng.choice(
        segment_names,
        size=n,
        p=segment_probabilities,
    )

    # Customer-specific monthly baseline demand.
    lambda_means = customer_cfg["monthly_order_lambda"]

    gamma_shape = float(
        customer_cfg["monthly_lambda_customer_variation"]["shape"]
    )

    segment_lambda = np.array([
        float(lambda_means[segment])
        for segment in latent_segment
    ])

    lambda_gamma = rng.gamma(
        shape=gamma_shape,
        scale=segment_lambda / gamma_shape,
    )

    # Latent affinity.
    affinity_cfg = latent_cfg["affinity"]

    affinity = rng.normal(
        loc=float(affinity_cfg["mean"]),
        scale=float(affinity_cfg["sd"]),
        size=n,
    )

    gamma_affinity = float(
        latent_cfg["lambda_affinity_effect"]["coefficient"]
    )

    # Mean-preserving lognormal demand effect.
    lambda_i = lambda_gamma * np.exp(
        gamma_affinity * affinity
        - (gamma_affinity ** 2) / 2.0
    )

    # Correlated price sensitivity.
    price_cfg = latent_cfg["price_sensitivity"]

    price_sd = float(price_cfg["sd"])
    price_corr = float(price_cfg["corr_with_affinity"])

    independent_noise = rng.normal(size=n)

    standardized_price_noise = (
        price_corr * affinity
        + math.sqrt(1.0 - price_corr ** 2)
        * independent_noise
    )

    price_multiplier = (
        1.0 + price_sd * standardized_price_noise
    )

    price_clip = price_cfg["clip"]

    price_multiplier = np.clip(
        price_multiplier,
        float(price_clip[0]),
        float(price_clip[1]),
    )

    # Customer city.
    city_names = list(
        cfg["data"]["customer_city_weights"].keys()
    )

    city_probabilities = np.array([
        float(cfg["data"]["customer_city_weights"][city])
        for city in city_names
    ])

    cities = rng.choice(
        city_names,
        size=n,
        p=city_probabilities,
    )

    historical_start = pd.Timestamp(
        cfg["data"]["historical_start"]
    )

    customers = pd.DataFrame({
        "customer_id": [
            f"C{i:07d}"
            for i in range(1, n + 1)
        ],
        "city": cities,
        "registration_date": historical_start,
    })

    # Latent variables are retained only for validation.
    ground_truth = pd.DataFrame({
        "customer_id": customers["customer_id"],
        "latent_segment": latent_segment,
        "latent_affinity": affinity,
        "latent_lambda_gamma": lambda_gamma,
        "latent_lambda": lambda_i,
        "latent_price_sensitivity": price_multiplier,
    })

    return customers, ground_truth


# =========================================================================
# 4. BASELINE ORDER GENERATION
# =========================================================================

def empty_orders() -> pd.DataFrame:
    return pd.DataFrame(columns=[
        "order_id",
        "customer_id",
        "order_date",
        "city",
        "order_type",
        "campaign_id",
        "is_incremental",
        "redemption_id",
        "discount_vnd",
    ])


def generate_historical_orders(
    cfg: dict,
    customers: pd.DataFrame,
    truth: pd.DataFrame,
    dates: pd.DatetimeIndex,
    seasonality: pd.Series,
    rng: np.random.Generator,
) -> pd.DataFrame:
    """
    Generate baseline orders using a non-homogeneous Poisson process.

    N_i ~ Poisson(lambda_i * sum(seasonality) / 30)

    Conditional order dates are sampled proportional to daily
    seasonality weights.

    Every generated order is expanded into a separate transaction row.
    """

    lambda_i = truth["latent_lambda"].to_numpy(dtype=float)

    seasonal_weights = seasonality.to_numpy(dtype=float)

    total_seasonality = float(seasonal_weights.sum())

    expected_orders = (
        lambda_i * total_seasonality / 30.0
    )

    order_counts = rng.poisson(expected_orders)

    total_orders = int(order_counts.sum())

    if total_orders == 0:
        return empty_orders()

    probabilities = seasonal_weights / total_seasonality

    date_values = dates.to_numpy(dtype="datetime64[ns]")

    # One customer index per actual transaction.
    customer_indices = np.repeat(
        np.arange(len(customers)),
        order_counts,
    )

    # Sample transaction dates customer by customer.
    order_dates = np.empty(
        total_orders,
        dtype="datetime64[ns]",
    )

    cursor = 0

    for customer_idx, count in enumerate(order_counts):
        count = int(count)

        if count == 0:
            continue

        sampled_dates = rng.choice(
            date_values,
            size=count,
            replace=True,
            p=probabilities,
        )

        order_dates[cursor:cursor + count] = sampled_dates

        cursor += count

    customer_ids = customers["customer_id"].to_numpy()

    city_by_customer = customers.set_index(
        "customer_id"
    )["city"]

    output = pd.DataFrame({
        "customer_id": customer_ids[customer_indices],
        "order_date": pd.to_datetime(order_dates),
    })

    output["city"] = output["customer_id"].map(
        city_by_customer
    )

    output["order_type"] = "baseline"
    output["campaign_id"] = pd.NA
    output["is_incremental"] = 0
    output["redemption_id"] = pd.NA
    output["discount_vnd"] = 0.0

    output = output.sort_values(
        ["order_date", "customer_id"],
        kind="mergesort",
    ).reset_index(drop=True)

    output.insert(
        0,
        "order_id",
        [
            f"O{i:09d}"
            for i in range(1, len(output) + 1)
        ],
    )

    return output


# =========================================================================
# 5. OBSERVED CUSTOMER SEGMENTATION
# =========================================================================

def observed_features(
    customers: pd.DataFrame,
    orders: pd.DataFrame,
    snapshot_date: pd.Timestamp,
    lookback_days: int,
) -> pd.DataFrame:

    window_start = (
        snapshot_date - pd.Timedelta(days=lookback_days)
    )

    relevant = orders[
        (orders["order_date"] >= window_start)
        & (orders["order_date"] < snapshot_date)
    ]

    if relevant.empty:
        grouped = pd.DataFrame(
            columns=[
                "orders_90d",
                "last_order_date",
            ]
        )

        grouped.index.name = "customer_id"

    else:
        grouped = relevant.groupby("customer_id").agg(
            orders_90d=("order_id", "count"),
            last_order_date=("order_date", "max"),
        )

    features = customers[
        ["customer_id", "city"]
    ].merge(
        grouped,
        left_on="customer_id",
        right_index=True,
        how="left",
    )

    features["orders_90d"] = (
        features["orders_90d"]
        .fillna(0)
        .astype(int)
    )

    features["recency_days"] = (
        snapshot_date - features["last_order_date"]
    ).dt.days

    return features


def classify_observed_segments(
    features: pd.DataFrame,
    cfg: dict,
) -> pd.DataFrame:

    rules = cfg["observed_segment_rules"]

    vip_min = int(rules["vip_min_orders_90d"])
    regular_min = int(rules["regular_min_orders_90d"])
    at_risk_recency = int(
        rules["at_risk_min_recency_days"]
    )

    out = features.copy()

    conditions = [
        out["orders_90d"].eq(0),

        (
            out["orders_90d"].ge(1)
            & out["recency_days"].gt(at_risk_recency)
        ),

        out["orders_90d"].ge(vip_min),

        out["orders_90d"].ge(regular_min),
    ]

    choices = [
        "dormant",
        "at_risk",
        "high_value",
        "regular",
    ]

    out["observed_segment"] = np.select(
        conditions,
        choices,
        default="new_infrequent",
    )

    return out


def build_snapshot(
    customers: pd.DataFrame,
    orders: pd.DataFrame,
    snapshot_date: pd.Timestamp,
    cfg: dict,
) -> pd.DataFrame:

    lookback = int(
        cfg["observed_segment_rules"]["lookback_days"]
    )

    features = observed_features(
        customers,
        orders,
        snapshot_date,
        lookback,
    )

    return classify_observed_segments(
        features,
        cfg,
    )


# =========================================================================
# 6. VIP OBSERVATIONAL ASSIGNMENT
# =========================================================================

def sigmoid(x: np.ndarray) -> np.ndarray:
    x = np.clip(x, -40.0, 40.0)

    return 1.0 / (1.0 + np.exp(-x))


def solve_vip_intercept(
    linear_predictor: np.ndarray,
    target_mean: float,
    clip_min: float,
    clip_max: float,
    lower: float,
    upper: float,
    tolerance: float = 1e-10,
    max_iter: int = 300,
) -> float:
    """
    Solve:

    mean(clip(sigmoid(b0 + x), clip_min, clip_max))
        = target_mean
    """

    def mean_probability(intercept: float) -> float:
        p = sigmoid(intercept + linear_predictor)

        return float(
            np.clip(p, clip_min, clip_max).mean()
        )

    lo = float(lower)
    hi = float(upper)

    if mean_probability(lo) > target_mean:
        raise ValueError(
            "VIP intercept lower bound is too high."
        )

    if mean_probability(hi) < target_mean:
        raise ValueError(
            "VIP intercept upper bound is too low."
        )

    for _ in range(max_iter):
        mid = (lo + hi) / 2.0

        current = mean_probability(mid)

        if abs(current - target_mean) <= tolerance:
            return mid

        if current < target_mean:
            lo = mid
        else:
            hi = mid

    return (lo + hi) / 2.0


def assign_vip_campaign(
    cfg: dict,
    snapshot: pd.DataFrame,
    truth: pd.DataFrame,
    rng: np.random.Generator,
) -> tuple[pd.DataFrame, pd.DataFrame]:

    campaign = cfg["campaigns"]["vip_targeted"]
    vip_cfg = cfg["vip_assignment"]

    # Config v3.3.0 explicitly targets observed high_value.
    # Latent segment is NOT used to define VIP eligibility.
    target_segment = campaign["target_segment"]

    target = snapshot[
        snapshot["observed_segment"].eq(target_segment)
    ].copy()

    if target.empty:
        raise ValueError(
            "VIP target population is empty."
        )

    target = target.merge(
        truth[[
            "customer_id",
            "latent_affinity",
        ]],
        on="customer_id",
        how="left",
        validate="one_to_one",
    )

    if target["latent_affinity"].isna().any():
        raise ValueError(
            "Missing latent affinity in VIP target population."
        )

    log_orders = np.log1p(
        target["orders_90d"].to_numpy(dtype=float)
    )

    recency_feature = (
        target["recency_days"].to_numpy(dtype=float) / 30.0
    )

    # Standardize within the observed target population.
    orders_sd = float(log_orders.std(ddof=0))
    recency_sd = float(recency_feature.std(ddof=0))

    z_orders = (
        log_orders - log_orders.mean()
    ) / (orders_sd if orders_sd > 0 else 1.0)

    z_recency = (
        recency_feature - recency_feature.mean()
    ) / (recency_sd if recency_sd > 0 else 1.0)

    affinity = target["latent_affinity"].to_numpy(
        dtype=float
    )

    linear_predictor = (
        float(vip_cfg["b_orders"]) * z_orders
        + float(vip_cfg["b_recency"]) * z_recency
        + float(vip_cfg["benchmark_b3"]) * affinity
    )

    clip_cfg = cfg["treatment"]["assignment"]["propensity_clip"]

    clip_min = float(clip_cfg["min"])
    clip_max = float(clip_cfg["max"])

    bounds = vip_cfg["intercept_search_bounds"]

    intercept = solve_vip_intercept(
        linear_predictor=linear_predictor,
        target_mean=float(vip_cfg["target_mean_pi"]),
        clip_min=clip_min,
        clip_max=clip_max,
        lower=float(bounds[0]),
        upper=float(bounds[1]),
    )

    propensity = np.clip(
        sigmoid(intercept + linear_predictor),
        clip_min,
        clip_max,
    )

    assigned = rng.binomial(
        1,
        propensity,
    )

    target["campaign_id"] = campaign["campaign_id"]
    target["eligible"] = 1
    target["treatment"] = assigned
    target["control"] = 1 - assigned
    target["assignment_stratum"] = "observed_high_value"

    analytics = target[[
        "customer_id",
        "campaign_id",
        "eligible",
        "treatment",
        "control",
        "assignment_stratum",
        "city",
        "observed_segment",
        "orders_90d",
        "recency_days",
    ]].copy()

    # Latent propensity is validation-only.
    ground_truth = target[[
        "customer_id",
        "campaign_id",
        "latent_affinity",
    ]].copy()

    ground_truth["assignment_probability"] = propensity
    ground_truth["vip_intercept"] = intercept
    ground_truth["z_orders"] = z_orders
    ground_truth["z_recency"] = z_recency

    return analytics, ground_truth


# =========================================================================
# 7. PAYDAY STRATIFIED RANDOMIZATION
# =========================================================================

def assign_payday_campaign(
    cfg: dict,
    snapshot: pd.DataFrame,
    rng: np.random.Generator,
) -> pd.DataFrame:

    campaign = cfg["campaigns"]["payday_randomized"]

    eligibility_rule = campaign["eligibility_rule"]

    if eligibility_rule != "orders_90d >= 1":
        raise ValueError(
            f"Unsupported Payday rule: {eligibility_rule}"
        )

    eligible = snapshot[
        snapshot["orders_90d"].ge(1)
    ].copy()

    treatment_share = float(
        campaign["treatment_share"]
    )

    strata_columns = list(
        campaign["stratification"]
    )

    missing = set(strata_columns) - set(eligible.columns)

    if missing:
        raise ValueError(
            f"Missing Payday strata: {missing}"
        )

    eligible["treatment"] = 0
    eligible["control"] = 0

    eligible["assignment_stratum"] = (
        eligible[strata_columns]
        .astype(str)
        .agg("|".join, axis=1)
    )

    for _, group_indices in eligible.groupby(
        strata_columns,
        dropna=False,
        sort=True,
    ).groups.items():

        indices = np.asarray(
            list(group_indices),
            dtype=int,
        )

        n = len(indices)

        n_treat = int(
            round(n * treatment_share)
        )

        n_treat = min(
            max(n_treat, 0),
            n,
        )

        treated_indices = rng.choice(
            indices,
            size=n_treat,
            replace=False,
        )

        eligible.loc[
            treated_indices,
            "treatment",
        ] = 1

        eligible.loc[
            indices,
            "control",
        ] = (
            1 - eligible.loc[
                indices,
                "treatment",
            ]
        )

    eligible["campaign_id"] = campaign["campaign_id"]
    eligible["eligible"] = 1

    return eligible[[
        "customer_id",
        "campaign_id",
        "eligible",
        "treatment",
        "control",
        "assignment_stratum",
        "city",
        "observed_segment",
        "orders_90d",
        "recency_days",
    ]].copy()


# =========================================================================
# 8. ECONOMICS
# =========================================================================

def contribution_margin_by_segment(
    cfg: dict,
) -> dict[str, float]:

    economics = cfg["economics"]

    delivery_fee = float(
        economics["revenue"]["delivery_fee_per_order"]
    )

    commission_rate = float(
        economics["revenue"]["merchant_commission_rate"]
    )

    fulfillment = float(
        economics["variable_cost"]["fulfillment_per_order"]
    )

    payment_support = float(
        economics["variable_cost"]["payment_and_support_per_order"]
    )

    return {
        segment: (
            delivery_fee
            + commission_rate * float(aov)
            - fulfillment
            - payment_support
        )
        for segment, aov in economics["aov_by_segment"].items()
    }


def campaign_seasonality_sum(
    seasonality: pd.Series,
    start_date: pd.Timestamp,
    window_days: int,
) -> float:

    end_date = (
        start_date
        + pd.Timedelta(days=window_days - 1)
    )

    window = seasonality.loc[
        start_date:end_date
    ]

    if len(window) != window_days:
        raise ValueError(
            f"Incomplete seasonality window: "
            f"{start_date} to {end_date}"
        )

    return float(window.sum())


def get_baseline_order_counts(
    baseline_orders: pd.DataFrame,
    customer_ids: np.ndarray,
    campaign: dict,
) -> np.ndarray:
    """
    Count actual baseline transactions per customer
    inside the campaign observation window.
    """

    start = pd.Timestamp(campaign["start_date"])

    end = (
        start
        + pd.Timedelta(
            days=int(campaign["observation_window_days"])
        )
    )

    relevant = baseline_orders[
        (baseline_orders["order_date"] >= start)
        & (baseline_orders["order_date"] < end)
        & (baseline_orders["order_type"] == "baseline")
    ]

    counts = (
        relevant.groupby("customer_id")
        .size()
    )

    return (
        pd.Series(customer_ids)
        .map(counts)
        .fillna(0)
        .astype(int)
        .to_numpy()
    )


# =========================================================================
# 9. POTENTIAL OUTCOMES
# =========================================================================


def calculate_potential_outcomes(
    cfg: dict,
    campaign: dict,
    customer_ids: np.ndarray,
    baseline_order_counts: np.ndarray,
    truth: pd.DataFrame,
    seasonality: pd.Series,
    rng: np.random.Generator,
) -> pd.DataFrame:
    """
    Campaign potential outcomes are reconciled with actual baseline orders.

    Y0 = 1 if the customer has at least one baseline order in the window.

    If Y0 = 0:
        Y1 = 1 with probability kappa_i.

    Therefore:
        P(Y1 = 1) = p0 + kappa_i * (1 - p0)

    This preserves the configured p0/p1 relationship while ensuring
    observed baseline orders are consistent with the transaction table.
    """

    start = pd.Timestamp(campaign["start_date"])

    window_days = int(
        campaign["observation_window_days"]
    )

    seasonal_sum = campaign_seasonality_sum(
        seasonality,
        start,
        window_days,
    )

    lookup = truth.set_index(
        "customer_id"
    ).loc[customer_ids]

    lam = lookup["latent_lambda"].to_numpy(
        dtype=float
    )

    price_multiplier = lookup[
        "latent_price_sensitivity"
    ].to_numpy(dtype=float)

    p0 = 1.0 - np.exp(
        -lam * seasonal_sum / 30.0
    )

    # ---------------------------------------------------------
    # Dose-response configuration
    # ---------------------------------------------------------

    treatment_cfg = cfg["treatment"]
    potential_cfg = treatment_cfg["potential_outcomes"]
    dose_cfg = potential_cfg.get("dose_response", {})

    discount = float(campaign["discount_vnd"])

    if dose_cfg.get("enabled", False):
        kappa_max = float(dose_cfg["kappa_max"])
        half_saturation = float(
            dose_cfg["half_saturation_vnd"]
        )

        if discount < 0 or half_saturation <= 0:
            raise ValueError(
                "discount_vnd must be non-negative and "
                "half_saturation_vnd must be positive."
            )

        dose = discount / (
            discount + half_saturation
        )

        kappa = (
            kappa_max
            * price_multiplier
            * dose
        )

    else:
        kappa = np.full(
            len(customer_ids),
            float(potential_cfg["kappa_reference"]),
            dtype=float,
        )

    kappa = np.clip(
        kappa,
        0.0,
        1.0,
    )

    # ---------------------------------------------------------
    # Potential outcomes
    # ---------------------------------------------------------

    p1 = p0 + kappa * (1.0 - p0)

    p1 = np.clip(
        p1,
        p0,
        1.0,
    )

    # Y0 comes from actual baseline transactions.
    y0 = (
        np.asarray(baseline_order_counts) > 0
    ).astype(int)

    # Conditional persuasion probability among customers
    # who would not order without the campaign.
    persuasion_uniform = rng.uniform(
        size=len(customer_ids)
    )

    persuadable = (
        (y0 == 0)
        & (persuasion_uniform < kappa)
    ).astype(int)

    y1 = y0 + persuadable

    return pd.DataFrame({
        "customer_id": customer_ids,
        "baseline_order_count": baseline_order_counts,
        "p0": p0,
        "p1": p1,
        "kappa": kappa,
        "persuasion_uniform": persuasion_uniform,
        "y0": y0,
        "y1": y1,
        "persuadable": persuadable,
        "always_buyer": y0,
    })



# =========================================================================
# 10. CAMPAIGN OUTCOMES
# =========================================================================

def generate_campaign_outcomes(
    cfg: dict,
    campaign: dict,
    assignments: pd.DataFrame,
    baseline_orders: pd.DataFrame,
    truth: pd.DataFrame,
    seasonality: pd.Series,
    rng: np.random.Generator,
) -> tuple[pd.DataFrame, pd.DataFrame]:

    if assignments.empty:
        return pd.DataFrame(), pd.DataFrame()

    customer_ids = assignments[
        "customer_id"
    ].to_numpy()

    baseline_counts = get_baseline_order_counts(
        baseline_orders,
        customer_ids,
        campaign,
    )

    potential = calculate_potential_outcomes(
        cfg=cfg,
        campaign=campaign,
        customer_ids=customer_ids,
        baseline_order_counts=baseline_counts,
        truth=truth,
        seasonality=seasonality,
        rng=rng,
    )

    result = assignments.merge(
        potential,
        on="customer_id",
        how="left",
        validate="one_to_one",
    )

    # Only treatment customers can be exposed.
    exposure_probability = float(
        cfg["treatment"]["exposure"][
            "probability_after_issuance"
        ]
    )

    exposure_draw = rng.uniform(
        size=len(result)
    )

    result["exposed"] = (
        result["treatment"].eq(1)
        & (exposure_draw < exposure_probability)
    ).astype(int)

    # ---------------------------------------------------------
    # Redemption
    # ---------------------------------------------------------

    redemption_cfg = cfg["treatment"]["redemption"]

    rho = float(
        redemption_cfg["always_buyer_redeem_prob"]
    )

    redemption_draw = rng.uniform(
        size=len(result)
    )

    if redemption_cfg["incremental_customers_always_redeem"]:
        incremental_redeem = result["persuadable"].eq(1)
    else:
        incremental_redeem = (
            result["persuadable"].eq(1)
            & (redemption_draw < 1.0)
        )

    always_buyer_redeem = (
        result["always_buyer"].eq(1)
        & (redemption_draw < rho)
    )

    result["redeemed"] = (
        result["exposed"].eq(1)
        & (
            incremental_redeem
            | always_buyer_redeem
        )
    ).astype(int)

    # ---------------------------------------------------------
    # Observed campaign outcomes
    # ---------------------------------------------------------

    result["incremental_orders"] = (
        result["exposed"]
        * result["persuadable"]
    ).astype(int)

    result["observed_orders_in_window"] = (
        result["baseline_order_count"]
        + result["incremental_orders"]
    )

    result["campaign_start_date"] = pd.Timestamp(
        campaign["start_date"]
    )

    result["observation_window_days"] = int(
        campaign["observation_window_days"]
    )

    result["discount_vnd"] = float(
        campaign["discount_vnd"]
    )

    # ---------------------------------------------------------
    # Campaign economics
    # ---------------------------------------------------------

    cm_map = contribution_margin_by_segment(cfg)
    aov_map = cfg["economics"]["aov_by_segment"]

    result["aov_vnd"] = (
        result["observed_segment"]
        .map(aov_map)
        .astype(float)
    )

    result["contribution_margin_per_order_vnd"] = (
        result["observed_segment"]
        .map(cm_map)
        .astype(float)
    )

    result["baseline_contribution_vnd"] = (
        result["baseline_order_count"]
        * result["contribution_margin_per_order_vnd"]
    )

    result["incremental_contribution_vnd"] = (
        result["incremental_orders"]
        * result["contribution_margin_per_order_vnd"]
    )

    result["discount_spend_vnd"] = (
        result["redeemed"]
        * result["discount_vnd"]
    )

    result["net_incremental_contribution_vnd"] = (
        result["incremental_contribution_vnd"]
        - result["discount_spend_vnd"]
    )

    result["incremental_contribution_after_discount_vnd"] = (
        result["incremental_contribution_vnd"]
        - result["discount_spend_vnd"]
    )

    # ---------------------------------------------------------
    # Ground truth: retain simulation-only fields separately
    # ---------------------------------------------------------

    gt_columns = [
        "customer_id",
        "campaign_id",
        "baseline_order_count",
        "p0",
        "p1",
        "kappa",
        "persuasion_uniform",
        "y0",
        "y1",
        "persuadable",
        "always_buyer",
    ]

    ground_truth = result[gt_columns].copy()

    # ---------------------------------------------------------
    # Analytics output: remove simulation-only fields
    # ---------------------------------------------------------

    simulation_only_columns = [
        "p0",
        "p1",
        "kappa",
        "persuasion_uniform",
        "y0",
        "y1",
        "persuadable",
        "always_buyer",
    ]

    result = result.drop(
        columns=simulation_only_columns,
        errors="ignore",
    )

    return result, ground_truth


# =========================================================================
# 11. INCREMENTAL TRANSACTION GENERATION
# =========================================================================

def generate_campaign_incremental_orders(
    outcomes: pd.DataFrame,
    campaign: dict,
    rng: np.random.Generator,
) -> pd.DataFrame:

    if outcomes.empty:
        return empty_orders()

    incremental = outcomes[
        outcomes["incremental_orders"].eq(1)
    ].copy()

    if incremental.empty:
        return empty_orders()

    window_days = int(
        campaign["observation_window_days"]
    )

    offsets = rng.integers(
        low=0,
        high=window_days,
        size=len(incremental),
    )

    incremental["order_date"] = (
        pd.Timestamp(campaign["start_date"])
        + pd.to_timedelta(offsets, unit="D")
    )

    campaign_id = campaign["campaign_id"]

    output = pd.DataFrame({
        "customer_id": incremental["customer_id"].to_numpy(),
        "order_date": incremental["order_date"].to_numpy(),
        "city": incremental["city"].to_numpy(),
        "order_type": "campaign_incremental",
        "campaign_id": campaign_id,
        "is_incremental": 1,
        "redemption_id": pd.NA,
        "discount_vnd": 0.0,
    })

    output.insert(
        0,
        "order_id",
        [
            f"INC_{campaign_id}_{i:08d}"
            for i in range(1, len(output) + 1)
        ],
    )

    return output


# =========================================================================
# 12. VOUCHER REDEMPTIONS
# =========================================================================

def build_redemptions(
    outcomes: pd.DataFrame,
    campaign: dict,
    orders: pd.DataFrame,
) -> pd.DataFrame:
    """
    Each redemption must reference a real order.

    Incremental customer:
        Redemption is linked to the incremental order.

    Always buyer:
        Redemption is linked to the first baseline order
        in the campaign observation window.

    Redemption date equals the linked order date.
    """

    columns = [
        "redemption_id",
        "order_id",
        "customer_id",
        "campaign_id",
        "redemption_date",
        "discount_vnd",
        "redemption_type",
    ]

    if outcomes.empty:
        return pd.DataFrame(columns=columns)

    redeemed = outcomes[
        outcomes["redeemed"].eq(1)
    ].copy()

    if redeemed.empty:
        return pd.DataFrame(columns=columns)

    campaign_id = campaign["campaign_id"]

    start = pd.Timestamp(campaign["start_date"])

    end = (
        start
        + pd.Timedelta(
            days=int(campaign["observation_window_days"])
        )
    )

    campaign_orders = orders[
        (orders["order_date"] >= start)
        & (orders["order_date"] < end)
    ].copy()

    campaign_orders = campaign_orders[
        campaign_orders["campaign_id"].eq(campaign_id)
        | campaign_orders["campaign_id"].isna()
    ]

    baseline = campaign_orders[
        campaign_orders["order_type"].eq("baseline")
    ]

    incremental = campaign_orders[
        campaign_orders["campaign_id"].eq(campaign_id)
        & campaign_orders["is_incremental"].eq(1)
    ]

    baseline_first = (
        baseline.sort_values("order_date")
        .drop_duplicates("customer_id", keep="first")
        .set_index("customer_id")
    )

    incremental_by_customer = (
        incremental.set_index("customer_id")
    )

    rows = []

    for row in redeemed.itertuples(index=False):

        customer_id = row.customer_id

        if int(row.incremental_orders) == 1:

            if customer_id not in incremental_by_customer.index:
                raise ValueError(
                    "Incremental customer has no linked incremental order."
                )

            order = incremental_by_customer.loc[customer_id]

            redemption_type = "incremental_order"

        else:

            if customer_id not in baseline_first.index:
                raise ValueError(
                    "Redeemed always buyer has no baseline order."
                )

            order = baseline_first.loc[customer_id]

            redemption_type = "baseline_order"

        rows.append({
            "customer_id": customer_id,
            "order_id": order["order_id"],
            "campaign_id": campaign_id,
            "redemption_date": order["order_date"],
            "discount_vnd": float(row.discount_vnd),
            "redemption_type": redemption_type,
        })

    result = pd.DataFrame(rows)

    result.insert(
        0,
        "redemption_id",
        [
            f"R_{campaign_id}_{i:08d}"
            for i in range(1, len(result) + 1)
        ],
    )

    return result[columns]


def attach_redemptions_to_orders(
    orders: pd.DataFrame,
    redemptions: pd.DataFrame,
) -> pd.DataFrame:

    out = orders.copy()

    if redemptions.empty:
        return out

    if redemptions["order_id"].duplicated().any():
        raise ValueError(
            "An order cannot receive multiple voucher redemptions."
        )

    mapping = redemptions.set_index("order_id")

    out["redemption_id"] = (
        out["order_id"].map(mapping["redemption_id"])
    )

    out["discount_vnd"] = (
        out["order_id"]
        .map(mapping["discount_vnd"])
        .fillna(0.0)
        .astype(float)
    )

    redeemed_campaign = (
        out["order_id"]
        .map(mapping["campaign_id"])
    )

    out["campaign_id"] = (
        out["campaign_id"].combine_first(
            redeemed_campaign
        )
    )

    return out


# =========================================================================
# 13. ORDER ECONOMICS
# =========================================================================

def enrich_orders_with_economics(
    orders: pd.DataFrame,
    cfg: dict,
    reporting_segments: pd.DataFrame,
) -> pd.DataFrame:

    out = orders.copy()

    if out.empty:
        return out

    segment_map = reporting_segments.set_index(
        "customer_id"
    )["observed_segment"]

    out["observed_segment"] = (
        out["customer_id"]
        .map(segment_map)
        .fillna("new_infrequent")
    )

    economics = cfg["economics"]

    aov_map = economics["aov_by_segment"]
    cm_map = contribution_margin_by_segment(cfg)

    out["aov_vnd"] = (
        out["observed_segment"]
        .map(aov_map)
        .astype(float)
    )

    out["gross_merchandise_value_vnd"] = (
        out["aov_vnd"]
    )

    out["delivery_fee_vnd"] = float(
        economics["revenue"]["delivery_fee_per_order"]
    )

    out["merchant_commission_vnd"] = (
        out["aov_vnd"]
        * float(
            economics["revenue"]["merchant_commission_rate"]
        )
    )

    out["fulfillment_cost_vnd"] = float(
        economics["variable_cost"]["fulfillment_per_order"]
    )

    out["payment_support_cost_vnd"] = float(
        economics["variable_cost"]["payment_and_support_per_order"]
    )

    out["contribution_margin_vnd"] = (
        out["observed_segment"]
        .map(cm_map)
        .astype(float)
    )

    if "discount_vnd" not in out.columns:
        out["discount_vnd"] = 0.0

    out["net_contribution_after_promo_vnd"] = (
        out["contribution_margin_vnd"]
        - out["discount_vnd"]
    )

    return out


# =========================================================================
# 14. DAILY CUSTOMER ACTIVITY
# =========================================================================

def build_daily_activity(
    customers: pd.DataFrame,
    orders: pd.DataFrame,
    dates: pd.DatetimeIndex,
) -> pd.DataFrame:
    """
    Dense customer-day activity table.

    Grain:
        One row per customer per calendar day.
    """

    base = pd.MultiIndex.from_product(
        [
            customers["customer_id"],
            dates,
        ],
        names=[
            "customer_id",
            "activity_date",
        ],
    ).to_frame(index=False)

    if orders.empty:
        base["orders"] = 0

    else:
        daily = (
            orders.groupby(
                ["customer_id", "order_date"]
            )
            .size()
            .rename("orders")
            .reset_index()
            .rename(columns={
                "order_date": "activity_date",
            })
        )

        base = base.merge(
            daily,
            on=["customer_id", "activity_date"],
            how="left",
            validate="one_to_one",
        )

        base["orders"] = (
            base["orders"]
            .fillna(0)
            .astype(int)
        )

    base["active"] = (
        base["orders"].gt(0).astype(int)
    )

    return base


# =========================================================================
# 15. CAMPAIGN DIMENSION
# =========================================================================

def build_campaign_dimension(
    cfg: dict,
) -> pd.DataFrame:

    rows = []

    for campaign_key, campaign in cfg["campaigns"].items():

        start = pd.Timestamp(
            campaign["start_date"]
        )

        obs_days = int(
            campaign["observation_window_days"]
        )

        followup_days = int(
            campaign["followup_window_days"]
        )

        rows.append({
            "campaign_key": campaign_key,
            "campaign_id": campaign["campaign_id"],
            "start_date": start,
            "observation_end_date": (
                start + pd.Timedelta(days=obs_days - 1)
            ),
            "followup_end_date": (
                start + pd.Timedelta(
                    days=obs_days + followup_days - 1
                )
            ),
            "design": campaign["design"],
            "estimand": campaign["estimand"],
            "discount_vnd": float(
                campaign["discount_vnd"]
            ),
            "observation_window_days": obs_days,
            "followup_window_days": followup_days,
        })

    return pd.DataFrame(rows)


# =========================================================================
# 16. MONTHLY PROMOTION BUDGET
# =========================================================================

def build_monthly_promotion_budget(
    cfg: dict,
    orders: pd.DataFrame,
    redemptions: pd.DataFrame,
) -> pd.DataFrame:
    """
    Monthly cap monitoring.

    Numerator:
        Total voucher discount spend by redemption month,
        across all campaigns.

    Denominator:
        Total synthetic GMV by transaction month.

    All calendar months in the analysis period are retained,
    including months with zero redemption spend.
    """

    start = pd.Timestamp(
        cfg["data"]["analysis_start"]
    ).to_period("M")

    end = pd.Timestamp(
        cfg["data"]["analysis_end"]
    ).to_period("M")

    months = pd.period_range(
        start=start,
        end=end,
        freq="M",
    )

    budget = pd.DataFrame({
        "month": months.astype(str),
    })

    # Monthly GMV.
    order_data = orders.copy()

    order_data["order_month"] = (
        pd.to_datetime(order_data["order_date"])
        .dt.to_period("M")
        .astype(str)
    )

    monthly_gmv = (
        order_data[
            pd.to_datetime(order_data["order_date"])
            >= pd.Timestamp(cfg["data"]["analysis_start"])
        ]
        .groupby("order_month")[
            "gross_merchandise_value_vnd"
        ]
        .sum()
        .rename("synthetic_gmv_vnd")
        .reset_index()
    )

    budget = budget.merge(
        monthly_gmv,
        left_on="month",
        right_on="order_month",
        how="left",
    )

    budget = budget.drop(
        columns=["order_month"],
        errors="ignore",
    )

    # Monthly promotion spend.
    if redemptions.empty:
        monthly_spend = pd.DataFrame(
            columns=[
                "redemption_month",
                "promotion_spend_vnd",
                "redemption_count",
            ]
        )

    else:
        redemption_data = redemptions.copy()

        redemption_data["redemption_month"] = (
            pd.to_datetime(
                redemption_data["redemption_date"]
            )
            .dt.to_period("M")
            .astype(str)
        )

        monthly_spend = (
            redemption_data.groupby("redemption_month")
            .agg(
                promotion_spend_vnd=("discount_vnd", "sum"),
                redemption_count=("redemption_id", "count"),
            )
            .reset_index()
        )

    budget = budget.merge(
        monthly_spend,
        left_on="month",
        right_on="redemption_month",
        how="left",
    )

    budget = budget.drop(
        columns=["redemption_month"],
        errors="ignore",
    )

    budget["synthetic_gmv_vnd"] = (
        budget["synthetic_gmv_vnd"]
        .fillna(0.0)
    )

    budget["promotion_spend_vnd"] = (
        budget["promotion_spend_vnd"]
        .fillna(0.0)
    )

    budget["redemption_count"] = (
        budget["redemption_count"]
        .fillna(0)
        .astype(int)
    )

    cap_pct = float(
        cfg["economics"]["campaign_budget"][
            "monthly_cap_pct_of_gmv"
        ]
    )

    budget["cap_pct_of_gmv"] = cap_pct

    budget["cap_vnd"] = (
        budget["synthetic_gmv_vnd"] * cap_pct
    )

    budget["cap_utilization"] = np.where(
        budget["cap_vnd"] > 0,
        budget["promotion_spend_vnd"] / budget["cap_vnd"],
        np.nan,
    )

    budget["remaining_budget_vnd"] = (
        budget["cap_vnd"]
        - budget["promotion_spend_vnd"]
    )

    budget["cap_status"] = np.select(
        [
            budget["cap_vnd"].eq(0),
            budget["cap_utilization"].gt(1.0),
        ],
        [
            "NO_GMV",
            "OVER_CAP",
        ],
        default="WITHIN_CAP",
    )

    return budget[[
        "month",
        "synthetic_gmv_vnd",
        "promotion_spend_vnd",
        "redemption_count",
        "cap_pct_of_gmv",
        "cap_vnd",
        "cap_utilization",
        "remaining_budget_vnd",
        "cap_status",
    ]]


# =========================================================================
# 17. QA
# =========================================================================

def run_qa(
    cfg: dict,
    customers: pd.DataFrame,
    orders: pd.DataFrame,
    assignments: pd.DataFrame,
    outcomes: pd.DataFrame,
    redemptions: pd.DataFrame,
    daily: pd.DataFrame,
    vip_assignment_truth: pd.DataFrame,
    payday_assignments: pd.DataFrame,
    monthly_budget: pd.DataFrame,
) -> dict:

    report: dict[str, Any] = {
        "project_version": cfg["project"]["version"],
        "generator_version": "4.0.0",
        "synthetic_data": True,
        "checks": {},
        "row_counts": {
            "customers": int(len(customers)),
            "orders": int(len(orders)),
            "campaign_assignments": int(len(assignments)),
            "campaign_outcomes": int(len(outcomes)),
            "voucher_redemptions": int(len(redemptions)),
            "customer_daily_activity": int(len(daily)),
            "monthly_promotion_budget": int(len(monthly_budget)),
        },
    }

    def check(
        name: str,
        passed: bool,
        detail: str,
    ) -> None:

        report["checks"][name] = {
            "status": "PASS" if bool(passed) else "FAIL",
            "detail": str(detail),
        }

    # -------------------------------------------------------------
    # Primary keys
    # -------------------------------------------------------------

    check(
        "unique_customer_id",
        customers["customer_id"].is_unique,
        "Customer primary key is unique.",
    )

    check(
        "unique_order_id",
        orders["order_id"].is_unique,
        "Order primary key is unique.",
    )

    check(
        "unique_assignment_customer_campaign",
        assignments.empty
        or not assignments.duplicated(
            ["customer_id", "campaign_id"]
        ).any(),
        "One assignment row per customer and campaign.",
    )

    check(
        "unique_outcome_customer_campaign",
        outcomes.empty
        or not outcomes.duplicated(
            ["customer_id", "campaign_id"]
        ).any(),
        "One campaign outcome row per customer and campaign.",
    )

    check(
        "unique_redemption_id",
        redemptions.empty
        or redemptions["redemption_id"].is_unique,
        "Redemption primary key is unique.",
    )

    check(
        "unique_redemption_order",
        redemptions.empty
        or redemptions["order_id"].is_unique,
        "At most one voucher redemption per order.",
    )

    # -------------------------------------------------------------
    # Foreign keys
    # -------------------------------------------------------------

    check(
        "order_customer_fk",
        orders.empty
        or orders["customer_id"].isin(
            customers["customer_id"]
        ).all(),
        "All order customer IDs exist in customers.",
    )

    check(
        "assignment_customer_fk",
        assignments.empty
        or assignments["customer_id"].isin(
            customers["customer_id"]
        ).all(),
        "All assignment customer IDs exist in customers.",
    )

    check(
        "redemption_order_fk",
        redemptions.empty
        or redemptions["order_id"].isin(
            orders["order_id"]
        ).all(),
        "Every redemption references an existing order.",
    )

    check(
        "redemption_customer_fk",
        redemptions.empty
        or redemptions["customer_id"].isin(
            customers["customer_id"]
        ).all(),
        "Every redemption customer exists.",
    )

    # -------------------------------------------------------------
    # Assignment integrity
    # -------------------------------------------------------------

    check(
        "assignment_binary",
        assignments.empty
        or assignments["treatment"].isin([0, 1]).all(),
        "Treatment indicator is binary.",
    )

    check(
        "assignment_partition",
        assignments.empty
        or (
            assignments["treatment"]
            + assignments["control"]
        ).eq(1).all(),
        "Treatment and control partition eligible customers.",
    )

    # -------------------------------------------------------------
    # VIP assignment
    # -------------------------------------------------------------

    vip_id = cfg["campaigns"]["vip_targeted"]["campaign_id"]

    vip_rows = assignments[
        assignments["campaign_id"].eq(vip_id)
    ]

    vip_truth_ids = set(
        vip_assignment_truth["customer_id"]
    )

    vip_assignment_ids = set(
        vip_rows["customer_id"]
    )

    check(
        "vip_target_matches_ground_truth",
        vip_truth_ids == vip_assignment_ids,
        "VIP assignment ground truth matches the observed high-value target.",
    )

    check(
        "vip_target_nonempty",
        len(vip_assignment_ids) > 0,
        "Observed high-value VIP target is non-empty.",
    )

    # -------------------------------------------------------------
    # Payday stratification
    # -------------------------------------------------------------

    payday_cfg = cfg["campaigns"]["payday_randomized"]

    stratum_results = []
    payday_stratification_pass = True

    for stratum, group in payday_assignments.groupby(
        "assignment_stratum"
    ):

        n = len(group)

        observed_share = float(
            group["treatment"].mean()
        )

        expected_share = float(
            payday_cfg["treatment_share"]
        )

        tolerance = 1.0 / n + 1e-9

        passed = (
            abs(observed_share - expected_share)
            <= tolerance
        )

        payday_stratification_pass &= passed

        stratum_results.append({
            "stratum": str(stratum),
            "n": int(n),
            "treatment_share": observed_share,
            "expected_share": expected_share,
            "pass": bool(passed),
        })

    check(
        "payday_stratified_randomization",
        payday_stratification_pass,
        json.dumps(stratum_results),
    )

    # -------------------------------------------------------------
    # Exposure and redemption logic
    # -------------------------------------------------------------

    check(
        "exposure_only_treatment",
        outcomes.empty
        or outcomes.loc[
            outcomes["exposed"].eq(1),
            "treatment",
        ].eq(1).all(),
        "Only treatment customers can be exposed.",
    )

    check(
        "redemption_only_exposed",
        outcomes.empty
        or outcomes.loc[
            outcomes["redeemed"].eq(1),
            "exposed",
        ].eq(1).all(),
        "Only exposed customers can redeem vouchers.",
    )

    check(
        "incremental_only_exposed",
        outcomes.empty
        or outcomes.loc[
            outcomes["incremental_orders"].eq(1),
            "exposed",
        ].eq(1).all(),
        "Incremental orders only occur among exposed customers.",
    )

    check(
        "incremental_max_one_per_customer_campaign",
        outcomes.empty
        or outcomes["incremental_orders"].isin([0, 1]).all(),
        "At most one incremental order per customer and campaign.",
    )

    check(
        "redemption_customer_campaign_unique",
        redemptions.empty
        or not redemptions.duplicated(
            ["customer_id", "campaign_id"]
        ).any(),
        "Single-use voucher per customer per campaign.",
    )

    # -------------------------------------------------------------
    # Transaction and campaign reconciliation
    # -------------------------------------------------------------

    incremental_orders = orders[
        orders["is_incremental"].eq(1)
    ]

    expected_incremental = int(
        outcomes["incremental_orders"].sum()
    ) if not outcomes.empty else 0

    check(
        "incremental_order_count_reconciliation",
        len(incremental_orders) == expected_incremental,
        (
            f"Transaction rows={len(incremental_orders)}; "
            f"campaign incremental outcomes={expected_incremental}."
        ),
    )

    redemption_spend_orders = float(
        orders["discount_vnd"].sum()
    ) if not orders.empty else 0.0

    redemption_spend_table = float(
        redemptions["discount_vnd"].sum()
    ) if not redemptions.empty else 0.0

    redemption_spend_outcomes = float(
        outcomes["discount_spend_vnd"].sum()
    ) if not outcomes.empty else 0.0

    check(
        "discount_spend_reconciliation",
        math.isclose(
            redemption_spend_orders,
            redemption_spend_table,
            abs_tol=1e-6,
        )
        and math.isclose(
            redemption_spend_table,
            redemption_spend_outcomes,
            abs_tol=1e-6,
        ),
        (
            f"Orders={redemption_spend_orders:.2f}; "
            f"redemptions={redemption_spend_table:.2f}; "
            f"outcomes={redemption_spend_outcomes:.2f}."
        ),
    )

    if not redemptions.empty:
        linked_orders = redemptions.merge(
            orders[[
                "order_id",
                "customer_id",
                "order_date",
                "discount_vnd",
            ]],
            on="order_id",
            how="left",
            suffixes=("_redemption", "_order"),
            validate="one_to_one",
        )

        link_pass = (
            linked_orders["customer_id_redemption"]
            .eq(linked_orders["customer_id_order"]).all()
            and pd.to_datetime(
                linked_orders["redemption_date"]
            ).eq(
                pd.to_datetime(
                    linked_orders["order_date"]
                )
            ).all()
            and np.allclose(
                linked_orders["discount_vnd_redemption"],
                linked_orders["discount_vnd_order"],
            )
        )

    else:
        link_pass = True

    check(
        "redemption_transaction_link",
        link_pass,
        "Redemption customer, date and discount match the linked order.",
    )

    # Campaign outcome must reconcile to baseline transaction count
    # plus campaign incremental transactions.
    outcome_reconciliation = True

    for row in outcomes.itertuples(index=False):

        start = pd.Timestamp(row.campaign_start_date)

        end = (
            start
            + pd.Timedelta(
                days=int(row.observation_window_days)
            )
        )

        baseline_count = len(
            orders[
                orders["customer_id"].eq(row.customer_id)
                & orders["order_type"].eq("baseline")
                & (orders["order_date"] >= start)
                & (orders["order_date"] < end)
            ]
        )

        incremental_count = len(
            orders[
                orders["customer_id"].eq(row.customer_id)
                & orders["campaign_id"].eq(row.campaign_id)
                & orders["is_incremental"].eq(1)
            ]
        )

        expected = baseline_count + incremental_count

        if expected != int(row.observed_orders_in_window):
            outcome_reconciliation = False
            break

    check(
        "campaign_order_outcome_reconciliation",
        outcome_reconciliation,
        "Campaign observed orders equal baseline transactions plus incremental transactions.",
    )

    # -------------------------------------------------------------
    # Analytics data governance
    # -------------------------------------------------------------

    forbidden_fields = {
        "latent_affinity",
        "latent_segment",
        "latent_price_sensitivity",
        "latent_lambda",
        "latent_lambda_gamma",
        "assignment_probability",
        "true_assignment_propensity",
        "persuasion_uniform",
        "potential_outcomes",
        "oracle_weights",
        "p0",
        "p1",
        "y0",
        "y1",
        "kappa",
        "persuadable",
        "always_buyer",
    }

    analytics_frames = {
        "customers": customers,
        "orders": orders,
        "campaign_assignments": assignments,
        "campaign_outcomes": outcomes,
        "voucher_redemptions": redemptions,
    }

    leaked_fields = {}

    for table_name, frame in analytics_frames.items():
        leaked = sorted(
            set(frame.columns) & forbidden_fields
        )

        if leaked:
            leaked_fields[table_name] = leaked

    check(
        "analytics_no_latent_or_potential_outcome_fields",
        len(leaked_fields) == 0,
        json.dumps(leaked_fields),
    )

    # -------------------------------------------------------------
    # Monthly budget
    # -------------------------------------------------------------

    budget_reconciliation = True

    if not monthly_budget.empty:

        expected_monthly_spend = (
            redemptions.assign(
                month=pd.to_datetime(
                    redemptions["redemption_date"]
                ).dt.to_period("M").astype(str)
            )
            .groupby("month")["discount_vnd"]
            .sum()
        )

        for row in monthly_budget.itertuples(index=False):

            expected = float(
                expected_monthly_spend.get(row.month, 0.0)
            )

            if not math.isclose(
                float(row.promotion_spend_vnd),
                expected,
                abs_tol=1e-6,
            ):
                budget_reconciliation = False
                break

    check(
        "monthly_budget_reconciliation",
        budget_reconciliation,
        "Monthly promotion spend reconciles to redemption-date attribution.",
    )

    failed = [
        name
        for name, item in report["checks"].items()
        if item["status"] == "FAIL"
    ]

    report["overall_status"] = (
        "PASS" if not failed else "FAIL"
    )

    report["failed_checks"] = failed

    return report


# =========================================================================
# 18. ANALYTICS-SAFE CAMPAIGN OUTCOMES
# =========================================================================

def build_analytics_campaign_outcomes(
    outcomes: pd.DataFrame,
) -> pd.DataFrame:

    columns = [
        "customer_id",
        "campaign_id",
        "eligible",
        "treatment",
        "control",
        "assignment_stratum",
        "city",
        "observed_segment",
        "orders_90d",
        "recency_days",
        "baseline_order_count",
        "exposed",
        "redeemed",
        "observed_orders_in_window",
        "incremental_orders",
        "discount_vnd",
        "discount_spend_vnd",
        "aov_vnd",
        "contribution_margin_per_order_vnd",
        "baseline_contribution_vnd",
        "incremental_contribution_vnd",
        "net_incremental_contribution_vnd",
        "incremental_contribution_after_discount_vnd",
    ]

    if outcomes.empty:
        return pd.DataFrame(columns=columns)

    return outcomes[columns].copy()


# =========================================================================
# 19. MAIN PIPELINE
# =========================================================================

def main() -> None:

    parser = argparse.ArgumentParser(
        description=(
            "SwiftGo synthetic promotion and commercial "
            "analytics data generator."
        )
    )

    parser.add_argument(
        "--config",
        default="config.yaml",
        help="Path to YAML configuration.",
    )

    parser.add_argument(
        "--profile",
        choices=["development", "main"],
        default=None,
    )

    parser.add_argument(
        "--output-dir",
        default=None,
    )

    args = parser.parse_args()

    cfg = load_config(args.config)

    profile = (
        args.profile
        or cfg["data"]["active_profile"]
    )

    validate_config(cfg, profile)

    profile_cfg = cfg["data"][profile]

    n_customers = int(
        profile_cfg["n_customers"]
    )

    seed = int(
        cfg["data"]["random_seed"]
    )

    rng = np.random.default_rng(seed)

    output_dir = Path(
        args.output_dir
        or f"main_data_generator_out_{profile}"
    )

    output_dir.mkdir(
        parents=True,
        exist_ok=True,
    )

    print("=" * 78)
    print("SWIFTGO MAIN DATA GENERATOR")
    print(f"Project version : {cfg['project']['version']}")
    print("Generator       : 4.0.0")
    print(f"Profile         : {profile}")
    print(f"Customers       : {n_customers:,}")
    print(f"Random seed     : {seed}")
    print(f"Output          : {output_dir.resolve()}")
    print("=" * 78)

    # -------------------------------------------------------------
    # 1. Dates and seasonality
    # -------------------------------------------------------------

    dates = date_range(cfg)

    seasonality = build_seasonality(
        cfg,
        dates,
    )

    # -------------------------------------------------------------
    # 2. Customer population
    # -------------------------------------------------------------

    customers, truth = draw_customers(
        cfg,
        n_customers,
        rng,
    )

    # -------------------------------------------------------------
    # 3. Baseline transaction generation
    # -------------------------------------------------------------

    baseline_orders = generate_historical_orders(
        cfg,
        customers,
        truth,
        dates,
        seasonality,
        rng,
    )

    # -------------------------------------------------------------
    # 4. Point-in-time campaign snapshots
    # -------------------------------------------------------------

    vip_campaign = cfg["campaigns"]["vip_targeted"]

    payday_campaign = cfg["campaigns"]["payday_randomized"]

    vip_start = pd.Timestamp(
        vip_campaign["start_date"]
    )

    payday_start = pd.Timestamp(
        payday_campaign["start_date"]
    )

    vip_snapshot = build_snapshot(
        customers,
        baseline_orders,
        vip_start,
        cfg,
    )

    payday_snapshot = build_snapshot(
        customers,
        baseline_orders,
        payday_start,
        cfg,
    )

    # -------------------------------------------------------------
    # 5. VIP observational assignment
    # -------------------------------------------------------------

    vip_assignments, vip_assignment_truth = (
        assign_vip_campaign(
            cfg,
            vip_snapshot,
            truth,
            rng,
        )
    )

    # -------------------------------------------------------------
    # 6. Payday stratified randomization
    # -------------------------------------------------------------

    payday_assignments = assign_payday_campaign(
        cfg,
        payday_snapshot,
        rng,
    )

    assignments = pd.concat(
        [
            vip_assignments,
            payday_assignments,
        ],
        ignore_index=True,
    )

    # -------------------------------------------------------------
    # 7. Campaign outcomes
    # -------------------------------------------------------------

    vip_outcomes, vip_outcome_truth = (
        generate_campaign_outcomes(
            cfg,
            vip_campaign,
            vip_assignments,
            baseline_orders,
            truth,
            seasonality,
            rng,
        )
    )

    payday_outcomes, payday_outcome_truth = (
        generate_campaign_outcomes(
            cfg,
            payday_campaign,
            payday_assignments,
            baseline_orders,
            truth,
            seasonality,
            rng,
        )
    )

    all_outcomes = pd.concat(
        [
            vip_outcomes,
            payday_outcomes,
        ],
        ignore_index=True,
    )

    # -------------------------------------------------------------
    # 8. Incremental orders
    # -------------------------------------------------------------

    vip_incremental_orders = (
        generate_campaign_incremental_orders(
            vip_outcomes,
            vip_campaign,
            rng,
        )
    )

    payday_incremental_orders = (
        generate_campaign_incremental_orders(
            payday_outcomes,
            payday_campaign,
            rng,
        )
    )

    incremental_orders = pd.concat(
        [
            vip_incremental_orders,
            payday_incremental_orders,
        ],
        ignore_index=True,
    )

    orders = pd.concat(
        [
            baseline_orders,
            incremental_orders,
        ],
        ignore_index=True,
    )

    orders = orders.sort_values(
        ["order_date", "customer_id", "order_id"],
        kind="mergesort",
    ).reset_index(drop=True)

    # -------------------------------------------------------------
    # 9. Fixed reporting segment
    # -------------------------------------------------------------

    # Use an observable segment snapshot at analysis_start.
    # This is a fixed reporting attribute for transaction-level
    # commercial analysis. Campaign outcomes retain their own
    # point-in-time segment at campaign assignment.
    analysis_start = pd.Timestamp(
        cfg["data"]["analysis_start"]
    )

    reporting_snapshot = build_snapshot(
        customers,
        baseline_orders,
        analysis_start,
        cfg,
    )

    reporting_segments = reporting_snapshot[[
        "customer_id",
        "observed_segment",
    ]].copy()

    # -------------------------------------------------------------
    # 10. Voucher redemptions
    # -------------------------------------------------------------

    # First attach order economics-independent redemption links.
    vip_redemptions = build_redemptions(
        vip_outcomes,
        vip_campaign,
        orders,
    )

    payday_redemptions = build_redemptions(
        payday_outcomes,
        payday_campaign,
        orders,
    )

    redemptions = pd.concat(
        [
            vip_redemptions,
            payday_redemptions,
        ],
        ignore_index=True,
    )

    orders = attach_redemptions_to_orders(
        orders,
        redemptions,
    )

    # -------------------------------------------------------------
    # 11. Order-level economics
    # -------------------------------------------------------------

    orders = enrich_orders_with_economics(
        orders,
        cfg,
        reporting_segments,
    )

    # -------------------------------------------------------------
    # 12. Campaign dimension
    # -------------------------------------------------------------

    campaigns = build_campaign_dimension(cfg)

    # -------------------------------------------------------------
    # 13. Customer daily activity
    # -------------------------------------------------------------

    daily_activity = build_daily_activity(
        customers,
        orders,
        dates,
    )

    # -------------------------------------------------------------
    # 14. Region dimension
    # -------------------------------------------------------------

    regions = pd.DataFrame({
        "city": list(
            cfg["data"]["customer_city_weights"].keys()
        ),
        "customer_weight": list(
            cfg["data"]["customer_city_weights"].values()
        ),
    })

    # -------------------------------------------------------------
    # 15. Analytics-safe campaign outcomes
    # -------------------------------------------------------------

    campaign_outcomes_analytics = (
        build_analytics_campaign_outcomes(
            all_outcomes
        )
    )

    # -------------------------------------------------------------
    # 16. Ground-truth datasets
    # -------------------------------------------------------------

    ground_truth_customers = truth.copy()

    # Combine VIP assignment and outcome truth at customer-campaign grain.
    vip_truth = vip_assignment_truth.merge(
        vip_outcome_truth,
        on=[
            "customer_id",
            "campaign_id",
        ],
        how="inner",
        validate="one_to_one",
    )

    payday_truth = payday_outcome_truth.copy()

    ground_truth_campaigns = pd.concat(
        [
            vip_truth,
            payday_truth,
        ],
        ignore_index=True,
        sort=False,
    )

    # -------------------------------------------------------------
    # 17. Monthly promotion budget
    # -------------------------------------------------------------

    monthly_budget = build_monthly_promotion_budget(
        cfg,
        orders,
        redemptions,
    )

    # -------------------------------------------------------------
    # 18. Campaign summaries
    # -------------------------------------------------------------

    if campaign_outcomes_analytics.empty:
        campaign_summary = []

    else:
        campaign_summary = (
            campaign_outcomes_analytics.groupby(
                "campaign_id"
            )
            .agg(
                eligible_customers=(
                    "customer_id",
                    "nunique",
                ),
                treatment_customers=(
                    "treatment",
                    "sum",
                ),
                control_customers=(
                    "control",
                    "sum",
                ),
                exposed_customers=(
                    "exposed",
                    "sum",
                ),
                redeemed_customers=(
                    "redeemed",
                    "sum",
                ),
                baseline_orders=(
                    "baseline_order_count",
                    "sum",
                ),
                incremental_orders=(
                    "incremental_orders",
                    "sum",
                ),
                discount_spend_vnd=(
                    "discount_spend_vnd",
                    "sum",
                ),
                incremental_contribution_vnd=(
                    "incremental_contribution_vnd",
                    "sum",
                ),
                net_incremental_contribution_vnd=(
                    "net_incremental_contribution_vnd",
                    "sum",
                ),
            )
            .reset_index()
            .to_dict(orient="records")
        )

    # -------------------------------------------------------------
    # 19. QA
    # -------------------------------------------------------------

    qa = run_qa(
        cfg=cfg,
        customers=customers,
        orders=orders,
        assignments=assignments,
        outcomes=all_outcomes,
        redemptions=redemptions,
        daily=daily_activity,
        vip_assignment_truth=vip_assignment_truth,
        payday_assignments=payday_assignments,
        monthly_budget=monthly_budget,
    )

    qa["campaign_summary"] = campaign_summary

    qa["monthly_budget_summary"] = (
        monthly_budget.to_dict(orient="records")
    )

    qa["data_period"] = {
        "historical_start": str(
            cfg["data"]["historical_start"]
        ),
        "analysis_start": str(
            cfg["data"]["analysis_start"]
        ),
        "analysis_end": str(
            cfg["data"]["analysis_end"]
        ),
    }

    qa["methodological_notes"] = [
        (
            "All data are synthetic and are not estimates "
            "of Ahamove performance."
        ),
        (
            "VIP eligibility uses observed high_value segmentation; "
            "latent affinity affects assignment probability only."
        ),
        (
            "Campaign baseline outcomes are reconciled to actual "
            "baseline transactions in the observation window."
        ),
        (
            "Incremental orders are generated only for exposed "
            "persuadable treatment customers."
        ),
        (
            "Voucher redemptions reference actual order IDs and "
            "use the linked order date."
        ),
        (
            "Transaction-level observed_segment is fixed at "
            "analysis_start for reporting; campaign outcomes retain "
            "point-in-time campaign segments."
        ),
        (
            "Monthly promotion spend is attributed by redemption date "
            "and aggregated across all campaigns."
        ),
    ]



    # -------------------------------------------------------------
    # 20. Analytics exports
    # -------------------------------------------------------------

    # Create analyst-facing copies.
    # Internal simulation data remains unchanged for QA and validation.

    analytics_orders = orders.copy()
    analytics_campaign_outcomes = campaign_outcomes_analytics.copy()
    analytics_redemptions = redemptions.copy()

    # -------------------------------------------------------------
    # Remove simulation ground-truth fields from analytics
    # -------------------------------------------------------------

    # Order-level ground truth:
    # An analyst must not directly observe whether an order
    # was generated as incremental by the simulation.

    order_simulation_only_columns = [
        "is_incremental",
        "order_type",
    ]

    analytics_orders = analytics_orders.drop(
        columns=order_simulation_only_columns,
        errors="ignore",
    )

    # Campaign-level ground truth:
    # Incremental outcomes and counterfactual results must remain
    # hidden from the analyst-facing dataset.

    campaign_simulation_only_columns = [
        "incremental_orders",
        "incremental_contribution_vnd",
        "net_incremental_contribution_vnd",
        "incremental_contribution_after_discount_vnd",
    ]

    analytics_campaign_outcomes = (
        analytics_campaign_outcomes.drop(
            columns=campaign_simulation_only_columns,
            errors="ignore",
        )
    )

    # Redemption-level ground truth:
    # Do not reveal whether a voucher redemption was associated
    # with a baseline order or an incremental order.

    redemption_simulation_only_columns = [
        "redemption_type",
    ]

    analytics_redemptions = analytics_redemptions.drop(
        columns=redemption_simulation_only_columns,
        errors="ignore",
    )

    # -------------------------------------------------------------
    # Build analyst-facing tables
    # -------------------------------------------------------------

    analytics_tables = {
        "customers": customers,
        "orders": analytics_orders,
        "campaigns": campaigns,
        "campaign_assignments": assignments,
        "campaign_outcomes": analytics_campaign_outcomes,
        "voucher_redemptions": analytics_redemptions,
        "customer_daily_activity": daily_activity,
        "regions": regions,
        "monthly_promotion_budget": monthly_budget,
    }

    for table_name, frame in analytics_tables.items():
        frame.to_csv(
            output_dir / f"{table_name}.csv",
            index=False,
        )

    # -------------------------------------------------------------
    # 21. Ground truth exports
    # -------------------------------------------------------------

    if cfg["output"].get(
        "export_ground_truth_separately",
        True,
    ):
        gt_dir = output_dir / "ground_truth"
        gt_dir.mkdir(
            parents=True,
            exist_ok=True,
        )

        ground_truth_customers.to_csv(
            gt_dir / "ground_truth_customers.csv",
            index=False,
        )

        ground_truth_campaigns.to_csv(
            gt_dir / "ground_truth_campaign_outcomes.csv",
            index=False,
        )

        # Preserve order-level simulation truth separately.
        # This allows later validation of estimated incrementality
        # against the actual simulated incremental-order labels.

        ground_truth_orders = orders[
            [
                "order_id",
                "customer_id",
                "campaign_id",
                "is_incremental",
            ]
        ].copy()

        ground_truth_orders.to_csv(
            gt_dir / "ground_truth_orders.csv",
            index=False,
        )

    # -------------------------------------------------------------
    # 22. QA report
    # -------------------------------------------------------------

    with open(
        output_dir / "qa_report.json",
        "w",
        encoding="utf-8",
    ) as file:

        json.dump(
            qa,
            file,
            indent=2,
            ensure_ascii=False,
            default=str,
        )

    # -------------------------------------------------------------
    # 23. Console summary
    # -------------------------------------------------------------

    print("\n=== OUTPUT ROW COUNTS ===")

    for name, frame in analytics_tables.items():
        print(
            f"{name:<32} {len(frame):>12,}"
        )

    print("\n=== CAMPAIGN SUMMARY ===")

    if campaign_summary:
        print(
            pd.DataFrame(campaign_summary).to_string(
                index=False
            )
        )

    print("\n=== MONTHLY PROMOTION BUDGET ===")

    print(
        monthly_budget.to_string(
            index=False
        )
    )

    print("\n=== QA RESULTS ===")

    for name, item in qa["checks"].items():

        print(
            f"[{item['status']}] "
            f"{name}: {item['detail']}"
        )

    print(
        f"\nOverall QA status: {qa['overall_status']}"
    )

    print(
        f"Output directory: {output_dir.resolve()}"
    )

    if qa["overall_status"] != "PASS":
        raise SystemExit(
            "QA FAILED. Do not use this dataset for SQL/Power BI "
            "until all failed checks are resolved."
        )


if __name__ == "__main__":
    main()
