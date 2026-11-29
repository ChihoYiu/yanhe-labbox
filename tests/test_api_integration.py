"""HTTP integration tests for the member-A handoff API.

These exercise the routes as member A will call them: one box, pasted text, CSV
upload, metadata review, experiment card, notes, retrieval, tasks and analysis
envelopes. Business modules keep their own tests; here we only assert the wire
contract (paths, envelope, status and the fields a screen switches on).
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

import labbox.api.app as api
from labbox.experiments.store import ExperimentStore
from labbox.notes.store import NoteStore
from labbox.parsing.store import PaperStore
from labbox.qa.store import QAStore
from labbox.tasks.analysis import AnalysisStore
from labbox.tasks.datasets import DatasetStore
from labbox.boxscope.registry import BoxRegistry


ZH_TEXT = """生物炭对亚甲基蓝的吸附动力学

摘要：本文以稻壳生物炭为吸附剂，考察投加量与温度对去除率的影响。

1. 材料与方法
吸附实验的投加量为 0.5 g，溶液体积 0.1 L，转速 100 rpm，温度 25 摄氏度，反应时间 120 分钟。

2. 结果
平衡吸附量为 46.2 mg/g，去除率为 92%。
拟二级动力学模型拟合优度为 0.999。
"""

CSV_TEXT = """组别,温度(℃),初始浓度(mg/L),吸附量(mg/g)
对照组,25,50,30.2
对照组,25,100,45.1
对照组,25,150,59.8
"""


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(api.runtime, "data_dir", tmp_path / "api")
    monkeypatch.setattr(api.runtime, "files_dir", tmp_path / "api" / "files")
    monkeypatch.setattr(
        api.runtime, "state_path", tmp_path / "api" / "state.json"
    )
    # SQLite is a second persistence path: isolate it too, and use JSON for tests,
    # or persist() writes the production /data/state.db inside a deployment.
    monkeypatch.setattr(api.runtime, "sqlite_path", tmp_path / "api" / "state.db")
    monkeypatch.setattr(api.runtime, "backend", "json")
    monkeypatch.setenv("LABBOX_ALLOW_DEV_QA", "1")
    api.runtime.upload_tickets = {}
    api.runtime.papers = PaperStore()
    api.runtime.registry = BoxRegistry()
    api.runtime.experiments = ExperimentStore(papers=api.runtime.papers)
    api.runtime.datasets = DatasetStore()
    api.runtime.analyses = AnalysisStore()
    api.runtime.qa = QAStore()
    api.runtime.notes = NoteStore()
    api.runtime.mappings = []
    api.runtime.compatibility = {}
    api.runtime.saved_analysis_ids = {}
    api.runtime.linked_papers = {}
    api.runtime.failed_papers = {}
    api.runtime.whiteboards = {}
    return TestClient(api.app)


def _box(client: TestClient) -> str:
    response = client.post(
        "/boxes", json={"name": "吸附实验", "description": "接口联调"}
    )
    assert response.status_code == 201
    return response.json()["data"]["id"]


def _paper(client: TestClient, box_id: str) -> str:
    response = client.post(
        f"/boxes/{box_id}/papers/text",
        json={"title": "生物炭吸附", "text": ZH_TEXT},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["processing_status"] in {"completed", "partial"}
    return body["data"]["id"]


def _dataset(client: TestClient, box_id: str) -> str:
    payload = CSV_TEXT.encode("utf-8")
    ticket = client.post(
        "/uploads/tickets",
        json={"file_name": "data.csv", "size": len(payload), "mime": "text/csv"},
    ).json()["data"]
    uploaded = client.put(
        ticket["upload_url"].replace("http://testserver", ""),
        content=payload,
        headers={"Content-Type": "text/csv"},
    )
    assert uploaded.status_code == 201
    created = client.post(
        f"/boxes/{box_id}/datasets",
        json={"file_id": ticket["file_id"], "file_name": "data.csv", "name": "吸附数据"},
    )
    assert created.status_code == 201
    return created.json()["data"]["id"]


def test_envelope_and_missing_box(client: TestClient):
    response = client.get("/boxes/not-a-box")
    assert response.status_code == 404
    body = response.json()
    assert body["processing_status"] == "failed"
    assert body["error"]["code"] == "NOT_FOUND"
    assert body["request_id"]


def test_box_paper_metadata_card_reader(client: TestClient):
    box_id = _box(client)
    paper_id = _paper(client, box_id)

    listing = client.get(f"/boxes/{box_id}/papers").json()["data"]
    assert [item["id"] for item in listing] == [paper_id]

    detail = client.get(f"/boxes/{box_id}/papers/{paper_id}").json()["data"]
    assert detail["spans"]
    assert detail["experiments"]

    report = client.get(
        f"/boxes/{box_id}/papers/{paper_id}/metadata"
    ).json()["data"]
    assert len(report["fields"]) == 7
    assert report["paper_id"] == paper_id

    reviewed = client.patch(
        f"/boxes/{box_id}/papers/{paper_id}/metadata",
        json={"fields": {"title": {"review_status": "confirmed"}}},
    ).json()
    assert reviewed["data"]["fields"][0]["review_status"] == "confirmed"

    experiments = client.get(
        f"/boxes/{box_id}/papers/{paper_id}/experiments"
    ).json()["data"]
    assert experiments
    experiment_id = experiments[0]["id"]

    card = client.get(
        f"/boxes/{box_id}/experiments/{experiment_id}/card"
    ).json()["data"]
    assert card["experiment_id"] == experiment_id
    assert card["sections"]

    evidence = client.get(
        f"/boxes/{box_id}/experiments/{experiment_id}/evidence",
        params={"field": "conditions[0]"},
    ).json()["data"]
    assert evidence["field_key"] == "conditions[0]"
    assert evidence["status"] in {"resolved", "no_evidence", "unresolved"}

    reader = client.get(
        f"/boxes/{box_id}/papers/{paper_id}/reader"
    ).json()["data"]
    assert reader["paper_id"] == paper_id
    assert reader["pages"]


def test_notes_feed_retrieval_and_search(client: TestClient):
    box_id = _box(client)
    _paper(client, box_id)

    created = client.post(
        f"/boxes/{box_id}/notes",
        json={"title": "预实验", "content": "温度 25 摄氏度下去除率最高。\n\n需要复做。"},
    )
    assert created.status_code == 201
    note_id = created.json()["data"]["id"]
    assert len(client.get(f"/boxes/{box_id}/notes").json()["data"]) == 1

    retrieval = client.post(
        f"/boxes/{box_id}/retrieval",
        json={"question": "温度 25 摄氏度下去除率如何", "limit": 5},
    ).json()
    assert retrieval["processing_status"] in {"completed", "partial"}
    assert retrieval["data"]["box_id"] == box_id

    search = client.get(
        f"/boxes/{box_id}/search", params={"query": "25", "limit": 5}
    ).json()
    assert search["data"]["box_id"] == box_id
    assert search["data"]["count"] >= 1

    updated = client.patch(f"/notes/{note_id}", json={"title": "预实验（更新）"})
    assert updated.json()["data"]["title"] == "预实验（更新）"
    client.delete(f"/notes/{note_id}")
    assert client.get(f"/boxes/{box_id}/notes").json()["data"] == []

    index = client.get(f"/boxes/{box_id}/index").json()["data"]
    assert index["record_count"] >= 1
    audit = client.get(f"/boxes/{box_id}/audit").json()["data"]
    assert audit["box_id"] == box_id


def test_task_endpoint_envelope(client: TestClient):
    box_id = _box(client)
    paper_id = _paper(client, box_id)

    summary = client.post(
        f"/boxes/{box_id}/tasks",
        json={
            "task_type": "paper_summary",
            "question": "总结这篇论文",
            "paper_ids": [paper_id],
        },
    ).json()
    assert summary["task_type"] == "paper_summary"
    assert summary["processing_status"] in {"completed", "partial", "failed"}
    assert "data" in summary and "warnings" in summary

    answer = client.post(
        f"/boxes/{box_id}/tasks",
        json={"task_type": "box_qa", "question": "温度是多少？"},
    ).json()
    assert answer["task_type"] == "box_qa"
    assert answer["qa_id"]
    records = client.get(f"/boxes/{box_id}/qa/messages").json()["data"]
    assert records


def test_dataset_mapping_and_analysis_envelope(client: TestClient):
    box_id = _box(client)
    paper_id = _paper(client, box_id)
    dataset_id = _dataset(client, box_id)

    dataset = client.get(f"/datasets/{dataset_id}").json()["data"]
    assert dataset["row_count"] == 3
    assert dataset["box_id"] == box_id

    mapping = client.post(
        f"/datasets/{dataset_id}/mappings",
        json={
            "column_name": dataset["columns"][0]["name"],
            "standard_name": "组别",
            "paper_variable_name": "组别",
            "paper_id": paper_id,
        },
    )
    assert mapping.status_code == 201
    mapping_id = mapping.json()["data"]["id"]
    confirmed = client.patch(
        f"/mappings/{mapping_id}", json={"review_status": "confirmed"}
    )
    assert confirmed.json()["data"]["review_status"] == "confirmed"

    result = client.post(
        f"/boxes/{box_id}/analyses",
        json={
            "analysis_type": "data_summary",
            "dataset_id": dataset_id,
            "paper_ids": [paper_id],
        },
    )
    body = result.json()
    assert body["processing_status"] in {"completed", "partial", "failed"}
    assert "data" in body


def test_upload_pdf_then_import(client: TestClient):
    box_id = _box(client)
    payload = b"%PDF-1.4\nnot a real pdf"
    ticket = client.post(
        "/uploads/tickets",
        json={
            "file_name": "paper.pdf",
            "size": len(payload),
            "mime": "application/pdf",
        },
    ).json()["data"]
    uploaded = client.put(
        ticket["upload_url"].replace("http://testserver", ""),
        content=payload,
        headers={"Content-Type": "application/pdf"},
    )
    assert uploaded.status_code == 201
    response = client.post(
        f"/boxes/{box_id}/papers/file",
        json={"file_id": ticket["file_id"], "file_name": "paper.pdf"},
    )
    body = response.json()
    assert body["processing_status"] in {"failed", "partial", "completed"}
    assert body["data"]["processing_status"] in {"failed", "partial", "completed"}


def test_qa_reads_notes_and_returns_citations(client: TestClient):
    box_id = _box(client)
    _paper(client, box_id)
    client.post(
        f"/boxes/{box_id}/notes",
        json={"content": "温度 25 摄氏度下去除率最高。"},
    )
    response = client.post(
        f"/boxes/{box_id}/qa", json={"question": "去除率是多少？"}
    ).json()
    assert response["processing_status"] in {"completed", "partial"}
    assert not any("笔记不可用" in warning for warning in response["warnings"])
    assert response["data"]["citations"]
    assert any("占位" in warning for warning in response["warnings"])


def test_translation_refusal_is_failed_envelope(client: TestClient):
    box_id = _box(client)
    paper_id = _paper(client, box_id)
    response = client.post(f"/papers/{paper_id}/translate")
    body = response.json()
    assert body["processing_status"] == "failed"
    assert body["error"]["code"] == "TRANSLATE_TARGET_EQUALS_SOURCE"
    assert body["data"] is None


def test_box_scope_header_hides_other_box_object(client: TestClient):
    box_id = _box(client)
    paper_id = _paper(client, box_id)
    other = client.post("/boxes", json={"name": "另一个盒子"}).json()["data"]["id"]
    hidden = client.get(f"/papers/{paper_id}", headers={"X-Box-Id": other})
    assert hidden.status_code == 404
    assert hidden.json()["error"]["code"] == "NOT_FOUND"
    visible = client.get(f"/papers/{paper_id}", headers={"X-Box-Id": box_id})
    assert visible.status_code == 200
    assert visible.json()["data"]["id"] == paper_id


def test_csv_upload_ticket_uses_dataset_limit(client: TestClient):
    too_large = client.post(
        "/uploads/tickets",
        json={
            "file_name": "large.csv",
            "size": 11 * 1024 * 1024,
            "mime": "text/csv",
        },
    )
    body = too_large.json()
    assert too_large.status_code == 413
    assert body["error"]["code"] == "FILE_TOO_LARGE"
    assert body["error"]["details"]["max_bytes"] == 10 * 1024 * 1024

    ticket = client.post(
        "/uploads/tickets",
        json={"file_name": "small.csv", "size": 10, "mime": "text/csv"},
    ).json()["data"]
    assert ticket["max_bytes"] == 10 * 1024 * 1024


def _map_columns(client: TestClient, box_id: str, dataset_id: str, paper_id: str):
    dataset = client.get(f"/datasets/{dataset_id}").json()["data"]
    roles = {
        dataset["columns"][0]["name"]: ("group", "group"),
        dataset["columns"][1]["name"]: ("temperature", "x"),
        dataset["columns"][2]["name"]: ("initial_concentration", "x"),
        dataset["columns"][3]["name"]: ("equilibrium_capacity", "y"),
    }
    for column_name, (standard_name, role) in roles.items():
        saved = client.post(
            f"/datasets/{dataset_id}/mappings",
            json={
                "box_id": box_id,
                "column_name": column_name,
                "standard_name": standard_name,
                "paper_variable_name": standard_name,
                "paper_id": paper_id,
                "role": role,
                "review_status": "confirmed",
            },
        )
        assert saved.status_code == 201


def test_data_summary_reports_one_mapping_per_role(client: TestClient):
    box_id = _box(client)
    paper_id = _paper(client, box_id)
    dataset_id = _dataset(client, box_id)
    _map_columns(client, box_id, dataset_id, paper_id)

    body = client.post(
        f"/boxes/{box_id}/analyses",
        json={
            "analysis_type": "data_summary",
            "dataset_id": dataset_id,
            "paper_ids": [paper_id],
        },
    ).json()
    assert body["processing_status"] == "completed"
    names = {metric["name"] for metric in body["data"]["metrics"]}
    assert any(name.startswith("temperature.") for name in names)
    # The second x mapping must not be reported with the first column's values.
    assert not any(name.startswith("initial_concentration.") for name in names)


def test_curve_fit_gate_returns_structured_result(client: TestClient):
    box_id = _box(client)
    paper_id = _paper(client, box_id)
    dataset_id = _dataset(client, box_id)
    _map_columns(client, box_id, dataset_id, paper_id)

    response = client.post(
        f"/boxes/{box_id}/analyses",
        json={
            "analysis_type": "curve_fit",
            "dataset_id": dataset_id,
            "paper_ids": [paper_id],
        },
    )
    assert response.status_code != 500
    body = response.json()
    assert body["processing_status"] in {"failed", "partial", "completed"}
    data = body.get("data") or {}
    assert data.get("fit_state") in {"blocked", "needs_confirmation", "ready"}


def test_confirm_comparability_accepts_raw_dimensions(client: TestClient):
    box_id = _box(client)
    paper_id = _paper(client, box_id)
    dataset_id = _dataset(client, box_id)
    _map_columns(client, box_id, dataset_id, paper_id)

    created = client.post(
        f"/boxes/{box_id}/analyses",
        json={
            "analysis_type": "comparability_check",
            "dataset_id": dataset_id,
            "paper_ids": [paper_id],
        },
    ).json()["data"]
    unknown = sorted(
        {
            item["dimension"]
            for item in created["comparability_checks"]
            if item["status"]
            in {"conversion_required", "needs_confirmation", "not_reported"}
        }
    )
    if not unknown:
        return
    confirmed = client.post(
        f"/analyses/{created['id']}/comparability-confirmation",
        json={"confirmed_dimensions": unknown},
    ).json()
    assert confirmed["processing_status"] in {"completed", "partial"}
    assert confirmed["data"]["comparability_status"] == "comparable"


def test_health_reports_model_capabilities(client: TestClient):
    body = client.get("/health").json()["data"]
    assert body["status"] == "ok"
    assert isinstance(body["llm_configured"], bool)
    assert body["qa_client"]
    assert body["translation_client"]


def test_clear_qa_history_requires_confirmation(client: TestClient):
    box_id = _box(client)
    _paper(client, box_id)
    client.post(f"/boxes/{box_id}/qa", json={"question": "去除率是多少？"})
    refused = client.delete(f"/boxes/{box_id}/qa/messages")
    assert refused.status_code == 422
    assert refused.json()["error"]["code"] == "CONFIRM_REQUIRED"

    cleared = client.delete(
        f"/boxes/{box_id}/qa/messages", params={"confirm": "true"}
    ).json()
    assert cleared["data"]["removed"] >= 1
    assert client.get(f"/boxes/{box_id}/qa/messages").json()["data"] == []


def test_data_summary_chart_contains_points(client: TestClient):
    box_id = _box(client)
    paper_id = _paper(client, box_id)
    dataset_id = _dataset(client, box_id)
    _map_columns(client, box_id, dataset_id, paper_id)

    body = client.post(
        f"/boxes/{box_id}/analyses",
        json={
            "analysis_type": "data_summary",
            "dataset_id": dataset_id,
            "paper_ids": [paper_id],
        },
    ).json()
    charts = (body.get("data") or {}).get("charts") or []
    assert charts
    assert any(
        series.get("points")
        for chart in charts
        for series in chart.get("series") or []
    )


def test_standard_variables_endpoint(client: TestClient):
    body = client.get("/standard-variables").json()
    assert body["processing_status"] == "completed"
    assert body["data"]["version"]
    names = {item["name"] for item in body["data"]["variables"]}
    assert {"温度", "初始浓度", "平衡吸附量"} <= names
    box_id = _box(client)
    box_body = client.get(f"/boxes/{box_id}/standard-variables").json()
    assert box_body["data"]["box_id"] == box_id


def test_whiteboard_shared_snapshot_and_version_conflict(client: TestClient):
    box_id = _box(client)
    empty = client.get(f"/boxes/{box_id}/whiteboard").json()["data"]
    assert empty["version"] == 0
    node = {"id": "paper-a", "type": "paper", "position": {"x": 10, "y": 20}, "data": {"label": "A"}}
    saved = client.put(
        f"/boxes/{box_id}/whiteboard",
        json={"nodes": [node], "edges": [], "base_version": 0},
    ).json()["data"]
    assert saved["version"] == 1
    assert saved["nodes"][0]["id"] == "paper-a"
    conflict = client.put(
        f"/boxes/{box_id}/whiteboard",
        json={"nodes": [], "edges": [], "base_version": 0},
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "WHITEBOARD_VERSION_CONFLICT"
    loaded = client.get(f"/boxes/{box_id}/whiteboard").json()["data"]
    assert loaded["version"] == 1
    assert loaded["nodes"][0]["id"] == "paper-a"


def test_openapi_has_typed_request_bodies_and_created_status(client: TestClient):
    schema = client.get("/openapi.json").json()
    schemas = schema["components"]["schemas"]
    box = schemas["BoxCreate"]
    assert box["required"] == ["name"]
    assert "name" in box["properties"]
    qa = schemas["QAAsk"]
    assert qa["required"] == ["question"]
    assert "201" in schema["paths"]["/boxes"]["post"]["responses"]
    assert "200" not in schema["paths"]["/boxes"]["post"]["responses"]


def test_access_token_guard(client: TestClient, monkeypatch):
    monkeypatch.setenv("LABBOX_ACCESS_TOKEN", "demo-secret")
    try:
        assert client.get("/health").status_code == 200
        denied = client.get("/boxes")
        assert denied.status_code == 401
        assert denied.json()["error"]["code"] == "UNAUTHORIZED"
        allowed = client.get(
            "/boxes", headers={"Authorization": "Bearer demo-secret"}
        )
        assert allowed.status_code == 200
    finally:
        monkeypatch.delenv("LABBOX_ACCESS_TOKEN", raising=False)


def test_rate_limit_guard(client: TestClient, monkeypatch):
    box_id = _box(client)
    _paper(client, box_id)
    monkeypatch.setenv("LABBOX_RATE_LIMIT_PER_MINUTE", "1")
    try:
        first = client.post(
            f"/boxes/{box_id}/qa", json={"question": "去除率是多少？"}
        )
        second = client.post(
            f"/boxes/{box_id}/qa", json={"question": "平衡吸附量是多少？"}
        )
        assert first.status_code == 200
        assert second.status_code == 429
        assert second.json()["error"]["code"] == "RATE_LIMITED"
    finally:
        monkeypatch.delenv("LABBOX_RATE_LIMIT_PER_MINUTE", raising=False)


def test_qa_context_does_not_change_stored_question(client: TestClient):
    box_id = _box(client)
    paper_id = _paper(client, box_id)
    body = client.post(
        f"/boxes/{box_id}/qa",
        json={
            "question": "温度是多少？",
            "context": {
                "paper_id": paper_id,
                "paper_title": "生物炭吸附",
                "page_number": 1,
                "paragraph_index": 1,
                "excerpt": "温度 25 摄氏度",
            },
        },
    ).json()
    assert body["processing_status"] in {"completed", "partial", "failed"}
    records = client.get(f"/boxes/{box_id}/qa/messages").json()["data"]
    assert records[-1]["question"] == "温度是多少？"


def test_sqlite_backend_persists_state(tmp_path, monkeypatch):
    import labbox.api.app as api

    monkeypatch.setenv("LABBOX_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("LABBOX_STORAGE_BACKEND", "sqlite")
    first = api.Runtime()
    box = first.registry.create(
        name="SQLite 盒子", owner_user_id=api.LOCAL_USER_ID
    )
    first.persist()
    assert (tmp_path / "state.db").is_file()
    assert (tmp_path / "state.json").is_file()

    second = api.Runtime()
    assert second.backend == "sqlite"
    assert second.registry.get(box.id) is not None


def test_ocr_empty_detection():
    from labbox.parsing.ocr import _empty_ocr

    assert _empty_ocr("由于图片中没有任何文字内容，因此没有可供识别的文字。")
    assert _empty_ocr("   ")
    assert not _empty_ocr("Rice husk biochar reduced methylene blue by 92 percent.")


def test_reextract_experiments(client: TestClient):
    box_id = _box(client)
    paper_id = _paper(client, box_id)
    single = client.post(f"/papers/{paper_id}/reextract").json()
    assert single["processing_status"] in {"completed", "partial"}
    assert single["data"]
    bulk = client.post(f"/boxes/{box_id}/experiments/reextract").json()
    assert bulk["data"]["experiments"] >= 1
    experiments = client.get(
        f"/boxes/{box_id}/papers/{paper_id}/experiments"
    ).json()["data"]
    assert experiments


def test_delete_box_requires_confirmation_and_cascades(client: TestClient):
    box_id = _box(client)
    _paper(client, box_id)
    _dataset(client, box_id)
    refused = client.delete(f"/boxes/{box_id}")
    assert refused.status_code == 422
    assert refused.json()["error"]["code"] == "CONFIRM_REQUIRED"

    removed = client.delete(f"/boxes/{box_id}", params={"confirm": "true"}).json()
    assert removed["data"]["papers"] >= 1
    assert removed["data"]["datasets"] >= 1
    assert client.get(f"/boxes/{box_id}").status_code == 404
    assert all(item["id"] != box_id for item in client.get("/boxes").json()["data"])
