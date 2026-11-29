"""CLI wiring: extract -> response JSON -> provenance audit must line up."""

from __future__ import annotations

import json
from pathlib import Path

from labbox.extraction.cli import main
from labbox.parsing.cli import main as parse_main

ROOT = Path(__file__).resolve().parents[1]
SAMPLE_PDF = ROOT / "samples" / "synthetic_experiment_paper.pdf"


def _parse_index(tmp_path: Path, box_id: str = "box-cli") -> Path:
    index = tmp_path / "index.json"
    assert parse_main(["parse", "--pdf", str(SAMPLE_PDF), "--box-id", box_id, "--json", str(index)]) == 0
    return index


def test_extract_writes_the_unified_response(tmp_path, capsys):
    index = _parse_index(tmp_path)
    output = tmp_path / "experiments.json"

    code = main(["extract", "--index", str(index), "--box-id", "box-cli", "--json", str(output)])

    assert code == 0
    stdout = capsys.readouterr().out
    assert "processing_status: partial" in stdout
    assert "field_evidence[research_object]" in stdout

    payload = json.loads(output.read_text(encoding="utf-8"))
    assert set(payload) == {"request_id", "processing_status", "data", "warnings", "error"}
    assert payload["processing_status"] == "partial"
    assert payload["error"] is None
    experiments = payload["data"]["experiments"]
    assert len(experiments) >= 2
    assert {record["name"] for record in experiments} >= {"RH300", "RH600"}
    for record in experiments:
        assert set(record) == {
            "id",
            "schema_version",
            "box_id",
            "paper_id",
            "name",
            "research_object",
            "materials",
            "methods",
            "variables",
            "conditions",
            "results",
            "limitations",
            "evidence_ids",
            "field_evidence",
            "review_status",
            "created_at",
            "updated_at",
        }


def test_audit_confirms_every_value_walks_back_to_the_paper(tmp_path, capsys):
    index = _parse_index(tmp_path)
    output = tmp_path / "experiments.json"
    assert main(["extract", "--index", str(index), "--box-id", "box-cli", "--json", str(output)]) == 0
    capsys.readouterr()

    code = main(
        [
            "audit",
            "--index",
            str(index),
            "--experiments",
            str(output),
            "--box-id",
            "box-cli",
        ]
    )

    stdout = capsys.readouterr().out
    assert code == 0
    assert "全部通过" in stdout
    assert "field_evidence" in stdout


def test_extract_from_pdf_directly_and_keep_the_index(tmp_path, capsys):
    output = tmp_path / "experiments.json"
    index = tmp_path / "index.json"

    code = main(
        [
            "extract",
            "--pdf",
            str(SAMPLE_PDF),
            "--box-id",
            "box-cli",
            "--json",
            str(output),
            "--store-index",
            str(index),
        ]
    )

    assert code == 0
    assert index.is_file()
    assert json.loads(output.read_text(encoding="utf-8"))["data"]["experiments"]


def test_failed_extraction_returns_the_error_and_no_records(tmp_path, capsys):
    text = tmp_path / "intro.txt"
    text.write_text(
        "Dyes discharged from textile effluents remain a persistent water quality problem. "
        "Low-cost sorbents are discussed widely in the literature of the field.",
        encoding="utf-8",
    )
    output = tmp_path / "experiments.json"

    code = main(
        ["extract", "--text-file", str(text), "--box-id", "box-cli", "--json", str(output)]
    )

    assert code == 1
    stdout = capsys.readouterr().out
    assert "EXTRACT_NO_EXPERIMENT_INFO" in stdout
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert payload["processing_status"] == "failed"
    assert payload["data"] is None
    assert payload["error"]["code"] == "EXTRACT_NO_EXPERIMENT_INFO"


def test_demo_runs_all_sample_branches(capsys):
    assert main(["demo"]) == 0

    printed = capsys.readouterr().out
    assert "非真实论文" in printed
    assert "status=completed" in printed
    assert "status=partial" in printed
    assert "status=failed" in printed
    assert "出处审计=通过" in printed


def test_missing_file_is_a_usage_error(capsys):
    assert main(["extract", "--pdf", "no-such-paper.pdf", "--box-id", "box-cli"]) == 2
    assert "找不到" in capsys.readouterr().err
