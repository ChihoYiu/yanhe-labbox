"""Segmentation: lines -> blocks -> title / abstract / body spans.

Every rule here is a *recognition* rule. When a rule does not match, the field
stays ``null`` instead of being guessed: that is what makes ``partial`` honest.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .models import EvidenceSpan, new_id

# Block kinds.
BODY = "body"
HEADING = "heading"
SUBHEADING = "subheading"

MAX_SPAN_CHARS = 1200
MIN_BODY_CHARS = 20

# Only these canonical section names may ever land in `EvidenceSpan.section`.
# Anything else keeps `section = null` rather than inventing a chapter name.
SECTION_LABELS: dict[str, str] = {
    "abstract": "Abstract",
    "simple summary": "Abstract",
    "summary": "Abstract",
    "摘要": "Abstract",
    "introduction": "Introduction",
    "background": "Introduction",
    "引言": "Introduction",
    "前言": "Introduction",
    "materials and methods": "Methods",
    "materials and method": "Methods",
    "materials": "Methods",
    "methods": "Methods",
    "method": "Methods",
    "methodology": "Methods",
    "experimental": "Methods",
    "experimental section": "Methods",
    "materials and experimental": "Methods",
    "材料与方法": "Methods",
    "实验部分": "Methods",
    "研究方法": "Methods",
    "results": "Results",
    "results and discussion": "Results",
    "结果": "Results",
    "结果与讨论": "Results",
    "discussion": "Discussion",
    "讨论": "Discussion",
    "conclusions": "Conclusions",
    "conclusion": "Conclusions",
    "summary and conclusions": "Conclusions",
    "结论": "Conclusions",
    "小结": "Conclusions",
    "acknowledgements": "Acknowledgements",
    "acknowledgments": "Acknowledgements",
    "致谢": "Acknowledgements",
    "funding": "Funding",
    "author contributions": "Author Contributions",
    "data availability statement": "Data Availability Statement",
    "data availability": "Data Availability Statement",
    "supplementary materials": "Supplementary Materials",
    "supplementary material": "Supplementary Materials",
    "references": "References",
    "reference": "References",
    "bibliography": "References",
    "参考文献": "References",
}

# Sections that are not paper body text: they stop span collection entirely.
NON_BODY_SECTIONS = frozenset({"References"})

_HEADING_PREFIX_RE = re.compile(r"^\s*(?:[0-9]+|[ivxlcdm]+|[a-h])\s*[.、)]\s*", re.IGNORECASE)
_NUMBERED_HEADING_RE = re.compile(r"^\s*[0-9]+(?:\.[0-9]+)+[.、)]?\s+\S")
_PAGE_FURNITURE_RE = re.compile(
    r"^(?:page\s*)?\d{1,4}(?:\s*(?:/|of)\s*\d{1,4})?$", re.IGNORECASE
)
_ROMAN_RE = re.compile(r"^[ivxlcdm]{1,7}$")
_METADATA_FURNITURE_RE = re.compile(
    r"^(received|accepted|published|online[- ]published|copyright|©|cc by"
    r"|open access|research article|review article|editor.*|check for updates"
    r"|how to cite|citation|version of record|downloaded from|hosted on"
    r"|journal homepage|available online|academic editor)\b[:.\-]?",
    re.IGNORECASE,
)
_DOI_LINE_RE = re.compile(r"^(?:https?://)?(?:dx\.)?doi\.org/\S+$", re.IGNORECASE)
_URL_RE = re.compile(r"^https?://\S+$", re.IGNORECASE)
_DATE_LINE_RE = re.compile(r"^\d{4}[-/.]\d{1,2}[-/.]\d{1,2}$")
_ABSTRACT_INLINE_RE = re.compile(r"^\s*(abstract|摘要)\s*[:：]\s*(.+)$", re.IGNORECASE | re.DOTALL)
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?。！？])\s+")
_CJK_RE = re.compile(r"[぀-ヿ㐀-䶿一-鿿豈-﫿가-힯]")


@dataclass
class SourceLine:
    text: str
    page: int | None = None


@dataclass
class Block:
    kind: str
    text: str
    page_start: int | None = None
    page_end: int | None = None
    section: str | None = None


def normalize_space(text: str) -> str:
    """Collapse blank runs to one space.

    Deliberately no NFKC: compatibility folding rewrites full-width CJK
    punctuation (，：) into ASCII, which would alter the quoted original.
    """

    return re.sub(r"[ \t\r\n\f\v]+", " ", text).strip()


def join_lines(pieces: list[str]) -> str:
    """Rebuild a paragraph from wrapped lines without inserting spaces inside CJK."""

    out: list[str] = []
    for piece in pieces:
        chunk = piece.strip()
        if not chunk:
            continue
        if out:
            previous = out[-1][-1]
            separates = not (_is_cjk(previous) and _is_cjk(chunk[0]))
            out.append(" " if separates else "")
        out.append(chunk)
    return "".join(out)


def _is_cjk(char: str) -> bool:
    """True for CJK text and full-width punctuation, which take no space between them."""

    return bool(_CJK_RE.match(char)) or char in "，。、；：？！）》”’…！？"


# --------------------------------------------------------------------------
# line intake


def lines_from_pdf_lines(
    pages: list[tuple[int, list[str]]], edge_noise: frozenset[str] = frozenset()
) -> tuple[list[SourceLine], int]:
    """Flatten per-page line lists, breaking paragraphs at page boundaries.

    Also reports how many lines were dropped as page furniture (running headers,
    bare page numbers, DOI/URL-only lines).
    """

    out: list[SourceLine] = []
    dropped = 0
    for page_number, raw_lines in pages:
        for line in raw_lines:
            stripped = line.strip()
            if stripped and is_furniture_line(stripped, edge_noise):
                dropped += 1
                out.append(SourceLine(text="", page=page_number))
                continue
            out.append(SourceLine(text=line, page=page_number))
        # A page break always ends the current paragraph so page attribution
        # stays exact; a paragraph continued on the next page becomes two spans.
        out.append(SourceLine(text="", page=page_number))
    return out, dropped


def lines_from_pasted_text(raw: str) -> list[SourceLine]:
    text = raw.replace("\r\n", "\n").replace("\r", "\n")
    return [SourceLine(text=line, page=None) for line in text.split("\n")]


def is_furniture_line(stripped: str, edge_noise: frozenset[str] = frozenset()) -> bool:
    if len(stripped) < MIN_BODY_CHARS // 2 and not re.search(r"[0-9A-Za-z一-鿿]", stripped):
        return True
    if _PAGE_FURNITURE_RE.match(stripped):
        return True
    if _ROMAN_RE.match(stripped):
        return True
    if _DOI_LINE_RE.match(stripped) or _URL_RE.match(stripped):
        return True
    if _DATE_LINE_RE.match(stripped):
        return True
    if len(stripped) <= 120 and _METADATA_FURNITURE_RE.match(stripped):
        return True
    if stripped.lower() in edge_noise:
        return True
    return False


def running_edge_noise(pages: list[tuple[int, list[str]]], page_count: int) -> frozenset[str]:
    """Repeated first/last lines across pages: journal name, headers, footers."""

    if page_count < 3:
        return frozenset()
    seen: dict[str, set[int]] = {}
    for page_number, raw_lines in pages:
        non_empty = [line.strip() for line in raw_lines if line.strip()]
        if not non_empty:
            continue
        for candidate in (non_empty[0], non_empty[-1]):
            seen.setdefault(candidate.lower(), set()).add(page_number)
    threshold = max(3, int(page_count * 0.6))
    return frozenset(
        key
        for key, pages_hit in seen.items()
        if len(pages_hit) >= threshold and len(key) <= 120
    )


# --------------------------------------------------------------------------
# headings


def heading_section(line: str) -> str | None:
    """Canonical section name when the whole line *is* a known heading."""

    stripped = line.strip()
    if not stripped or len(stripped) > 60:
        return None
    if re.search(r"[.!?。！？]$", stripped.rstrip(".:：")) :
        return None
    core = _HEADING_PREFIX_RE.sub("", stripped)
    core = core.rstrip(".:：").strip()
    core = re.sub(r"\s+", " ", core)
    return SECTION_LABELS.get(core.lower())


def is_numbered_subheading(line: str) -> bool:
    stripped = line.strip()
    if not _NUMBERED_HEADING_RE.match(stripped) or len(stripped) > 90:
        return False
    return not re.search(r"[.!?。！？]$", stripped)


def segment_blocks(lines: list[SourceLine]) -> list[Block]:
    """Group lines into body / heading / subheading blocks."""

    blocks: list[Block] = []
    buffer: list[str] = []
    page_start: int | None = None
    page_end: int | None = None

    def flush() -> None:
        nonlocal buffer, page_start, page_end
        text = normalize_space(join_lines(buffer))
        if text:
            blocks.append(Block(kind=BODY, text=text, page_start=page_start, page_end=page_end))
        buffer = []
        page_start = None
        page_end = None

    for line in lines:
        stripped = line.text.strip()
        if not stripped:
            if buffer:
                flush()
            continue
        section = heading_section(stripped)
        if section:
            flush()
            blocks.append(
                Block(
                    kind=HEADING,
                    text=stripped,
                    page_start=line.page,
                    page_end=line.page,
                    section=section,
                )
            )
            continue
        if is_numbered_subheading(stripped):
            flush()
            blocks.append(
                Block(
                    kind=SUBHEADING,
                    text=stripped,
                    page_start=line.page,
                    page_end=line.page,
                )
            )
            continue
        if not buffer:
            page_start = line.page
        page_end = line.page
        buffer.append(stripped)
    flush()
    return blocks


def body_blocks(blocks: list[Block]) -> list[Block]:
    """Body paragraphs only, stopping where the reference list starts."""

    out: list[Block] = []
    current_section: str | None = None
    for block in blocks:
        if block.kind == HEADING:
            current_section = block.section
            if block.section in NON_BODY_SECTIONS:
                break
            continue
        if block.kind == SUBHEADING:
            continue
        out.append(Block(kind=BODY, text=block.text, page_start=block.page_start,
                         page_end=block.page_end, section=current_section))
    return out


# --------------------------------------------------------------------------
# title


def title_from_metadata(metadata_title: str | None, file_name: str | None) -> str | None:
    """Use the PDF /Title only when it plausibly *is* the paper title."""

    if not metadata_title:
        return None
    candidate = normalize_space(metadata_title)
    if not _plausible_title(candidate):
        return None
    if file_name:
        stem = re.sub(r"\.pdf$", "", file_name, flags=re.IGNORECASE)
        if normalize_space(stem).lower() == candidate.lower():
            return None
        if re.fullmatch(r"[A-Za-z0-9_\-.]{16,}", stem) and candidate.lower().replace(" ", "") == stem.lower():
            return None
    return candidate


def title_from_font_runs(font_runs: list[tuple[str, float]], page_height: float | None) -> str | None:
    """Largest-font text near the top of page 1.

    Runs are ``(y\\x1fx\\x1fsize\\x1ftext, size)`` as emitted by source_pdf. Returns
    None unless the biggest font forms one bounded title block; no usable size
    signal (Type3 fonts, size 0) means "unknown", not "guess something".
    """

    if not font_runs:
        return None
    max_size = max(size for _raw, size in font_runs)
    if max_size <= 0:
        return None
    body_size = _median(size for _raw, size in font_runs)
    if body_size and max_size < body_size * 1.15:
        # Everything is the same size: there is no typographic title signal.
        return None

    placed: list[tuple[float, float, str]] = []
    for raw, size in font_runs:
        if size < max_size * 0.97:
            continue
        try:
            y_raw, x_raw, _size_raw, text = raw.split("\x1f", 3)
        except ValueError:
            continue
        y, x = float(y_raw), float(x_raw)
        if page_height and y < page_height * 0.55:
            continue
        if text.strip():
            placed.append((y, x, text.strip()))

    if not placed:
        return None
    placed.sort(key=lambda item: (-item[0], item[1]))
    candidate = normalize_space(" ".join(text for _y, _x, text in placed))
    if not _plausible_title(candidate):
        return None
    return candidate


def _median(values) -> float | None:
    items = sorted(v for v in values if v and v > 0)
    if not items:
        return None
    return items[len(items) // 2]


def title_from_first_line(lines: list[SourceLine]) -> str | None:
    """Fallback for pasted text: accept a first line only when unambiguous."""

    texts = [line.text.strip() for line in lines if line.text.strip()]
    if not texts:
        return None
    first = normalize_space(texts[0])
    if not _plausible_title(first):
        return None
    if len(texts) > 1:
        second = normalize_space(texts[1])
        # A second title-looking line means the title wraps: refuse to guess
        # where it ends rather than emitting half a title.
        if _plausible_title(second, allow_short=True) and not looks_like_author_line(second):
            return None
    return first


def looks_like_author_line(line: str) -> bool:
    if looks_like_affiliation(line):
        return True
    chunks = [chunk.strip() for chunk in re.split(r",|&", line) if chunk.strip()]
    if len(chunks) >= 2 and all(len(chunk.split()) <= 5 for chunk in chunks):
        return True
    return bool(re.search(r"(?:\d\s*\)|[0-9]+,)", line) and len(line.split()) <= 12)


def looks_like_affiliation(line: str) -> bool:
    return bool(
        re.search(
            r"(department|faculty|school|institute|university|college|laboratory"
            r"|academy of sciences|e-?mail|corresponding)",
            line,
            re.IGNORECASE,
        )
    )


def _plausible_title(text: str, allow_short: bool = False) -> bool:
    if not text:
        return False
    if not (6 if allow_short else 12) <= len(text) <= 280:
        return False
    if re.search(r"(doi|issn|isbn|\bhttps?://|©|\babstract\b|关键词|keywords)", text, re.IGNORECASE):
        return False
    if text.endswith((".", "。", ";", "；")):
        return False
    if _CJK_RE.search(text):
        return len(_CJK_RE.findall(text)) >= 6
    return len(text.split()) >= 3


# --------------------------------------------------------------------------
# abstract


def detect_abstract(blocks: list[Block]) -> str | None:
    """Abstract paragraph, taken from a labelled heading or an inline prefix."""

    for index, block in enumerate(blocks):
        if block.kind == HEADING and block.section == "Abstract":
            parts: list[str] = []
            for following in blocks[index + 1 :]:
                if following.kind in (HEADING, SUBHEADING):
                    break
                if following.kind == BODY:
                    parts.append(following.text)
            return normalize_space("\n\n".join(parts)) or None
        match = _ABSTRACT_INLINE_RE.match(block.text)
        if match:
            return normalize_space(match.group(2)) or None
    return None


# --------------------------------------------------------------------------
# language + spans


def detect_language(text: str) -> str | None:
    if not text:
        return None
    cjk = len(_CJK_RE.findall(text))
    latin = len(re.findall(r"[A-Za-z]", text))
    signals = cjk + latin
    if signals < 40:
        return None
    if cjk / signals >= 0.2:
        return "zh"
    if latin / signals >= 0.8:
        return "en"
    return None


def split_long_block(text: str, limit: int = MAX_SPAN_CHARS) -> list[str]:
    if len(text) <= limit:
        return [text]
    pieces = _SENTENCE_SPLIT_RE.split(text)
    out: list[str] = []
    current = ""
    for piece in pieces:
        if not current:
            candidate = piece.strip()
        else:
            joined = join_lines([current, piece])
            candidate = joined.strip()
        if len(candidate) > limit and current:
            out.append(current)
            current = piece.strip()
        else:
            current = candidate
    if current:
        out.append(current)
    return [piece for piece in out if piece]


def build_spans(
    *,
    paper_id: str,
    box_id: str,
    blocks: list[Block],
    created_at: str,
    language: str | None = None,
) -> list[EvidenceSpan]:
    """Contract section 5 objects.

    `paragraph_index` numbers the *source* paragraph from 0; a paragraph too
    long for one span yields several spans that share that index, so the index
    still points at the same place in the parsed text.
    """

    spans: list[EvidenceSpan] = []
    for paragraph_index, block in enumerate(blocks):
        if len(block.text) < MIN_BODY_CHARS:
            continue
        for piece in split_long_block(block.text):
            spans.append(
                EvidenceSpan(
                    id=new_id(),
                    schema_version="1.0",
                    box_id=box_id,
                    paper_id=paper_id,
                    section=block.section,
                    page_start=block.page_start,
                    page_end=block.page_end,
                    paragraph_index=paragraph_index,
                    text=piece,
                    translated_text=None,
                    language=language or detect_language(piece),
                    created_at=created_at,
                )
            )
    return spans

