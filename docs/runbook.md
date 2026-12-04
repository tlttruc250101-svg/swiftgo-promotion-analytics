# SwiftGo — Runbook

## 1. Scope

This runbook describes the local Windows workflow and the intended execution order of the SwiftGo workstreams. It distinguishes local Python execution from cloud-dependent BigQuery steps.

The project includes six workstreams:

1. Data Generation and Economics.
2. BigQuery Data Engineering.
3. Campaign Analytics.
4. BI Dashboard.
5. Commercial Decision Support.
6. Automation and Monitoring.

The Commercial menu has been smoke-tested by launching it and exiting with option `0`. The Automation and Monitoring workflow has also been executed in `all` mode, combining local and BigQuery checks. These validations confirm the tested operations in the recorded development environment; they do not establish clean-room reproducibility or validate every possible pipeline scenario.

All datasets and analytical results are synthetic.

## 2. Environment

### 2.1 Requirements

The current `requirements.txt` lists:

- `pyyaml`
- `numpy`
- `pandas`

The BigQuery workflow and monitoring checks also require Google Cloud libraries. The documented development environment has the following packages installed:

- `google-cloud-bigquery`

Install the relevant additional dependency into the active virtual environment before running cloud-dependent scripts:

```powershell
python -m pip install google-cloud-bigquery
```

If a script reports another missing package, inspect its imports and install the required dependency into the active `.venv`. Update `requirements.txt` only after confirming that the package is a project dependency.

### 2.2 Setup on Windows PowerShell

Open PowerShell in the project root:

```powershell
.\setup_env.ps1
```

If the environment already exists:

```powershell
.\.venv\Scripts\Activate.ps1
python --version
python -m pip install -r .\requirements.txt
```

If PowerShell blocks activation, use the interpreter directly:

```powershell
& ".\.venv\Scripts\python.exe" --version
& ".\.venv\Scripts\python.exe" -m pip install -r ".\requirements.txt"
```

Confirm that commands are being executed from the project root:

```powershell
Get-Location
```

### 2.3 BigQuery Authentication

BigQuery operations require an authorized Google Cloud identity, suitable IAM permissions, API enablement, and an appropriate billing configuration.

One possible local authentication method is:

```powershell
gcloud auth application-default login
```

Use this only if Google Cloud CLI is installed and the authentication method is approved for the environment.

Never place service-account secrets or access tokens in source control.

## 3. Recommended Execution Sequence

Run each stage only after reviewing its configuration and expected outputs. Scripts may overwrite existing files or cloud tables.

### Stage 1 — Data Generation and Economics

Scripts:

- `01_data_generation_economics/scripts/calibrate_design.py`
- `01_data_generation_economics/scripts/economics_check.py`
- `01_data_generation_economics/scripts/economics_sim.py`
- `01_data_generation_economics/scripts/main_data_generator.py`

Review `01_data_generation_economics/config/config.yaml` before execution.

The generated development data used by downstream analysis is under:

`01_data_generation_economics/outputs/main_data_generator_out_development/`

This folder contains generated source CSVs, QA reports, schema/header audit outputs, and ground-truth files.

Preserve the current outputs if you need to compare a new run with the recorded analysis.

Example invocation:

```powershell
python .\01_data_generation_economics\scripts\economics_check.py
```

For the other scripts, inspect their entry points, configuration, prompts, and expected side effects before running. Not all scripts necessarily use the same arguments or execution order.

Do not assume that running one script automatically executes the entire data-generation and economics workflow.

### Stage 2 — BigQuery Data Engineering

Scripts:

- `02_data_engineering_bigquery/scripts/normalize_int64_csv.py`
- `02_data_engineering_bigquery/scripts/normalize_monthly_budget.py`
- `02_data_engineering_bigquery/scripts/convert_staging_tables.py`
- `02_data_engineering_bigquery/scripts/create_tables_bigquery.py`
- `02_data_engineering_bigquery/scripts/load_csv_to_bigquery.py`

Schema:

`02_data_engineering_bigquery/sql/00_schema/schema.sql`

The recorded development environment used:

- GCP project: `thanh-truc-1`
- Staging dataset: `swiftgo_dev`
- Analytics dataset: `swiftgo_analytics`
- Location: `asia-southeast1`
- Sandbox configuration with a 60-day table TTL

These are historical project settings, not credentials or universal defaults.

Before running BigQuery scripts:

1. Confirm the target GCP project and dataset names.
2. Confirm billing, IAM permissions, API enablement, and dataset location.
3. Authenticate using an approved Google Cloud method.
4. Confirm the required BigQuery Python client dependency is installed.
5. Review each script's configuration, table schema, and overwrite behaviour.
6. Never place service-account secrets in source control.

The exact execution order should follow the script logic and dependencies in the current environment. Review normalization and staging-conversion requirements before table creation and loading.

Do not run table-creation or load scripts against a production project without explicit review.

The recorded development warehouse contains:

- Nine staging tables.
- Four analytics tables.
- Three dashboard views.

The data engineering workflow is cloud-dependent. Its results are not necessarily represented as local output files.

### Stage 3 — Campaign Analytics

Input files are under:

`03_campaign_analytics/inputs/`

Key inputs:

- `payday_interaction_analysis.csv`
- `vip_campaign_outcomes.csv`
- `vip_propensity_input.csv`

Outputs are under:

`03_campaign_analytics/outputs/`

#### VIP workflow

The VIP workflow includes dependencies between propensity estimation, matching, ATT analysis, and cluster inference.

Run the scripts in this order for that pipeline:

1. `vip_propensity.py`
2. `vip_matching_balance.py`
3. `vip_att_analysis.py`
4. `vip_att_cluster_inference.py`

The additional IPW/AIPW and sensitivity scripts are separate analysis paths:

- `vip_att_ipw.py`
- `vip_att_aipw.py`
- `vip_aipw_sensitivity.py`
- `vip_aipw_support_sensitivity.py`

These are alternative estimators or sensitivity analyses applied to the same observational case, not independent experimental replications.

#### Payday workflow

Run the Payday analysis separately:

```powershell
python .\03_campaign_analytics\scripts\payday_interaction_analysis.py
```

Before rerunning any analysis, preserve or back up existing outputs if you need to retain the current portfolio results.

### Stage 4 — BI Dashboard

The `04_bi_dashboard/` folder contains the exported dashboard PDF and supporting DOCX report.

The dashboard itself is hosted in Looker Studio. Opening or refreshing the live report may require access to the relevant Google account and connected data sources.

The local PDF is a static export and does not refresh automatically.

When updating the dashboard:

1. Confirm that the relevant BigQuery analytics tables and views are available.
2. Review the Looker Studio data-source connection.
3. Refresh the report.
4. Check KPI definitions, filters, date ranges, and aggregation grain.
5. Reconcile displayed totals with the intended source tables or views.
6. Export an updated PDF if a new static deliverable is required.

The dashboard is primarily descriptive. Observed campaign performance should not be interpreted as incremental treatment impact without the corresponding experimental or observational analysis.

### Stage 5 — Commercial Tools

Launch the consolidated menu:

```powershell
python .\05_commercial\scripts\commercial_analysis.py
```

Menu:

1. Create Commercial Decision Log.
2. Create Payday Test Plan.
3. Calculate Payday Sample Size.
0. Exit.

Option `0` exits without running a generation function.

Options 1–3 may overwrite the corresponding CSV files in:

`05_commercial/outputs/`

Review or back up the current files before selecting them.

The sample-size calculation uses the development Payday outcome distribution and documented planning assumptions. It is an approximate planning tool, not a production experiment-sizing service.

The archived `05_commercial/archive/create_decision_log.py` is retained for historical reference. Use the consolidated `commercial_analysis.py` menu as the current entry point.

### Stage 6 — Automation and Monitoring

The monitoring framework is located under:

`06_automation_monitoring/`

Structure:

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

The configuration file is:

`06_automation_monitoring/config/monitoring.yaml`

Review the configured data paths, expected files, required columns, row-count rules, BigQuery project, datasets, and expected warehouse objects before execution.

#### 6.1 Local Monitoring

Run local checks only:

```powershell
python .\06_automation_monitoring\scripts\run_monitoring.py --mode local
```

This mode validates configured local data assets and business rules, including:

- Required and optional CSV file availability.
- CSV readability and expected columns.
- Minimum row counts.
- Configured key completeness and uniqueness.
- Treatment/control assignment reconciliation.
- Selected cross-field and business-rule checks.

Local mode does not require BigQuery access.

#### 6.2 BigQuery Monitoring

Run BigQuery checks only:

```powershell
python .\06_automation_monitoring\scripts\run_monitoring.py --mode bigquery
```

This mode checks configured BigQuery assets, including:

- Dataset accessibility.
- Required staging table availability.
- Required analytics table availability and non-empty status.
- Dashboard view availability and query execution.

A valid Google Cloud authentication context and appropriate permissions are required.

#### 6.3 Combined Monitoring

Run both local and BigQuery checks:

```powershell
python .\06_automation_monitoring\scripts\run_monitoring.py --mode all
```

This is the recommended final monitoring command when both local files and cloud resources are available.

The recorded development execution returned:

| Status | Checks |
|---|---:|
| PASS | 34 |
| WARNING | 0 |
| FAIL | 0 |
| **Total** | **34** |

These figures describe the recorded execution, not a guaranteed result for future runs or other environments.

#### 6.4 Monitoring Outputs

The latest reports are written under:

`06_automation_monitoring/outputs/latest/`

The framework generates:

- JSON monitoring report.
- CSV check-level report.
- HTML summary report.

Execution logs are written under:

`06_automation_monitoring/logs/`

Historical report snapshots are maintained under:

`06_automation_monitoring/outputs/history/`

Review the latest report and execution log after each run.

#### 6.5 Status Interpretation

| Status | Meaning | Recommended action |
|---|---|---|
| PASS | Configured check completed successfully | No action required for that check |
| WARNING | Check identified a non-blocking issue or condition requiring attention | Review the report and determine whether action is needed |
| FAIL | Check did not meet its configured requirement | Investigate before relying on the affected assets |

A PASS status confirms only that the configured check passed at execution time.

The monitoring framework is read-only with respect to source data and BigQuery assets. It does not regenerate data, rebuild warehouse tables, or automatically repair detected issues.

Monitoring is manually triggered. Scheduled execution, alert notifications, and CI/CD integration are outside the current implementation.

## 4. Output Locations

| Workstream | Output location |
|---|---|
| Data generation and economics | `01_data_generation_economics/outputs/` |
| BigQuery data engineering | BigQuery datasets `swiftgo_dev` and `swiftgo_analytics` |
| Campaign analytics | `03_campaign_analytics/outputs/` |
| BI dashboard | `04_bi_dashboard/` |
| Commercial decision support | `05_commercial/outputs/` |
| Monitoring latest reports | `06_automation_monitoring/outputs/latest/` |
| Monitoring historical reports | `06_automation_monitoring/outputs/history/` |
| Monitoring execution logs | `06_automation_monitoring/logs/` |

The BigQuery workstream creates or loads cloud tables; its results are not necessarily represented as local output files.

## 5. Validation Checklist

### 5.1 Data Generation and Data Engineering

After running the relevant scripts, verify:

- Expected input files exist and are non-empty.
- Output files have current timestamps and expected row counts.
- Key columns, data types, and table grain are preserved.
- Baseline orders with both `campaign_id` and `redemption_id` null are treated according to the data model.
- No partially populated campaign/redemption key pairs are introduced.
- BigQuery staging tables have expected schemas and row counts.
- Required analytics tables and views exist.
- Campaign-level incremental outcomes are not reconstructed solely from the order fact.

### 5.2 Campaign Analytics and Dashboard

Verify:

- The correct campaign population and assignment groups are used.
- Statistical estimates include uncertainty intervals.
- Results use the correct design label: randomized or observational.
- Exposure and redemption are not substituted for ITT outcomes.
- Observed campaign totals are distinguished from incremental effects.
- Dashboard totals reconcile to the intended source tables/views.
- Dashboard metric denominators and aggregation grain are correct.

### 5.3 Commercial Decision Support

Verify:

- Decision-log records distinguish observed metrics from estimated incremental effects.
- Test-plan assumptions and outcome definitions are documented.
- Sample-size calculations use the intended MDE, alpha, power, and attrition assumptions.
- Zero-order customers are retained as valid observations in ITT analysis.

### 5.4 Automation and Monitoring

After running monitoring, verify:

- The intended mode (`local`, `bigquery`, or `all`) was executed.
- The execution log identifies the selected mode.
- JSON, CSV, and HTML reports are generated in the latest output directory.
- The overall status and individual check results are reviewed.
- Warnings and failures are investigated rather than ignored.
- A monitoring PASS is not interpreted as proof of complete analytical correctness.

## 6. Troubleshooting

### 6.1 Python Interpreter Not Found

Use the virtual environment interpreter directly:

```powershell
& ".\.venv\Scripts\python.exe" --version
```

If necessary, reinstall the base requirements:

```powershell
& ".\.venv\Scripts\python.exe" -m pip install -r ".\requirements.txt"
```

### 6.2 Missing Python Package

Install the missing dependency into the active `.venv`:

```powershell
python -m pip install <package-name>
```

Confirm whether the dependency belongs in `requirements.txt` before documenting it as a project requirement.

### 6.3 BigQuery Authentication or Permission Error

Check:

- Active Google Cloud identity.
- Selected GCP project.
- IAM roles and dataset permissions.
- BigQuery API enablement.
- Billing configuration.
- Dataset location.
- Application Default Credentials.

Do not work around permission errors by embedding credentials in code.

### 6.4 BigQuery Dataset or Table Not Found

Check:

- Project ID and dataset names in the relevant scripts.
- Whether the required table-creation step has completed.
- Whether the correct staging and analytics datasets are being used.
- Whether the configured region matches the existing datasets.

Do not create or overwrite cloud resources without reviewing the target project and expected schema.

### 6.5 Monitoring Reports a Missing Local File

Check the configured file path in:

`06_automation_monitoring/config/monitoring.yaml`

The development data is expected under:

`01_data_generation_economics/outputs/main_data_generator_out_development/`

Confirm the file exists and that the configured relative or absolute path resolves correctly from the project root.

### 6.6 Monitoring Reports a BigQuery Failure

Check:

- Cloud authentication.
- Dataset access.
- Project and dataset configuration.
- Required staging and analytics objects.
- Whether the expected tables and views have been created and loaded.

Run local monitoring separately to distinguish local data issues from BigQuery access or warehouse-object issues:

```powershell
python .\06_automation_monitoring\scripts\run_monitoring.py --mode local
```

### 6.7 Output Appears in an Unexpected Folder

Run scripts from their documented project paths and check the `BASE_DIR`, `INPUT_DIR`, and `OUTPUT_DIR` definitions.

The Campaign Analytics and Commercial scripts have been normalized to resolve paths from their project folders.

### 6.8 Existing Outputs May Be Overwritten

Copy the relevant output folder before rerunning.

The project currently retains dated script backups for rollback. Do not remove them until the updated scripts and outputs have been validated.

## 7. Clean-up Policy

Python `__pycache__` folders are generated cache and can be recreated. They are not source deliverables.

Dated backup folders contain rollback copies and should only be removed after the updated scripts and outputs have been validated and the project owner explicitly approves cleanup.

Do not delete current portfolio outputs, monitoring reports, or historical execution logs before confirming that they are no longer needed for comparison or documentation.

Do not remove cloud datasets or tables as part of routine local clean-up. BigQuery resources should be reviewed and managed separately.