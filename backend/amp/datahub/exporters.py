from __future__ import annotations

import csv
import io
import json
from typing import Any


def export_summary_json(status: dict[str, Any]) -> str:
    return json.dumps(status, ensure_ascii=True, indent=2)


def export_records_csv(records: list[dict[str, Any]]) -> str:
    buffer = io.StringIO()
    fields = ["internal_id", "name", "length", "source_databases", "activity_labels", "target_contexts", "evidence_count"]
    writer = csv.DictWriter(buffer, fieldnames=fields)
    writer.writeheader()
    for row in records:
        writer.writerow({field: row.get(field, "") for field in fields})
    return buffer.getvalue()
