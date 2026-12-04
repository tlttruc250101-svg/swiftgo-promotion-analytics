import csv
from pathlib import Path
from decimal import Decimal, ROUND_HALF_UP

SOURCE_DIR = Path("main_data_generator_out_development")

SOURCE_FILE = SOURCE_DIR / "monthly_promotion_budget_bq.csv"
OUTPUT_FILE = SOURCE_DIR / "monthly_promotion_budget_bq2.csv"

COLUMN = "cap_utilization"
QUANTUM = Decimal("0.000000001")


def main():

    with SOURCE_FILE.open(
        "r", encoding="utf-8-sig", newline=""
    ) as f:
        reader = csv.DictReader(f)
        headers = reader.fieldnames
        rows = list(reader)

    if not headers or COLUMN not in headers:
        raise ValueError(f"Missing column: {COLUMN}")

    max_delta = Decimal("0")
    normalized_count = 0

    for row_number, row in enumerate(rows, start=2):

        raw_value = row[COLUMN].strip()

        if not raw_value:
            continue

        original = Decimal(raw_value)

        if not original.is_finite():
            raise ValueError(
                f"Invalid value at row {row_number}: {raw_value}"
            )

        normalized = original.quantize(
            QUANTUM,
            rounding=ROUND_HALF_UP
        )

        delta = abs(original - normalized)
        max_delta = max(max_delta, delta)

        row[COLUMN] = format(normalized, ".9f")
        normalized_count += 1

    with OUTPUT_FILE.open(
        "w", encoding="utf-8", newline=""
    ) as f:
        writer = csv.DictWriter(
            f,
            fieldnames=headers
        )
        writer.writeheader()
        writer.writerows(rows)

    # Re-read and validate
    with OUTPUT_FILE.open(
        "r", encoding="utf-8-sig", newline=""
    ) as f:
        check_reader = csv.DictReader(f)
        check_rows = list(check_reader)

        if check_reader.fieldnames != headers:
            raise RuntimeError("Header mismatch")

    if len(check_rows) != len(rows):
        raise RuntimeError("Row count mismatch")

    for row_number, row in enumerate(check_rows, start=2):
        value = Decimal(row[COLUMN])

        if value.as_tuple().exponent < -9:
            raise RuntimeError(
                f"Scale exceeds 9 at row {row_number}"
            )

    print("=" * 70)
    print("SWIFTGO - MONTHLY BUDGET NUMERIC NORMALIZATION")
    print("=" * 70)
    print("Source:", SOURCE_FILE.name)
    print("Output:", OUTPUT_FILE.name)
    print("Rows:", len(rows))
    print("Normalized values:", normalized_count)
    print("Maximum rounding difference:", max_delta)
    print("Header validation: PASS")
    print("Row reconciliation: PASS")
    print("NUMERIC scale validation: PASS")
    print("NORMALIZATION SUCCESS")


if __name__ == "__main__":
    main()