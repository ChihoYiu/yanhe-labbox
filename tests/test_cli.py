"""CLI wiring: the parse -> JSON index -> search chain must actually line up."""

from __future__ import annotations

import json

from labbox.parsing import cli


def test_parse_then_search_through_the_json_index(tmp_path, capsys, synthetic_paper_pdf):
    pdf = tmp_path / "paper.pdf"
    pdf.write_bytes(synthetic_paper_pdf)
    index = tmp_path / "index.json"

    assert cli.main(["parse", "--pdf", str(pdf), "--box-id", "box-cli", "--json", str(index)]) == 0
    payload = json.loads(index.read_text(encoding="utf-8"))
    assert set(payload) == {"schema_version", "papers", "spans", "pages"}
    assert payload["papers"][0]["processing_status"] in ("completed", "partial")
    capsys.readouterr()

    rc = cli.main(
        ["search", "--index", str(index), "--box-id", "box-cli", "--query", "equilibrium capacity"]
    )
    out = capsys.readouterr().out
    assert rc == 0
    assert "第 1 页" in out
    assert "evidence_id=" in out

    capsys.readouterr()
    rc = cli.main(["search", "--index", str(index), "--box-id", "box-other", "--query", "equilibrium"])
    assert rc == 1
    assert "没有匹配" in capsys.readouterr().out


def test_failed_parse_does_not_write_an_index(tmp_path, capsys, scanned_pdf):
    pdf = tmp_path / "scan.pdf"
    pdf.write_bytes(scanned_pdf)
    index = tmp_path / "index.json"

    rc = cli.main(["parse", "--pdf", str(pdf), "--box-id", "box-cli", "--json", str(index)])

    assert rc == 1
    assert not index.exists()
    out = capsys.readouterr().out
    assert "processing_status: failed" in out
    assert "PARSE_PDF_NO_TEXT_LAYER" in out
    assert "OCR" in out


def test_rejects_an_index_in_the_wrong_shape(tmp_path, capsys):
    broken = tmp_path / "index.json"
    broken.write_text(json.dumps({"paper": {}}), encoding="utf-8")

    rc = cli.main(["search", "--index", str(broken), "--box-id", "b", "--query", "x"])

    assert rc == 2
    assert "索引" in capsys.readouterr().err


def test_pasted_text_and_demo_runs(tmp_path, capsys):
    text = tmp_path / "paste.txt"
    text.write_text(
        "稻壳生物炭对亚甲基蓝的吸附动力学研究\n\n"
        "摘要：考察投加量与初始浓度对去除率的影响，平衡吸附量达到 1.200 mg/g。\n\n"
        "3. 结果\n投加量为 5 g/L、转速 100 rpm 时去除率最高。\n",
        encoding="utf-8",
    )
    index = tmp_path / "index.json"

    rc = cli.main(["parse", "--text-file", str(text), "--box-id", "box-cli", "--json", str(index)])
    assert rc == 0
    out = capsys.readouterr().out
    assert "processing_status: completed" in out

    capsys.readouterr()
    assert cli.main(["demo"]) == 0
    printed = capsys.readouterr().out
    assert "PARSE_PDF_ENCRYPTED" in printed
    assert "PARSE_UNSUPPORTED_FORMAT" in printed
    assert "非真实论文" in printed
