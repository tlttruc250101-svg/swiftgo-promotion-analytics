
from pathlib import Path
from datetime import datetime, timezone

import pandas as pd


def make_result(name, status, category, actual=None, expected=None, message=""):
    return {
        "check_name": name,
        "category": category,
        "status": status,
        "actual": actual,
        "expected": expected,
        "message": message,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


def resolve_path(root: Path, relative_path: str) -> Path:
    return (root / relative_path).resolve()


def check_local_files(root: Path, config: dict) -> list:
    results = []

    for spec in config.get("local", {}).get("files", []):
        name = spec["name"]
        path = resolve_path(root, spec["path"])
        required = spec.get("required", True)

        if not path.exists():
            status = "FAIL" if required else "WARNING"
            results.append(make_result(
                f"{name}: file existence",
                status,
                "file",
                actual="missing",
                expected="exists",
                message=str(path),
            ))
            continue

        results.append(make_result(
            f"{name}: file existence",
            "PASS",
            "file",
            actual="exists",
            expected="exists",
            message=str(path),
        ))

        try:
            df = pd.read_csv(path, low_memory=False)
        except Exception as exc:
            results.append(make_result(
                f"{name}: CSV readable",
                "FAIL",
                "data_quality",
                actual="unreadable",
                expected="readable CSV",
                message=str(exc),
            ))
            continue

        row_count = len(df)

        min_rows = spec.get("min_rows")
        if min_rows is not None:
            status = "PASS" if row_count >= min_rows else "FAIL"
            results.append(make_result(
                f"{name}: minimum row count",
                status,
                "data_quality",
                actual=row_count,
                expected=f">= {min_rows}",
                message="CSV row count validation",
            ))

        expected_columns = spec.get("expected_columns", [])
        missing_columns = [
            col for col in expected_columns if col not in df.columns
        ]

        results.append(make_result(
            f"{name}: schema validation",
            "FAIL" if missing_columns else "PASS",
            "data_quality",
            actual=list(df.columns),
            expected=expected_columns,
            message=(
                f"Missing columns: {missing_columns}"
                if missing_columns
                else "Required columns are present"
            ),
        ))

        primary_key = spec.get("primary_key")
        if primary_key:
            if primary_key not in df.columns:
                results.append(make_result(
                    f"{name}: primary key uniqueness",
                    "FAIL",
                    "data_quality",
                    actual="column missing",
                    expected=primary_key,
                    message="Cannot validate primary key",
                ))
            else:
                null_count = int(df[primary_key].isna().sum())
                duplicate_count = int(
                    df[primary_key].duplicated().sum()
                )

                status = (
                    "PASS"
                    if null_count == 0 and duplicate_count == 0
                    else "FAIL"
                )

                results.append(make_result(
                    f"{name}: primary key uniqueness",
                    status,
                    "data_quality",
                    actual={
                        "null_count": null_count,
                        "duplicate_count": duplicate_count,
                    },
                    expected={
                        "null_count": 0,
                        "duplicate_count": 0,
                    },
                    message="Primary key validation",
                ))

    return results



def check_business_reconciliation(root: Path, config: dict) -> list:
    results = []

    rules = config.get("local", {}).get(
        "business_reconciliation", []
    )

    for rule in rules:
        name = rule["name"]
        path = resolve_path(root, rule["file"])

        if not path.exists():
            results.append(make_result(
                name,
                "FAIL",
                "business_reconciliation",
                actual="source file missing",
                expected="source file available",
                message=str(path),
            ))
            continue

        try:
            df = pd.read_csv(path, low_memory=False)
        except Exception as exc:
            results.append(make_result(
                name,
                "FAIL",
                "business_reconciliation",
                actual="unreadable",
                expected="readable CSV",
                message=str(exc),
            ))
            continue

        eligible_col = rule["eligible_column"]
        treatment_col = rule["treatment_column"]
        control_col = rule["control_column"]
        positive_value = rule.get("positive_value", 1)

        required_columns = [
            eligible_col,
            treatment_col,
            control_col,
        ]

        missing_columns = [
            col for col in required_columns
            if col not in df.columns
        ]

        if missing_columns:
            results.append(make_result(
                name,
                "FAIL",
                "business_reconciliation",
                actual={"missing_columns": missing_columns},
                expected={"required_columns": required_columns},
                message="Required assignment columns are missing.",
            ))
            continue

        # Convert the three assignment fields to numeric values.
        numeric = df[required_columns].apply(
            pd.to_numeric,
            errors="coerce"
        )

        invalid_values = int(numeric.isna().sum().sum())

        if invalid_values > 0:
            results.append(make_result(
                name,
                "FAIL",
                "business_reconciliation",
                actual={"invalid_or_null_values": invalid_values},
                expected="No null or non-numeric assignment values",
                message="Assignment columns contain invalid values.",
            ))
            continue

        eligible = numeric[eligible_col] == positive_value

        eligible_df = numeric.loc[eligible]

        treatment = eligible_df[treatment_col] == positive_value
        control = eligible_df[control_col] == positive_value

        treatment_count = int(treatment.sum())
        control_count = int(control.sum())
        eligible_count = int(len(eligible_df))

        overlap_count = int((treatment & control).sum())

        unassigned_count = int(
            (~treatment & ~control).sum()
        )

        invalid_group_count = int(
            (
                (eligible_df[treatment_col] != 0)
                & (eligible_df[treatment_col] != positive_value)
            ).sum()
            +
            (
                (eligible_df[control_col] != 0)
                & (eligible_df[control_col] != positive_value)
            ).sum()
        )

        passed = (
            eligible_count > 0
            and treatment_count > 0
            and control_count > 0
            and overlap_count == 0
            and unassigned_count == 0
            and invalid_group_count == 0
        )

        status = "PASS" if passed else "FAIL"

        results.append(make_result(
            name,
            status,
            "business_reconciliation",
            actual={
                "total_source_rows": int(len(df)),
                "eligible_assignments": eligible_count,
                "treatment": treatment_count,
                "control": control_count,
                "overlap": overlap_count,
                "unassigned": unassigned_count,
                "invalid_group_values": invalid_group_count,
            },
            expected={
                "eligible_assignments": "Treatment + Control",
                "overlap": 0,
                "unassigned": 0,
                "invalid_group_values": 0,
            },
            message=(
                "Treatment-control assignment is mutually exclusive "
                "and exhaustive."
                if passed
                else "Treatment-control assignment reconciliation failed."
            ),
        ))

    return results


def run_local_checks(root: Path, config: dict) -> list:
    results = []
    results.extend(check_local_files(root, config))
    results.extend(check_business_reconciliation(root, config))
    return results
