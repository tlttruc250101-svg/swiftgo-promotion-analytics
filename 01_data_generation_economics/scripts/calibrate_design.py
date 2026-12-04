
#!/usr/bin/env python3
"""
calibrate_design.py - SwiftGo VIP observational design calibration.

Part A:
    - Simulate baseline order histories.
    - Apply observed 90-day segment rules.
    - Compare observed shares with latent archetype weights.
    - Report segment purity, VIP -> Payday transitions and Payday strata.

Part B:
    - Monte Carlo calibration of VIP observational assignment.
    - gamma: affinity -> baseline lambda coefficient.
    - b3: affinity -> assignment coefficient.
    - Four estimators: naive, regression-imputation, estimated IPW, oracle IPW.
    - Uses ONLY the configured assignment propensity clipping.
    - Reports bias, SD, RMSE, MCSE, 95% Monte Carlo intervals,
      estimated-vs-oracle decomposition, ESS, overlap and balance.
    - Saves cumulative convergence results at configured checkpoints.

Important:
    Oracle IPW is a synthetic benchmark, not an estimator available
    in real-world observational data.

Usage:
    python calibrate_design.py
    python calibrate_design.py --part B --seeds 2000
    python calibrate_design.py --part AB --seeds 2000
    python calibrate_design.py --part B --seeds 3000 --out calibration_3000

This calibrates the design, not the final generator output.
"""

import argparse
import copy
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

import economics_sim as es


SEGS = es.SEGS
NEW, REG, VIP, AT, DOR = range(5)

PP = 100.0
EHAT_FLOOR = 1e-3

GAMMAS = [0.0, 0.15, 0.25, 0.35]
B3S = [0.0, 0.5, 1.0, 1.5]

# Cumulative checkpoints for Monte Carlo convergence diagnostics.
DEFAULT_CHECKPOINTS = [300, 500, 1000, 1500, 2000]

# 95% normal Monte Carlo interval.
MC_Z = 1.96


# -----------------------------------------------------------------------------
# General utilities
# -----------------------------------------------------------------------------

def validate_clip_bounds(lo, hi, name="propensity_clip"):
    if not (0.0 < lo < hi < 1.0):
        raise ValueError(
            f"{name} must satisfy 0 < min < max < 1; "
            f"received ({lo}, {hi})."
        )


def sigmoid(x):
    """Numerically stable logistic function."""
    x = np.asarray(x, dtype=float)
    out = np.empty_like(x)

    positive = x >= 0
    out[positive] = 1.0 / (1.0 + np.exp(-x[positive]))

    ex = np.exp(x[~positive])
    out[~positive] = ex / (1.0 + ex)

    return out


def get_rules(cfg):
    r = cfg.get("observed_segment_rules", {})

    return dict(
        vip_min=r.get("vip_min_orders_90d", 8),
        regular_min=r.get("regular_min_orders_90d", 3),
        at_risk_recency=r.get("at_risk_min_recency_days", 45),
    )


def get_configured_clip(cfg):
    clip = cfg["treatment"]["assignment"]["propensity_clip"]

    lo = float(clip["min"])
    hi = float(clip["max"])

    validate_clip_bounds(lo, hi)

    return lo, hi


def get_checkpoints(max_seeds):
    """Return valid cumulative checkpoints, always including max_seeds."""
    points = [
        x for x in DEFAULT_CHECKPOINTS
        if x <= max_seeds
    ]

    if max_seeds not in points:
        points.append(max_seeds)

    return sorted(set(points))


# -----------------------------------------------------------------------------
# Observed segments and historical features
# -----------------------------------------------------------------------------

def observed_segment(o90, rec, rules):
    code = np.full(len(o90), NEW)

    code[o90 >= rules["regular_min"]] = REG
    code[o90 >= rules["vip_min"]] = VIP

    # At-risk overrides regular/VIP when sufficiently inactive.
    code[
        (o90 >= 1)
        & (rec > rules["at_risk_recency"])
    ] = AT

    # Dormant has highest priority for zero orders.
    code[o90 == 0] = DOR

    return code


def history(lam, season, i_end, rng):
    """Baseline Poisson order process over history days [0, i_end)."""
    if i_end <= 0:
        raise ValueError("i_end must be positive.")

    s = np.asarray(season.s[:i_end], dtype=float)
    S = s.sum()

    if S <= 0:
        raise ValueError("Seasonality sum must be positive.")

    N = rng.poisson(lam * S / 30.0)
    owner = np.repeat(np.arange(len(lam)), N)

    if owner.size == 0:
        return owner, np.array([], dtype=int)

    cum = np.cumsum(s) / S

    day = np.minimum(
        np.searchsorted(cum, rng.random(owner.size), side="right"),
        i_end - 1,
    )

    return owner, day


def features_at(owner, day, n, cut, lookback=90):
    """Calculate 90-day order count and recency at a historical cutoff."""
    owner = np.asarray(owner)
    day = np.asarray(day)

    m = day < cut

    o90 = np.bincount(
        owner[m & (day >= cut - lookback)],
        minlength=n,
    )

    last = np.full(n, -1, dtype=int)

    if m.any():
        np.maximum.at(last, owner[m], day[m])

    rec = np.where(last >= 0, cut - last, cut + 1)

    return o90, rec


# -----------------------------------------------------------------------------
# Propensity and outcome estimators
# -----------------------------------------------------------------------------

def logit_fit(X, y, iters=100, ridge=1e-4, tol=1e-8):
    """Penalized logistic regression using Newton-Raphson and line search."""
    X = np.asarray(X, dtype=float)
    y = np.asarray(y, dtype=float)

    if X.ndim != 2:
        raise ValueError("X must be a 2D matrix.")

    if len(y) != X.shape[0]:
        raise ValueError("X and y have inconsistent row counts.")

    if not np.isfinite(X).all() or not np.isfinite(y).all():
        raise ValueError("X and y must contain only finite values.")

    if not np.isin(y, [0.0, 1.0]).all():
        raise ValueError("Logistic outcome y must be binary.")

    if ridge < 0:
        raise ValueError("ridge must be non-negative.")

    p = X.shape[1]
    beta = np.zeros(p)

    penalty = ridge * np.eye(p)
    penalty[0, 0] = 0.0  # Do not penalize intercept.

    def objective(b):
        eta = X @ b
        ll = np.sum(y * eta - np.logaddexp(0.0, eta))
        penalty_value = 0.5 * b @ penalty @ b
        return ll - penalty_value

    current_obj = objective(beta)

    for _ in range(iters):
        eta = np.clip(X @ beta, -35.0, 35.0)
        prob = sigmoid(eta)

        W = np.maximum(prob * (1.0 - prob), 1e-9)

        gradient = X.T @ (y - prob) - penalty @ beta
        hessian = (X.T * W) @ X + penalty

        try:
            step = np.linalg.solve(hessian, gradient)
        except np.linalg.LinAlgError:
            step = np.linalg.lstsq(
                hessian,
                gradient,
                rcond=None,
            )[0]

        if not np.isfinite(step).all():
            break

        scale = 1.0
        accepted = False

        for _ in range(25):
            candidate = beta + scale * step
            candidate_obj = objective(candidate)

            if (
                np.isfinite(candidate_obj)
                and candidate_obj >= current_obj - 1e-12
            ):
                beta = candidate
                current_obj = candidate_obj
                accepted = True
                break

            scale *= 0.5

        if not accepted:
            break

        if np.max(np.abs(scale * step)) < tol:
            break

    return beta


def smd(x, t, w=None):
    """Standardized mean difference: treated vs weighted controls."""
    x = np.asarray(x, dtype=float)
    t = np.asarray(t).astype(bool)

    xt = x[t]
    xc = x[~t]

    if len(xt) < 2 or len(xc) < 2:
        return np.nan

    wt = np.ones(len(xt))
    wc = np.ones(len(xc)) if w is None else np.asarray(w, dtype=float)

    if (
        len(wc) != len(xc)
        or np.any(~np.isfinite(wc))
        or np.any(wc <= 0)
    ):
        return np.nan

    mt = np.average(xt, weights=wt)
    mc = np.average(xc, weights=wc)

    vt = np.average((xt - mt) ** 2, weights=wt)
    vc = np.average((xc - mc) ** 2, weights=wc)

    pooled_sd = np.sqrt((vt + vc) / 2.0)

    if pooled_sd < 1e-12:
        return 0.0 if abs(mt - mc) < 1e-12 else np.nan

    return (mt - mc) / pooled_sd


def solve_intercept(base_eta, lo, hi, target):
    """Solve intercept so mean clipped assignment propensity matches target."""
    validate_clip_bounds(lo, hi)

    if not (lo < target < hi):
        raise ValueError(
            f"target_mean_pi={target} must be strictly between "
            f"clip bounds ({lo}, {hi})."
        )

    a, b = -40.0, 40.0

    for _ in range(100):
        m = (a + b) / 2.0

        pi = np.clip(
            sigmoid(base_eta + m),
            lo,
            hi,
        )

        if pi.mean() < target:
            a = m
        else:
            b = m

    return (a + b) / 2.0


def observed_design(d):
    """Flexible propensity/outcome design using observed covariates only."""
    zlo = d["lo"]
    zrec = d["rec"]

    return np.column_stack([
        np.ones(len(zlo)),
        zlo,
        zrec,
        zlo ** 2,
        zrec ** 2,
        zlo * zrec,
    ])


def weight_diagnostics(w):
    """Diagnostics for a positive vector of control weights."""
    w = np.asarray(w, dtype=float)

    if (
        len(w) == 0
        or np.any(~np.isfinite(w))
        or np.any(w <= 0)
    ):
        return dict(
            weight_min=np.nan,
            weight_median=np.nan,
            weight_p95=np.nan,
            weight_p99=np.nan,
            weight_max=np.nan,
            ess=np.nan,
            ess_ratio=np.nan,
        )

    ess = w.sum() ** 2 / np.sum(w ** 2)

    return dict(
        weight_min=w.min(),
        weight_median=np.median(w),
        weight_p95=np.quantile(w, 0.95),
        weight_p99=np.quantile(w, 0.99),
        weight_max=w.max(),
        ess=ess,
        ess_ratio=ess / len(w),
    )


def overlap_diagnostics(propensity, t):
    """Range-based common-support diagnostics; coarse, not distributional."""
    propensity = np.asarray(propensity, dtype=float)
    t = np.asarray(t).astype(bool)

    et = propensity[t]
    ec = propensity[~t]

    if len(et) == 0 or len(ec) == 0:
        return dict(
            common_support=False,
            support_low=np.nan,
            support_high=np.nan,
            support_width=np.nan,
            treated_in_support=np.nan,
            control_in_support=np.nan,
        )

    support_low = max(et.min(), ec.min())
    support_high = min(et.max(), ec.max())

    has_overlap = support_low <= support_high

    if has_overlap:
        treated_in_support = (
            (et >= support_low) & (et <= support_high)
        ).mean()

        control_in_support = (
            (ec >= support_low) & (ec <= support_high)
        ).mean()

        support_width = support_high - support_low
    else:
        treated_in_support = 0.0
        control_in_support = 0.0
        support_width = 0.0

    return dict(
        common_support=has_overlap,
        support_low=support_low,
        support_high=support_high,
        support_width=support_width,
        treated_in_support=treated_in_support,
        control_in_support=control_in_support,
    )


# -----------------------------------------------------------------------------
# Part A - Observed segments
# -----------------------------------------------------------------------------

def part_a(cfg, season, out):
    rng = np.random.default_rng(cfg["data"]["random_seed"])

    n = cfg["data"][
        cfg["data"]["active_profile"]
    ]["n_customers"]

    rules = get_rules(cfg)

    seg_idx = rng.choice(
        5,
        size=n,
        p=[
            cfg["customer"]["segment_weights"][k]
            for k in SEGS
        ],
    )

    lam, a, pm = es.draw_customers(n, seg_idx, cfg, rng)

    city_w = cfg["data"]["customer_city_weights"]

    city = rng.choice(
        list(city_w),
        size=n,
        p=list(city_w.values()),
    )

    vip_i = season.days.get_loc(
        pd.Timestamp(cfg["campaigns"]["vip_targeted"]["start_date"])
    )

    pay_i = season.days.get_loc(
        pd.Timestamp(cfg["campaigns"]["payday_randomized"]["start_date"])
    )

    owner, day = history(lam, season, pay_i, rng)

    print(
        f"\n=== A. OBSERVED SEGMENT RULES "
        f"(n={n:,}, rules {rules}) ==="
    )

    res = {}

    for name, cut in (("VIP date", vip_i), ("Payday date", pay_i)):
        o90, rec = features_at(owner, day, n, cut)

        res[name] = (
            o90,
            rec,
            observed_segment(o90, rec, rules),
        )

    arche = pd.Series(
        cfg["customer"]["segment_weights"]
    ).reindex(SEGS)

    tab = pd.DataFrame(
        {"latent_archetype_weight": arche.values},
        index=SEGS,
    )

    for name in res:
        tab[f"observed@{name}"] = (
            np.bincount(res[name][2], minlength=5) / n
        )

    print("\nLatent archetype weights vs observed segment shares:")
    print(tab.round(3).to_string())

    code = res["VIP date"][2]

    conf = pd.crosstab(
        pd.Series(np.array(SEGS)[seg_idx], name="latent"),
        pd.Series(np.array(SEGS)[code], name="observed"),
        normalize="index",
    ).reindex(
        index=SEGS,
        columns=SEGS,
        fill_value=0,
    )

    print("\nP(observed | latent archetype) at VIP date:")
    print(conf.round(3).to_string())

    tgt = code == VIP

    if tgt.sum() > 0:
        purity = (seg_idx[tgt] == VIP).mean()

        rest = ", ".join(
            f"{SEGS[k]} {(seg_idx[tgt] == k).mean():.0%}"
            for k in range(5)
            if k != VIP and (seg_idx[tgt] == k).any()
        )

        print(
            f"\nObserved VIP target: {tgt.sum():,} customers; "
            f"{purity:.1%} are latent high_value "
            f"(rest: {rest})"
        )
    else:
        print("\nWARNING: Observed VIP target is empty.")

    trans = pd.crosstab(
        pd.Series(
            np.array(SEGS)[res["VIP date"][2]],
            name="VIP date",
        ),
        pd.Series(
            np.array(SEGS)[res["Payday date"][2]],
            name="Payday date",
        ),
        normalize="index",
    ).reindex(
        index=SEGS,
        columns=SEGS,
        fill_value=0,
    )

    print("\nObserved-segment transition VIP date -> Payday date:")
    print(trans.round(3).to_string())

    o90p, recp, codep = res["Payday date"]
    elig = o90p >= 1

    n_eligible = int(elig.sum())
    n_treatment = round(0.8 * n_eligible)
    n_control = n_eligible - n_treatment

    print(
        f"\nPayday eligible (>=1 order in 90d): "
        f"{n_eligible:,} ({elig.mean():.1%}); "
        f"treatment {n_treatment:,}, control {n_control:,}"
    )

    strata = pd.crosstab(
        pd.Series(city[elig], name="city"),
        pd.Series(np.array(SEGS)[codep[elig]], name="observed"),
    )

    print("Eligible customers per stratum (city x observed segment):")
    print(strata.to_string())

    if strata.size:
        small = (strata.values < 30).sum()
        print(
            f"Strata with <30 customers: {small} "
            f"(min {strata.values.min()})"
        )

    tab.to_csv(out / "observed_segment_shares.csv")
    conf.to_csv(out / "latent_vs_observed.csv")


# -----------------------------------------------------------------------------
# Part B - Generate one VIP observational dataset
# -----------------------------------------------------------------------------

def one_dataset(cfg, season, gamma, n, rng, rules):
    """Generate one VIP-targeted observational dataset."""
    cfg_local = copy.deepcopy(cfg)

    cfg_local[
        "latent_customer"
    ][
        "lambda_affinity_effect"
    ][
        "coefficient"
    ] = gamma

    seg_idx = rng.choice(
        5,
        size=n,
        p=[
            cfg_local["customer"]["segment_weights"][k]
            for k in SEGS
        ],
    )

    lam, a, pm = es.draw_customers(
        n,
        seg_idx,
        cfg_local,
        rng,
    )

    vc = cfg_local["campaigns"]["vip_targeted"]

    vip_i = season.days.get_loc(
        pd.Timestamp(vc["start_date"])
    )

    owner, day = history(lam, season, vip_i, rng)

    o90, rec = features_at(owner, day, n, vip_i)

    code = observed_segment(o90, rec, rules)
    tgt = np.where(code == VIP)[0]

    if len(tgt) == 0:
        return dict(
            lo=np.array([]),
            rec=np.array([]),
            a=np.array([]),
            p0=np.array([]),
            p1=np.array([]),
            n=0,
        )

    _, ws = season.window(
        vc["start_date"],
        vc["observation_window_days"],
    )

    p0 = es.p0_of(lam[tgt], ws.sum())

    kap = es.kappa_fn(
        vc["discount_vnd"],
        cfg_local,
        pm[tgt],
    )

    p1 = p0 + kap * (1.0 - p0)

    if (
        np.any(~np.isfinite(p0))
        or np.any(~np.isfinite(p1))
        or np.any(p0 < 0)
        or np.any(p0 > 1)
        or np.any(p1 < 0)
        or np.any(p1 > 1)
    ):
        raise ValueError(
            "Invalid p0/p1 generated. Check p0_of, kappa_fn "
            "and price-multiplier bounds."
        )

    return dict(
        lo=np.log1p(o90[tgt]),
        rec=rec[tgt] / 30.0,
        a=a[tgt],
        p0=p0,
        p1=p1,
        n=len(tgt),
    )


# -----------------------------------------------------------------------------
# Part B - Assignment and estimation
# -----------------------------------------------------------------------------

def assign_and_estimate(d, b, cfg, rng, clip_bounds):
    """
    Assign treatment and estimate ATT.

    True ATT:
        E[e * (p1 - p0) | T=1]

    Estimated IPW:
        Observed covariates only.

    Oracle IPW:
        Actual DGP propensity, including latent affinity.
    """
    e = cfg["treatment"]["exposure"]["probability_after_issuance"]

    clip_lo, clip_hi = clip_bounds
    validate_clip_bounds(clip_lo, clip_hi)

    n = d["n"]

    if n < 40:
        return None

    lo_sd = max(d["lo"].std(), 1e-12)
    rec_sd = max(d["rec"].std(), 1e-12)

    zlo = (d["lo"] - d["lo"].mean()) / lo_sd
    zrec = (d["rec"] - d["rec"].mean()) / rec_sd

    base = (
        b["b1"] * zlo
        + b["b2"] * zrec
        + b["b3"] * d["a"]
    )

    b0 = solve_intercept(
        base,
        clip_lo,
        clip_hi,
        b["mean_pi"],
    )

    raw_pi = sigmoid(base + b0)

    # Frozen configured clipping. No clipping sensitivity selection.
    pi = np.clip(raw_pi, clip_lo, clip_hi)

    T = (rng.random(n) < pi).astype(int)

    U = rng.random(n)
    E = rng.random(n) < e

    # Common random numbers for potential outcomes.
    Y = np.where(
        (T == 1) & E,
        U < d["p1"],
        U < d["p0"],
    ).astype(float)

    t = T == 1
    c = T == 0

    nt = int(t.sum())
    nc = int(c.sum())

    if nt < 20 or nc < 20:
        return None

    individual_effect = e * (d["p1"] - d["p0"])
    truth = individual_effect[t].mean()

    sel_bias = d["p0"][t].mean() - d["p0"][c].mean()

    X = observed_design(
        dict(
            lo=zlo,
            rec=zrec,
        )
    )

    # 1. Naive difference in means.
    naive = Y[t].mean() - Y[c].mean()

    # 2. Regression-imputation ATT.
    beta = np.linalg.lstsq(
        X[c],
        Y[c],
        rcond=None,
    )[0]

    reg = Y[t].mean() - (X[t] @ beta).mean()

    # 3. Estimated IPW ATT: latent affinity excluded.
    g = logit_fit(
        X,
        T.astype(float),
    )

    eta_hat = np.clip(X @ g, -35.0, 35.0)
    ehat_raw = sigmoid(eta_hat)

    ehat = np.clip(
        ehat_raw,
        EHAT_FLOOR,
        1.0 - EHAT_FLOOR,
    )

    w = ehat[c] / (1.0 - ehat[c])

    ipw = Y[t].mean() - np.average(
        Y[c],
        weights=w,
    )

    # 4. Oracle IPW ATT: synthetic benchmark only.
    w_oracle = pi[c] / (1.0 - pi[c])

    ipw_oracle = Y[t].mean() - np.average(
        Y[c],
        weights=w_oracle,
    )

    est_w_diag = weight_diagnostics(w)
    oracle_w_diag = weight_diagnostics(w_oracle)

    # Observed-covariate balance.
    observed_balance_vars = {
        "orders": zlo,
        "recency": zrec,
        "orders_sq": zlo ** 2,
        "recency_sq": zrec ** 2,
        "orders_x_recency": zlo * zrec,
    }

    balance = {}

    for name, x in observed_balance_vars.items():
        balance[f"smd_{name}_before"] = abs(smd(x, T))
        balance[f"smd_{name}_after"] = abs(smd(x, T, w))
        balance[f"smd_{name}_oracle_after"] = abs(
            smd(x, T, w_oracle)
        )

    # Latent affinity is a diagnostic only; not used in estimated IPW.
    balance["smd_affinity_before"] = abs(smd(d["a"], T))
    balance["smd_affinity_after"] = abs(smd(d["a"], T, w))
    balance["smd_affinity_oracle_after"] = abs(
        smd(d["a"], T, w_oracle)
    )

    smd_before = np.array([
        balance[f"smd_{name}_before"]
        for name in observed_balance_vars
    ])

    smd_after = np.array([
        balance[f"smd_{name}_after"]
        for name in observed_balance_vars
    ])

    smd_oracle_after = np.array([
        balance[f"smd_{name}_oracle_after"]
        for name in observed_balance_vars
    ])

    est_overlap = overlap_diagnostics(ehat, T)
    oracle_overlap = overlap_diagnostics(pi, T)

    return dict(
        truth=truth,
        naive=naive,
        reg=reg,
        ipw=ipw,
        ipw_oracle=ipw_oracle,
        ipw_minus_oracle=ipw - ipw_oracle,
        sel_bias=sel_bias,

        nt=nt,
        nc=nc,

        pi_mean=pi.mean(),
        pi_min=pi.min(),
        pi_max=pi.max(),

        clip_low=clip_lo,
        clip_high=clip_hi,

        assignment_clipped=(
            (raw_pi < clip_lo) | (raw_pi > clip_hi)
        ).mean(),

        ehat_clip_rate=(
            (ehat_raw < EHAT_FLOOR)
            | (ehat_raw > 1.0 - EHAT_FLOOR)
        ).mean(),

        ehat_treated_min=ehat[t].min(),
        ehat_treated_max=ehat[t].max(),
        ehat_control_min=ehat[c].min(),
        ehat_control_max=ehat[c].max(),

        **{
            f"estimated_{k}": v
            for k, v in est_w_diag.items()
        },

        **{
            f"oracle_{k}": v
            for k, v in oracle_w_diag.items()
        },

        **{
            f"estimated_{k}": v
            for k, v in est_overlap.items()
        },

        **{
            f"oracle_{k}": v
            for k, v in oracle_overlap.items()
        },

        smd_before_max=(
            np.nanmax(smd_before)
            if np.isfinite(smd_before).any()
            else np.nan
        ),

        smd_after_max=(
            np.nanmax(smd_after)
            if np.isfinite(smd_after).any()
            else np.nan
        ),

        smd_oracle_after_max=(
            np.nanmax(smd_oracle_after)
            if np.isfinite(smd_oracle_after).any()
            else np.nan
        ),

        **balance,
    )


# -----------------------------------------------------------------------------
# Monte Carlo aggregation and uncertainty
# -----------------------------------------------------------------------------

def mcse_and_ci(values):
    """
    MCSE and normal 95% Monte Carlo interval for a sample mean.

    This quantifies simulation uncertainty in the Monte Carlo mean.
    It is NOT the within-dataset estimator standard error.
    """
    x = np.asarray(values, dtype=float)
    x = x[np.isfinite(x)]

    if len(x) < 2:
        return dict(
            mean=np.nan,
            sd=np.nan,
            mcse=np.nan,
            ci95_low=np.nan,
            ci95_high=np.nan,
            n=len(x),
        )

    mean = x.mean()
    sd = x.std(ddof=1)
    mcse = sd / np.sqrt(len(x))

    return dict(
        mean=mean,
        sd=sd,
        mcse=mcse,
        ci95_low=mean - MC_Z * mcse,
        ci95_high=mean + MC_Z * mcse,
        n=len(x),
    )


def summarize_cell(df, gamma, b3):
    """Aggregate one gamma/b3 cell, including paired-difference MCSE."""

    def errors(col):
        return (df[col] - df["truth"]).to_numpy()

    def bias(col):
        return errors(col).mean() * PP

    def sd(col):
        return errors(col).std(ddof=1) * PP

    def rmse(col):
        err = errors(col)
        return np.sqrt(np.mean(err ** 2)) * PP

    def bias_mc(col):
        return mcse_and_ci(errors(col) * PP)

    def mean_pp(col):
        return df[col].mean() * PP

    ipw_err = errors("ipw") * PP
    oracle_err = errors("ipw_oracle") * PP

    ipw_mc = mcse_and_ci(ipw_err)
    oracle_mc = mcse_and_ci(oracle_err)

    # Paired differences: same simulated dataset/seed for both estimators.
    # Do not calculate this MCSE from independent IPW and oracle MCSEs.
    paired_diff_pp = (
        df["ipw"].to_numpy()
        - df["ipw_oracle"].to_numpy()
    ) * PP

    diff_mc = mcse_and_ci(paired_diff_pp)

    ipw_bias_pp = bias("ipw")
    oracle_bias_pp = bias("ipw_oracle")

    row = dict(
        gamma=gamma,
        b3=b3,
        valid_seeds=len(df),

        clip_low=df.clip_low.mean(),
        clip_high=df.clip_high.mean(),

        nt=df.nt.mean(),
        nc=df.nc.mean(),
        mean_pi=df.pi_mean.mean(),
        min_pi=df.pi_min.mean(),
        max_pi=df.pi_max.mean(),

        assignment_clipped=df.assignment_clipped.mean(),
        ehat_clip_rate=df.ehat_clip_rate.mean(),

        truth_pp=mean_pp("truth"),
        sel_gap_pp=mean_pp("sel_bias"),

        # Naive.
        naive_bias_pp=bias("naive"),
        naive_sd_pp=sd("naive"),
        naive_rmse_pp=rmse("naive"),
        naive_bias_mcse_pp=bias_mc("naive")["mcse"],
        naive_bias_ci95_low_pp=bias_mc("naive")["ci95_low"],
        naive_bias_ci95_high_pp=bias_mc("naive")["ci95_high"],

        # Regression-imputation.
        reg_bias_pp=bias("reg"),
        reg_sd_pp=sd("reg"),
        reg_rmse_pp=rmse("reg"),
        reg_bias_mcse_pp=bias_mc("reg")["mcse"],
        reg_bias_ci95_low_pp=bias_mc("reg")["ci95_low"],
        reg_bias_ci95_high_pp=bias_mc("reg")["ci95_high"],

        # Estimated IPW.
        ipw_bias_pp=ipw_bias_pp,
        ipw_sd_pp=sd("ipw"),
        ipw_rmse_pp=rmse("ipw"),
        ipw_bias_mcse_pp=ipw_mc["mcse"],
        ipw_bias_ci95_low_pp=ipw_mc["ci95_low"],
        ipw_bias_ci95_high_pp=ipw_mc["ci95_high"],

        ipw_bias_over_sd=(
            ipw_bias_pp / sd("ipw")
            if sd("ipw") > 0
            else np.nan
        ),

        # Oracle IPW.
        oracle_ipw_bias_pp=oracle_bias_pp,
        oracle_ipw_sd_pp=sd("ipw_oracle"),
        oracle_ipw_rmse_pp=rmse("ipw_oracle"),
        oracle_ipw_bias_mcse_pp=oracle_mc["mcse"],
        oracle_ipw_bias_ci95_low_pp=oracle_mc["ci95_low"],
        oracle_ipw_bias_ci95_high_pp=oracle_mc["ci95_high"],

        oracle_ipw_bias_over_sd=(
            oracle_bias_pp / sd("ipw_oracle")
            if sd("ipw_oracle") > 0
            else np.nan
        ),

        # Paired estimated-vs-oracle difference.
        ipw_minus_oracle_mean_pp=diff_mc["mean"],
        ipw_minus_oracle_sd_pp=diff_mc["sd"],
        ipw_minus_oracle_mcse_pp=diff_mc["mcse"],
        ipw_minus_oracle_ci95_low_pp=diff_mc["ci95_low"],
        ipw_minus_oracle_ci95_high_pp=diff_mc["ci95_high"],

        bias_decomposition_check_pp=(
            ipw_bias_pp
            - oracle_bias_pp
            - diff_mc["mean"]
        ),

        # Estimated IPW weights.
        ess=df.estimated_ess.mean(),
        ess_ratio=df.estimated_ess_ratio.mean(),

        weight_min=df.estimated_weight_min.mean(),
        weight_median=df.estimated_weight_median.mean(),
        weight_p95=df.estimated_weight_p95.mean(),
        weight_p99=df.estimated_weight_p99.mean(),
        weight_max=df.estimated_weight_max.mean(),

        # Oracle IPW weights.
        oracle_ess=df.oracle_ess.mean(),
        oracle_ess_ratio=df.oracle_ess_ratio.mean(),

        oracle_weight_min=df.oracle_weight_min.mean(),
        oracle_weight_median=df.oracle_weight_median.mean(),
        oracle_weight_p95=df.oracle_weight_p95.mean(),
        oracle_weight_p99=df.oracle_weight_p99.mean(),
        oracle_weight_max=df.oracle_weight_max.mean(),

        # Estimated propensity overlap.
        ehat_treated_min=df.ehat_treated_min.mean(),
        ehat_treated_max=df.ehat_treated_max.mean(),
        ehat_control_min=df.ehat_control_min.mean(),
        ehat_control_max=df.ehat_control_max.mean(),

        common_support_rate=df.estimated_common_support.mean(),
        support_width=df.estimated_support_width.mean(),
        treated_in_support=df.estimated_treated_in_support.mean(),
        control_in_support=df.estimated_control_in_support.mean(),

        # Oracle propensity overlap.
        oracle_common_support_rate=df.oracle_common_support.mean(),
        oracle_support_width=df.oracle_support_width.mean(),
        oracle_treated_in_support=df.oracle_treated_in_support.mean(),
        oracle_control_in_support=df.oracle_control_in_support.mean(),

        # Observed-covariate balance.
        smd_before_max=df.smd_before_max.mean(),
        smd_after_max=df.smd_after_max.mean(),
        smd_oracle_after_max=df.smd_oracle_after_max.mean(),

        # Latent affinity balance.
        smd_affinity_before=df.smd_affinity_before.mean(),
        smd_affinity_after_estimated=df.smd_affinity_after.mean(),
        smd_affinity_after_oracle=df.smd_affinity_oracle_after.mean(),
    )

    for name in [
        "orders",
        "recency",
        "orders_sq",
        "recency_sq",
        "orders_x_recency",
    ]:
        row[f"smd_{name}_before"] = df[
            f"smd_{name}_before"
        ].mean()

        row[f"smd_{name}_after_estimated"] = df[
            f"smd_{name}_after"
        ].mean()

        row[f"smd_{name}_after_oracle"] = df[
            f"smd_{name}_oracle_after"
        ].mean()

    return row


# -----------------------------------------------------------------------------
# Part B - Monte Carlo
# -----------------------------------------------------------------------------

def part_b(cfg, season, out, seeds):
    rules = get_rules(cfg)

    n = cfg["data"][
        cfg["data"]["active_profile"]
    ]["n_customers"]

    va = cfg.get("vip_assignment", {})

    b = dict(
        b1=va.get("b_orders", 0.5),
        b2=va.get("b_recency", -0.3),
        mean_pi=va.get("target_mean_pi", 0.5),
    )

    if not (0.0 < b["mean_pi"] < 1.0):
        raise ValueError("target_mean_pi must be between 0 and 1.")

    # One frozen clipping rule for the entire official calibration.
    clip_bounds = get_configured_clip(cfg)

    print(
        f"\n=== B. VIP OBSERVATIONAL DESIGN MONTE CARLO "
        f"(n={n:,}, {seeds} seeds per cell) ==="
    )

    print(
        f"b_orders={b['b1']}, "
        f"b_recency={b['b2']}, "
        f"target mean pi={b['mean_pi']}, "
        f"rules={rules}"
    )

    print(f"gamma grid: {GAMMAS}")
    print(f"b3 grid: {B3S}")
    print(f"FROZEN configured propensity clipping: {clip_bounds}")
    print(f"Cells: {len(GAMMAS) * len(B3S)}")
    print(f"Total cell simulations: {len(GAMMAS) * len(B3S) * seeds:,}")

    # Keep individual seed results for final estimates and convergence table.
    acc = {
        (g, b3): []
        for g in GAMMAS
        for b3 in B3S
    }

    progress_every = max(1, seeds // 20)

    for s in range(seeds):
        if (s + 1) % progress_every == 0 or s == 0:
            print(f"Progress: {s + 1:,}/{seeds:,} seeds")

        for g in GAMMAS:
            # Independent deterministic data stream per seed and gamma.
            rng_data = np.random.default_rng(
                10_000 * s + int(round(g * 1000))
            )

            d = one_dataset(
                cfg,
                season,
                g,
                n,
                rng_data,
                rules,
            )

            if d["n"] < 40:
                continue

            for b3 in B3S:
                # Common random numbers across b3 cells within a seed.
                # This supports paired sensitivity comparisons.
                rng_assignment = np.random.default_rng(777 + s)

                result = assign_and_estimate(
                    d,
                    dict(b, b3=b3),
                    cfg,
                    rng_assignment,
                    clip_bounds,
                )

                if result is not None:
                    result["seed"] = s + 1
                    acc[(g, b3)].append(result)

    # ------------------------------------------------------------------
    # Full-sample results
    # ------------------------------------------------------------------
    rows = []
    raw_frames = {}

    for (g, b3), lst in acc.items():
        if len(lst) < 2:
            print(
                f"WARNING: insufficient valid simulations "
                f"for gamma={g}, b3={b3}; valid={len(lst)}"
            )
            continue

        df = pd.DataFrame(lst)
        raw_frames[(g, b3)] = df

        rows.append(
            summarize_cell(
                df,
                gamma=g,
                b3=b3,
            )
        )

    res = pd.DataFrame(rows)

    if res.empty:
        raise RuntimeError(
            "Part B produced no valid Monte Carlo results."
        )

    res = (
        res.sort_values(["gamma", "b3"])
        .reset_index(drop=True)
    )

    pd.set_option(
        "display.width", 500,
        "display.max_columns", 200,
        "display.float_format", lambda v: f"{v:,.4f}",
    )

    print("\n=== VIP ASSIGNMENT CALIBRATION RESULTS ===")
    print(res.to_string(index=False))

    # ------------------------------------------------------------------
    # Cumulative convergence / MCSE table
    # ------------------------------------------------------------------
    checkpoint_rows = []
    checkpoints = get_checkpoints(seeds)

    for (g, b3), df in raw_frames.items():
        df = df.sort_values("seed").reset_index(drop=True)

        for checkpoint in checkpoints:
            sub = df.head(checkpoint)

            # If some seeds were invalid, report actual valid n.
            if len(sub) < 2:
                continue

            row = summarize_cell(
                sub,
                gamma=g,
                b3=b3,
            )

            row["requested_checkpoint"] = checkpoint
            row["valid_seeds"] = len(sub)
            row["checkpoint_coverage"] = len(sub) / checkpoint

            checkpoint_rows.append(row)

    convergence = pd.DataFrame(checkpoint_rows)

    if not convergence.empty:
        convergence = convergence.sort_values(
            ["gamma", "b3", "requested_checkpoint"]
        ).reset_index(drop=True)

    # ------------------------------------------------------------------
    # Save outputs
    # ------------------------------------------------------------------
    res.to_csv(
        out / "vip_assignment_grid.csv",
        index=False,
    )

    convergence.to_csv(
        out / "vip_mc_convergence.csv",
        index=False,
    )

    # Compact report table: the main metrics to interpret the design.
    compact_cols = [
        "gamma",
        "b3",
        "valid_seeds",
        "truth_pp",
        "ipw_bias_pp",
        "ipw_bias_mcse_pp",
        "ipw_bias_ci95_low_pp",
        "ipw_bias_ci95_high_pp",
        "oracle_ipw_bias_pp",
        "oracle_ipw_bias_mcse_pp",
        "oracle_ipw_bias_ci95_low_pp",
        "oracle_ipw_bias_ci95_high_pp",
        "ipw_minus_oracle_mean_pp",
        "ipw_minus_oracle_mcse_pp",
        "ipw_minus_oracle_ci95_low_pp",
        "ipw_minus_oracle_ci95_high_pp",
        "ipw_sd_pp",
        "ipw_rmse_pp",
        "ess_ratio",
        "smd_after_max",
        "smd_affinity_after_estimated",
        "smd_affinity_after_oracle",
        "assignment_clipped",
    ]

    compact_cols = [
        c for c in compact_cols
        if c in res.columns
    ]

    compact = res[compact_cols].copy()

    compact.to_csv(
        out / "vip_assignment_summary.csv",
        index=False,
    )

    # ------------------------------------------------------------------
    # Interpretation notes
    # ------------------------------------------------------------------
    print("\n=== INTERPRETATION NOTES ===")

    print(
        "Bias and RMSE are in percentage points relative to the "
        "ground-truth ATT among assigned treated customers."
    )

    print(
        "MCSE is the Monte Carlo standard error of the mean bias "
        "across independent simulation seeds. It is NOT the "
        "within-dataset ATT standard error."
    )

    print(
        "95% Monte Carlo intervals are mean bias +/- 1.96 * MCSE."
    )

    print(
        "ipw_minus_oracle_mean_pp is calculated from paired "
        "estimated-IPW minus oracle-IPW differences within each seed. "
        "Its MCSE uses the SD of those paired differences."
    )

    print(
        "ipw_minus_oracle_mean_pp is NOT pure latent-confounding bias. "
        "It also reflects propensity-model specification and estimation."
    )

    print(
        "bias_decomposition_check_pp should be approximately zero: "
        "estimated IPW bias = oracle IPW bias + estimated-vs-oracle difference."
    )

    print(
        "assignment_clipped is the share of raw DGP propensities outside "
        "the configured clipping bounds. The configured bounds were "
        "held fixed across all cells."
    )

    print(
        "ehat_clip_rate is the share of fitted estimated propensities "
        f"requiring numerical clipping at [{EHAT_FLOOR}, "
        f"{1.0 - EHAT_FLOOR}]."
    )

    print(
        "ESS ratio = estimated control IPW ESS / number of controls."
    )

    print(
        "Observed-covariate SMD measures balance on variables included "
        "in the estimated propensity model. Affinity SMD is a latent "
        "synthetic diagnostic and is deliberately excluded from that model."
    )

    print(
        "Range-based common support is a coarse diagnostic; it does not "
        "replace inspection of propensity distributions."
    )

    print("\n=== OUTPUT FILES ===")
    print(f"Full results:       {out / 'vip_assignment_grid.csv'}")
    print(f"Compact summary:    {out / 'vip_assignment_summary.csv'}")
    print(f"MC convergence:     {out / 'vip_mc_convergence.csv'}")

    return res


# -----------------------------------------------------------------------------
# Main
# -----------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(
        description="SwiftGo VIP observational design calibration."
    )

    ap.add_argument(
        "--config",
        default="config.yaml",
    )

    ap.add_argument(
        "--part",
        default="AB",
        help="A, B, AB or BA",
    )

    ap.add_argument(
        "--seeds",
        type=int,
        default=2000,
        help="Number of Monte Carlo seeds per gamma/b3 cell.",
    )

    ap.add_argument(
        "--out",
        default="calibration_out",
    )

    a = ap.parse_args()

    if a.seeds < 2:
        raise ValueError("--seeds must be at least 2.")

    part = a.part.upper()

    if part not in {"A", "B", "AB", "BA"}:
        raise ValueError("--part must be A, B, AB or BA.")

    with open(a.config, encoding="utf-8") as fh:
        cfg = yaml.safe_load(fh)

    # Validate configured clipping. No alternative clipping scenarios.
    clip_bounds = get_configured_clip(cfg)

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    season = es.Season(cfg)

    print("SwiftGo calibration")
    print(f"Config: {a.config}")
    print(f"Output: {out}")
    print(f"Seeds per cell: {a.seeds}")
    print(f"Configured propensity clipping: {clip_bounds}")

    if "A" in part:
        part_a(cfg, season, out)

    if "B" in part:
        part_b(
            cfg,
            season,
            out,
            a.seeds,
        )


if __name__ == "__main__":
    main()
