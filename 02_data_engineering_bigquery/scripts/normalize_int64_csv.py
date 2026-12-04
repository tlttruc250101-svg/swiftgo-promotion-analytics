import csv
from pathlib import Path
from decimal import Decimal, InvalidOperation

SOURCE_DIR = Path("main_data_generator_out_development")

FILES = {
    "campaign_assignments.csv": "campaign_assignments_bq.csv",
    "campaign_outcomes.csv": "campaign_outcomes_bq.csv",
}

COLUMN_TO_NORMALIZE = "recency_days"


def normalize_file(source_name, output_name):

    source = SOURCE_DIR / source_name
    output = SOURCE_DIR / output_name

    with source.open(
        "r",
        encoding="utf-8-sig",
        newline=""
    ) as f:

        reader = csv.DictReader(f)
        headers = reader.fieldnames
        rows = list(reader)

    if not headers or COLUMN_TO_NORMALIZE not in headers:
        raise ValueError(
            f"Missing column {COLUMN_TO_NORMALIZE} in {source_name}"
        )

    normalized_count = 0

    for row_number, row in enumerate(rows, start=2):

        value = row[COLUMN_TO_NORMALIZE].strip()

        try:
            number = Decimal(value)
        except InvalidOperation:
            raise ValueError(
                f"Invalid value at row {row_number}: {value}"
            )

        if not number.is_finite():
            raise ValueError(
                f"Non-finite value at row {row_number}: {value}"
            )

        if number != number.to_integral_value():
            raise ValueError(
                f"Non-integer value at row {row_number}: {value}"
            )

        row[COLUMN_TO_NORMALIZE] = str(int(number))
        normalized_count += 1

    # Write normalized copy; preserve original CSV.
    with output.open(
        "w",
        encoding="utf-8",
        newline=""
    ) as f:

        writer = csv.DictWriter(
            f,
            fieldnames=headers,
            extrasaction="raise"
        )

        writer.writeheader()
        writer.writerows(rows)

    # Re-read output and verify.
    with output.open(
        "r",
        encoding="utf-8-sig",
        newline=""
    ) as f:

        check_reader = csv.DictReader(f)
        check_rows = list(check_reader)

        if check_reader.fieldnames != headers:
            raise RuntimeError("Header mismatch after normalization.")

    if len(check_rows) != len(rows):
        raise RuntimeError("Row count mismatch after normalization.")

    for original, normalized in zip(rows, check_rows):

        if Decimal(original[COLUMN_TO_NORMALIZE]) != Decimal(
            normalized[COLUMN_TO_NORMALIZE]
        ):
            raise RuntimeError("Value integrity check failed.")

    print("-" * 70)
    print("Source:", source_name)
    print("Output:", output_name)
    print("Rows:", len(rows))
    print("Normalized values:", normalized_count)
    print("Header validation: PASS")
    print("Row reconciliation: PASS")
    print("Value integrity: PASS")


def main():

    print("=" * 70)
    print("SWIFTGO - INT64 CSV NORMALIZATION")
    print("=" * 70)

    for source_name, output_name in FILES.items():
        normalize_file(source_name, output_name)

    print("\nNORMALIZATION SUCCESS.")


if __name__ == "__main__":
    main()