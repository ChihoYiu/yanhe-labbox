"""任务 5.2：CSV 字段识别、预览与数据摘要。

The tests use small inline CSVs rather than a fixture file so each recognition rule
(mixed values, unit clues, missing markers, row alignment) is visible in the test
that asserts it.
"""

from __future__ import annotations

import pytest

from labbox.boxscope.models import Dataset
from labbox.tasks import datasets as datasets_module
from labbox.tasks.datasets import (
    DATASET_DELIMITER_UNSUPPORTED,
    DATASET_ENCODING_UNSUPPORTED,
    DATASET_FILE_TOO_LARGE,
    DATASET_HEADER_INVALID,
    DATASET_TOO_MANY_COLUMNS,
    DATASET_TOO_MANY_ROWS,
    DATASET_ROW_STRUCTURE_INVALID,
    DATASET_UNREADABLE,
    DatasetError,
    DatasetStore,
    read_csv,
)

BOX = "box-dataset-fixture"


def column(dataset: Dataset, name: str) -> dict:
    return next(item for item in dataset.columns if item["name"] == name)


def test_profiles_columns_and_keeps_preview_column_value_mapping():
    csv_text = """组别,温度(℃),初始浓度(mg/L),吸附量(mg/g),备注
对照组,25,50,30.2,空白对照实验
对照组,25,100,45.1,第二次重复测定
改性组,25,150,59.8,第三次重复测定
改性组,25,50,50.3,低温条件测定
改性组,25,100,65.4,高温条件测定
改性组,25,150,79.9,验证性重复测定
"""
    table = read_csv(csv_text, box_id=BOX, name="吸附实验数据")
    dataset = table.dataset

    assert dataset.row_count == 6
    assert dataset.column_count == 5
    assert dataset.processing_status == "completed"
    assert dataset.summary["row_count"] == 6
    assert dataset.summary["column_count"] == 5
    assert dataset.summary["columns_by_type"]["number"] == 3
    assert dataset.summary["columns_by_type"]["category"] == 1
    assert dataset.summary["columns_by_type"]["text"] == 1

    assert dataset.preview_rows[0] == {
        "组别": "对照组",
        "温度(℃)": "25",
        "初始浓度(mg/L)": "50",
        "吸附量(mg/g)": "30.2",
        "备注": "空白对照实验",
    }
    assert len(dataset.preview_rows) == 6

    temperature = column(dataset, "温度(℃)")
    assert temperature["name"] == "温度(℃)"
    assert temperature["display_name"] == "温度"
    assert temperature["data_type"] == "number"
    assert temperature["unit"] == "℃"
    assert temperature["unit_source"] == "header"
    assert temperature["role"] == "independent"
    assert temperature["review_status"] == "pending"


def test_statistics_use_parsed_values_and_zero_is_not_missing():
    csv_text = """浓度(mg/L),采样日期,组别,备注
0,2024-01-02,甲,第一次
2,2024-03-01,甲,第二次
4,2024-02-01,乙,第三次
NA,,乙,第四次
"""
    table = read_csv(csv_text, box_id=BOX, name="统计口径")
    dataset = table.dataset

    concentration = column(dataset, "浓度(mg/L)")
    stats = concentration["statistics"]
    assert concentration["missing_count"] == 1
    assert concentration["missing_markers"] == ["NA"]
    assert stats["total_count"] == 4
    assert stats["valid_count"] == 3
    assert stats["missing_count"] == 1
    assert stats["zero_count"] == 1
    assert stats["min"] == 0.0
    assert stats["max"] == 4.0
    assert stats["mean"] == 2.0
    assert stats["median"] == 2.0
    assert stats["sd"] == pytest.approx(2.0)

    date_column = column(dataset, "采样日期")
    assert date_column["data_type"] == "datetime"
    assert date_column["statistics"]["min"] == "2024-01-02"
    assert date_column["statistics"]["max"] == "2024-03-01"
    assert date_column["statistics"]["mean"] is None

    group = column(dataset, "组别")
    assert group["data_type"] == "category"
    assert group["statistics"]["unique_count"] == 2
    assert group["statistics"]["top_values"][0] == {"value": "甲", "count": 2}
    assert group["statistics"]["mean"] is None

    note = column(dataset, "备注")
    assert note["data_type"] == "text"
    assert note["statistics"]["valid_count"] == 4
    assert note["statistics"]["min"] is None
    assert note["statistics"]["unique_count"] is None

    assert dataset.summary["missing_cells"] == 2
    assert dataset.summary["missing_value_rule"].startswith("空单元格")
    for item in dataset.columns:
        stats = item["statistics"]
        assert stats["valid_count"] + stats["missing_count"] == stats["total_count"]


def test_single_value_explains_that_standard_deviation_is_unavailable():
    table = read_csv("读数\n3.5\n", box_id=BOX)
    stats = column(table.dataset, "读数")["statistics"]

    assert stats["valid_count"] == 1
    assert stats["mean"] == 3.5
    assert stats["sd"] is None
    assert "标准差无法计算" in stats["basis"]


def test_mixed_values_become_needs_review_and_no_numeric_summary_is_faked():
    csv_text = """读数
1.0
2.0
<0.5
4.0
"""
    table = read_csv(csv_text, box_id=BOX, name="混合列")
    dataset = table.dataset
    readings = column(dataset, "读数")

    assert readings["data_type"] == "mixed"
    assert readings["review_status"] == "needs_review"
    assert readings["value_profile"] == {
        "non_missing_count": 4,
        "numeric_count": 3,
        "datetime_count": 0,
        "other_count": 1,
    }
    assert readings["statistics"]["valid_count"] == 4
    assert readings["statistics"]["unparsed_count"] == 1
    assert readings["statistics"]["mean"] is None
    assert readings["statistics"]["min"] is None
    assert readings["statistics"]["top_values"] is None
    assert readings["review_reasons"]
    assert dataset.processing_status == "partial"
    assert "mixed" in dataset.warnings[0]


def test_mixed_column_with_cell_units_keeps_unit_null_and_explains():
    csv_text = """读数
1.0 mg/L
可疑
"""
    table = read_csv(csv_text, box_id=BOX, name="混合单位")
    readings = column(table.dataset, "读数")

    assert readings["data_type"] == "mixed"
    assert readings["unit"] is None
    assert any("部分数值带单位" in reason for reason in readings["review_reasons"])


def test_invalid_date_makes_the_column_mixed_instead_of_silently_dropped():
    csv_text = """采样日期
2024-01-02
2024-02-03
2024-02-30
"""
    table = read_csv(csv_text, box_id=BOX, name="日期异常")
    dates = column(table.dataset, "采样日期")

    assert dates["data_type"] == "mixed"
    assert dates["review_status"] == "needs_review"
    assert dates["value_profile"]["datetime_count"] == 2
    assert dates["value_profile"]["other_count"] == 1
    assert dates["statistics"]["min"] is None
    assert table.dataset.processing_status == "partial"


def test_unit_from_cells_only_when_every_number_agrees():
    csv_text = """读数
1.0 mg/L
2.0 mg/L
3.0 mg/L
"""
    table = read_csv(csv_text, box_id=BOX, name="单元格单位")
    readings = column(table.dataset, "读数")

    assert readings["data_type"] == "number"
    assert readings["unit"] == "mg/L"
    assert readings["unit_source"] == "cells"
    assert readings["review_status"] == "pending"
    assert readings["statistics"]["mean"] == 2.0


def test_common_chinese_units_in_cells_are_recognized():
    csv_text = """读数
1.0 毫克/升
2.0 毫克/升
"""
    table = read_csv(csv_text, box_id=BOX, name="中文单位")
    readings = column(table.dataset, "读数")

    assert readings["data_type"] == "number"
    assert readings["unit"] == "毫克/升"
    assert readings["unit_source"] == "cells"
    assert readings["statistics"]["mean"] == 1.5


def test_inconsistent_cell_units_stay_null_and_need_review():
    csv_text = """读数
1.0 mg/L
2.0 µg/L
"""
    table = read_csv(csv_text, box_id=BOX, name="单位不一致")
    readings = column(table.dataset, "读数")

    assert readings["data_type"] == "number"
    assert readings["unit"] is None
    assert readings["unit_source"] is None
    assert readings["review_status"] == "needs_review"
    assert any("单位" in reason for reason in readings["review_reasons"])
    assert table.dataset.processing_status == "partial"


def test_bracketed_header_comment_is_not_mistaken_for_a_unit():
    csv_text = """备注（说明）
甲
乙
"""
    table = read_csv(csv_text, box_id=BOX, name="表头注释")
    note = column(table.dataset, "备注（说明）")

    assert note["unit"] is None
    assert note["unit_source"] is None
    assert note["display_name"] == "备注（说明）"


def test_header_unit_conflicting_with_cell_unit_is_not_chosen():
    csv_text = """浓度(mg/L)
1.0 g/L
2.0 g/L
"""
    table = read_csv(csv_text, box_id=BOX, name="单位冲突")
    concentration = column(table.dataset, "浓度(mg/L)")

    assert concentration["unit"] is None
    assert concentration["review_status"] == "needs_review"
    assert any("不一致" in reason for reason in concentration["review_reasons"])


def test_identifier_names_and_leading_zero_numbers_are_not_treated_as_quantities():
    csv_text = """编号,样本号,读数
001,7,1.0
002,8,2.0
003,9,3.0
"""
    table = read_csv(csv_text, box_id=BOX, name="编号列")
    dataset = table.dataset
    code = column(dataset, "编号")
    sample = column(dataset, "样本号")

    assert code["role"] == "identifier"
    assert code["data_type"] == "category"
    assert code["statistics"]["mean"] is None
    assert code["statistics"]["unique_count"] == 3
    assert code["review_status"] == "needs_review"
    assert sample["role"] == "identifier"
    assert sample["data_type"] == "category"


def test_preview_is_capped_at_twenty_rows():
    lines = ["值"] + [str(index) for index in range(25)]
    table = read_csv("\n".join(lines) + "\n", box_id=BOX)
    dataset = table.dataset

    assert dataset.row_count == 25
    assert len(dataset.preview_rows) == 20
    assert dataset.summary["preview_row_count"] == 20
    assert dataset.preview_rows[0] == {"值": "0"}
    assert dataset.preview_rows[-1] == {"值": "19"}
    assert dataset.columns[0]["statistics"]["valid_count"] == 25


def test_misaligned_rows_are_skipped_with_a_warning_not_shifted():
    csv_text = """组别,读数
甲,1.0
乙
丙,3.0,多余
丁,4.0
"""
    table = read_csv(csv_text, box_id=BOX, name="错位行")
    dataset = table.dataset

    assert dataset.row_count == 2
    assert table.rows == [{"组别": "甲", "读数": "1.0"}, {"组别": "丁", "读数": "4.0"}]
    assert dataset.summary["skipped_row_count"] == 2
    assert dataset.processing_status == "partial"
    assert any("列数与表头不一致" in warning for warning in dataset.warnings)


def test_header_only_file_is_partial_and_explains_why():
    table = read_csv("组别,读数\n", box_id=BOX, name="空表")
    dataset = table.dataset

    assert dataset.row_count == 0
    assert dataset.processing_status == "partial"
    assert dataset.summary["total_cells"] == 0
    assert dataset.columns[0]["review_status"] == "needs_review"
    assert any("没有数据行" in warning for warning in dataset.warnings)


def test_empty_header_duplicate_header_and_data_only_file_are_refused():
    for text in ("a,,c\n1,2,3\n", "a,A\n1,2\n", "1,2\n3,4\n"):
        with pytest.raises(DatasetError) as caught:
            read_csv(text, box_id=BOX)
        assert caught.value.code == DATASET_HEADER_INVALID
        assert caught.value.to_dict()["message"] == str(caught.value)


def test_multiline_header_is_refused_because_the_contract_is_one_header_row():
    with pytest.raises(DatasetError) as caught:
        read_csv('"第一行\n第二行",读数\n1,2\n', box_id=BOX)
    assert caught.value.code == DATASET_HEADER_INVALID
    assert "单行" in str(caught.value)


def test_semicolon_and_tab_files_are_refused_with_a_reason():
    with pytest.raises(DatasetError) as semicolon:
        read_csv("a;b\n1;2\n", box_id=BOX)
    assert semicolon.value.code == DATASET_DELIMITER_UNSUPPORTED
    assert "分号" in str(semicolon.value)

    with pytest.raises(DatasetError) as tab:
        read_csv("a\tb\n1\t2\n", box_id=BOX)
    assert tab.value.code == DATASET_DELIMITER_UNSUPPORTED


def test_encoding_reports_utf8_and_strips_a_utf8_bom():
    plain = read_csv("a\n1\n", box_id=BOX)
    assert plain.dataset.encoding == "utf-8"

    with_bom = read_csv("\ufeffa\n1\n".encode("utf-8"), box_id=BOX, file_name="bom.csv")
    assert with_bom.dataset.encoding == "utf-8-sig"
    assert with_bom.dataset.columns[0]["name"] == "a"


def test_utf16_bom_is_refused_instead_of_read_as_one_column():
    raw = "组别,读数\n甲,1\n".encode("utf-16")
    with pytest.raises(DatasetError) as caught:
        read_csv(raw, box_id=BOX, file_name="utf16.csv")
    assert caught.value.code == DATASET_ENCODING_UNSUPPORTED
    assert "UTF-8" in str(caught.value)


def test_limits_are_refused_not_truncated(monkeypatch):
    monkeypatch.setattr(datasets_module, "MAX_ROWS", 2)
    with pytest.raises(DatasetError) as rows:
        read_csv("a\n1\n2\n3\n", box_id=BOX)
    assert rows.value.code == DATASET_TOO_MANY_ROWS

    monkeypatch.setattr(datasets_module, "MAX_COLUMNS", 2)
    with pytest.raises(DatasetError) as columns:
        read_csv("a,b,c\n1,2,3\n", box_id=BOX)
    assert columns.value.code == DATASET_TOO_MANY_COLUMNS

    monkeypatch.setattr(datasets_module, "MAX_BYTES", 4)
    with pytest.raises(DatasetError) as size:
        read_csv("a,b\n1,2\n", box_id=BOX)
    assert size.value.code == DATASET_FILE_TOO_LARGE


def test_file_path_is_size_checked_before_reading(tmp_path, monkeypatch):
    monkeypatch.setattr(datasets_module, "MAX_BYTES", 4)
    path = tmp_path / "large.csv"
    path.write_text("a,b\n1,2\n", encoding="utf-8")

    with pytest.raises(DatasetError) as caught:
        read_csv(path, box_id=BOX)
    assert caught.value.code == DATASET_FILE_TOO_LARGE
    assert caught.value.details["file_size_bytes"] > 4


def test_malformed_quoting_is_refused_instead_of_read_into_a_wrong_column():
    with pytest.raises(DatasetError) as caught:
        read_csv('a,b\n"未闭合,2\n', box_id=BOX)
    assert caught.value.code == DATASET_UNREADABLE


def test_all_rows_misaligned_is_a_structural_failure():
    with pytest.raises(DatasetError) as caught:
        read_csv("a,b\n1\n2\n", box_id=BOX)
    assert caught.value.code == DATASET_ROW_STRUCTURE_INVALID


def test_export_and_load_keep_summary_statistics_and_rows():
    table = read_csv("组别,读数\n甲,1.0\n乙,2.0\n", box_id=BOX, name="往返")
    store = DatasetStore()
    store.add(table)

    restored = DatasetStore.load(store.export()).get(table.dataset.id, BOX)

    assert restored is not None
    assert restored.dataset.summary == table.dataset.summary
    assert restored.dataset.columns[1]["statistics"]["mean"] == 1.5
    assert restored.rows == [{"组别": "甲", "读数": "1.0"}, {"组别": "乙", "读数": "2.0"}]


def test_old_dataset_payload_still_loads_without_summary_or_new_column_keys():
    old_dataset = {
        "name": "旧数据",
        "box_id": BOX,
        "file_name": "old.csv",
        "columns": [
            {
                "name": "a",
                "display_name": "a",
                "data_type": "number",
                "unit": None,
                "role": "unknown",
                "missing_count": 0,
                "review_status": "pending",
            }
        ],
        "preview_rows": [{"a": "1"}],
        "row_count": 1,
        "column_count": 1,
        "processing_status": "completed",
        "warnings": [],
    }
    dataset = Dataset(**old_dataset)
    assert dataset.summary is None
    payload = dataset.to_dict()
    assert payload["summary"] is None

    store = DatasetStore.load({"schema_version": "1.0", "datasets": [old_dataset]})
    assert len(store) == 1
    loaded = store.list(BOX)[0]
    assert loaded.summary is None
    assert "statistics" not in loaded.columns[0]
