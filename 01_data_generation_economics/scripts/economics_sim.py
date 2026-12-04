
#!/usr/bin/env python3
"""
economics_sim.py - SwiftGo v3.3.0
Simulation layer; closed-form design-time gate lives in economics_check.py.

Recomputes, from config.yaml:
  1. Structural break-even per latent segment
  2. Campaign economics, redemption, spend by month vs monthly cap
  3. VIP expected and conservative assignment scenarios
  4. Payday ITT, MDE and power (simulation; two-sided test)
  5. Break-even habit orders (long-term scenario check)

VIP:
  - Expected assignment share = vip_assignment.target_mean_pi
  - Conservative upper bound = treatment.assignment.propensity_clip.max
  - Legacy fallback = economics_check.vip_assigned_share, then clip midpoint

All numbers are SYNTHETIC.
Segments in this script are LATENT archetypes, not observed customer segments.
VIP target population is therefore the latent high_value archetype, not a
reconstruction of the observed 90-day segmentation rules.

This script is a simulation layer, not a causal estimator or a forecast of
Ahamove's actual commercial performance.
"""

import argparse
from pathlib import Path
from statistics import NormalDist

import numpy as np
import pandas as pd
import yaml


SEGS = ["new_infrequent", "regular", "high_value", "at_risk", "dormant"]
ND = NormalDist()


# ----------------------------------------------------------------------------- config helpers
def get_vip_assignment_shares(cfg):
    """
    Return expected and conservative VIP assignment shares.

    Preferred source:
        vip_assignment.target_mean_pi

    Conservative scenario:
        treatment.assignment.propensity_clip.max

    Supports propensity_clip in either format:
        propensity_clip:
          min: 0.10
          max: 0.90

    or:
        propensity_clip: [0.10, 0.90]

    Backward-compatible fallback:
        economics_check.vip_assigned_share
        otherwise propensity clipping midpoint.
    """
    clip = cfg["treatment"]["assignment"]["propensity_clip"]

    # Support both dictionary and list/tuple configuration formats.
    if isinstance(clip, dict):
        if "min" not in clip or "max" not in clip:
            raise ValueError(
                "treatment.assignment.propensity_clip must contain "
                "'min' and 'max' keys"
            )

        clip_min = float(clip["min"])
        clip_max = float(clip["max"])

    elif isinstance(clip, (list, tuple)):
        if len(clip) != 2:
            raise ValueError(
                "treatment.assignment.propensity_clip must contain "
                "[min, max]"
            )

        clip_min, clip_max = map(float, clip)

    else:
        raise TypeError(
            "treatment.assignment.propensity_clip must be either "
            "a dictionary with min/max or a list/tuple [min, max]; "
            f"received {type(clip).__name__}"
        )

    # Validate clipping bounds.
    if not (
        np.isfinite(clip_min)
        and np.isfinite(clip_max)
        and 0 < clip_min < clip_max < 1
    ):
        raise ValueError(
            f"Invalid propensity clip [{clip_min}, {clip_max}]; "
            "expected 0 < min < max < 1"
        )

    # Preferred expected assignment share.
    va = cfg.get("vip_assignment", {})
    target_pi = va.get("target_mean_pi")

    source = "vip_assignment.target_mean_pi"

    # Backward-compatible fallback.
    if target_pi is None:
        legacy = (
            cfg.get("economics_check", {})
            .get("vip_assigned_share")
        )

        if legacy is not None:
            target_pi = float(legacy)
            source = "legacy economics_check.vip_assigned_share"

        else:
            target_pi = (clip_min + clip_max) / 2
            source = "propensity clipping midpoint fallback"

    target_pi = float(target_pi)

    if not np.isfinite(target_pi) or not (0 < target_pi < 1):
        raise ValueError(
            f"Invalid VIP target mean propensity: {target_pi}"
        )

    if not (clip_min <= target_pi <= clip_max):
        raise ValueError(
            f"VIP target mean propensity {target_pi} is outside "
            f"propensity clipping bounds [{clip_min}, {clip_max}]"
        )

    return {
        "expected": target_pi,
        "conservative": clip_max,
        "clip_min": clip_min,
        "clip_max": clip_max,
        "source": source,
    }


# ----------------------------------------------------------------------------- seasonality
class Season:
    def __init__(self, cfg):
        sc = cfg["seasonality"]
        d = cfg["data"]

        self.days = pd.date_range(
            d["historical_start"],
            d["analysis_end"],
            freq="D",
        )

        s = np.array(
            [sc["monthly_multipliers"][m] for m in self.days.month],
            dtype=float,
        )

        if sc["enabled"]:
            t = sc["tet"]

            pre = self.days.isin(
                pd.date_range(t["pre_tet_start"], t["pre_tet_end"])
            )
            hol = self.days.isin(
                pd.date_range(t["holiday_start"], t["holiday_end"])
            )

            rec_days = pd.date_range(
                t["recovery_start"],
                t["recovery_end"],
            )
            rec = self.days.isin(rec_days)

            s[pre] *= t["pre_tet_multiplier"]
            s[hol] *= t["holiday_multiplier"]

            if len(rec_days):
                s[rec] *= np.linspace(
                    t["recovery_start_multiplier"],
                    t["recovery_end_multiplier"],
                    len(rec_days),
                )

            p = sc["payday"]
            dom = self.days.day

            # Supports a month-end / beginning-of-next-month payday window,
            # e.g. day >= 25 OR day <= 5.
            s[
                (dom >= p["first_day_of_month"])
                | (dom <= p["last_day_of_next_month"])
            ] *= p["multiplier"]

        else:
            s[:] = 1.0

        in_analysis = self.days >= pd.Timestamp(d["analysis_start"])
        self.raw_mean = float(s[in_analysis].mean())

        if sc["enabled"] and sc["normalize_to_mean_one"]:
            s = s / self.raw_mean

        self.s = s
        self.mean_analysis = float(s[in_analysis].mean())

    def window(self, start, n):
        i = self.days.get_loc(pd.Timestamp(start))
        return self.days[i:i + n], self.s[i:i + n]

    def before(self, start, n):
        i = self.days.get_loc(pd.Timestamp(start))
        return self.s[i - n:i]

    def month_sum(self, year, month):
        m = (self.days.year == year) & (self.days.month == month)
        return self.s[m].sum()


# ----------------------------------------------------------------------------- population
def cm_by_segment(cfg):
    e = cfg["economics"]

    variable_cost = (
        e["variable_cost"]["fulfillment_per_order"]
        + e["variable_cost"]["payment_and_support_per_order"]
    )

    return {
        k: (
            e["revenue"]["delivery_fee_per_order"]
            + e["revenue"]["merchant_commission_rate"] * a
            - variable_cost
        )
        for k, a in e["aov_by_segment"].items()
    }


def draw_customers(n, seg_idx, cfg, rng):
    """
    Draw latent monthly order rate, affinity and price multiplier.

    seg_idx contains integer indices into SEGS.
    """
    lam_seg = np.array(
        [cfg["customer"]["monthly_order_lambda"][k] for k in SEGS]
    )[seg_idx]

    shape = cfg["customer"]["monthly_lambda_customer_variation"]["shape"]

    if shape <= 0:
        raise ValueError("monthly_lambda_customer_variation.shape must be > 0")

    lam = rng.gamma(shape, lam_seg / shape)

    lc = cfg["latent_customer"]

    a = rng.normal(
        lc["affinity"]["mean"],
        lc["affinity"]["sd"],
        n,
    )

    if lc["lambda_affinity_effect"]["coefficient"]:
        g = lc["lambda_affinity_effect"]["coefficient"]
        lam = lam * np.exp(g * a - g * g / 2)

    ps = lc["price_sensitivity"]
    corr = ps["corr_with_affinity"]

    if not -1 <= corr <= 1:
        raise ValueError("price_sensitivity.corr_with_affinity must be in [-1, 1]")

    z = corr * a + np.sqrt(1 - corr**2) * rng.standard_normal(n)

    pm = np.clip(
        1 + ps["sd"] * z,
        *ps["clip"],
    )

    return lam, a, pm


def p0_of(lam, s_sum):
    """Probability of at least one baseline order during a window."""
    return 1 - np.exp(-lam * s_sum / 30.0)


# ----------------------------------------------------------------------------- economics core
def kappa_fn(D, cfg, pm=1.0):
    dr = cfg["treatment"]["potential_outcomes"]["dose_response"]

    return (
        dr["kappa_max"]
        * pm
        * D
        / (D + dr["half_saturation_vnd"])
    )


def structural_table(cfg, rng):
    """
    Per-latent-segment break-even on a neutral 14-day window.

    Includes fixed-kappa closed forms and a dose-response grid check.
    """
    rho = cfg["treatment"]["redemption"]["always_buyer_redeem_prob"]

    dr = cfg["treatment"]["potential_outcomes"]["dose_response"]
    K = dr["kappa_max"]
    h = dr["half_saturation_vnd"]

    kref = cfg["treatment"]["potential_outcomes"]["kappa_reference"]
    D0 = cfg["campaigns"]["vip_targeted"]["discount_vnd"]

    n = cfg["economics_check"]["structural_sim_n_per_segment"]
    cm = cm_by_segment(cfg)

    if n <= 0:
        raise ValueError("structural_sim_n_per_segment must be positive")

    rows = []

    for si, seg in enumerate(SEGS):
        lam, _, pm = draw_customers(
            n,
            np.full(n, si),
            cfg,
            rng,
        )

        p0 = p0_of(lam, 14.0)

        A = (1 - p0).mean()
        Ap = (pm * (1 - p0)).mean()
        B = p0.mean()

        c = cm[seg]

        # Fixed-kappa reference formulas.
        d_legacy = c * kref * A / (kref * A + B)
        d_new = c * kref * A / (kref * A + rho * B)

        # Kappa needed for break-even at D0.
        k_need = (
            np.inf
            if D0 >= c
            else D0 * rho * B / (A * (c - D0))
        )

        # Dose-response break-even.
        num = K * Ap * c - rho * B * h

        d_star = (
            num / (K * Ap + rho * B)
            if num > 0
            else np.nan
        )

        grid = np.arange(100, 40001, 100.0)
        g = K * grid / (grid + h)

        net = (
            c * g * Ap
            - grid * (g * Ap + rho * B)
        )

        j = int(np.argmax(net))

        g0 = K * D0 / (D0 + h)

        net0 = (
            c * g0 * Ap
            - D0 * (g0 * Ap + rho * B)
        )

        rows.append(
            dict(
                segment=seg,
                CM=c,
                mean_p0=B,
                D_star_legacy_r1_kappa_ref=d_legacy,
                D_star_rho_kappa_ref=d_new,
                kappa_needed_at_D0=k_need,
                D_star_upper_dose_response=d_star,
                D_opt_dose_response=(
                    grid[j] if net[j] > 0 else np.nan
                ),
                max_net_per_exposed=(
                    net[j] if net[j] > 0 else np.nan
                ),
                net_per_exposed_at_D0=net0,
                kappa_D0=g0 * pm.mean(),
                _A=A,
                _Ap=Ap,
                _B=B,
            )
        )

    return pd.DataFrame(rows)


def campaign_rows(
    name,
    scenario,
    D_list,
    lam,
    p0,
    pm,
    cm,
    aov,
    win_days,
    win_s,
    e,
    rho,
    assignment_share,
    gmv_month,
    cfg,
):
    """
    Expected campaign economics for a reached population.

    assignment_share:
        Fraction of eligible / target customers assigned or reached.

    For VIP this is either:
        - expected mean propensity, or
        - conservative pi_max.

    For Payday this is the randomized treatment share.

    Exposure probability e is applied after assignment.
    """
    out = []

    if len(lam) == 0:
        raise ValueError(f"{name}: no customers in campaign population")

    if not (0 <= assignment_share <= 1):
        raise ValueError(f"{name}: assignment_share must be in [0, 1]")

    if not (0 <= e <= 1):
        raise ValueError("Exposure probability must be in [0, 1]")

    S = win_s.sum()

    if S <= 0:
        raise ValueError(f"{name}: seasonality sum in campaign window must be > 0")

    # Baseline order timing for always-buyers.
    cum = np.cumsum(win_s) / 30.0
    prev = cum - win_s / 30.0

    always_day = (
        np.exp(-lam[:, None] * prev[None, :])
        - np.exp(-lam[:, None] * cum[None, :])
    )

    months = pd.Series(win_days.strftime("%Y-%m"))

    n_population = len(lam)
    n_assigned = assignment_share * n_population
    n_not_assigned = n_population - n_assigned

    for D in D_list:
        kap = kappa_fn(D, cfg, pm)

        # Incremental purchase probability among non-baseline buyers.
        delta = kap * (1 - p0)

        # Redemption probability among exposed customers:
        # incremental persuadables + always-buyer redemption.
        pr = delta + rho * p0

        net = cm * delta - D * pr

        exposed = n_assigned * e

        # Daily redemption decomposition:
        # 1. Incremental orders distributed proportional to seasonality.
        # 2. Always-buyer orders distributed by the daily Poisson process.
        red_day = (
            e
            * assignment_share
            * (
                delta[:, None] * (win_s / S)[None, :]
                + rho * always_day
            ).sum(axis=0)
        )

        spend_by_month = (
            pd.Series(red_day * D)
            .groupby(months.to_numpy())
            .sum()
        )

        total_spend = float(spend_by_month.sum())

        row = dict(
            campaign=name,
            scenario=scenario,
            discount=D,
            population=n_population,
            assignment_share=assignment_share,
            assigned=n_assigned,
            not_assigned=n_not_assigned,
            exposed=exposed,
            P_redeem_given_exposed=pr.mean(),
            expected_redemptions=exposed * pr.mean(),
            incremental_orders=exposed * delta.mean(),
            ITT_pp=100 * e * delta.mean(),
            net_contribution_total=exposed * net.mean(),
            net_per_exposed=net.mean(),
            net_per_reached=e * net.mean(),
            spend=total_spend,
        )

        for period, value in spend_by_month.items():
            cap = (
                cfg["economics"]["campaign_budget"]["monthly_cap_pct_of_gmv"]
                * gmv_month[str(period)]
            )

            row[f"spend_{period}"] = value
            row[f"util_{period}"] = value / cap if cap > 0 else np.nan

        out.append(row)

    return pd.DataFrame(out)


def payday_power(
    p0,
    p1,
    e,
    share_t,
    reps,
    alpha,
    power_target,
    rng,
):
    """
    Simulate randomized Payday ITT power.

    Two-sided z-test, consistent with the reported two-sided MDE.
    """
    n = len(p0)

    if n < 2:
        raise ValueError("Payday power simulation requires at least 2 eligible customers")

    if reps <= 0:
        raise ValueError("power_sim_reps must be positive")

    if not (0 < share_t < 1):
        raise ValueError("Payday treatment share must be strictly between 0 and 1")

    if not (0 < alpha < 1):
        raise ValueError("alpha must be in (0, 1)")

    if not (0 < power_target < 1):
        raise ValueError("target_power must be in (0, 1)")

    if np.any((p0 < 0) | (p0 > 1)):
        raise ValueError("p0 contains probabilities outside [0, 1]")

    if np.any((p1 < 0) | (p1 > 1)):
        raise ValueError("p1 contains probabilities outside [0, 1]")

    nt = int(round(share_t * n))
    nc = n - nt

    if nt < 1 or nc < 1:
        raise ValueError("Payday simulation must have at least one treatment and control customer")

    zcrit = ND.inv_cdf(1 - alpha / 2)

    estimates = []
    se_list = []
    rejected = 0

    for _ in range(reps):
        T = np.zeros(n, dtype=bool)
        T[rng.permutation(n)[:nt]] = True

        E = rng.random(n) < e
        U = rng.random(n)

        # Treatment customers who are exposed receive p1.
        # All other customers retain baseline probability p0.
        y = np.where(
            T & E,
            U < p1,
            U < p0,
        )

        yt = y[T].mean()
        yc = y[~T].mean()

        se = np.sqrt(
            yt * (1 - yt) / nt
            + yc * (1 - yc) / nc
        )

        estimate = yt - yc

        estimates.append(estimate)
        se_list.append(se)

        if se > 0 and abs(estimate / se) > zcrit:
            rejected += 1

    mean_se = float(np.mean(se_list))

    return dict(
        n=n,
        n_treat=nt,
        n_control=nc,
        expected_ITT_pp=100 * e * (p1 - p0).mean(),
        mean_estimate_pp=100 * np.mean(estimates),
        mean_SE_pp=100 * mean_se,
        MDE_pp=100 * (
            zcrit + ND.inv_cdf(power_target)
        ) * mean_se,
        power=rejected / reps,
        test="two-sided normal-approximation z-test",
    )


# ----------------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()

    ap.add_argument("--config", default="config.yaml")
    ap.add_argument("--profile", default=None)
    ap.add_argument("--out", default="economics_sim_out")

    args = ap.parse_args()

    with open(args.config, encoding="utf-8") as fh:
        cfg = yaml.safe_load(fh)

    profile = args.profile or cfg["data"]["active_profile"]
    n = cfg["data"][profile]["n_customers"]

    rng = np.random.default_rng(cfg["data"]["random_seed"])

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    pd.set_option(
        "display.width",
        260,
        "display.max_columns",
        60,
        "display.float_format",
        lambda v: f"{v:,.4g}",
    )

    rho = cfg["treatment"]["redemption"]["always_buyer_redeem_prob"]
    e = cfg["treatment"]["exposure"]["probability_after_issuance"]

    D_list = cfg["treatment"]["potential_outcomes"]["discount_sensitivity_vnd"]
    D0 = cfg["campaigns"]["vip_targeted"]["discount_vnd"]

    cm = cm_by_segment(cfg)
    season = Season(cfg)

    vip_shares = get_vip_assignment_shares(cfg)

    print("=" * 88)
    print("SWIFTGO ECONOMICS SIMULATION v3.3.0")
    print("All data and assumptions are synthetic.")
    print("=" * 88)

    print(f"profile={profile} n={n} rho={rho} e={e}")

    print(
        "CM per latent segment:",
        {k: round(v) for k, v in cm.items()},
    )

    print(
        f"seasonality: raw mean over analysis window = {season.raw_mean:.4f}, "
        f"after normalisation = {season.mean_analysis:.4f}"
    )

    print("\nVIP assignment planning assumptions:")
    print(f"  expected assignment share = {vip_shares['expected']:.1%}")
    print(f"  conservative upper bound = {vip_shares['conservative']:.1%}")
    print(
        f"  propensity clipping = "
        f"[{vip_shares['clip_min']:.2f}, {vip_shares['clip_max']:.2f}]"
    )
    print(f"  source = {vip_shares['source']}")
    print(
        "  NOTE: expected share is a planning approximation; "
        "it is not an individual-level propensity simulation."
    )

    # ------------------------------------------------------------------------- 1. Structural
    st = structural_table(cfg, rng)

    print(
        "\n=== 1. STRUCTURAL BREAK-EVEN "
        "(neutral 14d window, latent archetypes) ==="
    )

    print(
        "D_star_legacy_r1 = old formula (every exposed order redeems); "
        "D_star_rho = fixed-kappa formula with always-buyer redemption rho."
    )

    print(
        "D_star_upper_dose_response = largest discount with net >= 0 "
        "under kappa(D); NaN means no break-even."
    )

    st_out = st.drop(columns=["_A", "_Ap", "_B"])

    print(st_out.to_string(index=False))
    st_out.to_csv(out / "structural_breakeven.csv", index=False)

    # ------------------------------------------------------------------------- population
    seg_weights = [
        cfg["customer"]["segment_weights"][k]
        for k in SEGS
    ]

    if not np.isclose(sum(seg_weights), 1.0):
        raise ValueError(f"Latent segment weights must sum to 1; got {sum(seg_weights)}")

    seg_idx = rng.choice(
        len(SEGS),
        size=n,
        p=seg_weights,
    )

    lam, aff, pm = draw_customers(
        n,
        seg_idx,
        cfg,
        rng,
    )

    cm_arr = np.array([cm[k] for k in SEGS])[seg_idx]

    aov_arr = np.array(
        [cfg["economics"]["aov_by_segment"][k] for k in SEGS]
    )[seg_idx]

    # ------------------------------------------------------------------------- 2. Monthly GMV
    gmv_month = {}

    for period in pd.period_range("2025-02", "2025-06", freq="M"):
        gmv_month[str(period)] = float(
            (
                lam
                * season.month_sum(period.year, period.month)
                / 30.0
                * aov_arr
            ).sum()
        )

    cap_pct = cfg["economics"]["campaign_budget"]["monthly_cap_pct_of_gmv"]

    print("\n=== 2. MONTHLY GMV AND BUDGET CAP (baseline orders only) ===")

    monthly = pd.DataFrame(
        {
            "GMV": gmv_month,
            "cap": {
                k: cap_pct * v
                for k, v in gmv_month.items()
            },
        }
    )

    print(monthly.to_string())

    monthly.to_csv(out / "monthly_gmv_and_cap.csv")

    # ------------------------------------------------------------------------- 3a. VIP
    vc = cfg["campaigns"]["vip_targeted"]

    vdays, vs = season.window(
        vc["start_date"],
        vc["observation_window_days"],
    )

    # IMPORTANT:
    # This is the latent high_value archetype, not observed 90-day VIP
    # classification. The generator may use observed-segment rules separately.
    vip_mask = seg_idx == SEGS.index(vc["target_segment"])

    vip_target_n = int(vip_mask.sum())

    if vip_target_n == 0:
        raise ValueError("VIP latent target population is empty")

    lam_v = lam[vip_mask]
    pm_v = pm[vip_mask]
    cm_v = cm_arr[vip_mask]
    aov_v = aov_arr[vip_mask]

    p0v = p0_of(lam_v, vs.sum())

    print("\n=== 3a. VIP TARGETED CAMPAIGN ===")
    print(f"Target archetype = {vc['target_segment']}")
    print(f"Latent target population = {vip_target_n:,}")
    print(
        "Reminder: this population is a latent archetype, "
        "not the observed 90-day VIP segment."
    )

    vip_expected = campaign_rows(
        name="VIP",
        scenario="EXPECTED",
        D_list=D_list,
        lam=lam_v,
        p0=p0v,
        pm=pm_v,
        cm=cm_v,
        aov=aov_v,
        win_days=vdays,
        win_s=vs,
        e=e,
        rho=rho,
        assignment_share=vip_shares["expected"],
        gmv_month=gmv_month,
        cfg=cfg,
    )

    vip_conservative = campaign_rows(
        name="VIP",
        scenario="CONSERVATIVE_PI_MAX",
        D_list=D_list,
        lam=lam_v,
        p0=p0v,
        pm=pm_v,
        cm=cm_v,
        aov=aov_v,
        win_days=vdays,
        win_s=vs,
        e=e,
        rho=rho,
        assignment_share=vip_shares["conservative"],
        gmv_month=gmv_month,
        cfg=cfg,
    )

    vip = pd.concat(
        [vip_expected, vip_conservative],
        ignore_index=True,
    )

    # ------------------------------------------------------------------------- 3b. Payday
    pc = cfg["campaigns"]["payday_randomized"]

    pdays, ps_ = season.window(
        pc["start_date"],
        pc["observation_window_days"],
    )

    hist = season.before(
        pc["start_date"],
        cfg["customer"]["segment_lookback_days"],
    )

    n90 = rng.poisson(
        lam * hist.sum() / 30.0
    )

    elig = n90 >= 1

    if not elig.any():
        raise ValueError("No Payday-eligible customers in simulated population")

    p0p = p0_of(
        lam[elig],
        ps_.sum(),
    )

    pay = campaign_rows(
        name="Payday",
        scenario="RANDOMIZED_TREATMENT_ARM",
        D_list=D_list,
        lam=lam[elig],
        p0=p0p,
        pm=pm[elig],
        cm=cm_arr[elig],
        aov=aov_arr[elig],
        win_days=pdays,
        win_s=ps_,
        e=e,
        rho=rho,
        assignment_share=pc["treatment_share"],
        gmv_month=gmv_month,
        cfg=cfg,
    )

    treatment_n = round(pc["treatment_share"] * elig.sum())
    control_n = int(elig.sum()) - treatment_n

    print("\n=== 3b. PAYDAY RANDOMIZED CAMPAIGN ===")

    print(
        f"Payday eligible = {elig.sum():,} ({elig.mean():.1%}); "
        f"treatment {treatment_n:,}; control {control_n:,}"
    )

    # ------------------------------------------------------------------------- campaign output
    camp = pd.concat(
        [vip, pay],
        ignore_index=True,
    )

    print(
        "\n=== 3. CAMPAIGN ECONOMICS BY DISCOUNT "
        "(dose-response kappa(D), no long-term effect) ==="
    )

    print(camp.to_string(index=False))
    camp.to_csv(out / "campaign_economics.csv", index=False)

    # Save a concise VIP scenario comparison at the configured VIP discount.
    vip_at_D0 = vip[vip["discount"] == D0].copy()

    if not vip_at_D0.empty:
        print("\n=== 3c. VIP EXPECTED VS CONSERVATIVE AT CONFIGURED DISCOUNT ===")

        cols = [
            "scenario",
            "population",
            "assignment_share",
            "assigned",
            "not_assigned",
            "exposed",
            "expected_redemptions",
            "incremental_orders",
            "spend",
            "net_contribution_total",
        ]

        print(vip_at_D0[cols].to_string(index=False))

        vip_at_D0[cols].to_csv(
            out / "vip_expected_vs_conservative.csv",
            index=False,
        )

    # ------------------------------------------------------------------------- 4. Payday power
    kap0 = kappa_fn(
        D0,
        cfg,
        pm[elig],
    )

    p1p = p0p + kap0 * (1 - p0p)

    if np.any(p1p > 1):
        raise ValueError(
            "Payday treatment probability exceeds 1; "
            "check dose-response and price-sensitivity assumptions."
        )

    pw = payday_power(
        p0=p0p,
        p1=p1p,
        e=e,
        share_t=pc["treatment_share"],
        reps=cfg["economics_check"]["power_sim_reps"],
        alpha=cfg["power"]["alpha"],
        power_target=cfg["power"]["target_power"],
        rng=rng,
    )

    print(
        "\n=== 4. PAYDAY ITT POWER "
        "(simulation, discount = %d) ===" % D0
    )

    print(pd.Series(pw).to_string())

    print(
        "Interpretation: randomized Payday ITT power under the synthetic "
        "DGP; this is not VIP observational ATT power."
    )

    pd.Series(pw).to_csv(out / "payday_power.csv")

    # ------------------------------------------------------------------------- 5. Habit orders
    print(
        "\n=== 5. BREAK-EVEN HABIT ORDERS at D=%d "
        "(per exposed customer, structural window) ===" % D0
    )

    cap_h = cfg["economics_check"]["habit_max_plausible_orders_per_exposed"]

    rows = []

    for _, r in st.iterrows():
        net = r["net_per_exposed_at_D0"]

        req = -net / r["CM"]

        status = (
            "already_profitable"
            if net >= 0
            else (
                "achievable_under_assumption"
                if req <= cap_h
                else "not_achievable"
            )
        )

        rows.append(
            dict(
                segment=r["segment"],
                net_contribution_if_no_habit=net,
                required_habit_orders=req,
                break_even_status=status,
            )
        )

    habit = pd.DataFrame(rows)

    print(habit.to_string(index=False))
    habit.to_csv(out / "break_even_habit.csv", index=False)

    # ------------------------------------------------------------------------- 6. Sanity assertions
    for _, r in st.iterrows():
        # Closed-form kappa* should zero the fixed-kappa net contribution.
        if np.isfinite(r["kappa_needed_at_D0"]):
            k = r["kappa_needed_at_D0"]

            net = (
                r["CM"] * k * r["_A"]
                - D0 * (k * r["_A"] + rho * r["_B"])
            )

            assert abs(net) < 1e-6 * r["CM"], (
                r["segment"],
                net,
            )

    # VIP expected and conservative assignment counts must be ordered.
    expected_assigned = (
        vip_shares["expected"] * vip_target_n
    )

    conservative_assigned = (
        vip_shares["conservative"] * vip_target_n
    )

    assert expected_assigned <= conservative_assigned + 1e-9

    # Exposure cannot exceed assigned customers.
    assert e * conservative_assigned <= conservative_assigned + 1e-9

    print("\n=== 6. SANITY CHECKS ===")
    print("[PASS] structural fixed-kappa break-even identities")
    print("[PASS] VIP expected assignment <= conservative assignment")
    print("[PASS] VIP exposure <= assigned population")
    print("[INFO] VIP expected share is a planning approximation")
    print("[INFO] VIP conservative case is an upper-bound stress scenario")
    print("[INFO] Latent archetypes are not observed customer segments")
    print("[INFO] All results are synthetic, not Ahamove actuals")

    print(f"\nOutputs written to {out.resolve()}/")


if __name__ == "__main__":
    main()
