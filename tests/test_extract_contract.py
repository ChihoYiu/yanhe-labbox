"""Contract conformance for `ExperimentInfo` and its nested structures.

Field lists are copied from docs/数据结构与接口字段约定.md sections 6, 6.1 and 6.2
so that member A's card view and this extractor cannot drift apart silently.
"""

from __future__ import annotations

import json

from labbox.extraction import (
    StructuredValue,
    Variable,
    audit_provenance,
    extract_experiments,
    limitation_key,
    name_key,
    research_object_key,
)
from labbox.extraction.models import experiment_from_dict
from labbox.parsing import parse_pasted_text
from labbox.parsing.models import SCHEMA_VERSION, async_response

BOX = "box-66666666-6666-6666-6666-666666666666"

# docs section 6, in table order.
EXPERIMENT_FIELDS = [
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
]
# docs section 6.1.
VALUE_FIELDS = [
    "name",
    "raw_value",
    "normalized_value",
    "normalized_unit",
    "unit",
    "evidence_ids",
    "review_status",
]
VARIABLE_FIELDS = VALUE_FIELDS + ["role", "data_type"]

PAPER = (
    "Biochar for methylene blue removal\n\n"
    "Batch adsorption experiments were performed to evaluate methylene blue removal "
    "by rice husk biochar.\n\n"
    "Rice husk was pyrolysed at 600 degrees Celsius for 2 h. Adsorbent dose was 0.5 g "
    "in 0.1 L solution at 25 degrees Celsius and 100 rpm, and the contact time was 120 min.\n\n"
    "The equilibrium adsorption capacity reached 46.2 mg/g and the removal efficiency was 92%.\n\n"
    "This study only examined single-dye solutions, and competitive adsorption in real "
    "effluent was not tested.\n"
)


def _extract():
    parsed = parse_pasted_text(PAPER, box_id=BOX)
    result = extract_experiments(parsed.paper, parsed.spans, box_id=BOX)
    return parsed, result


def test_field_lists_match_the_contract_tables():
    parsed, result = _extract()
    assert result.records, result.warnings

    assert list(result.records[0].to_dict().keys()) == EXPERIMENT_FIELDS
    entry = result.records[0].conditions[0]
    assert list(entry.to_dict().keys()) == VALUE_FIELDS
    variable = result.records[0].variables[0]
    assert list(variable.to_dict().keys()) == VARIABLE_FIELDS


def test_record_carries_box_and_paper_identity_and_schema_version():
    parsed, result = _extract()
    for record in result.records:
        assert record.box_id == BOX
        assert record.paper_id == parsed.paper.id
        assert record.schema_version == SCHEMA_VERSION
        assert record.created_at.endswith("Z") and record.updated_at.endswith("Z")


def test_missing_values_are_null_and_empty_lists_not_placeholders():
    parsed, result = _extract()
    payload = json.loads(json.dumps(result.to_payload()))
    for record in payload["experiments"]:
        for category in ("materials", "methods", "variables", "conditions", "results"):
            assert isinstance(record[category], list)
        assert isinstance(record["limitations"], list)
        for entry in record["conditions"] + record["results"]:
            if entry["raw_value"] is None:
                assert entry["normalized_value"] is None
            if entry["normalized_value"] is None:
                assert entry["normalized_unit"] is None
            assert entry["review_status"] in ("pending", "confirmed", "needs_review")


def test_field_evidence_keys_follow_section_6_2():
    parsed, result = _extract()
    record = result.records[0]
    assert research_object_key() == "research_object"
    assert name_key() == "name"
    assert limitation_key(1) == "limitations[1]"
    assert "research_object" in record.field_evidence
    for position in range(len(record.limitations)):
        assert record.field_evidence.get(limitation_key(position)), (
            "每条 limitations 都要有自己的出处键"
        )
    # Nested entries carry their own evidence_ids and therefore need no key.
    for category in ("materials", "methods", "variables", "conditions", "results"):
        assert all(f"{category}[" not in key for key in record.field_evidence)


def test_record_evidence_ids_are_the_union_of_field_sources():
    parsed, result = _extract()
    for record in result.records:
        used: set[str] = set()
        for entry in record.entries():
            used.update(entry.evidence_ids)
        for ids in record.field_evidence.values():
            used.update(ids)
        assert set(record.evidence_ids) == used


def test_serialised_records_reload_without_losing_provenance():
    parsed, result = _extract()
    payload = json.loads(json.dumps(result.export()))
    reloaded = [experiment_from_dict(raw) for raw in payload["data"]["experiments"]]

    assert audit_provenance(reloaded, parsed.spans) == []
    assert [record.to_dict() for record in reloaded] == [
        record.to_dict() for record in result.records
    ]


def test_async_response_uses_the_unified_task_shape():
    parsed, result = _extract()
    response = async_response(result, request_id="req-extract")

    assert set(response) == {"request_id", "processing_status", "data", "warnings", "error"}
    assert response["request_id"] == "req-extract"
    assert response["processing_status"] in ("completed", "partial")
    assert response["error"] is None
    assert set(response["data"]) == {"box_id", "paper_id", "experiments"}


def test_machine_extraction_never_reports_confirmed():
    parsed, result = _extract()
    statuses = {result.status.value}
    for record in result.records:
        statuses.add(record.review_status)
        statuses.update(entry.review_status for entry in record.entries())
    assert "confirmed" not in statuses


def test_structured_value_and_variable_are_dataclasses_of_the_contract_types():
    entry = StructuredValue(name="temperature", raw_value="25 °C", evidence_ids=["e-1"])
    variable = Variable(name="temperature", raw_value="25 °C", role="independent", data_type="number")

    assert entry.to_dict()["review_status"] == "pending"
    assert variable.to_dict()["role"] == "independent"
    assert variable.to_dict()["normalized_value"] is None
    assert isinstance(entry, StructuredValue) and isinstance(variable, StructuredValue)
