
"""
SwiftGo - CSV to BigQuery Loader
Version: 1.1

GCP Project : thanh-truc-1
BigQuery    : swiftgo_dev
Location    : asia-southeast1

Source:
    main_data_generator_out_development/

Destination:
    9 BigQuery staging tables (stg_*)

Important:
    - Explicit schema mapping
    - Header validation
    - Source/destination row reconciliation
    - WRITE_TRUNCATE for development reloads
    - Ground-truth data is never uploaded
"""

from pathlib import Path
import csv
import sys

from google.cloud import bigquery


# ============================================================
# 1. PROJECT CONFIGURATION
# ============================================================

PROJECT_ID = "thanh-truc-1"
DATASET_ID = "swiftgo_dev"
LOCATION = "asia-southeast1"

PROJECT_ROOT = Path(__file__).resolve().parent

SOURCE_DIR = (
    PROJECT_ROOT / "main_data_generator_out_development"
)

DATASET_REF = f"{PROJECT_ID}.{DATASET_ID}"


# ============================================================
# 2. CSV TO BIGQUERY TABLE MAPPING
# ============================================================

TABLE_CONFIG = {

    "customers.csv": {
        "table": "stg_customers",
        "schema": [
            ("customer_id", "STRING"),
            ("city", "STRING"),
            ("registration_date", "DATE"),
        ],
    },

    "orders.csv": {
        "table": "stg_orders",
        "schema": [
            ("order_id", "STRING"),
            ("customer_id", "STRING"),
            ("order_date", "DATE"),
            ("city", "STRING"),
            ("campaign_id", "STRING"),
            ("redemption_id", "STRING"),
            ("discount_vnd", "NUMERIC"),
            ("observed_segment", "STRING"),
            ("aov_vnd", "NUMERIC"),
            ("gross_merchandise_value_vnd", "NUMERIC"),
            ("delivery_fee_vnd", "NUMERIC"),
            ("merchant_commission_vnd", "NUMERIC"),
            ("fulfillment_cost_vnd", "NUMERIC"),
            ("payment_support_cost_vnd", "NUMERIC"),
            ("contribution_margin_vnd", "NUMERIC"),
            ("net_contribution_after_promo_vnd", "NUMERIC"),
        ],
    },

    "campaigns.csv": {
        "table": "stg_campaigns",
        "schema": [
            ("campaign_key", "STRING"),
            ("campaign_id", "STRING"),
            ("start_date", "DATE"),
            ("observation_end_date", "DATE"),
            ("followup_end_date", "DATE"),
            ("design", "STRING"),
            ("estimand", "STRING"),
            ("discount_vnd", "NUMERIC"),
            ("observation_window_days", "INT64"),
            ("followup_window_days", "INT64"),
        ],
    },

    "campaign_assignments.csv": {
        "table": "stg_campaign_assignments",
        "schema": [
            ("customer_id", "STRING"),
            ("campaign_id", "STRING"),
            ("eligible", "BOOL"),
            ("treatment", "BOOL"),
            ("control", "BOOL"),
            ("assignment_stratum", "STRING"),
            ("city", "STRING"),
            ("observed_segment", "STRING"),
            ("orders_90d", "INT64"),
            ("recency_days", "INT64"),
        ],
    },

    "campaign_outcomes.csv": {
        "table": "stg_campaign_outcomes",
        "schema": [
            ("customer_id", "STRING"),
            ("campaign_id", "STRING"),
            ("eligible", "BOOL"),
            ("treatment", "BOOL"),
            ("control", "BOOL"),
            ("assignment_stratum", "STRING"),
            ("city", "STRING"),
            ("observed_segment", "STRING"),
            ("orders_90d", "INT64"),
            ("recency_days", "INT64"),
            ("baseline_order_count", "INT64"),
            ("exposed", "BOOL"),
            ("redeemed", "BOOL"),
            ("observed_orders_in_window", "INT64"),
            ("discount_vnd", "NUMERIC"),
            ("discount_spend_vnd", "NUMERIC"),
            ("aov_vnd", "NUMERIC"),
            ("contribution_margin_per_order_vnd", "NUMERIC"),
            ("baseline_contribution_vnd", "NUMERIC"),
        ],
    },

    "voucher_redemptions.csv": {
        "table": "stg_voucher_redemptions",
        "schema": [
            ("redemption_id", "STRING"),
            ("order_id", "STRING"),
            ("customer_id", "STRING"),
            ("campaign_id", "STRING"),
            ("redemption_date", "DATE"),
            ("discount_vnd", "NUMERIC"),
        ],
    },

    "customer_daily_activity.csv": {
        "table": "stg_customer_daily_activity",
        "schema": [
            ("customer_id", "STRING"),
            ("activity_date", "DATE"),
            ("orders", "INT64"),
            ("active", "BOOL"),
        ],
    },

    "regions.csv": {
        "table": "stg_regions",
        "schema": [
            ("city", "STRING"),
            ("customer_weight", "NUMERIC"),
        ],
    },

    "monthly_promotion_budget.csv": {
        "table": "stg_monthly_promotion_budget",
        "schema": [
            ("month", "DATE"),
            ("synthetic_gmv_vnd", "NUMERIC"),
            ("promotion_spend_vnd", "NUMERIC"),
            ("redemption_count", "INT64"),
            ("cap_pct_of_gmv", "NUMERIC"),
            ("cap_vnd", "NUMERIC"),
            ("cap_utilization", "NUMERIC"),
            ("remaining_budget_vnd", "NUMERIC"),
            ("cap_status", "STRING"),
        ],
    },
}

# ============================================================
# 2.1. SELECTIVE LOAD PLAN
# ============================================================

# Only load the 7 tables that are currently empty.
# Existing stg_customers and stg_orders are intentionally excluded.

LOAD_PLAN = [
    ("monthly_promotion_budget_bq2.csv", "monthly_promotion_budget.csv"),
]

# ============================================================
# 3. BIGQUERY CLIENT
# ============================================================

def create_client():

    print("Connecting to BigQuery...")

    client = bigquery.Client(
        project=PROJECT_ID,
        location=LOCATION,
    )

    # Verify dataset exists and is accessible.
    dataset = client.get_dataset(DATASET_REF)

    if dataset.location != LOCATION:
        raise ValueError(
            f"Dataset location mismatch. "
            f"Expected={LOCATION}, actual={dataset.location}"
        )

    print(f"Project  : {PROJECT_ID}")
    print(f"Dataset  : {DATASET_REF}")
    print(f"Location : {dataset.location}")
    print("Connection: PASS")

    return client


# ============================================================
# 4. SCHEMA HELPER
# ============================================================

def build_schema(schema_definition):

    return [
        bigquery.SchemaField(
            name=column_name,
            field_type=data_type,
            mode="NULLABLE",
        )
        for column_name, data_type in schema_definition
    ]


# ============================================================
# 5. CSV INSPECTION
# ============================================================

def inspect_csv(file_path):

    with open(
        file_path,
        "r",
        encoding="utf-8-sig",
        newline="",
    ) as csv_file:

        reader = csv.reader(csv_file)

        header = next(reader, None)

        if header is None:
            raise ValueError(
                f"CSV is empty: {file_path.name}"
            )

        row_count = sum(1 for _ in reader)

    return header, row_count


# ============================================================
# 6. HEADER VALIDATION
# ============================================================

def validate_header(
    file_name,
    actual_header,
    expected_schema,
):

    expected_header = [
        column_name
        for column_name, _ in expected_schema
    ]

    if actual_header != expected_header:

        print(f"\nHEADER MISMATCH: {file_name}")
        print("Expected:", expected_header)
        print("Actual  :", actual_header)

        raise ValueError(
            f"Header validation failed: {file_name}"
        )

    return True


# ============================================================
# 7. LOAD ONE CSV
# ============================================================

def load_one_csv(
    client,
    source_file_name,
    config_key,
):

    config = TABLE_CONFIG[config_key]
    file_path = SOURCE_DIR / source_file_name

    table_id = (
        f"{PROJECT_ID}.{DATASET_ID}.{config['table']}"
    )

    if not file_path.exists():
        raise FileNotFoundError(
            f"Missing CSV: {file_path}"
        )

    print("\n" + "=" * 65)
    print(f"SOURCE FILE: {source_file_name}")
    print(f"SCHEMA CONFIG: {config_key}")
    print(f"TABLE: {table_id}")
    print("=" * 65)

    # 7.1 Inspect source CSV
    actual_header, source_row_count = inspect_csv(
        file_path
    )

    validate_header(
        source_file_name,
        actual_header,
        config["schema"],
    )

    print(f"Source rows: {source_row_count:,}")
    print("Header validation: PASS")

    # 7.2 Verify destination is still empty
    destination_before = client.get_table(table_id)

    if destination_before.num_rows != 0:
        raise RuntimeError(
            f"SAFETY STOP: {table_id} already contains "
            f"{destination_before.num_rows:,} rows."
        )

    # 7.3 Configure load job
    job_config = bigquery.LoadJobConfig(
        source_format=bigquery.SourceFormat.CSV,
        skip_leading_rows=1,
        schema=build_schema(config["schema"]),
        autodetect=False,

        # Never overwrite an existing table's data.
        write_disposition=(
            bigquery.WriteDisposition.WRITE_EMPTY
        ),

        create_disposition=(
            bigquery.CreateDisposition.CREATE_NEVER
        ),

        allow_quoted_newlines=True,
        max_bad_records=0,
        encoding="UTF-8",
    )

    # 7.4 Upload
    with open(file_path, "rb") as csv_file:

        load_job = client.load_table_from_file(
            csv_file,
            table_id,
            job_config=job_config,
            rewind=True,
        )

    load_job.result()

    # 7.5 Verify load job output
    job_output_rows = load_job.output_rows

    if job_output_rows != source_row_count:
        raise RuntimeError(
            f"Load job row mismatch for {source_file_name}: "
            f"source={source_row_count:,}, "
            f"job_output={job_output_rows:,}"
        )

    # 7.6 Verify actual destination row count
    count_query = f"""
        SELECT COUNT(*) AS row_count
        FROM `{table_id}`
    """

    query_result = list(
        client.query(count_query).result()
    )

    actual_loaded_rows = query_result[0]["row_count"]

    if actual_loaded_rows != source_row_count:
        raise RuntimeError(
            f"Destination row mismatch for {source_file_name}: "
            f"source={source_row_count:,}, "
            f"destination={actual_loaded_rows:,}"
        )

    print(f"Load job output: {job_output_rows:,}")
    print(f"Destination rows: {actual_loaded_rows:,}")
    print("Row reconciliation: PASS")
    print("Status: SUCCESS")

    return {
        "file": source_file_name,
        "table": config["table"],
        "source_rows": source_row_count,
        "loaded_rows": actual_loaded_rows,
        "status": "PASS",
    }

# ============================================================
# 8. MAIN
# ============================================================

def main():

    print("\n" + "#" * 65)
    print("SWIFTGO - BIGQUERY SELECTIVE DATA LOADER")
    print("#" * 65)

    if not SOURCE_DIR.exists():
        raise FileNotFoundError(
            f"Source directory not found: {SOURCE_DIR}"
        )

    print(f"\nSource directory: {SOURCE_DIR}")

    # --------------------------------------------------------
    # 8.1 Validate all 7 source files before loading
    # --------------------------------------------------------

    missing_files = [
        source_file
        for source_file, _ in LOAD_PLAN
        if not (SOURCE_DIR / source_file).exists()
    ]

    if missing_files:
        raise FileNotFoundError(
            f"Missing source files: {missing_files}"
        )

    print(f"Files selected for loading: {len(LOAD_PLAN)}")
    print("Existing customers/orders tables: SKIPPED")
    print("Ground-truth files: EXCLUDED")
    print("Header audit file: EXCLUDED")

    # --------------------------------------------------------
    # 8.2 Connect to BigQuery
    # --------------------------------------------------------

    client = create_client()

    # --------------------------------------------------------
    # 8.3 Preflight: verify all 7 destination tables are empty
    # --------------------------------------------------------

    print("\n" + "=" * 65)
    print("DESTINATION PREFLIGHT")
    print("=" * 65)

    for _, config_key in LOAD_PLAN:

        config = TABLE_CONFIG[config_key]

        table_id = (
            f"{PROJECT_ID}.{DATASET_ID}.{config['table']}"
        )

        destination = client.get_table(table_id)

        print(
            f"{config['table']:<40} "
            f"{destination.num_rows:>12,} rows"
        )

        if destination.num_rows != 0:
            raise RuntimeError(
                f"SAFETY STOP: {table_id} is not empty. "
                "No CSV files have been loaded."
            )

    print("\nPreflight: PASS")
    print("All 7 destination tables are empty.")

    # --------------------------------------------------------
    # 8.4 Load selected CSV files
    # --------------------------------------------------------

    results = []

    for source_file, config_key in LOAD_PLAN:

        result = load_one_csv(
            client=client,
            source_file_name=source_file,
            config_key=config_key,
        )

        results.append(result)

    # --------------------------------------------------------
    # 8.5 Final reconciliation
    # --------------------------------------------------------

    print("\n" + "#" * 65)
    print("FINAL LOAD SUMMARY")
    print("#" * 65)

    total_source_rows = 0
    total_loaded_rows = 0

    for result in results:

        print(
            f"{result['file']:<40} "
            f"{result['loaded_rows']:>12,} "
            f"{result['status']}"
        )

        total_source_rows += result["source_rows"]
        total_loaded_rows += result["loaded_rows"]

    print("-" * 65)

    print(
        f"Total source rows : {total_source_rows:,}"
    )

    print(
        f"Total loaded rows : {total_loaded_rows:,}"
    )

    if total_source_rows != total_loaded_rows:
        raise RuntimeError(
            "Final row reconciliation FAILED"
        )

    print("\nALL 7 SELECTED CSV FILES LOADED SUCCESSFULLY.")
    print("ALL ROW COUNTS RECONCILED.")
    print("stg_customers and stg_orders were not modified.")


# ============================================================
# 9. ENTRY POINT
# ============================================================

if __name__ == "__main__":

    try:

        main()

    except Exception as error:

        print("\n" + "!" * 65)
        print("LOAD PROCESS FAILED")
        print("!" * 65)

        print(f"{type(error).__name__}: {error}")

        sys.exit(1)
