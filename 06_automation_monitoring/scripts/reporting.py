
import csv
import html
import json
from pathlib import Path
from collections import Counter


def summarize(results):
    counts = Counter(
        result["status"] for result in results
    )

    if counts["FAIL"] > 0:
        overall = "FAIL"
    elif counts["WARNING"] > 0:
        overall = "WARNING"
    else:
        overall = "PASS"

    return {
        "overall_status": overall,
        "total_checks": len(results),
        "pass": counts["PASS"],
        "warning": counts["WARNING"],
        "fail": counts["FAIL"],
    }


def write_reports(results, output_root: Path, metadata: dict):
    summary = summarize(results)

    latest_dir = output_root / "latest"
    history_dir = output_root / "history" / metadata["run_id"]

    latest_dir.mkdir(parents=True, exist_ok=True)
    history_dir.mkdir(parents=True, exist_ok=True)

    report = {
        "project": metadata["project"],
        "run_id": metadata["run_id"],
        "mode": metadata["mode"],
        "started_at": metadata["started_at"],
        "finished_at": metadata["finished_at"],
        "duration_seconds": metadata["duration_seconds"],
        "summary": summary,
        "results": results,
    }

    json_text = json.dumps(
        report,
        indent=2,
        ensure_ascii=False,
        default=str,
    )

    csv_fields = [
        "check_name",
        "category",
        "status",
        "actual",
        "expected",
        "message",
        "timestamp",
    ]

    csv_path = latest_dir / "monitoring_results.csv"

    with csv_path.open(
        "w",
        newline="",
        encoding="utf-8-sig",
    ) as file:
        writer = csv.DictWriter(
            file,
            fieldnames=csv_fields,
            extrasaction="ignore",
        )
        writer.writeheader()
        writer.writerows(results)

    rows = []

    for item in results:
        rows.append(
            "<tr>"
            f"<td>{html.escape(str(item['check_name']))}</td>"
            f"<td>{html.escape(str(item['category']))}</td>"
            f"<td>{html.escape(str(item['status']))}</td>"
            f"<td>{html.escape(str(item.get('actual')))}</td>"
            f"<td>{html.escape(str(item.get('expected')))}</td>"
            f"<td>{html.escape(str(item.get('message')))}</td>"
            "</tr>"
        )

    html_report = f"""
    <!DOCTYPE html>
    <html>
    <head>
      <meta charset="utf-8">
      <title>SwiftGo Monitoring Report</title>
      <style>
        body {{
          font-family: Arial, sans-serif;
          margin: 32px;
          color: #222;
        }}
        table {{
          border-collapse: collapse;
          width: 100%;
          margin-top: 20px;
        }}
        th, td {{
          border: 1px solid #ddd;
          padding: 9px;
          text-align: left;
          font-size: 13px;
          overflow-wrap: anywhere;
        }}
        th {{
          background: #f2f2f2;
        }}
        .summary {{
          padding: 14px;
          background: #f7f7f7;
          margin: 16px 0;
        }}
      </style>
    </head>
    <body>
      <h1>SwiftGo Monitoring Report</h1>
      <div class="summary">
        <h2>Status: {summary['overall_status']}</h2>
        <p>Total: {summary['total_checks']}</p>
        <p>PASS: {summary['pass']}</p>
        <p>WARNING: {summary['warning']}</p>
        <p>FAIL: {summary['fail']}</p>
        <p>Run ID: {html.escape(metadata['run_id'])}</p>
        <p>Mode: {html.escape(metadata['mode'])}</p>
        <p>Duration: {metadata['duration_seconds']:.2f}s</p>
      </div>
      <table>
        <thead>
          <tr>
            <th>Check</th>
            <th>Category</th>
            <th>Status</th>
            <th>Actual</th>
            <th>Expected</th>
            <th>Message</th>
          </tr>
        </thead>
        <tbody>
          {''.join(rows)}
        </tbody>
      </table>
    </body>
    </html>
    """

    files = {
        "monitoring_report.json": json_text,
        "monitoring_report.html": html_report,
    }

    for filename, content in files.items():
        (latest_dir / filename).write_text(
            content,
            encoding="utf-8",
        )
        (history_dir / filename).write_text(
            content,
            encoding="utf-8",
        )

    # Keep a separate CSV snapshot in history.
    history_csv = history_dir / "monitoring_results.csv"
    history_csv.write_bytes(csv_path.read_bytes())

    return summary
