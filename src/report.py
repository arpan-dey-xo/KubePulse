import json
from datetime import datetime
from pathlib import Path


def save_report(report):
    project_root = Path(__file__).resolve().parent.parent
    reports_dir = project_root / "reports"
    reports_dir.mkdir(exist_ok=True)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"{report['deployment']}_{timestamp}.json"

    report_path = reports_dir / filename

    with report_path.open("w", encoding="utf-8") as file:
        json.dump(report, file, indent=4)

    print(f"[KubePulse] Report saved: {report_path}")
    return report_path
