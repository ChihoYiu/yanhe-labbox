"""Pasted plain text: paragraph positions, nulls and status."""

from __future__ import annotations

import pytest

from labbox.boxscope.errors import BOX_CONTEXT_REQUIRED
from labbox.parsing import (
    EMPTY_INPUT,
    NO_USABLE_CONTENT,
    ProcessingStatus,
    parse_pasted_text,
)

BOX = "box-22222222-2222-2222-2222-222222222222"

ENGLISH_PASTE = """Biochar for hexavalent chromium removal: effect of pyrolysis temperature

Zhou M, Li Q.

Abstract
Hexavalent chromium in groundwater is a health hazard, and biochar is a candidate
remediation amendment with a Langmuir capacity of 46.2 mg/g at pH 3.

1. Introduction
Chromium contamination originates from plating wastewater and tanning effluents.

2. Results
Biochar produced at 600 degrees Celsius removed 92 percent of hexavalent chromium.
"""

CHINESE_PASTE = """生物炭对亚甲基蓝的吸附动力学与孔结构影响

摘要：本文以稻壳生物炭为吸附剂，考察初始浓度与投加量对亚甲基蓝去除率的影响。
实验表明，拟二级动力学模型拟合优度高于 0.99，平衡吸附量达到 1.200 mg/g。

1. 引言
纺织废水中的亚甲基蓝残留对水生生物具有毒性，需要低成本的处理材料。

3. 结果
投加量为 5 g/L、转速 100 rpm、温度 25 摄氏度时，去除率最高。
"""


def test_pasted_text_uses_paragraph_positions_and_no_pages():
    result = parse_pasted_text(ENGLISH_PASTE, box_id=BOX)

    assert result.status is ProcessingStatus.COMPLETED
    assert result.paper.source_type == "pasted_text"
    assert result.paper.file_name is None
    assert result.paper.title.startswith("Biochar for hexavalent chromium")
    assert "46.2 mg/g" in result.paper.abstract
    assert result.paper.language == "en"
    assert all(span.page_start is None and span.page_end is None for span in result.spans)
    assert result.spans[0].paragraph_index == 0
    assert [span.paragraph_index for span in result.spans] == sorted(
        span.paragraph_index for span in result.spans
    )


def test_chinese_paste_detects_language_and_keeps_original_text():
    result = parse_pasted_text(CHINESE_PASTE, box_id=BOX)

    assert result.paper.language == "zh"
    assert result.paper.abstract is not None
    assert "拟二级动力学模型" in result.paper.abstract
    assert any("平衡吸附量达到 1.200 mg/g" in span.text for span in result.spans)


def test_wrapped_title_is_left_null_instead_of_guessing():
    pasted = (
        "Methylene blue removal by modified biochar produced from waste\n"
        "olive pomace under low temperature pyrolysis conditions\n\n"
        "Abstract\nWe tested the adsorbents at several initial dye concentrations.\n\n"
        "1. Introduction\nTextile effluents carry residual dyes that resist biodegradation.\n"
    )

    result = parse_pasted_text(pasted, box_id=BOX)

    assert result.paper.title is None
    assert result.status is ProcessingStatus.PARTIAL
    assert any("标题" in warning for warning in result.warnings)


def test_paste_without_abstract_is_partial_but_still_searchable():
    pasted = (
        "Adsorbent dose was 0.5 g in 0.1 L solution at 100 rpm and 25 degrees Celsius.\n\n"
        "The pseudo-second-order model described the kinetic data with R2 above 0.99.\n"
    )

    result = parse_pasted_text(pasted, box_id=BOX)

    assert result.status is ProcessingStatus.PARTIAL
    assert result.paper.abstract is None
    assert result.paper.title is None
    assert len(result.warnings) == 2
    assert result.spans


@pytest.mark.parametrize("raw", ["", "   \n\n  ", None])
def test_blank_paste_fails(raw):
    result = parse_pasted_text(raw, box_id=BOX)

    assert result.status is ProcessingStatus.FAILED
    assert result.error.code == EMPTY_INPUT
    assert result.paper is None and result.spans == []


def test_too_short_paste_fails_with_its_own_code():
    result = parse_pasted_text("just a note", box_id=BOX)

    assert result.status is ProcessingStatus.FAILED
    assert result.error.code == NO_USABLE_CONTENT
    assert "粘贴" in result.error.message


def test_box_id_is_required_for_isolation():
    """Task 4.1: a parse with no box is refused in band, not raised.

    The refusal carries `BOX_CONTEXT_REQUIRED` so the UI handles "先选择课题盒子"
    through the same error envelope as any other failed parse, and a crashed
    request never turns into an unscoped one.
    """

    for unusable in (None, "", "   "):
        result = parse_pasted_text(ENGLISH_PASTE, box_id=unusable)  # type: ignore[arg-type]

        assert result.status is ProcessingStatus.FAILED
        assert result.error.code == BOX_CONTEXT_REQUIRED
        assert result.paper is None and result.spans == []
