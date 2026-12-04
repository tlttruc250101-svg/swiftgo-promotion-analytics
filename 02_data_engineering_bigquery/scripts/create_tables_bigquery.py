
from google.cloud import bigquery
from google.api_core.exceptions import NotFound
from datetime import timedelta


# ============================================================
# SWIFTGO - BIGQUERY STAGING TABLE CREATION
# ============================================================

PROJECT_ID = "thanh-truc-1"
DATASET_ID = "swiftgo_dev"
LOCATION = "asia-southeast1"

DATASET_FULL_ID = f"{PROJECT_ID}.{DATASET_ID}"

# BigQuery Sandbox requires expiration below 60 days.
SANDBOX_EXPIRATION_DAYS = 59
EXPIRATION_MS = SANDBOX_EXPIRATION_DAYS * 24 * 60 * 60 * 1000


# ============================================================
# SCHEMA DEFINITIONS
# ============================================================

SCHEMAS = {

    "stg_customers": [
        bigquery.SchemaField("customer_id", "STRING"),
        bigquery.SchemaField("city", "STRING"),
        bigquery.SchemaField("registration_date", "DATE"),
    ],

    "stg_orders": [
        bigquery.SchemaField("order_id", "STRING"),
        bigquery.SchemaField("customer_id", "STRING"),
        bigquery.SchemaField("order_date", "DATE"),
        bigquery.SchemaField("city", "STRING"),
        bigquery.SchemaField("campaign_id", "STRING"),
        bigquery.SchemaField("redemption_id", "STRING"),
        bigquery.SchemaField("discount_vnd", "NUMERIC"),
        bigquery.SchemaField("observed_segment", "STRING"),
        bigquery.SchemaField("aov_vnd", "NUMERIC"),
        bigquery.SchemaField("gross_merchandise_value_vnd", "NUMERIC"),
        bigquery.SchemaField("delivery_fee_vnd", "NUMERIC"),
        bigquery.SchemaField("merchant_commission_vnd", "NUMERIC"),
        bigquery.SchemaField("fulfillment_cost_vnd", "NUMERIC"),
        bigquery.SchemaField("payment_support_cost_vnd", "NUMERIC"),
        bigquery.SchemaField("contribution_margin_vnd", "NUMERIC"),
        bigquery.SchemaField("net_contribution_after_promo_vnd", "NUMERIC"),
    ],

    "stg_campaigns": [
        bigquery.SchemaField("campaign_key", "STRING"),
        bigquery.SchemaField("campaign_id", "STRING"),
        bigquery.SchemaField("start_date", "DATE"),
        bigquery.SchemaField("observation_end_date", "DATE"),
        bigquery.SchemaField("followup_end_date", "DATE"),
        bigquery.SchemaField("design", "STRING"),
        bigquery.SchemaField("estimand", "STRING"),
        bigquery.SchemaField("discount_vnd", "NUMERIC"),
        bigquery.SchemaField("observation_window_days", "INT64"),
        bigquery.SchemaField("followup_window_days", "INT64"),
    ],

    "stg_campaign_assignments": [
        bigquery.SchemaField("customer_id", "STRING"),
        bigquery.SchemaField("campaign_id", "STRING"),
        bigquery.SchemaField("eligible", "BOOL"),
        bigquery.SchemaField("treatment", "BOOL"),
        bigquery.SchemaField("control", "BOOL"),
        bigquery.SchemaField("assignment_stratum", "STRING"),
        bigquery.SchemaField("city", "STRING"),
        bigquery.SchemaField("observed_segment", "STRING"),
        bigquery.SchemaField("orders_90d", "INT64"),
        bigquery.SchemaField("recency_days", "INT64"),
    ],

    "stg_campaign_outcomes": [
        bigquery.SchemaField("customer_id", "STRING"),
        bigquery.SchemaField("campaign_id", "STRING"),
        bigquery.SchemaField("eligible", "BOOL"),
        bigquery.SchemaField("treatment", "BOOL"),
        bigquery.SchemaField("control", "BOOL"),
        bigquery.SchemaField("assignment_stratum", "STRING"),
        bigquery.SchemaField("city", "STRING"),
        bigquery.SchemaField("observed_segment", "STRING"),
        bigquery.SchemaField("orders_90d", "INT64"),
        bigquery.SchemaField("recency_days", "INT64"),
        bigquery.SchemaField("baseline_order_count", "INT64"),
        bigquery.SchemaField("exposed", "BOOL"),
        bigquery.SchemaField("redeemed", "BOOL"),
        bigquery.SchemaField("observed_orders_in_window", "INT64"),
        bigquery.SchemaField("discount_vnd", "NUMERIC"),
        bigquery.SchemaField("discount_spend_vnd", "NUMERIC"),
        bigquery.SchemaField("aov_vnd", "NUMERIC"),
        bigquery.SchemaField("contribution_margin_per_order_vnd", "NUMERIC"),
        bigquery.SchemaField("baseline_contribution_vnd", "NUMERIC"),
    ],

    "stg_voucher_redemptions": [
        bigquery.SchemaField("redemption_id", "STRING"),
        bigquery.SchemaField("order_id", "STRING"),
        bigquery.SchemaField("customer_id", "STRING"),
        bigquery.SchemaField("campaign_id", "STRING"),
        bigquery.SchemaField("redemption_date", "DATE"),
        bigquery.SchemaField("discount_vnd", "NUMERIC"),
    ],

    "stg_customer_daily_activity": [
        bigquery.SchemaField("customer_id", "STRING"),
        bigquery.SchemaField("activity_date", "DATE"),
        bigquery.SchemaField("orders", "INT64"),
        bigquery.SchemaField("active", "BOOL"),
    ],

    "stg_regions": [
        bigquery.SchemaField("city", "STRING"),
        bigquery.SchemaField("customer_weight", "NUMERIC"),
    ],

    "stg_monthly_promotion_budget": [
        bigquery.SchemaField("month", "DATE"),
        bigquery.SchemaField("synthetic_gmv_vnd", "NUMERIC"),
        bigquery.SchemaField("promotion_spend_vnd", "NUMERIC"),
        bigquery.SchemaField("redemption_count", "INT64"),
        bigquery.SchemaField("cap_pct_of_gmv", "NUMERIC"),
        bigquery.SchemaField("cap_vnd", "NUMERIC"),
        bigquery.SchemaField("cap_utilization", "NUMERIC"),
        bigquery.SchemaField("remaining_budget_vnd", "NUMERIC"),
        bigquery.SchemaField("cap_status", "STRING"),
    ],
}


# ============================================================
# PARTITION CONFIGURATION
# ============================================================

PARTITION_CONFIG = {
    "stg_orders": "order_date",
    "stg_voucher_redemptions": "redemption_date",
    "stg_customer_daily_activity": "activity_date",
    "stg_monthly_promotion_budget": "month",
}

CLUSTER_CONFIG = {
    "stg_customers": ["city", "customer_id"],
    "stg_orders": ["customer_id", "campaign_id"],
    "stg_campaigns": ["campaign_id"],
    "stg_campaign_assignments": ["campaign_id", "customer_id"],
    "stg_campaign_outcomes": ["campaign_id", "customer_id"],
    "stg_voucher_redemptions": ["campaign_id", "customer_id"],
    "stg_customer_daily_activity": ["customer_id"],
    "stg_regions": ["city"],
}


# ============================================================
# HELPER: SCHEMA COMPARISON
# ============================================================

def schema_signature(schema):

    TYPE_ALIASES = {
        "INTEGER": "INT64",
        "INT64": "INT64",
        "FLOAT": "FLOAT64",
        "FLOAT64": "FLOAT64",
        "BOOLEAN": "BOOL",
        "BOOL": "BOOL",
        "RECORD": "STRUCT",
        "STRUCT": "STRUCT",
    }

    return [
        (
            field.name,
            TYPE_ALIASES.get(
                field.field_type.upper(),
                field.field_type.upper()
            ),
            field.mode.upper()
        )
        for field in schema
    ]


# ============================================================
# MAIN
# ============================================================

def main():

    client = bigquery.Client(project=PROJECT_ID)

    print("=" * 75)
    print("SWIFTGO - BIGQUERY STAGING TABLE CREATION")
    print("=" * 75)

    # --------------------------------------------------------
    # 1. Check dataset
    # --------------------------------------------------------

    dataset = client.get_dataset(DATASET_FULL_ID)

    print("Project:", PROJECT_ID)
    print("Dataset:", DATASET_ID)
    print("Location:", dataset.location)
    print("Sandbox expiration:", SANDBOX_EXPIRATION_DAYS, "days")

    if dataset.location != LOCATION:
        raise RuntimeError(
            f"Dataset location mismatch: {dataset.location}"
        )

    # --------------------------------------------------------
    # 2. Create or validate tables
    # --------------------------------------------------------

    created_count = 0
    existing_count = 0

    for table_name, schema in SCHEMAS.items():

        table_id = f"{DATASET_FULL_ID}.{table_name}"

        print("\n" + "-" * 75)
        print("TABLE:", table_name)

        try:
            existing = client.get_table(table_id)

            print("Status: ALREADY EXISTS")
            print("Rows:", existing.num_rows)

            expected = schema_signature(schema)
            actual = schema_signature(existing.schema)

            if expected != actual:
                raise RuntimeError(
                    f"Schema mismatch for {table_name}.\n"
                    f"Expected: {expected}\n"
                    f"Actual:   {actual}"
                )

            print("Schema validation: PASS")
            print("Existing table preserved.")

            existing_count += 1
            continue

        except NotFound:
            pass

        # ----------------------------------------------------
        # 3. Build new table
        # ----------------------------------------------------

        table = bigquery.Table(table_id, schema=schema)

        # Explicit expiration to avoid inheriting dataset's
        # 60-day default table expiration.
        table.expires = (
            bigquery.datetime.datetime.now(
                bigquery.datetime.timezone.utc
            )
            + timedelta(days=SANDBOX_EXPIRATION_DAYS)
        )

        # Partition configuration
        if table_name in PARTITION_CONFIG:

            partition_field = PARTITION_CONFIG[table_name]

            table.time_partitioning = bigquery.TimePartitioning(
                type_=bigquery.TimePartitioningType.DAY,
                field=partition_field,
                expiration_ms=EXPIRATION_MS,
            )

        # Clustering configuration
        if table_name in CLUSTER_CONFIG:
            table.clustering_fields = CLUSTER_CONFIG[table_name]

        # Create table
        created = client.create_table(table)

        print("Status: CREATED")
        print("Columns:", len(created.schema))
        print(
            "Partition field:",
            created.time_partitioning.field
            if created.time_partitioning else None
        )
        print("Table expiration:", created.expires)

        created_count += 1

    # --------------------------------------------------------
    # 4. Final summary
    # --------------------------------------------------------

    print("\n" + "=" * 75)
    print("CREATION SUMMARY")
    print("=" * 75)
    print("Created:", created_count)
    print("Already existed:", existing_count)
    print("Total expected:", len(SCHEMAS))

    print("\nAll table checks completed.")


if __name__ == "__main__":
    main()
