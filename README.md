# SwiftGo — Promotion & Commercial Analytics

> **A commercial analytics portfolio prototype built with synthetic data.**
>
> SwiftGo demonstrates how a Business Analyst can connect promotion economics, experiment design, data engineering, campaign analysis, BI reporting, commercial decision support, and data-quality monitoring in a modular analytical workflow.
>
> **Project disclaimer:** SwiftGo is an independent portfolio project. It is not an internal Ahamove system and does not contain actual Ahamove customer, campaign, operational, or financial data.

---

## 1. Project Objective

SwiftGo simulates the analytical workflow a Commercial or Business Analyst may use to evaluate promotion campaigns and support commercial decisions.

The project covers seven connected activities:

1. Define campaign mechanics, simulation assumptions, and unit economics.
2. Generate synthetic customer, order, assignment, redemption, and campaign outcome data.
3. Prepare staging and analytical data assets in Google BigQuery.
4. Evaluate randomized and observational campaign cases using methods appropriate to each design.
5. Present descriptive commercial performance through a Looker Studio dashboard.
6. Translate analytical findings into a commercial decision log, experiment test plan, and sample-size scenarios.
7. Validate local data quality, selected business rules, and BigQuery assets through a lightweight monitoring framework.

The project is organized around one central commercial question:

**Does a promotion generate enough incremental contribution to justify its discount and operating cost, and how should the next test be designed?**

The analytical workflow distinguishes observed campaign performance from incremental impact. Higher order volume or voucher redemption does not automatically establish that a campaign generated additional economic value.

---

## 2. Project Structure

```text
Prototype/
│
├── 01_data_generation_economics/
│   ├── config/
│   │   └── 1. config.yaml
│   ├── scripts/
│   │   ├── 2. economics_check.py
│   │   ├── 3. economics_sim.py
│   │   ├── 4. calibrate_design.py
│   │   └── 5. main_data_generator.py
│   └── outputs/
│       ├── main_data_generator_out_development/
│       ├── calibration_out/
│       └── economics_check_out/
│
├── 02_data_engineering_bigquery/
│   ├── scripts/
│   │   ├── 1. create_tables_bigquery.py
│   │   ├── 2. convert_staging_tables.py
│   │   ├── 3. normalize_int64_csv.py
│   │   ├── 4. normalize_monthly_budget.py
│   │   └── 5. load_csv_to_bigquery.py
│   └── sql/
│       └── 00_schema/
│           └── schema.sql
│
├── 03_campaign_analytics/
│   ├── inputs/
│   ├── scripts/
│   │   ├── 1. payday_interaction_analysis.py
│   │   ├── 2. vip_propensity.py
│   │   ├── 3. vip_matching_balance.py
│   │   ├── 4. vip_att_analysis.py
│   │   ├── 5. vip_att_cluster_inference.py
│   │   ├── 6. vip_att_ipw.py
│   │   ├── 7. vip_att_aipw.py
│   │   ├── 8. vip_aipw_sensitivity.py
│   │   └── 9. vip_aipw_support_sensitivity.py
│   └── outputs/
│
├── 04_bi_dashboard/
│   ├── Looker Studio dashboard export
│   └── supporting report
│
├── 05_commercial/
│   ├── archive/
│   ├── outputs/
│   └── scripts/
│       └── commercial_analysis.py
│
├── 06_automation_monitoring/
│   ├── config/
│   │   └── monitoring.yaml
│   ├── scripts/
│   │   ├── checks.py
│   │   ├── bigquery_checks.py
│   │   ├── reporting.py
│   │   └── run_monitoring.py
│   ├── outputs/
│   │   ├── latest/
│   │   └── history/
│   └── logs/
│
├── docs/
│   ├── methodology.md
│   ├── limitations.md
│   ├── runbook.md
│   └── technical_documentation.md
│
├── requirements.txt
├── setup_env.ps1
├── settings.json
├── .gitignore
└── README.md
```

Generated CSVs, analytical outputs, monitoring reports, and execution logs are stored under their respective workstream directories.

The consolidated Commercial entry point is:

`05_commercial/scripts/commercial_analysis.py`

Archived scripts are retained for reference and are not the primary execution entry point.

---

## 3. Project Workstreams

| Workstream | Purpose | Main Deliverables |
|---|---|---|
| 01 — Data Generation & Economics | Calibrate campaign assumptions, simulate unit economics, and generate synthetic data | Configuration, calibration outputs, economics checks, generated CSVs, QA reports |
| 02 — Data Engineering & BigQuery | Prepare source files, define schemas, and load warehouse assets | Python preparation/loading scripts, BigQuery staging tables, analytics assets, schema SQL |
| 03 — Campaign Analytics | Evaluate campaign outcomes using methods appropriate to each experimental design | Payday ITT analysis, VIP propensity analysis, matching, IPW, AIPW, sensitivity outputs |
| 04 — BI Dashboard | Communicate descriptive campaign and commercial performance | Four-page Looker Studio dashboard and supporting report |
| 05 — Commercial Decision Support | Translate analytical findings into decision records and future experiment design | Commercial decision log, Payday test plan, sample-size sensitivity |
| 06 — Automation & Monitoring | Validate local data assets, business rules, BigQuery objects, and execution outputs | Monitoring configuration, local and BigQuery checks, JSON/CSV/HTML reports, execution logs |

### 3.1. Data Generation & Economics

Synthetic data generation is driven by configurable assumptions, including:

- Customer characteristics and geographic distribution.
- Campaign mechanics and assignment design.
- Treatment and control allocation.
- Campaign exposure and voucher redemption.
- Order-level economic attributes.
- Contribution margin and promotion-related costs.

The workstream includes calibration and validation utilities to assess the consistency of simulated commercial assumptions.

The generator supports development and main profiles. The development profile is used for the current local validation workflow.

### 3.2. Data Engineering & BigQuery

The data engineering workflow prepares source CSV files, applies explicit schemas, creates and loads staging tables, and supports analytical data assets in BigQuery.

#### Verified BigQuery footprint

| Asset type | Count | Status |
|---|---:|---|
| Staging tables | 9 | Verified |
| Analytics base tables | 4 | Verified |
| Analytical views | 3 | Verified |
| Staging rows | Approximately 1.74 million | Previously recorded warehouse footprint |
| Analytics base-table rows | 54,563 | Directly queried and verified |

The four analytics base tables are:

| Table | Grain | Verified rows |
|---|---|---:|
| `dim_campaign` | One row per campaign | 2 |
| `fact_campaign_performance` | One row per customer-campaign record | 3,976 |
| `fact_order_economics` | One row per order | 50,577 |
| `fact_promotion_budget` | One row per month | 8 |
| **Total** | Different grains | **54,563** |

The total is the sum of rows across four tables with different grains. It does not represent unique customers or unique business entities.

The three analytical views are:

- `vw_campaign_performance_dashboard`
- `vw_campaign_economics_dashboard`
- `vw_campaign_regional_dashboard`

#### Selected staging-to-analytics reconciliation

| Staging table | Staging rows | Corresponding analytics table | Analytics rows |
|---|---:|---|---:|
| `stg_campaigns` | 2 | `dim_campaign` | 2 |
| `stg_campaign_assignments` | 3,976 | `fact_campaign_performance` | 3,976 |
| `stg_campaign_outcomes` | 3,976 | `fact_campaign_performance` | 3,976 |
| `stg_monthly_promotion_budget` | 8 | `fact_promotion_budget` | 8 |

These checks confirm matching row counts for the listed datasets. They do not establish complete field-level equality or prove every transformation.

**Warehouse implementation boundary:** The four analytics tables and three views have been verified as existing BigQuery assets. However, their creation and transformation logic was not located in the reviewed project `.py` and `.sql` files. Their existence and current structures are verified, but complete source-code lineage and clean-room recreation have not yet been established.

The reviewed staging schema definitions use explicit field types and `NULLABLE` modes. In particular, assignment indicators are represented using Boolean fields in BigQuery, while source CSV files use a 1/0 convention.

The transaction-level fact table does not independently contain every customer-level campaign outcome required for incrementality analysis. Campaign impact should therefore be evaluated using the appropriate campaign assignment and outcome data rather than relying solely on transaction-level aggregates.

### 3.3. Campaign Analytics

Two simulated campaign cases are evaluated using different analytical approaches.

**Payday — randomized campaign**

- Stratified treatment-control assignment.
- Intention-to-Treat (ITT) estimation.
- Confidence intervals for customer-level outcomes.
- Segment-level treatment interaction.
- Net contribution analysis.

**VIP — observational targeted campaign**

- Propensity-score analysis.
- Common-support assessment.
- Matching.
- Inverse Probability Weighting (IPW).
- Augmented Inverse Probability Weighting (AIPW).
- Sensitivity analysis.

The analytical approach is selected according to the campaign assignment design rather than applying one estimator indiscriminately.

### 3.4. BI Dashboard

The Looker Studio dashboard contains four analytical pages:

1. Executive Overview.
2. Campaign Performance.
3. Customer Segment Analysis.
4. Geographic Analysis.

The dashboard is designed for descriptive performance monitoring and commercial communication.

Observed performance metrics are not interpreted as incremental causal effects.

### 3.5. Commercial Decision Support

The consolidated commercial analysis script provides three menu options:

| Option | Function |
|---:|---|
| 1 | Create Commercial Decision Log |
| 2 | Create Payday Test Plan |
| 3 | Calculate Payday Sample Size |
| 0 | Exit |

The outputs translate analytical findings into structured decision records, future experiment requirements, and sample-size planning scenarios.

The module is designed to connect statistical evidence with commercial questions such as incremental contribution, promotion efficiency, customer response, and experiment feasibility.

### 3.6. Automation & Monitoring

The monitoring framework provides a lightweight validation layer across local data assets and selected BigQuery objects.

**Local monitoring includes:**

- Required and optional CSV file existence.
- CSV readability and configured row-count conditions.
- Expected column validation.
- Primary-key null and duplicate checks where configured.
- Selected relationship and business-rule checks.
- Treatment-control assignment reconciliation.
- Checks for mutually exclusive and exhaustive assignment groups among eligible records.
- Required pipeline artifact checks.

**BigQuery monitoring includes:**

- Dataset accessibility.
- Required staging table presence and configured count conditions.
- Required analytics table existence and non-empty checks.
- Analytics view existence and selected query-execution checks.

The monitoring framework classifies results into:

- `PASS`
- `WARNING`
- `FAIL`

It generates JSON, CSV, and HTML reports, maintains execution history, and records execution logs.

#### Monitoring modes

| Mode | Scope |
|---|---|
| `local` | Local data and business-rule validation |
| `bigquery` | BigQuery dataset, table, and view checks |
| `all` | Combined local and BigQuery monitoring |

The latest recorded end-to-end validation completed successfully:

<badge color="success">34 PASS · 0 WARNING · 0 FAIL</badge>

| Scope | PASS | WARNING | FAIL |
|---|---:|---:|---:|
| Local | 21 | 0 | 0 |
| BigQuery | 13 | 0 | 0 |
| Combined | 34 | 0 | 0 |

The latest recorded combined execution took approximately 9.1 seconds.

This is an execution-time validation result for the current synthetic development environment, not a guarantee of future pipeline health, complete data correctness, or clean-room reproducibility.

**Operational boundary:** The checks are executed automatically by the monitoring scripts after manual invocation. The framework does not currently include scheduled execution, automated alert delivery, CI/CD, or full pipeline orchestration.

---

## 4. Selected Analytical Results

### 4.1. Payday — Simulated Randomized Campaign

The synthetic Payday case contains 3,480 assigned customers:

| Metric | Value |
|---|---:|
| Assigned customers | 3,480 |
| Treatment | 2,784 |
| Control | 696 |
| Exposed customers | 1,833 |
| Redeemed customers | 609 |
| Observed orders | 2,131 |

Assignment was stratified by city and observed customer segment.

**Primary results**

- Stratified ITT estimate for orders per customer: **+0.0746 orders/customer** (95% CI: **+0.0073 to +0.1418**).
- Estimated ITT net contribution: **−64.25 VND/customer** (95% CI: **−551.06 to +422.55**).
- Segment interaction: **p = 0.185**.

The order outcome is positive in this simulation, but the net contribution confidence interval includes zero. The result therefore does **not** establish positive incremental profitability.

There is also insufficient evidence of heterogeneous treatment effects across the evaluated customer segments.

These are results from a synthetic randomized experiment, not observed Ahamove campaign results.

### 4.2. VIP — Simulated Observational Targeted Campaign

The VIP case is observational and targeted rather than randomized. Treatment and control customers differ in pre-treatment characteristics, including order frequency and recency.

| Metric | Value |
|---|---:|
| Assigned customers | 496 |
| Treatment | 263 |
| Control | 233 |
| Treated customers in common support | 243 |
| Matched treated customers | 237 |

**AIPW results on common support**

- Estimated order ATT: **−0.1131 orders/customer** (95% CI: **−0.3781 to +0.1362**).
- Estimated discount difference: **+1,012.35 VND/customer** (95% CI: **+827.16 to +1,185.19**).
- Estimated net contribution difference: **−1,973.68 VND/customer** (95% CI: **−4,215.48 to +120.58**).

Matching, IPW, and AIPW are alternative estimators applied to related data, not independent replications.

The VIP analysis is vulnerable to unmeasured confounding and must not be presented as definitive causal proof.

### 4.3. Sample-Size Planning

The Payday sample-size tool uses the generated campaign outcome distribution to calculate approximate two-arm sample-size requirements across candidate minimum detectable effects.

**Planning assumptions**

| Parameter | Value |
|---|---:|
| Two-sided significance level | 0.05 |
| Statistical power | 0.80 |
| Allocation | Equal treatment/control |
| Attrition allowance | 5% |
| MDE scenarios | 375, 500, 625 VND |

**Reference scenarios**

| MDE (VND) | Required sample per arm | Total |
|---:|---:|---:|
| 375 | 5,185 | 10,370 |
| 500 | 2,917 | 5,834 |
| 625 | 1,867 | 3,734 |

These are approximate planning estimates based on the current development dataset's pooled standard deviation and the stated assumptions.

The 5% attrition allowance represents unusable or missing outcome records, not customers with zero activity.

The assumptions should be revisited for the actual randomization unit, stratification, outcome distribution, and operational constraints before designing a live experiment.

---

## 5. Technology

| Area | Technologies |
|---|---|
| Programming | Python |
| Data processing | pandas, NumPy |
| Configuration | YAML, PyYAML |
| Data warehouse | Google BigQuery |
| BI and reporting | Looker Studio |
| Statistical analysis | Python-based statistical and causal inference workflows |
| Automation and monitoring | Python, logging, JSON, CSV, HTML |
| Local environment | Windows PowerShell, Python virtual environment |

BigQuery-related scripts require the Google Cloud BigQuery client library and valid Google Cloud authentication/configuration.

The monitoring framework also uses the BigQuery client library to perform cloud-side checks.

### Install dependencies

From the project root:

```powershell
python -m pip install -r .\requirements.txt
```

If the optional BigQuery and monitoring dependencies are not included in the base requirements file, install them separately:

```powershell
python -m pip install pandas pyyaml google-cloud-bigquery
```

Google Cloud authentication and permissions must be configured separately.

---

## 6. Quick Start

See [`docs/runbook.md`](docs/runbook.md) for the detailed setup instructions, execution sequence, and operational notes.

### 6.1. Set up the local environment

On Windows PowerShell, from the project root:

```powershell
.\setup_env.ps1
```

If the environment is already created:

```powershell
.\.venv\Scripts\Activate.ps1

python --version

python -m pip install -r .\requirements.txt
```

### 6.2. Run Commercial Decision Support

```powershell
python .\05_commercial\scripts\commercial_analysis.py
```

Choose `0` to exit without regenerating outputs.

The menu options create or recalculate commercial CSV deliverables. Review existing outputs and back them up before selecting options that may overwrite them.

### 6.3. Run Automation & Monitoring

Run local validation:

```powershell
python .\06_automation_monitoring\scripts\run_monitoring.py --mode local
```

Run BigQuery validation:

```powershell
python .\06_automation_monitoring\scripts\run_monitoring.py --mode bigquery
```

Run both monitoring layers:

```powershell
python .\06_automation_monitoring\scripts\run_monitoring.py --mode all
```

Monitoring reports are written to:

```text
06_automation_monitoring/outputs/latest/
```

Execution history is maintained under:

```text
06_automation_monitoring/outputs/history/
```

Logs are written under:

```text
06_automation_monitoring/logs/
```

The monitoring framework is read-only with respect to source data and existing BigQuery assets. It does not automatically regenerate synthetic data, modify source CSVs, or create warehouse tables.

**Note:** The quick-start commands do not represent a complete clean-room execution of every project workstream. Follow the runbook for the current execution dependencies and cloud setup requirements.

---

## 7. Documentation Guide

| Document | Purpose |
|---|---|
| [`docs/technical_documentation.md`](docs/technical_documentation.md) | System architecture, data dictionary, warehouse assets, analytical methodology, monitoring, and technical boundaries |
| [`docs/methodology.md`](docs/methodology.md) | Detailed data-generation and analytical methodology |
| [`docs/limitations.md`](docs/limitations.md) | Synthetic data assumptions, causal inference limitations, economic constraints, and implementation boundaries |
| [`docs/runbook.md`](docs/runbook.md) | Environment setup, execution commands, workflow sequence, and operational instructions |

The README provides a project overview and quick-start guide. The technical documentation is the primary reference for implementation details and verified warehouse characteristics.

---

## 8. Interpretation and Responsible Use

The following distinctions are important when interpreting SwiftGo:

- All customer, order, and campaign data in this portfolio are synthetic.
- Descriptive campaign totals are not incremental effects.
- Randomized ITT estimates are specific to the simulated assignment and outcome-generating assumptions.
- VIP estimates are observational and rely on measured covariates and overlap assumptions.
- Matching, IPW, and AIPW results are not independent replications.
- The dashboard is descriptive and should not be used to claim causal impact.
- Sample-size calculations are planning approximations.
- Monitoring `PASS` results indicate that configured checks passed at execution time; they do not establish complete data correctness or guarantee future pipeline reliability.
- Matching staging and analytics row counts do not establish complete field-level data lineage.
- The existence of BigQuery analytics assets does not, by itself, establish that their creation process can be reproduced from the reviewed source files.
- No confidential company data, credentials, or personally identifiable information should be committed to this repository.

---

## 9. Current Project Status

The project includes six completed workstreams:

1. Data Generation & Economics.
2. Data Engineering & BigQuery.
3. Campaign Analytics & Incrementality.
4. BI Dashboard.
5. Commercial Decision Support.
6. Automation & Monitoring.

Completed deliverables include:

- Synthetic data generation and economics validation utilities.
- BigQuery staging schemas, loading scripts, and verified warehouse assets.
- Randomized and observational campaign analyses.
- A four-page Looker Studio dashboard.
- Commercial decision-support outputs and sample-size scenarios.
- Local and BigQuery monitoring checks.
- JSON, CSV, and HTML monitoring reports and execution logs.
- Project documentation, including technical documentation, methodology, limitations, and runbook.

The latest combined monitoring execution completed with:

- **34 checks passed**
- **0 warnings**
- **0 failures**

The project has been validated within its current configured development environment.

The following capabilities remain outside the current implementation or have not yet been fully verified:

| Capability | Status |
|---|---|
| Scheduled monitoring | Not implemented |
| Automated alerts | Not implemented |
| CI/CD integration | Not implemented |
| Full end-to-end orchestration | Not implemented |
| Complete analytics-layer source-code lineage | Not yet verified |
| Complete field-level source-to-target reconciliation | Not yet verified |
| Clean-room reproducibility | Not yet verified |
| Production deployment | Not implemented |

Before claiming full reproducibility, the complete workflow should be validated from a clean environment, including data regeneration, BigQuery setup and loading, cloud authentication, analytics-layer recreation, and dataset lifecycle management.

Potential future enhancements include scheduled monitoring, alert notifications, CI/CD integration, broader pipeline-level data-quality checks, and fully reproducible warehouse transformations. These are outside the current implementation.

---

## 10. Disclaimer

SwiftGo is an independently developed synthetic-data portfolio prototype created for demonstration and learning.

It is not affiliated with, endorsed by, or representative of Ahamove.

All customers, orders, campaigns, budgets, analytical results, and business metrics are simulated. They must not be interpreted as actual Ahamove business performance or as recommendations based on Ahamove's internal operations.
