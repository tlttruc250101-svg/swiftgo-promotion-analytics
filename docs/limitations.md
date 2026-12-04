# SwiftGo — Limitations and Interpretation Guardrails

## 1. Synthetic Data

SwiftGo is built entirely from generated data. Customer attributes, order behaviour, campaign assignment, exposure, redemption, contribution, and campaign outcomes are simulated. The project demonstrates an analytical workflow; it does not establish how Ahamove or any real delivery platform performs.

The assumptions and data-generating process influence the observed patterns and estimated effects. A statistically significant result in a synthetic experiment is evidence that the simulated design and analysis behave as configured—not evidence of real-world business impact.

All reported figures, effect estimates, confidence intervals, and commercial recommendations should therefore be interpreted within the context of the simulation.

## 2. Payday: Randomized Design Does Not Remove Simulation Limitations

The Payday case uses a simulated stratified randomized assignment. Its ITT estimate is valid for the generated experiment under the specified assignment and data-generation assumptions, but external validity is unknown.

The simulated order ITT is positive, while the net contribution ITT is close to zero and statistically inconclusive. It would be incorrect to conclude that the promotion is profitable based on the order uplift alone.

The approximately 80/20 treatment-control allocation, exposure, redemption, and response mechanisms are design assumptions. They should be recalibrated using actual operational constraints before applying the design elsewhere.

The confidence interval quantifies sampling uncertainty under the simulated experiment; it does not account for uncertainty about whether the simulation assumptions represent a real business environment.

## 3. VIP: Observational Selection and Unmeasured Confounding

VIP is a targeted observational campaign, not a randomized experiment. Treated customers differ from controls on pre-treatment characteristics. Propensity score methods can adjust only for measured covariates included and appropriately modelled.

Potential unmeasured confounders—such as unrecorded customer intent, relationship-management prioritization, channel contact, or other targeting signals—may remain. Common-support trimming changes the target population: estimates apply to the treated customers retained within overlap, not automatically to all VIP-targeted customers.

Matching, IPW, and AIPW use the same observational data and related assumptions. Agreement across them is a sensitivity signal, not independent causal confirmation. AIPW's double-robust property does not protect against unmeasured confounding or violations of overlap.

The estimated effects should be interpreted as adjusted observational associations under the modelling assumptions, not definitive causal proof.

## 4. Outcome and Data-Model Boundaries

The order transaction fact does not represent every incremental campaign order in the generated campaign outcome process. Campaign outcome analysis should use the appropriate campaign-level assignment/outcome data. Do not reconstruct incremental campaign effects by counting only rows in the order fact.

Observed campaign totals are not incremental effects. Exposure and redemption are post-assignment behaviours and should not be used to replace the assigned-group ITT comparison.

The project contains generated ground-truth artefacts for validation. Ground truth is available because the data are simulated; it would not be observable in a real business deployment.

The analytics tables and dashboard views are designed for specific reporting purposes. Their aggregation levels and available fields should be checked before combining them with other datasets or using them for causal analysis.

## 5. Economics Assumptions

Contribution margins, fees, commissions, fulfillment costs, payment/support costs, and discount costs are illustrative configured assumptions. Results are sensitive to these inputs.

The model may not capture all real-world costs, including fixed overhead, fraud, operational capacity constraints, customer support variation, long-term retention effects, cross-campaign interference, or changes in merchant/driver behaviour.

The simulated net contribution metric should not be treated as a complete measure of company-level profitability. Validate unit economics with Finance and Operations before using them for a live decision.

## 6. Sample-Size Approximations

The sample-size tool uses a pooled standard deviation and an approximate two-arm formula. The calculation may not fully reflect stratified randomization, clustered assignment, repeated measures, unequal variance, baseline covariate adjustment, or noncompliance.

The attrition assumption is for missing or unusable outcomes, not zero-activity customers. Keep zero outcomes in the analysis population when they are valid observations.

The resulting sample sizes are planning approximations. Actual experiment design should consider the randomization unit, treatment allocation, outcome variance, minimum detectable effect, operational capacity, and expected data quality.

## 7. BigQuery and Dashboard Limitations

The recorded BigQuery setup is a sandbox development environment with a finite table TTL. Dataset names, region, project ID, IAM permissions, billing, credentials, and client-library versions are environment-specific.

The Looker Studio dashboard is descriptive. Unless an explicit experimental estimator and uncertainty interval are displayed, dashboard comparisons should not be interpreted as causal effects.

Cloud resources may expire under the configured TTL. A rerun may need to recreate datasets/tables and reload data.

The current BigQuery setup demonstrates a working development workflow, not a production-grade warehouse architecture. Cost management, access governance, orchestration, backup, and long-term data retention require additional design before production use.

## 8. Automation and Monitoring Limitations

The monitoring framework provides configured local data checks and BigQuery asset validation. The latest combined execution completed with 34 checks passed, 0 warnings, and 0 failures.

This result confirms that the configured checks passed against the current development environment at the time of execution. It does not prove that every data transformation, analytical assumption, or business result is correct.

Specific limitations include:

- Monitoring is manually triggered through the Python entry point; scheduled execution is not currently implemented.
- No automated email, messaging, or incident alerting is configured.
- No CI/CD integration or deployment pipeline is included.
- Local checks cover configured CSV files, schema expectations, row counts, primary keys, and selected assignment reconciliation rules. They do not validate every possible data-quality issue.
- BigQuery checks validate dataset accessibility, selected table and view existence, non-empty tables, and view query execution. They do not comprehensively validate every table's business logic, metric definitions, or source-to-target reconciliation.
- A successful view query does not guarantee that the resulting metric is analytically appropriate for every business question.
- Monitoring reports describe the checks executed in a particular run. They do not guarantee future availability or pipeline reliability.

The framework is a lightweight portfolio-level monitoring implementation, not a production observability or orchestration platform.

## 9. Reproducibility and Operational Readiness

The current project includes generated outputs, analytical scripts, BigQuery assets, commercial tools, and a monitoring framework. The Commercial menu has been smoke-tested, and local plus BigQuery monitoring has passed in the current configured environment.

This is not the same as a clean-room end-to-end reproducibility test.

Before presenting the project as fully reproducible, run the pipeline from a fresh environment, validate all script entry points and BigQuery dependencies, confirm that output files are generated deterministically where intended, and verify the cloud setup and dataset lifecycle.

The current project does not include a fully automated orchestration process that regenerates all datasets, rebuilds all warehouse assets, reruns every analytical workflow, and refreshes the dashboard in one operation.

Do not commit service-account keys, access tokens, passwords, private datasets, or other credentials.

## 10. Recommended Wording for a Portfolio or Interview

Prefer:

- "I built a synthetic campaign analytics prototype to demonstrate promotion economics, incrementality analysis, and commercial decision support."
- "In the simulated randomized Payday case, the estimated ITT was..."
- "The VIP analysis is observational; adjusted estimates remained uncertain..."
- "The dashboard summarizes observed performance, while incremental impact is evaluated separately."
- "I implemented a lightweight monitoring framework covering local data validation, business reconciliation, and BigQuery asset checks."
- "The combined monitoring run passed 34 configured checks in the development environment."

Avoid:

- "Ahamove's campaign increased orders/profit by..."
- "The VIP campaign caused a decline..."
- "The dashboard proves incremental ROI..."
- "The analysis guarantees the same effect in production."
- "The monitoring framework guarantees data correctness."
- "The project is fully production-ready or fully reproducible."