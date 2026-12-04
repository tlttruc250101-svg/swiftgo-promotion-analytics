# SwiftGo — Methodology

## 1. Analytical Framework

SwiftGo follows a six-workstream analytical workflow:

1. **Design and assumptions:** Specify campaign assignment, exposure, redemption, customer response, discount mechanics, and contribution economics.
2. **Synthetic data generation:** Create customer, order, campaign, assignment, outcome, redemption, activity, region, and budget records.
3. **Data preparation:** Normalize source files, define table schemas, load staging data, and construct analytics-layer tables and views.
4. **Campaign evaluation:** Apply a randomized-design estimator for Payday and observational estimators for VIP.
5. **Commercial translation:** Record decisions, design the next test, and estimate sample-size scenarios.
6. **Automation and monitoring:** Validate local data assets, business reconciliation rules, and BigQuery analytics objects.

All data and results are synthetic. The methodology demonstrates an analytical workflow rather than measuring actual Ahamove performance.

## 2. Data Generation and Campaign Economics

The `01_data_generation_economics/config/config.yaml` file is the central configuration artefact. The scripts in `01_data_generation_economics/scripts/` cover:

- `calibrate_design.py`: Calibrates design parameters and evaluates alternative assignment and clipping settings.
- `economics_check.py`: Checks unit economics and structural break-even conditions.
- `economics_sim.py`: Simulates campaign economics and supporting scenarios.
- `main_data_generator.py`: Generates synthetic analytical datasets and associated QA artefacts.

The generated development dataset includes customers, orders, campaigns, campaign assignments and outcomes, daily activity, voucher redemptions, regions, monthly promotion budgets, ground-truth files, a QA report, and schema/header audit outputs.

### 2.1 Contribution Logic

The project models contribution at order/campaign level using configured revenue and variable-cost assumptions. In the Payday reference case, the illustrative economics include delivery fee, commission, fulfillment cost, payment/support cost, segment-level contribution margin, and discount cost.

These values are simulation assumptions rather than company-verified unit economics.

A key distinction is maintained between:

- **Observed campaign totals:** Observed orders, gross contribution, discount spend, and net contribution in the simulated campaign window.
- **Incremental treatment effects:** Differences attributable to treatment assignment under the randomized design assumptions.

Observed campaign gross/net contribution must not be relabelled as incremental profit.

## 3. Data Engineering and Analytical Model

The data engineering workstream prepares CSVs for BigQuery staging and analytics layers.

The documented development environment used:

- GCP project: `thanh-truc-1`
- Datasets: `swiftgo_dev`, `swiftgo_analytics`
- Location: `asia-southeast1`
- Sandbox configuration with a 60-day table TTL

These are project-specific development settings. A user rerunning the cloud workflow must substitute their own project, dataset permissions, billing configuration, and authentication as appropriate.

### 3.1 Staging Layer

The staging layer contains nine tables and 1,739,243 rows in the recorded development run.

| Staging table | Rows |
|---|---:|
| `stg_customers` | 5,000 |
| `stg_orders` | 50,577 |
| `stg_campaigns` | 2 |
| `stg_campaign_assignments` | 3,976 |
| `stg_campaign_outcomes` | 3,976 |
| `stg_voucher_redemptions` | 700 |
| `stg_customer_daily_activity` | 1,675,000 |
| `stg_regions` | 4 |
| `stg_monthly_promotion_budget` | 8 |
| **Total** | **1,739,243** |

### 3.2 Analytics Layer

The analytics layer contains:

- `dim_campaign`
- `fact_campaign_performance`
- `fact_order_economics`
- `fact_promotion_budget`

It also includes three dashboard-oriented views:

- `vw_campaign_performance_dashboard`
- `vw_campaign_economics_dashboard`
- `vw_campaign_regional_dashboard`

These objects support campaign-level, economic, and regional reporting.

### 3.3 Data Quality

The recorded QA work covers key completeness, grain/uniqueness, referential integrity, cross-table consistency, and business rules.

Baseline orders may have both `redemption_id` and `campaign_id` null. This is an expected structural condition in the generated data, not necessarily a missing-data defect. Partially populated pairs should be treated as a data-quality exception.

A known modelling boundary: the transaction-level `stg_orders` table does not contain every incremental campaign order represented in campaign outcome data. Therefore, campaign-period incremental outcomes must be evaluated from the campaign outcome/assignment data, not inferred solely from the transaction fact.

## 4. Payday Randomized Analysis

### 4.1 Design

The Payday synthetic campaign has 3,480 assigned customers:

- Treatment: 2,784
- Control: 696
- Allocation: 80/20
- Stratification: city × observed customer segment
- Number of strata: 16

The assignment data contains 3,976 eligible records across the generated campaign assignments. The 3,480-customer Payday reference case is the specific campaign population used for the reported randomized analysis.

The analysis uses intention-to-treat (ITT), preserving customers in their assigned group regardless of whether they were exposed to or redeemed the promotion. This avoids conditioning the main treatment comparison on post-assignment behaviours.

### 4.2 Outcome Estimation

The primary order outcome is orders per assigned customer. The stratified estimator aggregates within-stratum treatment-control differences using stratum weights.

The estimated ITT is approximately **+0.0746 orders/customer**, with a 95% confidence interval from **+0.0073 to +0.1418**.

For net contribution, the estimated ITT is approximately **−64 VND/customer**, with a 95% confidence interval from **−551 to +423 VND**. The interval includes zero.

The simulated campaign therefore illustrates why an increase in orders does not automatically imply positive incremental contribution.

Exposure and redemption are useful funnel diagnostics, but they are post-assignment variables and are not substitutes for the ITT estimate.

### 4.3 Segment Analysis

Segment-specific ITTs and treatment-by-segment interactions are exploratory.

The reported joint interaction test (p = 0.185) does not provide sufficient evidence of heterogeneous treatment effects. Avoid selecting a segment solely because its point estimate is larger.

## 5. VIP Observational Analysis

### 5.1 Design and Selection

The VIP case is a targeted observational campaign with 496 assigned customers:

- Treated: 263
- Control: 233
- All are in the high-value segment in the synthetic case.

Pre-treatment imbalance is present: treated customers have higher prior 90-day order frequency and lower recency. This makes an unadjusted treated-control comparison unsuitable for causal interpretation.

### 5.2 Propensity Score and Common Support

A logistic propensity model estimates the probability of treatment from measured pre-treatment covariates, including prior orders, recency, and city indicators.

The recorded common-support interval is approximately **0.2052–0.8420**. The common-support sample contains 243 treated and 233 controls; 20 treated observations fall outside support.

### 5.3 Estimators

The project applies several estimators to the same underlying observational case:

- **Nearest-neighbour matching:** 1:1 matching, exact city, replacement, and a caliper of 0.2 standard deviations of the logit propensity score. Reuse of control units is tracked and inference accounts for clustering by reused control.
- **ATT-IPW:** Inverse-probability weighting for the average treatment effect on the treated within common support, with weight diagnostics and bootstrap uncertainty.
- **ATT-AIPW:** Augmented inverse-probability weighting using a control-only outcome model, with bootstrap uncertainty.
- **Sensitivity analysis:** Alternative outcome-model specifications and common-support choices are compared.

The matching analysis has 237 matched treated observations, with 6 treated observations unmatched; 110 unique controls are used, and some controls are reused. The balance diagnostics show improved measured-covariate balance after matching.

Across matching, IPW, and AIPW, estimated order effects are slightly negative and confidence intervals include zero. Estimated discount spend is higher for treated customers. Net contribution estimates are negative but imprecise, with intervals that include zero in the reported bootstrap analyses.

### 5.4 Interpretation

Matching, IPW, and AIPW are robustness-oriented alternative estimators, not independent experimental replications.

Their validity depends on measured confounder sufficiency, positivity/common support, correct implementation, and model assumptions. They do not remove bias from unobserved confounders.

## 6. Sample-Size Planning

The commercial sample-size calculator uses the Payday campaign outcome distribution to estimate a pooled standard deviation and calculate approximate two-arm sample sizes for specified minimum detectable effects.

Recorded assumptions:

- Two-sided alpha: 0.05
- Power: 0.80
- Attrition allowance: 0.05
- Equal allocation for planning
- Candidate MDEs: 375, 500, and 625 VND

The calculator's attrition allowance refers to unusable/missing outcome data. Customers who place zero orders remain valid observations and must not be removed from an ITT analysis.

The calculation is an approximate independent two-arm formula. For a real test, account for the actual assignment unit, stratification, clustering, baseline adjustment, unequal allocation, and operational constraints.

## 7. Commercial Decision Support

The Commercial module consolidates three workflows:

1. Create Commercial Decision Log.
2. Create Payday Test Plan.
3. Calculate Payday Sample Size.

These artefacts translate the analytical findings into decision records and future test design.

The decision log should separate:

- Observed metric.
- Estimated incremental effect.
- Statistical uncertainty.
- Economic implication.
- Recommendation.
- Owner.
- Follow-up measurement.

This structure helps distinguish descriptive performance from incremental impact and links analytical evidence to operational decisions.

## 8. Automation and Monitoring

### 8.1 Monitoring Architecture

The monitoring workstream implements a lightweight, read-only validation framework across local data assets and BigQuery.

The framework is organized into four Python modules:

| Module | Responsibility |
|---|---|
| `checks.py` | Local CSV, schema, row-count, primary-key, and business-rule checks |
| `bigquery_checks.py` | BigQuery dataset, table, and view validation |
| `reporting.py` | Status aggregation and report generation |
| `run_monitoring.py` | Configuration loading, execution orchestration, and logging |

Configuration is maintained in `06_automation_monitoring/config/monitoring.yaml`.

The monitoring framework supports three execution modes:

| Mode | Scope |
|---|---|
| `local` | Local data and business-rule validation |
| `bigquery` | BigQuery dataset, table, and view checks |
| `all` | Combined local and BigQuery monitoring |

### 8.2 Local Data Checks

Local monitoring validates configured source CSV files through:

- Required and optional file existence.
- CSV readability.
- Minimum row counts.
- Expected column availability.
- Primary-key null and duplicate checks where configured.
- Treatment-control assignment reconciliation.

The assignment reconciliation checks that eligible records are assigned to exactly one of the treatment or control groups, with no overlap or unassigned eligible records.

The current development dataset uses binary assignment indicators:

- `treatment = 1` identifies treatment assignments.
- `control = 1` identifies control assignments.

The two indicators are mutually exclusive in the validated assignment file.

### 8.3 BigQuery Checks

BigQuery monitoring validates:

- Dataset accessibility.
- Minimum staging table count.
- Required analytics table existence and non-empty status.
- Analytics view existence and query execution.

The current configuration expects nine staging tables, four analytics tables, and three dashboard views.

These checks establish basic availability and queryability. They do not comprehensively validate every transformation, business metric, or source-to-target reconciliation.

### 8.4 Reporting and Execution Results

Each monitoring run classifies checks into:

- `PASS`
- `WARNING`
- `FAIL`

The framework generates:

- JSON monitoring report.
- CSV check-level report.
- HTML summary report.
- Execution logs.
- Historical report snapshots.

The latest combined development execution completed with:

| Status | Checks |
|---|---:|
| PASS | 34 |
| WARNING | 0 |
| FAIL | 0 |
| **Total** | **34** |

This result confirms that all configured checks passed during that execution. It is not a guarantee of complete data correctness or future pipeline reliability.

### 8.5 Operational Boundaries

The current monitoring framework is manually triggered and read-only with respect to source data and BigQuery assets.

It does not currently implement:

- Scheduled execution.
- Email or messaging alerts.
- CI/CD integration.
- Automatic data regeneration or warehouse rebuilding.
- Comprehensive validation of every analytical metric and transformation.

It is intended as a lightweight portfolio-level monitoring implementation rather than a production observability platform.

## 9. End-to-End Execution Workflow

The six workstreams connect into the following operational sequence:

1. Configure synthetic assumptions and campaign economics.
2. Run the data generation and QA scripts.
3. Normalize source CSVs and prepare BigQuery staging inputs.
4. Load staging tables and construct analytics-layer tables/views.
5. Run randomized and observational campaign analyses.
6. Refresh and review the Looker Studio dashboard.
7. Generate the commercial decision log, test plan, and sample-size scenarios.
8. Execute local and BigQuery monitoring to validate configured data assets and warehouse objects.

The monitoring framework is an independent validation layer. A successful monitoring run does not automatically establish that every upstream analytical result is correct.

## 10. Methodological Boundaries

The following principles govern interpretation across the project:

- All data and results are synthetic.
- Observed campaign totals are not incremental effects.
- Randomized ITT analysis preserves the assigned treatment group regardless of exposure or redemption.
- Observational VIP estimates remain subject to unmeasured confounding.
- Matching, IPW, and AIPW are alternative estimators applied to related data, not independent causal replications.
- Sample-size calculations are planning approximations.
- BigQuery and dashboard outputs depend on their defined table grain and metric logic.
- Monitoring PASS results indicate that configured checks passed at execution time, not that all data and business assumptions are correct.
- The current workflow has not yet been established as fully reproducible from a clean environment.

For additional interpretation constraints, see `docs/limitations.md`.