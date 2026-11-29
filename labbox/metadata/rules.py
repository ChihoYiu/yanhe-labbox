"""Line-level metadata recognition rules (task 3.3).

Every rule reads text task 3.2 already lifted out of the file: nothing here
opens a PDF, runs OCR, calls a model or fetches a URL. A rule that cannot tell
reports the field missing or ambiguous — that is what lets the UI show 待核对
instead of shipping a confident guess.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from labbox.doi import extract_doi as find_doi_in_line
from labbox.doi import normalize_doi
from labbox.parsing import segment
from labbox.parsing.models import PageText, Paper, ReviewStatus

from .models import FieldFinding

FRONT_MATTER_MAX_LINES = 40
MIN_YEAR = 1500
MAX_YEAR = 2100

_CJK_RE = re.compile(r"[぀-ヿ㐀-䶿一-鿿豈-﫿가-힯]")
_ABSTRACT_INLINE_LABEL = re.compile(r"^\s*(?:abstract|摘要)\s*[:：]", re.IGNORECASE)


@dataclass
class DocLine:
    """One non-empty source line, in reading order, with its region flags."""

    order: int
    page: int | None
    text: str
    furniture: bool = False
    in_front_matter: bool = False
    after_references: bool = False


@dataclass
class LineIndex:
    lines: list[DocLine] = field(default_factory=list)
    front: list[DocLine] = field(default_factory=list)
    references_order: int | None = None

    def before_references(self) -> list[DocLine]:
        return [line for line in self.lines if not line.after_references]


# --------------------------------------------------------------------------
# index building


def build_line_index(pages: list[PageText], span_texts: list[str]) -> LineIndex:
    """Index the paper's lines, reusing task 3.2's furniture rules.

    Page lines come from the parse pass when it is available. An older saved
    index has only body spans, so those are indexed instead: running headers are
    missing there, which the extractor reports rather than works around.
    """

    raw: list[tuple[int | None, str]] = []
    if pages:
        pairs = [(page.page_number or 0, page.lines) for page in pages]
        edge_noise = segment.running_edge_noise(pairs, len(pairs))
        for page in pages:
            for line in page.lines:
                text = line.strip()
                if text:
                    raw.append((page.page_number, text))
    else:
        edge_noise = frozenset()
        for text in span_texts:
            for piece in text.split("\n"):
                stripped = piece.strip()
                if stripped:
                    raw.append((None, stripped))

    index = LineIndex()
    front_closed = False
    for order, (page, text) in enumerate(raw):
        section = segment.heading_section(text)
        if section == "References" and index.references_order is None:
            index.references_order = order
        if section in ("Abstract",) or section == "Introduction" or segment.is_numbered_subheading(
            text
        ) or _ABSTRACT_INLINE_LABEL.match(text):
            front_closed = True
        line = DocLine(
            order=order,
            page=page,
            text=text,
            furniture=segment.is_furniture_line(text, edge_noise),
            in_front_matter=not front_closed and order < FRONT_MATTER_MAX_LINES,
            after_references=index.references_order is not None
            and order >= index.references_order,
        )
        index.lines.append(line)
        if line.in_front_matter:
            index.front.append(line)
    return index


# --------------------------------------------------------------------------
# shared helpers


def _norm(text: str) -> str:
    return segment.normalize_space(text).casefold()


def _has_cjk(text: str) -> bool:
    return bool(_CJK_RE.search(text))


def _cjk_dominant(text: str) -> bool:
    return _has_cjk(text) and len(_CJK_RE.findall(text)) >= len(re.findall(r"[A-Za-z]", text))


def _line_containing(lines: list[DocLine], value: str) -> DocLine | None:
    needle = _norm(value)
    if not needle:
        return None
    for line in lines:
        if needle in _norm(line.text):
            return line
    return None


def _missing(field_name: str, note: str, empty: Any = None) -> FieldFinding:
    return FieldFinding(
        field=field_name,
        value=[] if isinstance(empty, list) else None,
        review_status=ReviewStatus.NEEDS_REVIEW.value,
        origin="none",
        note=note,
    )


# --------------------------------------------------------------------------
# title


def extract_title(paper: Paper, index: LineIndex) -> FieldFinding:
    value = paper.title
    if not value:
        return _missing(
            "title",
            "正文与文件属性中都没有可单独确认的标题行（可能跨行排版），请人工补填。",
        )
    line = _line_containing(index.lines, value)
    if line is None:
        return FieldFinding(
            field="title",
            value=value,
            review_status=ReviewStatus.NEEDS_REVIEW.value,
            origin="pdf_metadata",
            note="标题取自 PDF 文件属性，正文中没有同样文字，无法给出文本出处，请人工核对。",
        )
    return FieldFinding(
        field="title",
        value=value,
        review_status=ReviewStatus.PENDING.value,
        origin="paper_text",
        source_lines=[(line.page, line.text)],
    )


# --------------------------------------------------------------------------
# authors

_AUTHOR_LABEL_RE = re.compile(r"^\s*(?:by|authors?|作者|作者姓名)\s*[:：]\s*", re.IGNORECASE)
_AUTHOR_SKIP_RE = re.compile(
    r"(?:\b(?:department|faculty|school|college|universit|institute|laborator|academ"
    r"|affiliation|corresponding|e-?mail|orcid|funding|grant|supported|copyright|reprinted"
    r"|presented|supervisor|advisor|contributions|acknowledgement|acknowledgment"
    r"|data availability|declaration|edited by|translated by)\b"
    r"|大学|学院|研究所|研究室|作者单位|单位|基金|致谢|通讯作者|通信作者|邮箱)",
    re.IGNORECASE,
)
_DATE_LABEL_RE = re.compile(
    r"\b(?:received|accepted|revised|submitted|published|issued)\b|收稿|投稿|录用", re.IGNORECASE
)
_CITATION_HEADER_RE = re.compile(
    r"^[A-Z][\w&\-.,'’ ]{2,60}?\s+((?:19|20)\d{2})\s*[;,]\s*(?:[Vv]ol\.?\s*)?\d+"
)
_INCOMPLETE_MARKERS_RE = re.compile(r"(?:et al\.?|…|\.\.\.)|等[作者人]", re.IGNORECASE)
_NAME_SEPARATORS = r"[,;，；、|&]| and "
_CJK_SEPARATORS = r"[,;，；、\s/]|和|与"
_INITIAL_TOKEN_RE = re.compile(r"^(?:[A-Z]\.?\s*){1,3}$")
_NAME_PARTICLES = {
    "van", "von", "der", "den", "de", "del", "della", "di", "da", "du", "la", "le", "dos",
    "das", "bin", "binte", "ibn", "el", "al", "ter", "ten", "af",
}
_NON_NAME_TOKENS = {
    "phd", "md", "ms", "bs", "ba", "ma", "jr", "sr", "prof", "dr", "mr", "mrs", "miss",
    "esq", "abstract", "keywords", "article", "papers", "doi", "all", "rights", "reserved",
    "table", "figure", "equation", "supporting information",
    # CRediT 角色词：出现在署名位置时说明读到的是作者贡献声明，不是作者行。
    "conceptualisation", "conceptualization", "methodology", "software", "validation",
    "investigation", "resources", "supervision", "visualization", "visualisation",
    "writing", "draft", "acquisition", "administration", "curation",
}
_CREDIT_ROLE_RE = re.compile(
    r"\b(conceptuali[sz]ation|methodology|software|validation|formal\s+analysis|investigation"
    r"|resources|data\s+curation|writing|visuali[sz]ation|supervision"
    r"|project\s+administration|funding\s+acquisition|original\s+draft|review\s+and\s+editing)\b",
    re.IGNORECASE,
)


def _is_credit_statement(text: str) -> bool:
    """A CRediT author-contributions line lists roles, not a byline."""

    hits = _CREDIT_ROLE_RE.findall(text)
    return len(hits) >= 2 or bool(hits and ";" in text)


def _clean_name_chunk(chunk: str) -> str:
    text = re.sub(r"\((?:[^()]*)\)", " ", chunk)
    text = re.sub(r"(?<=[A-Za-z\u4e00-\u9fff])[0-9]+(?![0-9])", "", text)
    text = re.sub(r"[\*†‡§¶#^]|\[\w{1,3}\]", " ", text)
    text = re.sub(r"\s+[a-z]{1,2}\s*$", " ", text)
    text = re.sub(r"\s+", " ", text).strip(" ,;.、，；")
    return text


def _is_initial_token(token: str) -> bool:
    stripped = token.strip()
    return len(stripped) <= 6 and bool(_INITIAL_TOKEN_RE.match(stripped))


def _plausible_person_name(chunk: str) -> bool:
    text = chunk.strip()
    if not (2 <= len(text) <= 80):
        return False
    if _AUTHOR_SKIP_RE.search(text) or "@" in text or "http" in text.lower():
        return False
    if re.search(r"\d", text):
        return False
    if _has_cjk(text):
        return len(text) <= 8 and not re.search(r"[。；;:：!！?？]", text)
    words = text.split()
    if not 1 <= len(words) <= 6:
        return False
    for word in words:
        core = word.strip(".-'’").lower()
        if core in _NON_NAME_TOKENS:
            return False
        if re.match(r"^[A-ZÀ-Ý]", word):
            continue
        if core in _NAME_PARTICLES or _is_initial_token(word) or len(word) <= 2:
            continue
        return False
    return True


def split_author_names(line: str) -> tuple[list[str], bool, bool]:
    """``(names, list_looks_complete, had_separator)`` for one author line."""

    text = _AUTHOR_LABEL_RE.sub("", line).strip()
    if not text:
        return [], True, False
    complete = not bool(_INCOMPLETE_MARKERS_RE.search(text))
    separators = _CJK_SEPARATORS if _cjk_dominant(text) else _NAME_SEPARATORS
    chunks = [chunk.strip() for chunk in re.split(separators, text) if chunk.strip()]
    had_separator = len(chunks) > 1
    if re.search(r"[,;，；、]\s*$", text):
        complete = False

    merged: list[str] = []
    for chunk in chunks:
        cleaned = _clean_name_chunk(chunk)
        if not cleaned:
            continue
        if merged and _is_initial_token(cleaned):
            merged[-1] = f"{merged[-1]} {cleaned}"
            continue
        merged.append(cleaned)

    names = [name for name in merged if _plausible_person_name(name)]
    if len(names) != len(merged):
        complete = False
    return names, complete, had_separator


def extract_authors(paper: Paper, index: LineIndex) -> FieldFinding:
    title_needle = _norm(paper.title) if paper.title else ""
    candidates: list[tuple[DocLine, list[str], bool, bool]] = []
    for line in index.front:
        if line.furniture:
            continue
        if title_needle and title_needle in _norm(line.text):
            continue
        if _AUTHOR_SKIP_RE.search(line.text) or _DATE_LABEL_RE.search(line.text):
            continue
        if _is_credit_statement(line.text):
            continue
        if _CITATION_HEADER_RE.match(line.text):
            continue
        if len(line.text.split()) > 24 or len(line.text) > 160:
            continue
        names, complete, had_separator = split_author_names(line.text)
        if not names:
            continue
        candidates.append((line, names, complete, had_separator))

    if not candidates:
        return _missing(
            "authors",
            "首页作者区没有可确认的署名行，authors 返回 []；机构、致谢与贡献人员不作为作者。",
            [],
        )

    line, names, complete, had_separator = candidates[0]
    finding = FieldFinding(
        field="authors",
        value=names,
        review_status=ReviewStatus.PENDING.value,
        origin="paper_text",
        source_lines=[(line.page, line.text)],
    )
    if not complete:
        finding.review_status = ReviewStatus.NEEDS_REVIEW.value
        finding.note = "作者署名行疑似被截断或含 et al.／等等字样，仅保留已明确署名的人员，请补齐。"
    elif len(candidates) > 1:
        finding.review_status = ReviewStatus.NEEDS_REVIEW.value
        finding.note = "首页有 {} 处疑似署名行，只取第一处，请核对是否漏收作者。".format(len(candidates))
    elif len(names) == 1 and not had_separator:
        finding.review_status = ReviewStatus.NEEDS_REVIEW.value
        finding.note = "只识别出单个署名且没有分隔标记，请核对是否还有其他作者。"
    return finding


# --------------------------------------------------------------------------
# year

_PUBLISHED_LABEL_RE = re.compile(
    r"(?:published|publication date|first published|published online|issue published"
    r"|发表|刊发|出版|上线)",
    re.IGNORECASE,
)
_EXCLUDED_YEAR_LABEL_RE = re.compile(
    r"(?:received|accepted|revised|submitted|copyright|©|修订|收稿|投稿|录用)", re.IGNORECASE
)
_YEAR_RE = re.compile(r"(?<!\d)((?:19|20)\d{2})(?!\d)")
_VOLUME_YEAR_PAREN_RE = re.compile(
    r"^[A-Z][\w&\-.,'’ ]{2,60}?\s+(?:[Vv]ol\.?\s*)?\d{1,4}\s*\(\s*((?:19|20)\d{2})\s*\)"
)
_TRAILING_CITATION_YEAR_RE = re.compile(
    r"(?:vol\.?|no\.?|pp?\.?)\s*\d[\d\-–, ]{0,20}[, ]?\s*((?:19|20)\d{2})\s*[.,]?\s*$",
    re.IGNORECASE,
)


def _valid_year(number: int) -> bool:
    return MIN_YEAR <= number <= MAX_YEAR


def _years_in(text: str) -> list[int]:
    return [
        int(match.group(1))
        for match in _YEAR_RE.finditer(text)
        if _valid_year(int(match.group(1)))
    ]


def extract_year(paper: Paper, index: LineIndex) -> FieldFinding:
    strong: dict[int, DocLine] = {}
    weak: dict[int, DocLine] = {}
    for line in index.before_references():
        if _PUBLISHED_LABEL_RE.search(line.text):
            for year in _years_in(line.text):
                strong.setdefault(year, line)
            continue
        if _EXCLUDED_YEAR_LABEL_RE.search(line.text):
            # 投稿／接收／修订／版权年份一律不用，也不降级当作发表年份候选。
            continue
        if _CITATION_HEADER_RE.match(line.text) or _VOLUME_YEAR_PAREN_RE.match(line.text):
            for year in _years_in(line.text):
                weak.setdefault(year, line)
            continue
        match = _TRAILING_CITATION_YEAR_RE.search(line.text)
        if match and len(line.text.split()) <= 12:
            year = int(match.group(1))
            if _valid_year(year):
                weak.setdefault(year, line)

    if strong or weak:
        candidates = strong or weak
        year, line = next(iter(candidates.items()))
        finding = FieldFinding(
            field="year",
            value=year,
            review_status=ReviewStatus.PENDING.value
            if strong and len(strong) == 1
            else ReviewStatus.NEEDS_REVIEW.value,
            origin="paper_text",
            source_lines=[(line.page, line.text)],
        )
        if len(candidates) > 1:
            finding.review_status = ReviewStatus.NEEDS_REVIEW.value
            finding.note = "论文中有多个候选发表年份（{}），请人工确认正式发表年份。".format(
                "、".join(str(item) for item in sorted(candidates))
            )
        elif not strong:
            finding.note = (
                "年份只出现在刊头／卷期引用行，未与投稿或接收日期明确区分，请核对：{}".format(
                    line.text[:60]
                )
            )
        return finding

    return _missing(
        "year",
        "未找到可确认的正式发表年份；投稿、接收、修订和版权年份不作为发表年份，year 返回 null。",
    )


# --------------------------------------------------------------------------
# abstract / keywords

_KEYWORD_LABEL_HEAD = re.compile(
    r"^\s*(?:key[\s-]*words?|关键词|主题词|关键字|index terms|principal statements)"
    r"(?:\s*[（(][^）)]*[）)])?\s*[:：]\s*",
    re.IGNORECASE,
)
_KEYWORD_LABEL_INLINE = re.compile(
    r"(?:^|(?<=[.。])\s*)(?:key[\s-]*words?|关键词|主题词|index terms)"
    r"(?:\s*[（(][^）)]*[）)])?\s*[:：]\s*",
    re.IGNORECASE | re.MULTILINE,
)
_KEYWORD_SPLIT_SEVER = re.compile(r"[;；]")
_KEYWORD_SPLIT_SOFT = re.compile(r"[,，、|]")
_KEYWORD_REJECT_RE = re.compile(r"(?:abstract|references?|copyright|©|https?://|doi|issn|isbn)", re.IGNORECASE)


def split_keyword_tail(text: str) -> tuple[str, str | None]:
    """``(abstract_without_keyword_line, keyword_line_or_None)``.

    Some PDFs put ``Keywords:`` on the line right after the abstract with no
    blank between them, so task 3.2's paragraph split glued them together. The
    abstract keeps its own words verbatim; the label line moves to keywords.
    """

    match = _KEYWORD_LABEL_INLINE.search(text)
    if not match:
        return text, None
    head = text[: match.start()].strip()
    tail = text[match.end() :].strip()
    if not head or not tail:
        return text, None
    return head, tail


def extract_abstract(paper: Paper, index: LineIndex) -> FieldFinding:
    value = paper.abstract
    if not value:
        return _missing(
            "abstract",
            "未找到明确的 Abstract／摘要 段落，abstract 返回 null；不生成总结代替原文。",
        )
    head, _tail = split_keyword_tail(value)
    finding = FieldFinding(
        field="abstract",
        value=head,
        review_status=ReviewStatus.PENDING.value,
        origin="paper_text",
    )
    if head != value:
        finding.note = "摘要段落末尾粘连的关键词行已从 abstract 中剥离并改记入 keywords，原文用词未改写。"
    return finding


def _clean_keyword_term(raw: str) -> str | None:
    term = re.sub(r"\s+", " ", raw).strip(" \t\"'“”‘’「」『』()[]{}")
    term = term.rstrip(".。;；,，")
    if not (2 <= len(term) <= 60):
        return None
    if _KEYWORD_REJECT_RE.search(term):
        return None
    if len(term.split()) > 12:
        return None
    if not re.search(r"[A-Za-z\u4e00-\u9fff぀-ヿ]", term):
        return None
    return term


def parse_keyword_list(tail: str) -> tuple[list[str], bool]:
    """``(terms, list_looks_complete)`` for the text after a ``Keywords:`` label."""

    text = tail.strip()
    if not text:
        return [], False
    complete = not bool(re.search(r"[,;，；、]\s*$", text)) and not bool(
        _INCOMPLETE_MARKERS_RE.search(text)
    )
    splitter = _KEYWORD_SPLIT_SEVER if _KEYWORD_SPLIT_SEVER.search(text) else _KEYWORD_SPLIT_SOFT
    terms: list[str] = []
    seen: set[str] = set()
    for raw in splitter.split(text):
        if not raw.strip():
            continue
        term = _clean_keyword_term(raw)
        if term is None:
            # 条目不像关键词（过长或含句子标点）：保留其余条目，但整体标为待核对。
            complete = False
            continue
        key = term.casefold()
        if key in seen:
            continue
        seen.add(key)
        terms.append(term)
    return terms, complete


def extract_keywords(paper: Paper, index: LineIndex) -> FieldFinding:
    candidates: list[tuple[DocLine, list[str], bool]] = []
    for line in index.before_references():
        match = _KEYWORD_LABEL_HEAD.match(line.text)
        if not match:
            continue
        tail = line.text[match.end():]
        if not tail.strip():
            followers: list[str] = []
            for nxt in index.lines:
                if nxt.order <= line.order or nxt.order > line.order + 6:
                    continue
                if segment.heading_section(nxt.text):
                    break
                followers.append(nxt.text)
                if len(followers) >= 3:
                    break
            tail = "; ".join(followers)
        terms, complete = parse_keyword_list(tail)
        if terms:
            candidates.append((line, terms, complete))

    if not candidates:
        # 关键词行可能被并进摘要段落，从摘要文本里再找一次。
        _head, tail = split_keyword_tail(paper.abstract or "")
        if tail:
            terms, complete = parse_keyword_list(tail)
            if terms:
                return _keywords_finding(None, terms, complete)
        return _missing(
            "keywords",
            "论文未明确列出关键词，keywords 返回 []；不由模型、主题或文件名自行生成。",
            [],
        )

    line, terms, complete = candidates[0]
    finding = _keywords_finding(line, terms, complete)
    if len(candidates) > 1:
        finding.review_status = ReviewStatus.NEEDS_REVIEW.value
        finding.note = "论文中有多处关键词声明，已取第一处，请核对应使用哪一处。"
    return finding


def _keywords_finding(line: DocLine | None, terms: list[str], complete: bool) -> FieldFinding:
    finding = FieldFinding(
        field="keywords",
        value=terms,
        review_status=ReviewStatus.PENDING.value if complete else ReviewStatus.NEEDS_REVIEW.value,
        origin="paper_text",
    )
    if not complete:
        finding.note = "关键词列表疑似被截断或混入非关键词句子，仅保留可确认条目，请人工补齐。"
    if line is not None:
        finding.source_lines = [(line.page, line.text)]
    else:
        finding.note = ((finding.note + " ") if finding.note else "") + "关键词取自摘要段落末尾的关键词行，原文未改写。"
    return finding


# --------------------------------------------------------------------------
# doi


@dataclass
class DoiOccurrence:
    doi: str
    line: DocLine


def find_doi_occurrences(index: LineIndex) -> list[DoiOccurrence]:
    return [
        DoiOccurrence(doi=found, line=line)
        for line in index.lines
        if (found := find_doi_in_line(line.text))
    ]


def extract_doi(paper: Paper, index: LineIndex, provided: str | None = None) -> FieldFinding:
    occurrences = find_doi_occurrences(index)
    front = [item for item in occurrences if item.line.in_front_matter and not item.line.after_references]
    body = [item for item in occurrences if not item.line.in_front_matter and not item.line.after_references]
    refs = [item for item in occurrences if item.line.after_references]
    provided = normalize_doi(provided) or normalize_doi(paper.doi)

    def from_provided(line: DocLine | None) -> FieldFinding:
        finding = FieldFinding(
            field="doi",
            value=provided,
            review_status=ReviewStatus.PENDING.value,
            origin="import" if line is None else "paper_text",
        )
        if line is not None:
            finding.source_lines = [(line.page, line.text)]
        else:
            finding.note = "DOI 来自导入时填写的来源信息，正文未重复标注，因此没有文本出处。"
        return finding

    if provided:
        front_match = [item for item in front if item.doi.casefold() == provided.casefold()]
        if front_match:
            return from_provided(front_match[0].line)
        elsewhere = [item for item in occurrences if item.doi.casefold() == provided.casefold()]
        if elsewhere:
            finding = from_provided(elsewhere[0].line)
            finding.review_status = ReviewStatus.NEEDS_REVIEW.value
            finding.note = "导入填写的 DOI 在论文中出现在{}，请核对是否为本文 DOI。".format(
                "参考文献列表" if elsewhere[0].line.after_references else "正文非首页区域"
            )
            return finding
        conflicting = sorted({item.doi for item in front if item.doi.casefold() != provided.casefold()})
        if conflicting:
            finding = from_provided(None)
            finding.review_status = ReviewStatus.NEEDS_REVIEW.value
            finding.note = "导入的 DOI 与论文首页标注的 {} 不一致，已保留导入值，请人工确认。".format(
                "、".join(conflicting)
            )
            return finding
        return from_provided(None)

    if front:
        distinct = sorted({item.doi for item in front})
        finding = FieldFinding(
            field="doi",
            value=distinct[0],
            review_status=ReviewStatus.PENDING.value
            if len(distinct) == 1
            else ReviewStatus.NEEDS_REVIEW.value,
            origin="paper_text",
            source_lines=[(front[0].line.page, front[0].line.text)],
        )
        if len(distinct) > 1:
            finding.note = "论文首页标注了多个 DOI（{}），请人工确认本文 DOI。".format("、".join(distinct))
        return finding

    if body:
        return FieldFinding(
            field="doi",
            value=body[0].doi,
            review_status=ReviewStatus.NEEDS_REVIEW.value,
            origin="paper_text",
            source_lines=[(body[0].line.page, body[0].line.text)],
            note="DOI 出现在首页以外的正文，可能是文中引用的其他文献，请核对。",
        )

    if refs:
        return FieldFinding(
            field="doi",
            value=refs[0].doi,
            review_status=ReviewStatus.NEEDS_REVIEW.value,
            origin="paper_text",
            source_lines=[(refs[0].line.page, refs[0].line.text)],
            note="DOI 只出现在参考文献列表，很可能不是本文 DOI，请人工确认或清空。",
        )

    return _missing(
        "doi",
        "论文与导入信息中都没有明确的 DOI；不推测出版社页面，doi 返回 null，请人工补充。",
    )


# --------------------------------------------------------------------------
# source url


def extract_source_url(
    paper: Paper, index: LineIndex, provided: str | None = None
) -> FieldFinding:
    value = (provided or paper.source_url or "").strip()
    if not value:
        return _missing(
            "source_url",
            "导入时未提供来源链接；正文中的期刊主页或下载链接不作为论文来源 URL，不做拼造。",
        )
    line = _line_containing(index.lines, value)
    finding = FieldFinding(
        field="source_url",
        value=value,
        review_status=ReviewStatus.PENDING.value,
        origin="import" if line is None else "paper_text",
    )
    if line is not None:
        finding.source_lines = [(line.page, line.text)]
    else:
        finding.note = "来源链接来自导入时填写的信息，正文未标注同样链接，因此没有文本出处。"
    return finding
