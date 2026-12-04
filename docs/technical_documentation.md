# SwiftGo — Technical Documentation
**Promotion & Commercial Analytics**

**Version:** 1.1  
**Last updated:** 04 December 2026  
**Project type:** Synthetic portfolio project  
**Primary technologies:** Python, SQL, Google BigQuery, Looker Studio, YAML  
**Documentation scope:** System Architecture, Data Dictionary, Analytical Methodology, Warehouse Implementation, Monitoring, and Technical Limitations

---

# 1. System Architecture

## 1.1. Architecture Overview

SwiftGo is a modular commercial analytics prototype designed to demonstrate an end-to-end workflow for promotion and commercial performance analysis.

The project integrates synthetic data generation, economic simulation, data engineering, campaign impact measurement, business intelligence, commercial decision support, and lightweight data-quality monitoring.

The architecture is organized into six workstreams:

1. Data Generation & Economics
2. Data Engineering — BigQuery
3. Campaign Analytics
4. BI Dashboard
5. Commercial Decision Support
6. Automation & Monitoring

### Logical Architecture

```text
             SYNTHETIC DATA GENERATION
                Python + YAML
                      |
                      v
             DATA VALIDATION & ECONOMICS
             Economics Check / Calibration
                      |
                      v
                CSV OUTPUT LAYER
       Customers | Orders | Campaigns | Assignments
       Outcomes | Redemptions | Budget | Daily Activity
                      |
                      v
             DATA ENGINEERING — BIGQUERY
             Schema Definition / CSV Loading
                      |
                      v
                STAGING DATA LAYER
                 9 Staging Tables
                      |
                      v
               ANALYTICS DATA LAYER
             4 Base Tables + 3 Views
                      |
             +--------+---------+
             |                  |
             v                  v
       CAMPAIGN ANALYTICS   LOOKER STUDIO
       Python / Statistics  BI Dashboards
             |                  |
             +--------+---------+
                      |
                      v
           COMMERCIAL DECISION SUPPORT
          Decision Log / Test Plan /
               Sample Size Analysis
                      |
                      v
            AUTOMATION & MONITORING
          Local Checks / BigQuery Checks
             JSON / CSV / HTML Reports
```

The diagram represents the project's logical architecture and analytical dependencies. It does not imply that all stages are orchestrated automatically or that every warehouse transformation is reproducible through a single execution command.

## 1.2. Technology Stack

| Layer | Technology | Purpose |
|---|---|---|
| Data generation | Python, NumPy, Pandas | Generate synthetic customers, orders, campaigns, assignments, and economic outcomes |
| Configuration | YAML | Centralize generation and monitoring parameters |
| Local storage | CSV | Store generated datasets and intermediate outputs |
| Data warehouse | Google BigQuery | Store staging and analytical datasets |
| Data processing | Python, SQL | Define schemas, load data, validate assets, and support analytical transformations |
| Statistical analysis | Python | Estimate campaign effects and perform sensitivity analysis |
| Visualization | Looker Studio | Present commercial and campaign KPIs |
| Monitoring | Python, YAML, JSON, HTML, CSV | Validate configured data assets and report execution status |

## 1.3. Main Project Components

### A. Data Generation & Economics

Location:

`01_data_generation_economics/`

Main components:

- `scripts/main_data_generator.py`
- `config/config.yaml`
- `economics_sim.py`
- `economics_check.py`
- `calibrate_design.py`

Responsibilities:

- Generate synthetic customer and transaction data.
- Simulate campaign eligibility, treatment/control assignment, exposure, and redemption.
- Generate order-level economic attributes.
- Calculate contribution margin and promotion-related costs.
- Validate economic assumptions and data-generation parameters.

The generator supports development and main profiles. The development profile is used for the current local validation workflow.

The project uses a configured random seed to support controlled data generation. However, a complete clean-room reproduction of all local and BigQuery assets has not yet been verified.

### B. Data Engineering — BigQuery

Location:

`02_data_engineering_bigquery/`

Main components:

- `scripts/convert_staging_tables.py`
- `scripts/create_tables_bigquery.py`
- `scripts/load_csv_to_bigquery.py`
- `scripts/normalize_int64_csv.py`
- `scripts/normalize_monthly_budget.py`
- `sql/00_schema/schema.sql`

Responsibilities:

- Prepare source CSV files for warehouse ingestion.
- Define explicit staging table schemas.
- Create and validate BigQuery staging tables.
- Load selected source datasets into BigQuery.
- Reconcile selected source and warehouse row counts.
- Provide the warehouse assets used by downstream analytical workflows.

The project uses explicit schemas rather than relying on BigQuery schema autodetection for the configured CSV loading workflow.

The staging schema definitions are maintained in both SQL and Python. The table creation and loading scripts define the schemas and validate existing table structures before loading.

**Implementation boundary:** The four analytics base tables and three dashboard views have been verified as existing BigQuery assets. However, their creation and transformation logic was not located in the reviewed `.py` and `.sql` project files. Their existence and current structures are verified, but their complete source-code lineage and clean-room recreation process are not yet established.

#### Current BigQuery footprint

| Asset type | Count | Verification status |
|---|---:|---|
| Staging tables | 9 | Verified |
| Analytics base tables | 4 | Verified |
| Analytical views | 3 | Verified |
| Staging rows | Approximately 1.74 million | Previously recorded warehouse footprint |
| Analytics base-table rows | 54,563 | Directly queried and verified |

#### Analytics base tables

| Table | Grain | Verified rows |
|---|---|---:|
| `dim_campaign` | One row per campaign | 2 |
| `fact_campaign_performance` | One row per customer-campaign record | 3,976 |
| `fact_order_economics` | One row per order | 50,577 |
| `fact_promotion_budget` | One row per month | 8 |
| **Total** | Different grains | **54,563** |

The total is the sum of rows across four tables with different grains. It does not represent the number of unique customers, orders, or business entities.

#### Dashboard views

- `vw_campaign_performance_dashboard`
- `vw_campaign_economics_dashboard`
- `vw_campaign_regional_dashboard`

The three views provide campaign, economic, and regional reporting dimensions.

The verified view definitions query `fact_campaign_performance`. The existence of `fact_order_economics` is independently verified, but the three dashboard views should not be described as directly consuming that table based on the reviewed definitions.

#### Verified staging-to-analytics row-count comparisons

| Staging table | Staging rows | Corresponding analytics table | Analytics rows |
|---|---:|---|---:|
| `stg_campaigns` | 2 | `dim_campaign` | 2 |
| `stg_campaign_assignments` | 3,976 | `fact_campaign_performance` | 3,976 |
| `stg_campaign_outcomes` | 3,976 | `fact_campaign_performance` | 3,976 |
| `stg_monthly_promotion_budget` | 8 | `fact_promotion_budget` | 8 |

These comparisons establish matching row counts for the listed datasets. They do not, by themselves, prove field-level equality, complete transformation correctness, or full source-to-target lineage.

The row count of `stg_orders` was not included in the latest comparison. Therefore, a direct staging-to-analytics row-count reconciliation for `fact_order_economics` remains unverified.

### C. Campaign Analytics

Location:

`03_campaign_analytics/`

Responsibilities:

- Analyze randomized campaign performance.
- Estimate intention-to-treat (ITT) effects.
- Evaluate observational campaign outcomes.
- Apply matching, inverse probability weighting (IPW), and augmented inverse probability weighting (AIPW).
- Assess uncertainty using confidence intervals.
- Examine segment-level interactions and economic outcomes.

The analytical workflow distinguishes randomized assignment from actual campaign exposure and voucher redemption.

### D. BI Dashboard

Location:

`04_bi_dashboard/`

The Looker Studio dashboard contains four pages:

1. Executive Overview
2. Campaign Performance
3. Customer Segment Analysis
4. Geographic Analysis

The dashboard is designed for descriptive performance monitoring and exploration.

It presents observed campaign and commercial metrics. It should not be interpreted as an independent causal impact measurement tool.

### E. Commercial Decision Support

Location:

`05_commercial/`

Main script:

`05_commercial/scripts/commercial_analysis.py`

The module provides three functions:

1. Create Commercial Decision Log.
2. Create Payday Test Plan.
3. Calculate Payday Sample Size.

Outputs include:

- `commercial_decision_log.csv`
- `payday_test_plan.csv`
- `payday_sample_size_results.csv`

The module translates analytical findings into structured commercial planning artifacts, including test design considerations and approximate sample-size requirements.

### F. Automation & Monitoring

Location:

`06_automation_monitoring/`

```text
06_automation_monitoring/
├── config/
│   └── monitoring.yaml
├── scripts/
│   ├── checks.py
│   ├── bigquery_checks.py
│   ├── reporting.py
│   └── run_monitoring.py
├── outputs/
│   ├── latest/
│   └── history/
└── logs/
```

Responsibilities:

- Validate local data files.
- Check configured schemas and row-count conditions.
- Validate selected business rules and relationships.
- Check selected BigQuery tables and views.
- Generate structured monitoring reports and execution logs.

Monitoring is read-only. It does not regenerate source data or modify warehouse assets.

## 1.4. Data Flow and Storage Boundaries

The project uses three principal storage layers:

| Layer | Storage | Purpose |
|---|---|---|
| Source layer | Local CSV files | Store generated synthetic data |
| Warehouse staging layer | BigQuery staging tables | Store ingested source datasets |
| Analytics layer | BigQuery base tables and views | Support analytical and dashboard consumption |

Python scripts perform generation, schema preparation, loading, validation, and selected analytical calculations.

BigQuery provides the warehouse and analytical data layer. Looker Studio consumes the configured dashboard views.

The campaign analytics and commercial decision-support workflows use their designated analytical inputs. The transaction-level fact table should not be treated as a complete substitute for customer-campaign-level outcome data.

**Important implementation boundary:** SwiftGo is a modular prototype, not a fully orchestrated production pipeline. Individual stages are executed through their respective scripts and workflows.

---

# 2. Data Dictionary

## 2.1. Data Model Overview

The synthetic data model represents customers, orders, promotions, campaign assignments, campaign outcomes, voucher redemptions, customer activity, regions, and monthly promotion budgets.

The main conceptual relationships are:

```text
CUSTOMERS
   |
   | 1:N
   v
ORDERS ---------------- VOUCHER_REDEMPTIONS
   |                            |
   |                            |
   +------------+---------------+
                |
                v
             CAMPAIGNS
                |
                | 1:N
                v
       CAMPAIGN_ASSIGNMENTS
                |
                v
        CAMPAIGN_OUTCOMES

CUSTOMERS
   |
   | 1:N
   v
CUSTOMER_DAILY_ACTIVITY

MONTHLY_PROMOTION_BUDGET
   |
   +--- Monthly budget monitoring
```

This is a conceptual relationship diagram. It describes the business entities and analytical concepts rather than asserting that every relationship is implemented as a physical foreign-key constraint.

Actual warehouse joins and table grains should follow the implemented schemas and transformation logic.

## 2.2. Source Dataset Inventory

| Dataset | Grain | Description |
|---|---|---|
| `customers.csv` | One row per customer | Customer identifiers, city, and registration date |
| `orders.csv` | One row per order | Order-level operational and economic attributes |
| `campaigns.csv` | One row per campaign | Campaign design, dates, estimand, and discount parameters |
| `campaign_assignments.csv` | One row per customer-campaign assignment | Eligibility, treatment/control assignment, and customer attributes |
| `campaign_assignments_bq.csv` | One row per customer-campaign assignment | BigQuery-oriented assignment data |
| `campaign_outcomes.csv` | One row per customer-campaign outcome | Campaign exposure, redemption, observed orders, and economics |
| `campaign_outcomes_bq.csv` | One row per customer-campaign outcome | BigQuery-oriented campaign outcome data |
| `voucher_redemptions.csv` | One row per redemption | Voucher redemption and associated order |
| `customer_daily_activity.csv` | One row per customer per date | Daily order activity |
| `regions.csv` | One row per city | Synthetic customer distribution weights |
| `monthly_promotion_budget.csv` | One row per month | Promotion spending and budget utilization |
| `monthly_promotion_budget_bq.csv` | One row per month | BigQuery-oriented monthly budget data |
| `monthly_promotion_budget_bq2.csv` | One row per month | Additional BigQuery-oriented budget output |

The `_bq` suffix identifies warehouse-oriented output variants. These files should not automatically be treated as independent business datasets.

## 2.3. Field-Level Data Dictionary

The following definitions are based on available source CSV headers and the project's analytical concepts.

Logical types describe the intended meaning of fields. They are not a substitute for checking the physical schema of each individual storage layer.

### A. Customers — `customers.csv`

| Field | Logical type | Description |
|---|---|---|
| `customer_id` | String | Unique synthetic customer identifier |
| `city` | String | Customer's assigned city |
| `registration_date` | Date | Customer registration date |

**Conceptual primary key:** `customer_id`

### B. Orders — `orders.csv`

| Field | Logical type | Description |
|---|---|---|
| `order_id` | String | Unique synthetic order identifier |
| `customer_id` | String | Customer associated with the order |
| `order_date` | Date | Order date |
| `city` | String | City associated with the order |
| `campaign_id` | String / nullable | Associated campaign identifier, where applicable |
| `redemption_id` | String / nullable | Associated voucher redemption identifier |
| `discount_vnd` | Numeric | Discount value in VND |
| `observed_segment` | String | Customer segment used in the simulation |
| `aov_vnd` | Numeric | Average order value at the order level |
| `gross_merchandise_value_vnd` | Numeric | Gross merchandise value |
| `delivery_fee_vnd` | Numeric | Delivery fee |
| `merchant_commission_vnd` | Numeric | Merchant commission |
| `fulfillment_cost_vnd` | Numeric | Fulfillment cost |
| `payment_support_cost_vnd` | Numeric | Payment support cost |
| `contribution_margin_vnd` | Numeric | Contribution margin before promotion discount |
| `net_contribution_after_promo_vnd` | Numeric | Net contribution after promotion discount |

**Conceptual primary key:** `order_id`

**Important:** Economic definitions and sign conventions should be interpreted together with the implemented economics calculation. Net contribution does not represent complete company-level profitability.

### C. Campaigns — `campaigns.csv`

| Field | Logical type | Description |
|---|---|---|
| `campaign_key` | String | Campaign key used for identification or configuration |
| `campaign_id` | String | Campaign identifier |
| `start_date` | Date | Campaign start date |
| `observation_end_date` | Date | End of the observation window |
| `followup_end_date` | Date | End of the follow-up window |
| `design` | String | Campaign evaluation design |
| `estimand` | String | Target effect or estimation quantity |
| `discount_vnd` | Numeric | Campaign discount parameter |
| `observation_window_days` | Integer | Observation-window length |
| `followup_window_days` | Integer | Follow-up-window length |

**Conceptual key:** `campaign_id`

The development dataset contains two campaign records. The uniqueness of `campaign_id` should be treated as a data-model assumption rather than a formally enforced database constraint unless separately validated.

### D. Campaign Assignments — `campaign_assignments.csv`

| Field | Logical type | Description |
|---|---|---|
| `customer_id` | String | Assigned customer |
| `campaign_id` | String | Campaign identifier |
| `eligible` | Integer / Boolean | Indicates campaign eligibility |
| `treatment` | Integer / Boolean | 1 for treatment, 0 otherwise |
| `control` | Integer / Boolean | 1 for control, 0 otherwise |
| `assignment_stratum` | String | Assignment stratum used in the design |
| `city` | String | Customer city |
| `observed_segment` | String | Observed customer segment |
| `orders_90d` | Integer | Historical order count over the 90-day reference period |
| `recency_days` | Integer | Days since the customer's most recent order |

**Conceptual key:** `customer_id + campaign_id`

Assignment convention in source CSV files:

- `treatment = 1` indicates treatment assignment.
- `control = 1` indicates control assignment.
- `treatment` and `control` are mutually exclusive in the validated development assignment data.
- Eligible records are assigned to one of the two groups in the validated development dataset.

**Storage-type distinction:** The source CSV convention uses 1/0 indicators. The configured BigQuery staging schema represents `eligible`, `treatment`, and `control` as `BOOL` fields. These are different physical representations of the same logical indicators.

### E. Campaign Outcomes — `campaign_outcomes.csv`

| Field | Logical type | Description |
|---|---|---|
| `customer_id` | String | Customer identifier |
| `campaign_id` | String | Campaign identifier |
| `eligible` | Integer / Boolean | Eligibility indicator |
| `treatment` | Integer / Boolean | Treatment assignment indicator |
| `control` | Integer / Boolean | Control assignment indicator |
| `assignment_stratum` | String | Assignment stratum |
| `city` | String | Customer city |
| `observed_segment` | String | Customer segment |
| `orders_90d` | Integer | Historical order count |
| `recency_days` | Integer | Historical recency |
| `baseline_order_count` | Integer | Baseline order count |
| `exposed` | Integer / Boolean | Campaign exposure indicator |
| `redeemed` | Integer / Boolean | Voucher redemption indicator |
| `observed_orders_in_window` | Integer | Observed orders in the campaign observation window |
| `discount_vnd` | Numeric | Campaign discount value |
| `discount_spend_vnd` | Numeric | Observed discount spending |
| `aov_vnd` | Numeric | Average order value |
| `contribution_margin_per_order_vnd` | Numeric | Contribution margin per order |
| `baseline_contribution_vnd` | Numeric | Baseline contribution measure |

**Conceptual key:** `customer_id + campaign_id`

**Analytical note:** Campaign assignment, exposure, and redemption are separate concepts. Exposure and redemption should not be used as substitutes for randomized assignment when estimating an ITT effect.

### F. Voucher Redemptions — `voucher_redemptions.csv`

| Field | Logical type | Description |
|---|---|---|
| `redemption_id` | String | Unique redemption identifier |
| `order_id` | String | Associated order |
| `customer_id` | String | Customer making the redemption |
| `campaign_id` | String | Associated campaign |
| `redemption_date` | Date | Redemption date |
| `discount_vnd` | Numeric | Discount value in VND |

**Conceptual key:** `redemption_id`

### G. Customer Daily Activity — `customer_daily_activity.csv`

| Field | Logical type | Description |
|---|---|---|
| `customer_id` | String | Customer identifier |
| `activity_date` | Date | Activity date |
| `orders` | Integer | Number of orders on that date |
| `active` | Integer / Boolean | Daily activity indicator |

**Conceptual key:** `customer_id + activity_date`

### H. Regions — `regions.csv`

| Field | Logical type | Description |
|---|---|---|
| `city` | String | City identifier |
| `customer_weight` | Numeric | Synthetic customer allocation weight |

The weights represent simulation parameters rather than measured market shares.

### I. Monthly Promotion Budget — `monthly_promotion_budget.csv`

| Field | Logical type | Description |
|---|---|---|
| `month` | Date / String | Budget reporting month |
| `synthetic_gmv_vnd` | Numeric | Simulated gross merchandise value |
| `promotion_spend_vnd` | Numeric | Simulated promotion spending |
| `redemption_count` | Integer | Number of redemptions |
| `cap_pct_of_gmv` | Numeric | Budget cap as a percentage of GMV |
| `cap_vnd` | Numeric | Budget cap in VND |
| `cap_utilization` | Numeric | Budget utilization ratio |
| `remaining_budget_vnd` | Numeric | Remaining budget in VND |
| `cap_status` | String | Budget-cap status |

The budget data is synthetic and intended to demonstrate budget monitoring logic.

## 2.4. Data Model and Grain Considerations

The most important modeling consideration is the distinction between transaction-level and customer-campaign-level data.

| Dataset | Grain | Appropriate use |
|---|---|---|
| Orders | Order | Transaction and order economics |
| Campaign assignments | Customer-campaign | Assignment and experimental population |
| Campaign outcomes | Customer-campaign | Campaign-level outcome analysis |
| Voucher redemptions | Redemption | Voucher usage analysis |
| Customer daily activity | Customer-date | Activity trends |
| Monthly budget | Month | Budget utilization |

The verified analytics table `fact_campaign_performance` contains 3,976 customer-campaign records. The PAYDAY randomized analysis uses a separate campaign-specific sample of 3,480 assigned customers.

These figures refer to different analytical populations and should not be interchanged.

**Do not calculate campaign incrementality by relying exclusively on the order fact table.** The transaction fact does not contain all customer-level campaign outcomes required for a complete campaign evaluation.

The campaign outcome dataset is the primary analytical source for the campaign-level evaluation described in this project.

---

# 3. Analytical Methodology

## 3.1. Overall Analytical Framework

SwiftGo combines descriptive, randomized-experiment, observational, and planning approaches.

| Analytical question | Method |
|---|---|
| What happened during a campaign? | Descriptive KPI analysis |
| Did randomized assignment change customer outcomes? | Intention-to-Treat analysis |
| How did an observational campaign perform? | Matching, IPW, and AIPW |
| Was the result economically attractive? | Net contribution analysis |
| How many customers are needed for a future test? | Approximate sample-size planning |
| Which customer segments respond differently? | Segment interaction analysis |

The methods serve different purposes. Descriptive metrics, randomized estimates, and observational estimates should not be interpreted as interchangeable measures of campaign impact.

## 3.2. Randomized Campaign Evaluation — PAYDAY_2025_05

### Design

The PAYDAY campaign uses a randomized treatment-control design with stratification.

| Metric | Value |
|---|---:|
| Assigned customers | 3,480 |
| Treatment | 2,784 |
| Control | 696 |
| Exposed customers | 1,833 |
| Redeemed customers | 609 |
| Observed orders | 2,131 |

These figures describe the PAYDAY_2025_05 analytical sample, not the total number of customer-campaign records in the development warehouse.

### Primary estimand: Intention-to-Treat

The ITT approach estimates the effect of being assigned to the treatment group, regardless of whether the customer actually received or redeemed the promotion.

For an outcome \(Y\):

\[
ITT = E[Y \mid T=1] - E[Y \mid T=0]
\]

The reported analysis uses stratified estimation consistent with the campaign design.

### Outcomes

The analysis considers:

- Orders per customer.
- Net contribution per customer.
- Segment-level treatment interaction.

The commercial sample-size module uses the following customer-campaign economic calculation:

\[
NetContribution_i =
ObservedOrders_i \times
ContributionMarginPerOrder_i
-
DiscountSpend_i
\]

This is a simplified simulated economic measure. It should not be interpreted as a complete accounting profit measure.

### Results

| Outcome | Estimated effect | 95% confidence interval |
|---|---:|---:|
| Orders per customer | +0.0746 | [+0.0073, +0.1418] |
| Net contribution per customer | -64.25 VND | [-551.06, +422.55] |

Segment interaction:

- \(p = 0.185\)
- No clear evidence of heterogeneous treatment effects across the evaluated segments.

### Interpretation

The campaign shows a positive order-uplift signal. However, the estimated net contribution effect is statistically uncertain and does not establish incremental profitability.

The appropriate commercial interpretation is that increased order activity does not automatically imply improved economic performance.

## 3.3. Observational Campaign Evaluation — VIP_2025_02

### Design

The VIP campaign is evaluated as an observational campaign rather than a randomized experiment.

| Metric | Value |
|---|---:|
| Assigned customers | 496 |
| Treatment | 263 |
| Control | 233 |
| Treated customers in common support | 243 |
| Matched treated customers | 237 |

### Estimation Methods

The analysis applies:

1. Propensity-score matching.
2. Inverse probability weighting.
3. Augmented inverse probability weighting.

These are alternative estimators applied to related observational data. They should not be interpreted as independent replications of the same experiment.

### AIPW Results on Common Support

| Outcome | ATT estimate | 95% confidence interval |
|---|---:|---:|
| Orders per customer | -0.1131 | [-0.3781, +0.1362] |
| Discount per customer | +1,012.35 VND | [+827.16, +1,185.19] |
| Net contribution per customer | -1,973.68 VND | [-4,215.48, +120.58] |

### Interpretation

The analysis does not provide clear evidence that the observational VIP campaign improved order activity or net contribution.

Discount spending increased, while the estimated net contribution effect was negative but statistically uncertain.

Because treatment was not randomized, residual confounding may remain even after adjustment.

Common-support restrictions also affect the population to which the estimates apply. The findings should therefore be treated as adjusted observational estimates, not definitive causal proof.

## 3.4. Sample-Size Planning

The Commercial Decision Support module estimates sample-size requirements for a future randomized Payday test.

Planning assumptions:

| Parameter | Assumption |
|---|---:|
| Significance level | 0.05 |
| Statistical power | 0.80 |
| Allocation | Equal treatment/control |
| Attrition allowance | 5% |
| MDE scenarios | 375, 500, 625 VND |

Estimated sample sizes:

| MDE | Required per arm | Total sample |
|---:|---:|---:|
| 375 VND | 5,185 | 10,370 |
| 500 VND | 2,917 | 5,834 |
| 625 VND | 1,867 | 3,734 |

The calculations use an approximate planning method and the pooled standard deviation derived from the current development dataset.

The 5% attrition allowance represents unusable or missing outcome records, not customers with zero activity.

These figures are planning estimates rather than guaranteed sample requirements for a future live campaign.

## 3.5. Commercial Decision Framework

The analytical results are translated into a decision-oriented framework.

| Decision dimension | Key question |
|---|---|
| Incrementality | Did the campaign generate additional customer activity? |
| Economics | Did incremental activity translate into contribution? |
| Promotion efficiency | Was discount spending justified by the outcome? |
| Customer segments | Is there credible evidence of different responses? |
| Budget | Is spending within the planned budget cap? |
| Experiment design | Is the next test adequately powered? |

A campaign should not be recommended for expansion solely because redemption or order volume increased.

The decision should consider incremental outcomes, economic impact, uncertainty, budget constraints, and test design.

---

# 4. Monitoring and Data Quality

## 4.1. Monitoring Objectives

The monitoring module provides lightweight validation of local datasets and selected BigQuery assets.

Its objectives are to:

- Detect missing required files.
- Validate expected CSV structures.
- Check selected row-count and data-quality conditions.
- Validate selected relationships and business rules.
- Confirm the presence and basic state of BigQuery assets.
- Produce structured execution reports.

It is a validation utility, not a full production observability platform.

## 4.2. Monitoring Architecture

```text
                monitoring.yaml
                      |
                      v
                run_monitoring.py
                      |
            +---------+---------+
            |                   |
            v                   v
        LOCAL CHECKS        BIGQUERY CHECKS
         checks.py         bigquery_checks.py
            |                   |
            +---------+---------+
                      |
                      v
                  REPORTING
                 reporting.py
                      |
          +-----------+-----------+
          |           |           |
          v           v           v
        JSON         CSV         HTML
                      |
                      v
                 EXECUTION LOG
```

## 4.3. Monitoring Modes

| Mode | Scope | Dependency |
|---|---|---|
| `local` | Local CSV and configured validation checks | Local Python environment |
| `bigquery` | Selected BigQuery datasets, tables, and views | Google Cloud authentication and BigQuery access |
| `all` | Local and BigQuery checks | Both local environment and BigQuery access |

Local checks can run without a live BigQuery connection.

## 4.4. Local Data Quality Checks

The local monitoring module covers selected checks such as:

| Check category | Validation objective |
|---|---|
| File existence | Required source files are present |
| Schema | Required columns are available |
| Row count | Files contain expected or non-empty data |
| Null values | Selected required fields are not missing |
| Duplicates | Selected key fields do not contain unexpected duplicates |
| Relationships | Selected customer, campaign, and order references are valid |
| Assignment logic | Treatment and control indicators are mutually exclusive and exhaustive for eligible records |
| Pipeline artifacts | Required outputs are available |
| Business reconciliation | Selected business-level consistency conditions hold |

The assignment validation uses the project's 1/0 convention:

- Treatment = 1 for treatment assignment.
- Control = 1 for control assignment.
- Both indicators must not be 1 simultaneously.
- Eligible records must be assigned to one of the two groups.

These checks cover selected configured rules, not every possible data-quality issue.

## 4.5. BigQuery Checks

The BigQuery monitoring module checks selected warehouse assets, including:

- Dataset availability.
- Required table and view presence.
- Non-empty table conditions.
- Selected view-query validation.

The staging table creation and loading workflow uses explicit schemas. The configured staging fields are defined as `NULLABLE` in the reviewed schema definitions.

The latest BigQuery inspection also verified:

- 9 staging tables.
- 4 analytics base tables.
- 3 analytical views.
- The schemas and definitions of the four analytics tables and three views.
- Row counts for all four analytics base tables.
- Matching row counts for selected staging-to-analytics comparisons.

The monitoring module itself does not perform a comprehensive source-to-target reconciliation of every field and business metric.

## 4.6. Monitoring Outputs

Reports are written to:

```text
06_automation_monitoring/
├── outputs/
│   ├── latest/
│   └── history/
└── logs/
```

The monitoring module produces:

- JSON report.
- CSV report.
- HTML report.
- Execution log.

Status definitions:

| Status | Meaning |
|---|---|
| PASS | Configured check completed successfully |
| WARNING | Check completed with a non-blocking issue |
| FAIL | Check detected a configured failure condition |

## 4.7. Latest Validation Results

The latest recorded end-to-end execution reported:

| Monitoring scope | PASS | WARNING | FAIL |
|---|---:|---:|---:|
| Local | 21 | 0 | 0 |
| BigQuery | 13 | 0 | 0 |
| All | 34 | 0 | 0 |

The latest recorded `all` execution completed in approximately 9.1 seconds.

These figures describe the configured checks and environment at the time of execution. They are not a guarantee of future pipeline reliability or complete data correctness.

## 4.8. Operational Boundaries

Current monitoring behavior:

- Read-only validation.
- Manual execution.
- No automatic data regeneration.
- No automatic warehouse table creation.
- No scheduled monitoring.
- No alert delivery.
- No CI/CD integration.
- No full pipeline orchestration.

Example commands:

```powershell
python 06_automation_monitoring/scripts/run_monitoring.py --mode local

python 06_automation_monitoring/scripts/run_monitoring.py --mode bigquery

python 06_automation_monitoring/scripts/run_monitoring.py --mode all
```

---

# 5. Technical and Analytical Limitations

## 5.1. Synthetic Data Limitations

All data is generated for demonstration and analytical practice.

It does not represent:

- Actual Ahamove customers.
- Actual Ahamove orders.
- Actual campaign budgets or discount policies.
- Actual business performance.
- Actual operational or financial results.

The distributions, customer behavior, and economic parameters depend on simulation assumptions.

Consequently, the results cannot be generalized to Ahamove's real commercial operations.

## 5.2. Experimental Design Limitations

The randomized PAYDAY campaign is a synthetic experiment.

Although the analysis uses an ITT framework and reports confidence intervals, the experiment does not establish that the same effect would occur in a real operating environment.

The simulated assignment process, outcome generation, and economic assumptions may differ from real campaign execution.

## 5.3. Observational Analysis Limitations

The VIP campaign is observational.

Matching, IPW, and AIPW can adjust for measured covariates but cannot eliminate unmeasured confounding.

Common-support restrictions also change the population to which the estimates apply.

The resulting estimates should be interpreted within the analyzed common-support population.

## 5.4. Economic Model Limitations

The project uses simplified contribution economics.

The net contribution measure does not necessarily include every cost or financial consideration that a real delivery platform would need to account for.

It should not be interpreted as:

- Net profit.
- EBITDA.
- Company-level contribution.
- A complete financial accounting measure.

The economic outputs are appropriate for demonstrating promotion-level decision logic under stated assumptions.

## 5.5. Data Model and Warehouse Limitations

The project has separate transaction-level and customer-campaign-level data.

The transaction fact table does not contain all information required to estimate campaign incrementality.

The campaign outcome dataset is therefore used for campaign-level evaluation.

The BigQuery environment is a prototype warehouse rather than a production data platform.

Additional production controls would be required for:

- Formal data contracts.
- Schema versioning.
- Incremental loading and backfills.
- Comprehensive source-to-target reconciliation.
- Field-level data lineage.
- Access governance.
- Production-scale performance optimization.

Although selected staging-to-analytics row counts have been reconciled, matching row counts do not establish field-level equivalence or transformation correctness.

The analytics base tables and views were verified directly in BigQuery. However, their creation and transformation logic was not located in the reviewed project `.py` and `.sql` files. Full reproducibility of the analytics layer has therefore not been established.

## 5.6. Dashboard Limitations

The Looker Studio dashboard is descriptive.

It presents observed performance indicators and supports business exploration.

It does not independently estimate causal campaign effects.

An increase in orders, redemption, or revenue should not automatically be interpreted as incremental impact.

## 5.7. Sample-Size Limitations

Sample-size calculations are approximate planning estimates.

They rely on the current development data's observed variability and stated assumptions.

The actual sample size for a live experiment should be recalculated using:

- The primary outcome definition.
- Expected baseline variability.
- A commercially meaningful MDE.
- Allocation ratio.
- Expected missingness.
- Campaign duration and eligible population.

## 5.8. Monitoring Limitations

The monitoring module validates selected configured conditions.

It does not guarantee:

- Complete source-data correctness.
- Correctness of every transformation.
- Statistical validity of campaign estimates.
- Future availability of BigQuery.
- End-to-end pipeline reliability.
- Automatic recovery from failures.

The current version is manually executed and does not include scheduling, alerts, CI/CD, or orchestration.

## 5.9. Reproducibility and Production Readiness

The project has been tested in its current development environment, but a complete clean-room reproduction has not been established.

The BigQuery environment also uses Sandbox storage with a configured expiration date for the currently inspected analytics assets. The verified analytics tables and views showed an expiration timestamp of 01 February 2027. This is an environment-specific retention constraint, not a permanent data-retention guarantee.

A production-ready implementation would require additional work, including:

1. A documented and reproducible environment setup.
2. Versioned data and configuration artifacts.
3. Verified source code for all warehouse transformations.
4. Automated end-to-end execution.
5. More comprehensive data contracts and reconciliation.
6. Centralized logging and alerting.
7. Role-based access and security governance.
8. Performance, reliability, and recovery testing.
9. An explicit data-retention and lifecycle policy.

---

# 6. Documentation and Implementation Boundaries

The following table distinguishes current implementation from capabilities that should not be claimed as completed.

| Capability | Current status |
|---|---|
| Synthetic data generation | Implemented |
| Economics simulation and validation | Implemented |
| BigQuery staging schema definitions | Implemented |
| BigQuery staging table creation and loading | Implemented |
| Analytics base tables | Verified as existing BigQuery assets; creation source not located in reviewed project files |
| Analytical dashboard views | Verified as existing BigQuery assets; creation source not located in reviewed project files |
| Selected staging-to-analytics row-count reconciliation | Verified |
| Complete field-level source-to-target reconciliation | Not yet verified |
| Campaign randomized analysis | Implemented |
| Observational campaign analysis | Implemented |
| Looker Studio dashboard | Implemented |
| Commercial decision log and test plan | Implemented |
| Approximate sample-size planning | Implemented |
| Local monitoring | Implemented and validated |
| BigQuery monitoring | Implemented and validated |
| Monitoring reports and logs | Implemented |
| Scheduled monitoring | Not implemented |
| Automated alerts | Not implemented |
| CI/CD | Not implemented |
| Full end-to-end orchestration | Not implemented |
| Complete analytics-layer lineage | Not yet verified |
| Clean-room reproducibility | Not yet verified |
| Production deployment | Not implemented |

---

# 7. Recommended Technical Interpretation

SwiftGo should be presented as a **modular commercial analytics prototype** demonstrating how a Business Analyst can connect data generation, warehouse design, campaign measurement, business economics, dashboard reporting, and data-quality monitoring.

Its main contribution is the integration of analytical and commercial decision-making components into a coherent workflow, rather than the implementation of a production-scale data platform.

It demonstrates:

- Understanding of data entities, grain, and analytical relationships.
- Ability to structure a multi-stage data workflow.
- Application of Python, SQL, and BigQuery for analytical data preparation.
- Understanding of randomized and observational campaign evaluation.
- Translation of statistical outcomes into commercial decisions.
- Design of validation rules and monitoring reports.
- Awareness of the distinction between a working prototype and production-grade systems.
- Ability to communicate implementation boundaries, analytical assumptions, and data-quality limitations transparently.

**Project disclaimer:** SwiftGo is an independently developed synthetic portfolio project. It is not affiliated with Ahamove and does not use Ahamove's internal data, systems, or confidential business information.