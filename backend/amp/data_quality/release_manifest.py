from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from runtime.project_paths import runtime_root

from .report_writer import default_data_paths
from .schemas import DataQualityIssue, DataQualitySeverity, DataReleaseFile, DataReleaseManifest
from .validators import issue, read_json, sha256_file, write_json


def _file_record(path: Path, *, source_stage: str) -> DataReleaseFile:
    return DataReleaseFile(
        path=str(path),
        sha256=sha256_file(path),
        bytes=path.stat().st_size,
        source_stage=source_stage,
    )


def _copy_if_exists(source: Path, dest_dir: Path, *, source_stage: str, release_files: list[DataReleaseFile]) -> None:
    if not source.exists():
        return
    dest = dest_dir / source.name
    if source.resolve() != dest.resolve():
        shutil.copy2(source, dest)
    release_files.append(_file_record(dest, source_stage=source_stage))


def write_data_release(
    *,
    release_name: str,
    amp_db: str | Path | None = None,
    knowledge_manifest: str | Path | None = None,
    formulation_evidence: str | Path | None = None,
    quality_report: str | Path | None = None,
    allow_low_readiness: bool = False,
    readiness_threshold: float = 0.75,
) -> dict[str, Any]:
    paths = default_data_paths()
    release_dir = runtime_root() / "data_preparation" / "releases" / release_name
    release_dir.mkdir(parents=True, exist_ok=True)
    report_path = Path(quality_report or paths["reports_dir"] / "data_readiness_report.json")
    report = read_json(report_path, default={}) or {}
    failures: list[DataQualityIssue] = []
    if not report:
        failures.append(issue("release", DataQualitySeverity.BLOCKER, "quality report missing", record_id=release_name))
    readiness_score = float(report.get("readiness_score") or 0.0)
    for row in report.get("hard_failures", []) or []:
        try:
            failures.append(DataQualityIssue(**row))
        except Exception:
            failures.append(issue("release", DataQualitySeverity.BLOCKER, str(row), record_id=release_name))
    if readiness_score < readiness_threshold and not allow_low_readiness:
        failures.append(
            issue(
                "release",
                DataQualitySeverity.BLOCKER,
                f"readiness_score {readiness_score:.4f} below threshold {readiness_threshold:.2f}",
                record_id=release_name,
                suggested_fix="Resolve quality issues or pass --allow-low-readiness for a non-production/demo release.",
            )
        )

    release_files: list[DataReleaseFile] = []
    copy_specs = [
        (Path(amp_db or paths["amp_db"]), "amp_index"),
        (Path(knowledge_manifest or paths["knowledge_manifest"]), "knowledge_manifest"),
        (Path(formulation_evidence or paths["formulation_evidence"]), "formulation_evidence"),
        (report_path, "quality_report"),
        (runtime_root() / "data_preparation" / "manifest.json", "data_preparation_manifest"),
        (paths["literature_records"], "knowledge_index"),
        (paths["claim_cards"], "knowledge_index"),
        (paths["answerability_report"], "knowledge_index"),
        (paths["formulation_coverage_matrix"], "formulation_index"),
        (paths["reports_dir"] / "amp_source_coverage.json", "quality_report"),
        (paths["source_registry_audit"], "source_registry"),
        (paths["reports_dir"] / "literature_audit.json", "quality_report"),
        (paths["reports_dir"] / "formulation_audit.json", "quality_report"),
        (paths["reports_dir"] / "amp_duplicate_clusters.json", "quality_report"),
        (paths["reports_dir"] / "amp_conflicts.json", "quality_report"),
    ]
    for source, stage in copy_specs:
        if not source.exists():
            failures.append(issue("release", DataQualitySeverity.BLOCKER, f"release input missing: {source.name}", record_id=release_name))
            continue
        _copy_if_exists(source, release_dir, source_stage=stage, release_files=release_files)

    checksums_path = release_dir / "checksums.sha256"
    checksums_lines = [f"{row.sha256}  {Path(row.path).name}" for row in release_files]
    checksums_path.write_text("\n".join(checksums_lines) + ("\n" if checksums_lines else ""), encoding="utf-8")
    release_files.append(_file_record(checksums_path, source_stage="release_integrity"))

    build_log = release_dir / "build_log.txt"
    build_log.write_text(
        "\n".join(
            [
                f"release_name={release_name}",
                f"readiness_score={readiness_score:.4f}",
                f"allow_low_readiness={allow_low_readiness}",
                "policy=metadata-only literature; no raw sequence export; formulation review only",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    release_files.append(_file_record(build_log, source_stage="release_log"))

    release_allowed = not failures
    manifest = DataReleaseManifest(
        release_name=release_name,
        readiness_score=readiness_score,
        release_allowed=release_allowed,
        files=release_files,
        hard_failures=failures,
        warnings=[DataQualityIssue(**row) for row in report.get("warnings", [])[:50]] if report else [],
        policy={
            "raw_sequences": "hidden_by_default",
            "literature": "metadata/abstract/claim cards only",
            "formulation": "review evidence only; no SOP/recipe",
            "release_type": "product_data_asset",
        },
    )
    manifest_path = release_dir / "manifest.json"
    write_json(manifest_path, manifest)
    # Add manifest to checksum after it exists.
    with checksums_path.open("a", encoding="utf-8") as handle:
        handle.write(f"{sha256_file(manifest_path)}  manifest.json\n")
    return {
        "release_dir": str(release_dir),
        "manifest_path": str(manifest_path),
        "checksums_path": str(checksums_path),
        "release_allowed": release_allowed,
        "readiness_score": readiness_score,
        "hard_failures": [row.as_dict() for row in failures],
        "file_count": len(release_files) + 1,
    }
