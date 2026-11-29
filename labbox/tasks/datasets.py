"""Box-scoped datasets the ``data_analysis`` task is allowed to read (task 4.5).

``labbox.boxscope.models.Dataset`` is the contract section 7 object. This module
adds what a routed analysis and the upload preview need: a store that hands out a
dataset by id inside one box, a CSV reader that fills ``columns`` /
``preview_rows`` / ``summary`` / ``warnings``, and column lookups that refuse a
mapping to a column that does not exist.

Task 5.2 fills the field-recognition half of the contract: every column is read
in full before its type is decided, per-column statistics only use values that
really parsed, and ambiguous units or mixed values stay ``needs_review`` instead
of being rounded into a confident-looking number.

Nothing here converts units. A column says what the file said
(``unit="mg/L"``, ``data_type="number"``) and the analysis layer refuses to
compare columns whose units differ but were never confirmed as the same quantity
— an automatic ``mg/L`` → ``µg/mL`` rewrite would silently turn a
needs-confirmation into a conclusion.
"""

from __future__ import annotations

import codecs
import csv
import io
import math
import re
import statistics as _statistics
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable, Sequence

from labbox.boxscope.models import Dataset
from labbox.parsing.models import SCHEMA_VERSION, ProcessingStatus, ReviewStatus, new_id

MAX_BYTES = 10 * 1024 * 1024
MAX_ROWS = 100_000
MAX_COLUMNS = 100
PREVIEW_ROWS = 20
TOP_VALUES_LIMIT = 5

DATA_TYPES = ("number", "category", "datetime", "text", "mixed")
COLUMN_ROLES = ("independent", "dependent", "condition", "identifier", "other", "unknown")

# Import failures carry a stable code so an upload handler can switch on it; the
# message is the user-facing Chinese explanation.
DATASET_BOX_REQUIRED = "DATASET_BOX_REQUIRED"
DATASET_FILE_TOO_LARGE = "DATASET_FILE_TOO_LARGE"
DATASET_ENCODING_UNSUPPORTED = "DATASET_ENCODING_UNSUPPORTED"
DATASET_DELIMITER_UNSUPPORTED = "DATASET_DELIMITER_UNSUPPORTED"
DATASET_HEADER_INVALID = "DATASET_HEADER_INVALID"
DATASET_TOO_MANY_COLUMNS = "DATASET_TOO_MANY_COLUMNS"
DATASET_TOO_MANY_ROWS = "DATASET_TOO_MANY_ROWS"
DATASET_ROW_STRUCTURE_INVALID = "DATASET_ROW_STRUCTURE_INVALID"
DATASET_UNREADABLE = "DATASET_UNREADABLE"

# Conservative on purpose: "ND" / "未检出" often means below a detection limit,
# not missing, so treating them as missing would change the statistics silently.
MISSING_MARKERS = ("", "na", "n/a", "nan", "null", "none", "-", "—")
MISSING_VALUE_RULE = (
    "空单元格，以及忽略大小写和首尾空白后的 NA、N/A、NaN、null、none、-、— 计为缺失；"
    "数字 0 计为有效值。"
)
STATISTICS_BASIS = (
    "每列统计只使用成功解析的有效值；缺失值不计入，也不以 0 代替。"
    "不适用或无法计算的统计字段为 null；标准差为样本标准差（n-1）。"
)

_UNIT_IN_NAME_RE = re.compile(
    r"^(?P<base>.+?)\s*[\(\[（【]\s*(?P<unit>[^\)\]）】]{1,20})\s*[\)\]）】]\s*$"
)
# A unit clue must look like a unit, not any bracketed comment such as "（说明）".
_UNIT_RE = re.compile(
    r"^(?:"
    r"[A-Za-zµμ°℃%‰][A-Za-z0-9µμ°℃%‰·.^/^-]{0,15}"
    r"|摄氏度|分钟|小时|秒|天|周|次|个|组"
    r"|毫克每升|微克每升|毫克每克|微克每克|毫摩尔每升|摩尔每升"
    r"|毫克/升|微克/升|毫克/克|微克/克|毫摩尔/升|摩尔/升|转/分"
    r"|克|千克|毫克|微克|升|毫升|米|厘米|毫米|微米|纳米|摩尔"
    r")$"
)
_NUMBER_RE = re.compile(
    r"^[+-]?(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)$"
)
_NUMBER_WITH_UNIT_RE = re.compile(
    r"^(?P<number>[+-]?(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?(?:[eE][+-]?\d+)?))"
    r"(?P<unit>\S.*)$"
)
_THOUSANDS_RE = re.compile(r"^[+-]?\d{1,3}(?:,\d{3})+(?:\.\d+)?$")
_DATE_RE = re.compile(
    r"^(?P<year>\d{4})(?P<sep>[-/.])(?P<month>\d{1,2})(?P=sep)(?P<day>\d{1,2})"
    r"(?:[ T](?P<hour>\d{1,2}):(?P<minute>\d{2})(?::(?P<second>\d{2}))?)?$"
)
_LEADING_ZERO_RE = re.compile(r"^[+-]?0\d+$")
_IDENTIFIER_RE = re.compile(
    r"(^|[_\s-])(id|编号|代码|序号|no\.?|sample(?:_?id)?|样品(?:编号|号)?|样本(?:编号|号)?)"
    r"([_\s-]|$)"
)
_BLANKS = set(MISSING_MARKERS)


class DatasetError(ValueError):
    """A refused import: ``code`` is stable, ``str(error)`` is user-facing Chinese."""

    def __init__(
        self,
        message: str,
        *,
        code: str = DATASET_UNREADABLE,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.details = dict(details or {})

    @property
    def message(self) -> str:
        return str(self)

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, "details": dict(self.details)}


@dataclass
class DatasetTable:
    """A dataset plus the rows behind it, kept together and box-scoped.

    ``rows`` stays as read from the file (strings); conversion to numbers happens in
    :func:`numeric_column`, per analysis, so a non-numeric cell is reported instead of
    being coerced into a plausible-looking ``0``.
    """

    dataset: Dataset
    rows: list[dict[str, str]] = field(default_factory=list)


class DatasetStore:
    """Datasets by id, handed out only inside the box that owns them."""

    def __init__(self) -> None:
        self._items: dict[str, DatasetTable] = {}

    def add(self, table: DatasetTable) -> str:
        if not table.dataset.box_id:
            raise DatasetError(
                "数据集缺少 box_id：每个数据集必须属于一个课题盒子",
                code=DATASET_BOX_REQUIRED,
            )
        self._items[table.dataset.id] = table
        return table.dataset.id

    def get(self, dataset_id: str, box_id: str) -> DatasetTable | None:
        """``None`` for another box's dataset, not an error: ids are not enumerable."""

        item = self._items.get(dataset_id)
        if item is None or item.dataset.box_id != box_id:
            return None
        return item

    def list(self, box_id: str) -> list[Dataset]:
        return [
            item.dataset for item in self._items.values() if item.dataset.box_id == box_id
        ]

    def __len__(self) -> int:
        return len(self._items)

    def export(self) -> dict[str, Any]:
        return {
            "schema_version": SCHEMA_VERSION,
            "datasets": [
                {**item.dataset.to_dict(), "rows": [dict(row) for row in item.rows]}
                for item in self._items.values()
            ],
        }

    @classmethod
    def load(cls, payload: dict[str, Any]) -> "DatasetStore":
        store = cls()
        for raw in payload.get("datasets", []):
            # Unknown keys are ignored and new optional keys fall back to their
            # dataclass defaults, so a pre-5.2 export still loads unchanged.
            dataset = Dataset(**{
                key: value
                for key, value in raw.items()
                if key in Dataset.__dataclass_fields__
            })
            store.add(DatasetTable(dataset=dataset, rows=[dict(r) for r in raw.get("rows", [])]))
        return store


def read_csv(
    content: str | bytes | Path,
    *,
    box_id: str,
    name: str | None = None,
    file_name: str | None = None,
    data_ref: str | None = None,
) -> DatasetTable:
    """Read one CSV into a contract section 7 ``Dataset`` plus its rows.

    Over the section 7 limits the import is refused rather than truncated, and a file
    with no usable header is refused too — an analysis of a half-read table would
    report numbers the user cannot reconcile with their file.
    """

    if not box_id:
        raise DatasetError(
            "数据集缺少 box_id：每个数据集必须属于一个课题盒子",
            code=DATASET_BOX_REQUIRED,
        )

    raw_bytes, resolved_name = _as_bytes(content, file_name)
    if len(raw_bytes) > MAX_BYTES:
        raise DatasetError(
            f"CSV 文件超过 {MAX_BYTES // (1024 * 1024)} MB 上限，未导入：{resolved_name}",
            code=DATASET_FILE_TOO_LARGE,
            details={"limit_bytes": MAX_BYTES, "file_size_bytes": len(raw_bytes)},
        )
    text, encoding = _decode(raw_bytes, resolved_name)
    delimiter = _check_delimiter(text, resolved_name)

    reader = csv.reader(io.StringIO(text), delimiter=delimiter, strict=True)
    record = None
    try:
        record = next(reader)
    except StopIteration:
        pass
    except csv.Error as exc:
        raise DatasetError(
            f"CSV 无法按逗号分隔解析，请检查引号与换行：{resolved_name}（{exc}）",
            code=DATASET_UNREADABLE,
        ) from exc
    if not record or not [column for column in record if column.strip()]:
        raise DatasetError(
            f"CSV 缺少可识别的表头行：{resolved_name}",
            code=DATASET_HEADER_INVALID,
        )

    headers = [column.strip() for column in record]
    if len(headers) > MAX_COLUMNS:
        raise DatasetError(
            f"CSV 列数超过 {MAX_COLUMNS} 列上限，未导入：{resolved_name}",
            code=DATASET_TOO_MANY_COLUMNS,
            details={"limit_columns": MAX_COLUMNS, "column_count": len(headers)},
        )
    _validate_headers(headers, resolved_name)

    rows: list[dict[str, str]] = []
    line_warnings: list[int] = []
    data_rows_seen = 0
    while True:
        try:
            raw_row = next(reader)
        except StopIteration:
            break
        except csv.Error as exc:
            raise DatasetError(
                f"CSV 第 {reader.line_num} 行无法解析，未导入：{resolved_name}（{exc}）",
                code=DATASET_UNREADABLE,
            ) from exc

        # Blank lines are separators, not data; they do not consume the row budget.
        if not any(cell.strip() for cell in raw_row):
            continue
        data_rows_seen += 1
        if data_rows_seen > MAX_ROWS:
            raise DatasetError(
                f"CSV 行数超过 {MAX_ROWS} 行上限，未导入：{resolved_name}",
                code=DATASET_TOO_MANY_ROWS,
                details={"limit_rows": MAX_ROWS},
            )
        if len(raw_row) != len(headers):
            # Never pad or zip a short row against the header: a shifted cell would
            # put one column's value under another column's name.
            line_warnings.append(reader.line_num)
            continue
        rows.append({headers[i]: raw_row[i].strip() for i in range(len(headers))})

    if not rows and line_warnings:
        raise DatasetError(
            f"CSV 所有数据行的列数都与表头不一致，无法可靠读取，未导入：{resolved_name}",
            code=DATASET_ROW_STRUCTURE_INVALID,
            details={"skipped_rows": len(line_warnings)},
        )

    columns = [_profile(header, rows) for header in headers]
    warnings = _build_warnings(columns, line_warnings, has_rows=bool(rows))
    needs_review = any(
        column["review_status"] == ReviewStatus.NEEDS_REVIEW.value for column in columns
    )
    summary = _dataset_summary(
        rows=rows,
        headers=headers,
        columns=columns,
        encoding=encoding,
        delimiter=delimiter,
        skipped_rows=len(line_warnings),
    )
    dataset = Dataset(
        name=(name or resolved_name),
        box_id=box_id,
        file_name=resolved_name,
        file_size_bytes=len(raw_bytes),
        format="csv",
        encoding=encoding,
        delimiter=delimiter,
        row_count=len(rows),
        column_count=len(headers),
        columns=columns,
        preview_rows=[dict(row) for row in rows[:PREVIEW_ROWS]],
        data_ref=data_ref or f"mem:dataset/{new_id()}",
        processing_status=(
            ProcessingStatus.COMPLETED.value
            if not warnings and not needs_review
            else ProcessingStatus.PARTIAL.value
        ),
        warnings=warnings,
        summary=summary,
    )
    return DatasetTable(dataset=dataset, rows=rows)


def find_column(dataset: Dataset, reference: str) -> dict[str, Any] | None:
    """Resolve a column by raw name, display name or case-insensitive name."""

    needle = _normalize(reference)
    if not needle:
        return None
    for column in dataset.columns:
        if needle in {_normalize(str(column.get("name", ""))), _normalize(str(column.get("display_name", "")))}:
            return column
    return None


def column_unit(column: dict[str, Any] | None) -> str | None:
    if not column:
        return None
    unit = str(column.get("unit") or "").strip()
    return unit or None


def numeric_column(table: DatasetTable, column: dict[str, Any]) -> tuple[list[float], list[str]]:
    """The numbers of one column, plus a warning per value that is not a number.

    Only cells that really parse are counted. A column that turns out to hold no
    numbers is reported by the caller as a mapping problem, not analysed as zeros.
    """

    name = str(column.get("name"))
    values: list[float] = []
    notes: list[str] = []
    for row in table.rows:
        cell = str(row.get(name, "")).strip()
        if _is_missing(cell):
            continue
        parsed = _to_float(cell)
        if parsed is None:
            if len(notes) < 3:
                notes.append(f"列「{name}」的值 {cell!r} 不是数字，已排除在统计之外")
            continue
        values.append(parsed)
    if len(notes) == 3:
        notes.append(f"列「{name}」还有更多非数字值未逐条列出")
    return values, notes


def summarize_numbers(values: Sequence[float]) -> dict[str, Any]:
    """Descriptive statistics, computed here rather than by a language model."""

    if not values:
        return {"n": 0}
    out: dict[str, Any] = {
        "n": len(values),
        "mean": _round(_statistics.fmean(values)),
        "min": _round(min(values)),
        "max": _round(max(values)),
        "median": _round(_statistics.median(values)),
    }
    out["sd"] = _round(_statistics.stdev(values)) if len(values) > 1 else None
    return out


# --- reading helpers ---------------------------------------------------------


def _as_bytes(content: str | bytes | Path, file_name: str | None) -> tuple[bytes, str]:
    if isinstance(content, Path):
        return _read_file(content)
    if isinstance(content, bytes):
        return content, file_name or "dataset.csv"
    # A single-line string that exists on disk is a path; anything else is the CSV text
    # itself (pasting a table from a spreadsheet is how this gets demoed).
    if "\n" not in content:
        try:
            path = Path(content)
            if path.exists():
                return _read_file(path)
        except (OSError, ValueError):
            pass
    return content.encode("utf-8"), file_name or "pasted.csv"


def _read_file(path: Path) -> tuple[bytes, str]:
    # Check the size before reading: a 2 GB upload should be refused, not loaded
    # into memory first and then rejected.
    try:
        size = path.stat().st_size
    except OSError as exc:
        raise DatasetError(
            f"无法读取 CSV 文件：{path.name}（{exc.__class__.__name__}）",
            code=DATASET_UNREADABLE,
        ) from exc
    if size > MAX_BYTES:
        raise DatasetError(
            f"CSV 文件超过 {MAX_BYTES // (1024 * 1024)} MB 上限，未导入：{path.name}",
            code=DATASET_FILE_TOO_LARGE,
            details={"limit_bytes": MAX_BYTES, "file_size_bytes": size},
        )
    try:
        return path.read_bytes(), path.name
    except OSError as exc:
        raise DatasetError(
            f"无法读取 CSV 文件：{path.name}（{exc.__class__.__name__}）",
            code=DATASET_UNREADABLE,
        ) from exc


def _decode(raw: bytes, file_name: str) -> tuple[str, str]:
    # UTF-16/32 often decodes "successfully" under gb18030 into NUL-riddled text;
    # rejecting the BOM up front gives a clearer message than a one-column parse.
    if raw.startswith(
        (
            codecs.BOM_UTF32_LE,
            codecs.BOM_UTF32_BE,
            codecs.BOM_UTF16_LE,
            codecs.BOM_UTF16_BE,
        )
    ):
        raise DatasetError(
            f"检测到 UTF-16/UTF-32 编码，首版仅支持 UTF-8 或 GB18030，请另存为 UTF-8 后重新上传：{file_name}",
            code=DATASET_ENCODING_UNSUPPORTED,
        )
    candidates = (
        ("utf-8-sig", "utf-8", "gb18030")
        if raw.startswith(codecs.BOM_UTF8)
        else ("utf-8", "gb18030")
    )
    for encoding in candidates:
        try:
            text = raw.decode(encoding)
        except UnicodeDecodeError:
            continue
        if "\x00" in text:
            raise DatasetError(
                f"CSV 包含二进制内容或无法识别的编码，请另存为 UTF-8 后重新上传：{file_name}",
                code=DATASET_ENCODING_UNSUPPORTED,
            )
        return text, encoding
    raise DatasetError(
        f"无法识别 CSV 编码，请另存为 UTF-8 后重新上传：{file_name}",
        code=DATASET_ENCODING_UNSUPPORTED,
    )


def _check_delimiter(text: str, file_name: str) -> str:
    # Section 7 keeps the first version at a comma. A semicolon or tab file is almost
    # always a European / spreadsheet export, so it is refused with a reason instead
    # of being silently parsed into one column.
    first_line = next((line for line in text.splitlines() if line.strip()), "")
    commas = first_line.count(",")
    if first_line.count(";") > commas:
        raise DatasetError(
            f"CSV 仅支持逗号分隔，检测到分号分隔，请另存为逗号分隔后重新上传：{file_name}",
            code=DATASET_DELIMITER_UNSUPPORTED,
        )
    if first_line.count("\t") > commas:
        raise DatasetError(
            f"CSV 仅支持逗号分隔，检测到制表符分隔，请另存为逗号分隔后重新上传：{file_name}",
            code=DATASET_DELIMITER_UNSUPPORTED,
        )
    return ","


def _validate_headers(headers: list[str], file_name: str) -> None:
    if any("\n" in header or "\r" in header for header in headers):
        raise DatasetError(
            f"CSV 表头必须为单行，检测到跨行表头，未导入：{file_name}",
            code=DATASET_HEADER_INVALID,
        )
    empty = [str(index + 1) for index, header in enumerate(headers) if not header]
    if empty:
        raise DatasetError(
            f"CSV 表头存在空列名（第 {'、'.join(empty)} 列），未导入：{file_name}",
            code=DATASET_HEADER_INVALID,
        )

    seen: dict[str, int] = {}
    for index, header in enumerate(headers):
        key = _normalize(header)
        if key in seen:
            raise DatasetError(
                f"CSV 表头存在重复列名「{headers[seen[key]]}」与「{header}」，"
                f"列与值的对应关系会无法确定，未导入：{file_name}",
                code=DATASET_HEADER_INVALID,
            )
        seen[key] = index

    if all(_parse_number_cell(header) or _parse_datetime_cell(header) for header in headers):
        raise DatasetError(
            f"CSV 首行看起来是数据而不是表头（所有单元格都是数字或日期），未导入：{file_name}",
            code=DATASET_HEADER_INVALID,
        )


# --- column recognition ------------------------------------------------------


def _profile(header: str, rows: list[dict[str, str]]) -> dict[str, Any]:
    base, header_unit = _split_unit(header)
    display_name = base or header

    values = [row.get(header, "").strip() for row in rows]
    present: list[str] = []
    missing_count = 0
    missing_markers: list[str] = []
    seen_markers: set[str] = set()
    numbers: list[float] = []
    dates: list[tuple[datetime, str]] = []
    numeric_units: list[str] = []
    unitless_numbers = 0
    other_values: list[str] = []

    for cell in values:
        if _is_missing(cell):
            missing_count += 1
            marker = cell or "空单元格"
            marker_key = cell.lower()
            if marker_key not in seen_markers:
                seen_markers.add(marker_key)
                missing_markers.append(marker)
            continue
        present.append(cell)

        parsed_date = _parse_datetime_cell(cell)
        if parsed_date is not None:
            dates.append(parsed_date)
            continue
        parsed_number = _parse_number_cell(cell)
        if parsed_number is not None:
            value, cell_unit = parsed_number
            numbers.append(value)
            if cell_unit:
                numeric_units.append(cell_unit)
            else:
                unitless_numbers += 1
            continue
        other_values.append(cell)

    numeric_count = len(numbers)
    date_count = len(dates)
    other_count = len(other_values)
    non_missing = len(present)
    distinct = len(set(present))
    reasons: list[str] = []

    if non_missing == 0:
        data_type = "text"
        reasons.append("列中没有有效值，无法判断类型，需人工核对。")
    elif numeric_count == non_missing:
        data_type = "number"
    elif date_count == non_missing:
        data_type = "datetime"
    elif numeric_count == 0 and date_count == 0:
        data_type = "category" if _looks_categorical(present, distinct) else "text"
    else:
        data_type = "mixed"
        samples = "、".join(repr(value[:20]) for value in other_values[:3])
        sample_note = f"（无法解析示例：{samples}）" if samples else ""
        reasons.append(
            f"列内有 {numeric_count} 个数字、{date_count} 个日期、{other_count} 个"
            f"无法按数字或日期解析的值{sample_note}，已标记为 mixed，未计算数值统计。"
        )

    role = _guess_role(display_name, data_type)
    if role == "identifier" and data_type == "number":
        data_type = "category"
        reasons.append("列名像编号或标识符，数值按类别处理，未计算数值统计。")
    elif data_type == "number" and any(_LEADING_ZERO_RE.match(value) for value in present):
        data_type = "category"
        reasons.append("数值含前导零（如 007），按编号或类别处理，未计算数值统计。")

    unit, unit_source = _resolve_unit(
        data_type=data_type,
        header_unit=header_unit,
        numeric_units=numeric_units,
        unitless_numbers=unitless_numbers,
        numeric_count=numeric_count,
        reasons=reasons,
    )

    statistics = _column_statistics(
        data_type=data_type,
        values=values,
        present=present,
        numbers=numbers,
        dates=dates,
        missing_count=missing_count,
        other_count=other_count,
    )

    return {
        "name": header,
        "display_name": display_name,
        "data_type": data_type,
        "unit": unit,
        "unit_source": unit_source,
        "role": role,
        "missing_count": missing_count,
        "missing_markers": missing_markers,
        "review_status": (
            ReviewStatus.NEEDS_REVIEW.value
            if reasons
            else ReviewStatus.PENDING.value
        ),
        "review_reasons": reasons,
        "value_profile": {
            "non_missing_count": non_missing,
            "numeric_count": numeric_count,
            "datetime_count": date_count,
            "other_count": other_count,
        },
        "statistics": statistics,
    }


def _split_unit(header: str) -> tuple[str, str | None]:
    match = _UNIT_IN_NAME_RE.match(header)
    if not match:
        return header, None
    unit = match.group("unit").strip()
    if not _unit_is_plausible(unit):
        return header, None
    base = match.group("base").strip()
    return (base or header), unit


def _unit_is_plausible(unit: str) -> bool:
    text = (unit or "").strip()
    if not text or text.lower() in _BLANKS:
        return False
    return bool(_UNIT_RE.match(text))


def _resolve_unit(
    *,
    data_type: str,
    header_unit: str | None,
    numeric_units: list[str],
    unitless_numbers: int,
    numeric_count: int,
    reasons: list[str],
) -> tuple[str | None, str | None]:
    """Use a unit only when the header states it or every number agrees.

    A unit read off a subset of values is not a column unit: some rows may simply
    omit it, and guessing would make a later comparison look confirmed.
    """

    unit = header_unit
    unit_source = "header" if header_unit else None
    if data_type != "number" or numeric_count == 0:
        if data_type == "mixed" and not header_unit and numeric_units:
            distinct = "、".join(dict.fromkeys(numeric_units))
            reasons.append(
                f"列内部分数值带单位（{distinct}），但其他值无法解析，"
                "未将单元格单位作为列单位，需人工核对。"
            )
        return unit, unit_source

    distinct_units = list(dict.fromkeys(numeric_units))
    normalized = { _normalize_unit(value) for value in distinct_units }

    if header_unit:
        header_norm = _normalize_unit(header_unit)
        if not normalized or normalized == {header_norm}:
            # Unitless cells inherit the unit printed in the header.
            return unit, unit_source
        reasons.append(
            f"表头单位「{header_unit}」与单元格单位「{'、'.join(distinct_units)}」不一致，"
            "单位未采用，需人工核对。"
        )
        return None, None

    if normalized and len(normalized) == 1 and unitless_numbers == 0:
        return distinct_units[0], "cells"
    if normalized:
        if unitless_numbers:
            reasons.append(
                f"部分数值带单位（{'、'.join(distinct_units)}）、部分未带单位，"
                "单位无法唯一确定，需人工核对。"
            )
        else:
            reasons.append(
                f"单元格出现多种单位（{'、'.join(distinct_units)}），"
                "单位无法唯一确定，需人工核对。"
            )
    return None, None


def _column_statistics(
    *,
    data_type: str,
    values: list[str],
    present: list[str],
    numbers: list[float],
    dates: list[tuple[datetime, str]],
    missing_count: int,
    other_count: int,
) -> dict[str, Any]:
    """A stable statistics shape: a field is ``null`` when it does not apply.

    ``valid_count`` is the number of non-missing cells and always satisfies
    ``valid_count + missing_count == total_count``. For a mixed column,
    ``unparsed_count`` says how many of those valid cells could not be classified
    as a number or date; no summary statistic is filled for them.
    """

    stats = _base_statistics()
    stats["total_count"] = len(values)
    stats["valid_count"] = len(present)
    stats["missing_count"] = missing_count

    if data_type == "number":
        stats["unparsed_count"] = 0
        stats["zero_count"] = sum(1 for value in numbers if value == 0)
        stats["min"] = _round(min(numbers))
        stats["max"] = _round(max(numbers))
        stats["mean"] = _round(_statistics.fmean(numbers))
        stats["median"] = _round(_statistics.median(numbers))
        stats["sd"] = (
            _round(_statistics.stdev(numbers)) if len(numbers) > 1 else None
        )
        if len(numbers) > 1:
            stats["basis"] = (
                f"基于 {len(numbers)} 个有效数值计算，缺失 {missing_count} 个；"
                "标准差为样本标准差（n-1），数字 0 计入有效值。"
            )
        else:
            stats["basis"] = (
                f"基于 1 个有效数值计算，缺失 {missing_count} 个；"
                "仅 1 个有效值，标准差无法计算（null）。"
            )
    elif data_type == "datetime":
        stats["unparsed_count"] = 0
        ordered = sorted(dates)
        stats["min"] = ordered[0][1]
        stats["max"] = ordered[-1][1]
        stats["basis"] = (
            f"基于 {len(dates)} 个可解析日期计算，缺失 {missing_count} 个；"
            "最早／最晚按自然时间比较。"
        )
    elif data_type == "category":
        stats["unique_count"] = len(set(present))
        stats["top_values"] = _top_values(present)
        stats["basis"] = (
            f"基于 {len(present)} 个非缺失值计算，缺失 {missing_count} 个；"
            "出现次数相同的值按首次出现顺序排列。"
        )
    elif data_type == "mixed":
        stats["unparsed_count"] = other_count
        if other_count:
            stats["basis"] = (
                f"混合列未计算数值统计；{other_count} 个值无法按数字或日期解析，"
                "需人工核对后再决定统计口径。"
            )
        else:
            stats["basis"] = (
                "混合列同时包含数字与日期，未计算单一类型的统计；"
                "需人工核对后再决定统计口径。"
            )
    else:
        stats["basis"] = (
            f"文本列仅统计有效值（{len(present)} 个）与缺失值（{missing_count} 个），"
            "不计算数值统计。"
        )
    return stats


def _base_statistics() -> dict[str, Any]:
    return {
        "total_count": 0,
        "valid_count": 0,
        "missing_count": 0,
        "unparsed_count": None,
        "min": None,
        "max": None,
        "mean": None,
        "median": None,
        "sd": None,
        "zero_count": None,
        "unique_count": None,
        "top_values": None,
        "basis": "",
    }


def _top_values(values: list[str]) -> list[dict[str, Any]]:
    counts: dict[str, int] = {}
    for value in values:
        counts[value] = counts.get(value, 0) + 1
    ranked = sorted(counts.items(), key=lambda item: item[1], reverse=True)
    return [
        {"value": value, "count": count}
        for value, count in ranked[:TOP_VALUES_LIMIT]
    ]


def _looks_categorical(values: list[str], distinct: int) -> bool:
    if distinct <= 1:
        return True
    if distinct > 20 or any(len(value) > 60 for value in values):
        return False
    return distinct <= max(2, len(values) // 4)


def _guess_role(display_name: str, data_type: str) -> str:
    lowered = display_name.lower()
    if _IDENTIFIER_RE.search(lowered):
        return "identifier"
    if re.search(r"(q_?e|removal|yield|去除率|效率|吸附量|容量|含量|产率|结果)", lowered):
        return "dependent"
    if re.search(
        r"^(c_?0|dose|time|temp|temperature|转速|初始浓度|浓度|投加量|剂量|温度|时间)",
        lowered,
    ) or re.match(r"^ph($|[_\s-])", lowered):
        return "independent"
    if data_type in ("category", "datetime"):
        return "condition"
    return "unknown"


def _parse_number_cell(cell: str) -> tuple[float, str | None] | None:
    cleaned = cell.replace(" ", "")
    if _NUMBER_RE.match(cleaned):
        value = _to_float(cleaned)
        return (value, None) if value is not None else None

    match = _NUMBER_WITH_UNIT_RE.match(cleaned)
    if not match:
        return None
    unit = match.group("unit")
    if not _unit_is_plausible(unit):
        return None
    value = _to_float(match.group("number"))
    return (value, unit) if value is not None else None


def _to_float(cell: str) -> float | None:
    cleaned = cell.replace(" ", "")
    if _THOUSANDS_RE.match(cleaned):
        cleaned = cleaned.replace(",", "")
    if not _NUMBER_RE.match(cleaned):
        return None
    try:
        value = float(cleaned)
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def _parse_datetime_cell(cell: str) -> tuple[datetime, str] | None:
    match = _DATE_RE.match(cell)
    if not match:
        return None
    try:
        parsed = datetime(
            int(match.group("year")),
            int(match.group("month")),
            int(match.group("day")),
            int(match.group("hour") or 0),
            int(match.group("minute") or 0),
            int(match.group("second") or 0),
        )
    except ValueError:
        return None
    if match.group("hour") is None:
        return parsed, parsed.date().isoformat()
    return parsed, parsed.isoformat(sep=" ")


def _is_missing(cell: str) -> bool:
    return cell == "" or cell.lower() in _BLANKS


def _normalize_unit(unit: str) -> str:
    return re.sub(r"\s+", "", unit).lower()


# --- dataset summary and warnings -------------------------------------------


def _dataset_summary(
    *,
    rows: list[dict[str, str]],
    headers: list[str],
    columns: list[dict[str, Any]],
    encoding: str,
    delimiter: str,
    skipped_rows: int,
) -> dict[str, Any]:
    total_cells = len(rows) * len(headers)
    missing_cells = sum(int(column["missing_count"]) for column in columns)
    type_counts = {data_type: 0 for data_type in DATA_TYPES}
    for column in columns:
        type_counts[column["data_type"]] += 1
    needs_review = [
        column["name"]
        for column in columns
        if column["review_status"] == ReviewStatus.NEEDS_REVIEW.value
    ]
    return {
        "row_count": len(rows),
        "column_count": len(headers),
        "total_cells": total_cells,
        "missing_cells": missing_cells,
        "missing_ratio": _round(missing_cells / total_cells) if total_cells else 0.0,
        "skipped_row_count": skipped_rows,
        "preview_row_count": min(len(rows), PREVIEW_ROWS),
        "columns_by_type": type_counts,
        "columns_needing_review": needs_review,
        "encoding": encoding,
        "delimiter": delimiter,
        "missing_value_rule": MISSING_VALUE_RULE,
        "statistics_basis": STATISTICS_BASIS,
    }


def _build_warnings(
    columns: list[dict[str, Any]],
    line_warnings: list[int],
    *,
    has_rows: bool,
) -> list[str]:
    warnings: list[str] = []
    if line_warnings:
        shown = "、".join(str(line) for line in line_warnings[:5])
        more = (
            f" 等 {len(line_warnings)} 行"
            if len(line_warnings) > 5
            else ""
        )
        warnings.append(
            f"有 {len(line_warnings)} 行的列数与表头不一致（行号 {shown}{more}），"
            "已跳过这些行，未做错位解析。"
        )
    if not has_rows:
        warnings.append("CSV 只有表头，没有数据行；列结构已保留，但无法计算统计。")

    needs_review = [
        column
        for column in columns
        if column["review_status"] == ReviewStatus.NEEDS_REVIEW.value
    ]
    if needs_review:
        details = []
        for column in needs_review[:8]:
            reason = column["review_reasons"][0] if column["review_reasons"] else "需人工核对"
            details.append(f"「{column['name']}」{reason.rstrip('。')}")
        text = "以下列需要人工核对：" + "；".join(details)
        if len(needs_review) > 8:
            text += f"；另有 {len(needs_review) - 8} 列同样需要核对"
        warnings.append(text + "。")
    return warnings


def _normalize(text: Any) -> str:
    return re.sub(r"[\s_\-/()（）\[\]]", "", str(text or "")).lower()


def _round(value: float) -> float:
    return round(float(value), 6)


def column_options(dataset: Dataset, *, numeric_only: bool = False) -> list[dict[str, Any]]:
    """The column list a ``needs_input`` prompt shows so the user can answer in one click."""

    out: list[dict[str, Any]] = []
    for column in dataset.columns:
        if numeric_only and column.get("data_type") != "number":
            continue
        out.append(
            {
                "kind": "column",
                "dataset_id": dataset.id,
                "column_name": column.get("name"),
                "data_type": column.get("data_type"),
                "unit": column.get("unit"),
                "review_status": column.get("review_status"),
                "label": str(column.get("display_name") or column.get("name"))
                + (f"（{column['unit']}）" if column.get("unit") else ""),
            }
        )
    return out


def dataset_options(datasets: Iterable[Dataset]) -> list[dict[str, Any]]:
    return [
        {
            "kind": "dataset",
            "dataset_id": dataset.id,
            "label": dataset.name,
            "columns": [str(column.get("name")) for column in dataset.columns],
        }
        for dataset in datasets
    ]
