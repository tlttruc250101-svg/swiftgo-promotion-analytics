
import csv
import math
from pathlib import Path
from statistics import NormalDist, stdev

BASE_DIR = Path(__file__).resolve().parents[1]
OUTPUT_DIR = BASE_DIR / "outputs"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
OUTPUT_FILE = OUTPUT_DIR / "payday_sample_size_results.csv"


def get_float(prompt, minimum=None, maximum=None):
    while True:
        try:
            value = float(input(prompt).strip())
            if minimum is not None and value < minimum:
                print(f"Value must be >= {minimum}.")
                continue
            if maximum is not None and value > maximum:
                print(f"Value must be <= {maximum}.")
                continue
            return value
        except ValueError:
            print("Please enter a valid number.")


def estimate_sd_from_csv():
    file_path = input("Enter CSV file path: ").strip().strip('"')
    column_name = input("Enter customer-level outcome column name: ").strip()

    path = Path(file_path)
    if not path.is_absolute():
        path = BASE_DIR / path

    if not path.exists():
        raise FileNotFoundError(f"File not found: {path}")

    values = []

    with path.open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)

        if column_name not in (reader.fieldnames or []):
            raise ValueError(
                f"Column '{column_name}' not found. "
                f"Available columns: {reader.fieldnames}"
            )

        for row in reader:
            raw_value = row.get(column_name, "").strip()

            if raw_value == "":
                continue

            try:
                values.append(float(raw_value))
            except ValueError:
                continue

    if len(values) < 2:
        raise ValueError("At least 2 valid numeric observations are required.")

    return stdev(values), len(values), str(path)


def calculate_sample_size(sd, mde, alpha, power, attrition):
    """
    Two-sided, two-arm comparison of means.
    Equal allocation, normal approximation.
    """
    z_alpha = NormalDist().inv_cdf(1 - alpha / 2)
    z_power = NormalDist().inv_cdf(power)

    n_per_arm = (
        2 * (z_alpha + z_power) ** 2 * sd ** 2 / mde ** 2
    )

    n_per_arm = math.ceil(n_per_arm)

    # Inflate for expected attrition / unusable observations.
    adjusted_n = math.ceil(n_per_arm / (1 - attrition))

    return n_per_arm, adjusted_n


def main():
    print("=" * 68)
    print("PAYDAY EXPERIMENT - SAMPLE SIZE & MDE CALCULATOR")
    print("=" * 68)

    print("\nChoose how to obtain the outcome standard deviation:")
    print("1. Calculate SD from a customer-level CSV")
    print("2. Enter SD manually")

    method = input("\nSelect option (1/2): ").strip()

    source_description = ""

    if method == "1":
        sd, observation_count, source_description = estimate_sd_from_csv()
        print(f"\nValid observations: {observation_count:,}")
        print(f"Estimated sample SD: {sd:,.2f} VND")
        print(f"Source: {source_description}")

    elif method == "2":
        sd = get_float(
            "\nEnter customer-level net contribution SD (VND): ",
            minimum=0.000001,
        )
        observation_count = None
        source_description = "Manually entered SD"

    else:
        raise ValueError("Invalid selection. Please choose 1 or 2.")

    print("\nDefine the minimum commercially meaningful effect.")
    mde = get_float(
        "Enter MDE in net contribution per customer (VND): ",
        minimum=0.000001,
    )

    alpha = get_float(
        "Significance level alpha (default 0.05): ",
        minimum=0.000001,
        maximum=0.999999,
    )

    power = get_float(
        "Desired statistical power (default 0.80): ",
        minimum=0.500001,
        maximum=0.999999,
    )

    attrition = get_float(
        "Expected attrition rate (default 0.05; enter 0 for none): ",
        minimum=0,
        maximum=0.99,
    )

    n_per_arm, adjusted_n = calculate_sample_size(
        sd=sd,
        mde=mde,
        alpha=alpha,
        power=power,
        attrition=attrition,
    )

    total_n = n_per_arm * 2
    adjusted_total_n = adjusted_n * 2

    print("\n" + "=" * 68)
    print("BASE SAMPLE SIZE RESULT")
    print("=" * 68)
    print(f"Outcome SD:                 {sd:,.2f} VND")
    print(f"Minimum detectable effect:  {mde:,.2f} VND/customer")
    print(f"Alpha:                      {alpha:.3f}")
    print(f"Statistical power:          {power:.3f}")
    print(f"Expected attrition:         {attrition:.1%}")
    print("-" * 68)
    print(f"Treatment (before buffer):  {n_per_arm:,}")
    print(f"Control (before buffer):    {n_per_arm:,}")
    print(f"Total (before buffer):      {total_n:,}")
    print("-" * 68)
    print(f"Treatment (adjusted):       {adjusted_n:,}")
    print(f"Control (adjusted):         {adjusted_n:,}")
    print(f"TOTAL REQUIRED:             {adjusted_total_n:,}")
    print("=" * 68)

    # Sensitivity analysis: how sample size changes with MDE.
    scenarios = [
        ("Smaller effect (0.75x MDE)", 0.75 * mde),
        ("Base MDE", mde),
        ("Larger effect (1.25x MDE)", 1.25 * mde),
    ]

    output_rows = []

    for scenario_name, scenario_mde in scenarios:
        raw_n, adjusted_scenario_n = calculate_sample_size(
            sd=sd,
            mde=scenario_mde,
            alpha=alpha,
            power=power,
            attrition=attrition,
        )

        output_rows.append({
            "scenario": scenario_name,
            "sd_vnd": round(sd, 2),
            "mde_vnd_per_customer": round(scenario_mde, 2),
            "alpha": alpha,
            "power": power,
            "attrition_rate": attrition,
            "treatment_n_before_buffer": raw_n,
            "control_n_before_buffer": raw_n,
            "total_n_before_buffer": raw_n * 2,
            "treatment_n_adjusted": adjusted_scenario_n,
            "control_n_adjusted": adjusted_scenario_n,
            "total_n_adjusted": adjusted_scenario_n * 2,
            "source": source_description,
        })

    with OUTPUT_FILE.open(
        "w", newline="", encoding="utf-8-sig"
    ) as file:
        writer = csv.DictWriter(
            file,
            fieldnames=output_rows[0].keys()
        )
        writer.writeheader()
        writer.writerows(output_rows)

    print(f"\nSensitivity analysis saved to: {OUTPUT_FILE}")
    print("\nIMPORTANT:")
    print("- This is a planning approximation for a two-arm experiment.")
    print("- Use one row per assigned customer for the outcome SD.")
    print("- The outcome must include non-redeemers and zero-order customers.")
    print("- Do not calculate SD from order-level rows.")
    print("- Final power analysis may need refinement using simulation.")
    print("=" * 68)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"\nERROR: {error}")
        raise

