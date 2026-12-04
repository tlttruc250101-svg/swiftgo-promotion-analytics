
from datetime import datetime, timezone

from google.cloud import bigquery


def make_result(name, status, actual=None, expected=None, message=""):
    return {
        "check_name": name,
        "category": "bigquery",
        "status": status,
        "actual": actual,
        "expected": expected,
        "message": message,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


def run_bigquery_checks(config: dict) -> list:
    results = []
    settings = config.get("bigquery", {})

    project_id = settings.get("project_id")
    location = settings.get("location", "asia-southeast1")
    staging_dataset = settings.get("staging_dataset", "swiftgo_dev")
    analytics_dataset = settings.get(
        "analytics_dataset", "swiftgo_analytics"
    )

    if not project_id:
        return [make_result(
            "BigQuery configuration",
            "WARNING",
            actual="project_id missing",
            expected="project_id configured",
            message="Set bigquery.project_id in monitoring.yaml",
        )]

    try:
        client = bigquery.Client(project=project_id)
        client.get_dataset(f"{project_id}.{staging_dataset}")
        client.get_dataset(f"{project_id}.{analytics_dataset}")

        results.append(make_result(
            "BigQuery connection",
            "PASS",
            actual=project_id,
            expected="connected",
            message="Both datasets are accessible",
        ))

    except Exception as exc:
        return [make_result(
            "BigQuery connection",
            "WARNING",
            actual="unavailable",
            expected="connected",
            message=str(exc),
        )]

    # Staging dataset: validate dataset and minimum table count.
    try:
        staging_tables = list(
            client.list_tables(
                f"{project_id}.{staging_dataset}"
            )
        )

        table_count = len(staging_tables)
        minimum = settings.get("minimum_staging_tables", 9)

        results.append(make_result(
            "Staging table count",
            "PASS" if table_count >= minimum else "FAIL",
            actual=table_count,
            expected=f">= {minimum}",
            message=f"Dataset: {staging_dataset}",
        ))

    except Exception as exc:
        results.append(make_result(
            "Staging table listing",
            "FAIL",
            actual="error",
            expected="accessible dataset",
            message=str(exc),
        ))

    # Analytics tables and views.
    analytics_tables = settings.get("analytics_tables", [])
    analytics_views = settings.get("analytics_views", [])

    for table_name in analytics_tables:
        table_id = (
            f"{project_id}.{analytics_dataset}.{table_name}"
        )

        try:
            table = client.get_table(table_id)

            if table.table_type != "TABLE":
                raise ValueError(
                    f"Expected TABLE, got {table.table_type}"
                )

            results.append(make_result(
                f"Analytics table: {table_name}",
                "PASS",
                actual={
                    "type": table.table_type,
                    "rows": table.num_rows,
                },
                expected="TABLE with accessible metadata",
                message=table_id,
            ))

            query = f"SELECT COUNT(*) AS row_count FROM `{table_id}`"
            count = list(client.query(
                query,
                location=location,
            ).result())[0].row_count

            results.append(make_result(
                f"Analytics row count: {table_name}",
                "PASS" if count > 0 else "WARNING",
                actual=count,
                expected="> 0",
                message=table_id,
            ))

        except Exception as exc:
            results.append(make_result(
                f"Analytics table: {table_name}",
                "FAIL",
                actual="unavailable",
                expected="accessible TABLE",
                message=str(exc),
            ))

    for view_name in analytics_views:
        view_id = (
            f"{project_id}.{analytics_dataset}.{view_name}"
        )

        try:
            view = client.get_table(view_id)

            if view.table_type != "VIEW":
                raise ValueError(
                    f"Expected VIEW, got {view.table_type}"
                )

            # Execute a small query to test whether the view is usable.
            query = f"SELECT * FROM `{view_id}` LIMIT 1"
            list(client.query(
                query,
                location=location,
            ).result())

            results.append(make_result(
                f"Analytics view: {view_name}",
                "PASS",
                actual=view.table_type,
                expected="VIEW and query executable",
                message=view_id,
            ))

        except Exception as exc:
            results.append(make_result(
                f"Analytics view: {view_name}",
                "FAIL",
                actual="unavailable",
                expected="accessible VIEW",
                message=str(exc),
            ))

    return results
