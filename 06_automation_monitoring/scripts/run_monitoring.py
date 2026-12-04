
import argparse
import logging
import sys
import time
import uuid

from datetime import datetime, timezone
from pathlib import Path

import yaml

from checks import run_local_checks
from bigquery_checks import run_bigquery_checks
from reporting import write_reports


SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parents[1]
MONITORING_DIR = SCRIPT_DIR.parent

CONFIG_PATH = MONITORING_DIR / "config" / "monitoring.yaml"
OUTPUT_DIR = MONITORING_DIR / "outputs"
LOG_DIR = MONITORING_DIR / "logs"


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def setup_logging():
    LOG_DIR.mkdir(parents=True, exist_ok=True)

    log_path = LOG_DIR / "monitoring.log"

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s",
        handlers=[
            logging.FileHandler(
                log_path,
                encoding="utf-8",
            ),
            logging.StreamHandler(sys.stdout),
        ],
        force=True,
    )


def load_config():
    if not CONFIG_PATH.exists():
        raise FileNotFoundError(
            f"Configuration not found: {CONFIG_PATH}"
        )

    with CONFIG_PATH.open(
        "r",
        encoding="utf-8",
    ) as file:
        config = yaml.safe_load(file)

    if not isinstance(config, dict):
        raise ValueError("Invalid monitoring.yaml configuration")

    return config


def main():
    parser = argparse.ArgumentParser(
        description="SwiftGo Pipeline Health Check & Monitoring"
    )

    parser.add_argument(
        "--mode",
        choices=["local", "bigquery", "all"],
        default="local",
        help="Select monitoring scope",
    )

    args = parser.parse_args()

    setup_logging()
    logger = logging.getLogger("swiftgo_monitoring")

    started_clock = time.perf_counter()
    started_at = utc_now()
    run_id = datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:6]

    logger.info("Starting SwiftGo monitoring")
    logger.info("Mode: %s", args.mode)
    logger.info("Project root: %s", PROJECT_ROOT)

    try:
        config = load_config()
        results = []

        if args.mode in ("local", "all"):
            logger.info("Running local checks")
            local_results = run_local_checks(
                PROJECT_ROOT,
                config,
            )
            results.extend(local_results)
            logger.info(
                "Local checks completed: %s",
                len(local_results),
            )

        if args.mode in ("bigquery", "all"):
            logger.info("Running BigQuery checks")
            bq_results = run_bigquery_checks(config)
            results.extend(bq_results)
            logger.info(
                "BigQuery checks completed: %s",
                len(bq_results),
            )

        finished_at = utc_now()
        duration = time.perf_counter() - started_clock

        metadata = {
            "project": config.get("project", {}).get(
                "name", "SwiftGo"
            ),
            "run_id": run_id,
            "mode": args.mode,
            "started_at": started_at,
            "finished_at": finished_at,
            "duration_seconds": duration,
        }

        summary = write_reports(
            results,
            OUTPUT_DIR,
            metadata,
        )

        logger.info("Monitoring completed")
        logger.info(
            "Overall status: %s",
            summary["overall_status"],
        )
        logger.info(
            "PASS=%s | WARNING=%s | FAIL=%s",
            summary["pass"],
            summary["warning"],
            summary["fail"],
        )
        logger.info(
            "Report directory: %s",
            OUTPUT_DIR / "latest",
        )

        if summary["fail"] > 0:
            return 1

        return 0

    except Exception:
        logger.exception("Monitoring execution failed")
        return 2


if __name__ == "__main__":
    sys.exit(main())
