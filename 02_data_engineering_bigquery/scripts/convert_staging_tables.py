from google.cloud import bigquery

PROJECT_ID = "thanh-truc-1"
DATASET_ID = "swiftgo_dev"

TABLES = [
    "stg_voucher_redemptions",
    "stg_customer_daily_activity",
    "stg_monthly_promotion_budget",
]

client = bigquery.Client(project=PROJECT_ID)

print("=" * 75)
print("SWIFTGO - CONVERT EMPTY STAGING TABLES TO NON-PARTITIONED")
print("=" * 75)

# STEP 1: Inspect all tables before making changes
metadata = {}

for name in TABLES:
    table_id = f"{PROJECT_ID}.{DATASET_ID}.{name}"
    table = client.get_table(table_id)

    print("-" * 75)
    print("Table:", name)
    print("Rows:", table.num_rows)
    print("Partitioned:", table.time_partitioning is not None)

    if table.num_rows != 0:
        raise RuntimeError(
            f"STOP: {name} contains data. No tables were changed."
        )

    metadata[name] = {
        "schema": table.schema,
        "description": table.description,
        "labels": table.labels,
    }

# STEP 2: Recreate only after all three tables pass inspection
print("\nAll three tables are empty. Proceeding...")

for name in TABLES:
    table_id = f"{PROJECT_ID}.{DATASET_ID}.{name}"
    old = metadata[name]

    client.delete_table(table_id)

    new_table = bigquery.Table(
        table_id,
        schema=old["schema"]
    )

    new_table.description = old["description"]
    new_table.labels = old["labels"]

    created = client.create_table(new_table)

    print("-" * 75)
    print("Recreated:", name)
    print("Columns:", len(created.schema))
    print("Partitioning:", created.time_partitioning)
    print("Expiration:", created.expires)
    print("Status: SUCCESS")

print("\nAll three tables converted successfully.")