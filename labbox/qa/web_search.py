"""Optional public-web search for paper-related Q&A.

This is a fallback, never evidence inside a box. The box QA gate keeps owning
paper/note citations; a web answer is labelled ``web_result`` and always links to
the page it came from, so a reader can tell "this is what the box says" from
"this is what a search engine returned".

Only search-result titles and snippets are read. Result URLs are shown, never
fetched, so this module cannot be pointed at an internal address or made to read a
page the user did not open. Queries go to the fixed Bing RSS and OpenAlex
endpoints; no box text, file names or credentials are sent.
"""

from __future__ import annotations

import hashlib
import html
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from typing import Iterable

BING_ENDPOINTS = ("https://cn.bing.com/search", "https://www.bing.com/search")
OPENALEX_ENDPOINT = "https://api.openalex.org/works"
USER_AGENT = "LabBox/0.1 (paper Q&A web fallback)"
MAX_RESPONSE_BYTES = 768 * 1024
SNIPPET_CHARS = 700
_BARE_TERM_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+._/-]{0,31}$")
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")


@dataclass(frozen=True)
class WebResult:
    id: str
    title: str
    url: str
    snippet: str
    provider: str
    year: int | None = None


@dataclass
class WebSearchOutcome:
    results: list[WebResult] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    providers: list[str] = field(default_factory=list)

    @property
    def has_results(self) -> bool:
        return bool(self.results)


def _clean_text(value: object, limit: int = SNIPPET_CHARS) -> str:
    text = html.unescape(str(value or ""))
    text = _HTML_TAG_RE.sub(" ", text)
    text = _WS_RE.sub(" ", text).strip()
    return text[:limit].rstrip()


def _safe_url(value: object) -> str | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parts = urllib.parse.urlsplit(text)
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or not parts.netloc:
        return None
    if parts.netloc.lower() in {"bing.com", "www.bing.com", "cn.bing.com"}:
        return None
    query = [
        (key, value)
        for key, value in urllib.parse.parse_qsl(parts.query, keep_blank_values=True)
        if not key.lower().startswith("utm_")
        and key.lower() not in {"ref", "source", "sp", "scid"}
    ]
    return urllib.parse.urlunsplit(
        (parts.scheme, parts.netloc.lower(), parts.path, urllib.parse.urlencode(query), "")
    )


def _result_id(url: str) -> str:
    return f"web-{hashlib.sha1(url.encode('utf-8')).hexdigest()[:16]}"


def _dedupe_key(result: WebResult) -> str:
    return result.url.rstrip("/").lower()


def _bing_query(question: str) -> str:
    """A bare acronym gets a definition cue; a full question is left untouched."""

    if _BARE_TERM_RE.fullmatch(question.strip()):
        return f"{question.strip()} 是什么"
    return question.strip()


def _focus_term(question: str) -> str | None:
    """The one Latin acronym/term a definitional question is about.

    ``MACM是什么`` must not be answered from a result that never mentions MACM.
    Only a question whose non-question words collapse to one Latin term gets this
    guard; longer questions keep the broader search semantics.
    """

    stripped = question.strip()
    for phrase in (
        "是什么",
        "什么是",
        "什么",
        "定义",
        "含义",
        "意思",
        "缩写",
        "全称",
        "介绍",
        "解释",
        "说明",
        "？",
        "?",
    ):
        stripped = stripped.replace(phrase, " ")
    stripped = re.sub(r"[㐀-䶿一-鿿぀-ヿ]+", " ", stripped)
    stripped = re.sub(r"[\s，。；;：:,、]+", " ", stripped).strip()
    if not _BARE_TERM_RE.fullmatch(stripped):
        return None
    return stripped.lower()


def _mentions_focus(result: WebResult, focus: str | None) -> bool:
    if not focus:
        return True
    haystack = f"{result.title} {result.snippet}".lower()
    return focus in haystack


class WebSearchClient:
    """One cached search against the configured providers."""

    def __init__(
        self,
        *,
        providers: Iterable[str] = ("bing", "openalex"),
        timeout: float = 10.0,
        limit: int = 5,
        contact: str | None = None,
        cache_ttl: float = 600.0,
        enabled: bool = True,
    ) -> None:
        self.providers = tuple(
            name for name in providers if name in {"bing", "openalex"}
        )
        self.timeout = max(3.0, float(timeout))
        self.limit = min(max(int(limit), 1), 8)
        self.contact = (contact or "").strip() or None
        self.cache_ttl = max(0.0, float(cache_ttl))
        self.enabled = bool(enabled) and bool(self.providers)
        self._cache: dict[tuple[str, int], tuple[float, WebSearchOutcome]] = {}
        self._cache_lock = threading.Lock()
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def search(self, question: str) -> WebSearchOutcome:
        query = _clean_text(question, 300)
        if not self.enabled or not query:
            return WebSearchOutcome(warnings=["联网检索未启用或问题为空。"])
        key = (query.lower(), self.limit)
        now = time.monotonic()
        with self._cache_lock:
            cached = self._cache.get(key)
            if cached and now - cached[0] < self.cache_ttl:
                return cached[1]

        results: list[WebResult] = []
        warnings: list[str] = []
        used: list[str] = []
        focus = _focus_term(query)
        for provider in self.providers:
            try:
                if provider == "bing":
                    found = self._search_bing(_bing_query(query), self.limit)
                else:
                    found = self._search_openalex(
                        focus or query, min(self.limit, 4)
                    )
            except Exception:  # noqa: BLE001 - a provider failure is a fallback, not a crash
                warnings.append(
                    f"联网检索源 {provider} 暂时不可用，已尝试其他来源。"
                )
                continue
            relevant = [item for item in found if _mentions_focus(item, focus)]
            if relevant:
                used.append(provider)
                results.extend(relevant)

        unique: list[WebResult] = []
        seen: set[str] = set()
        for result in results:
            key_url = _dedupe_key(result)
            if key_url in seen:
                continue
            seen.add(key_url)
            unique.append(result)
            if len(unique) >= self.limit:
                break

        if not unique and not warnings:
            warnings.append("联网检索没有找到可用结果。")
        outcome = WebSearchOutcome(results=unique, warnings=warnings, providers=used)
        with self._cache_lock:
            self._cache[key] = (now, outcome)
            if len(self._cache) > 64:
                oldest = sorted(self._cache.items(), key=lambda item: item[1][0])[:16]
                for old_key, _ in oldest:
                    self._cache.pop(old_key, None)
        return outcome

    def _fetch(self, url: str, *, accept: str) -> bytes:
        request = urllib.request.Request(
            url,
            headers={
                "User-Agent": USER_AGENT,
                "Accept": accept,
                "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.6",
            },
        )
        with self._opener.open(request, timeout=self.timeout) as response:
            if response.status >= 400:
                raise OSError(f"search status {response.status}")
            return response.read(MAX_RESPONSE_BYTES)

    def _search_bing(self, query: str, limit: int) -> list[WebResult]:
        last_error: Exception | None = None
        for endpoint in BING_ENDPOINTS:
            url = endpoint + "?" + urllib.parse.urlencode(
                {"q": query, "format": "rss", "mkt": "zh-CN"}
            )
            try:
                payload = self._fetch(
                    url, accept="application/rss+xml,application/xml,text/xml"
                )
                root = ET.fromstring(payload)
            except Exception as exc:  # noqa: BLE001 - try the second Bing host
                last_error = exc
                continue
            out: list[WebResult] = []
            for item in root.findall(".//item"):
                title = _clean_text(item.findtext("title"), 240)
                link = _safe_url(item.findtext("link"))
                snippet = _clean_text(item.findtext("description"))
                if not title or not link or not snippet:
                    continue
                out.append(
                    WebResult(
                        id=_result_id(link),
                        title=title,
                        url=link,
                        snippet=snippet,
                        provider="Bing",
                    )
                )
                if len(out) >= limit:
                    break
            return out
        raise last_error or OSError("bing unavailable")

    def _search_openalex(self, query: str, limit: int) -> list[WebResult]:
        params = {
            "search": query,
            "per-page": str(max(1, limit)),
            "select": "id,doi,title,publication_year,abstract_inverted_index,primary_location",
        }
        if self.contact:
            params["mailto"] = self.contact
        url = OPENALEX_ENDPOINT + "?" + urllib.parse.urlencode(params)
        payload = self._fetch(url, accept="application/json")
        parsed = json.loads(payload.decode("utf-8", "replace"))
        out: list[WebResult] = []
        for work in parsed.get("results") or []:
            title = _clean_text(work.get("title"), 240)
            abstract = _openalex_abstract(work.get("abstract_inverted_index"))
            snippet = abstract or f"{title}（OpenAlex 学术记录）"
            location = work.get("primary_location") or {}
            link = _safe_url(
                work.get("doi")
                or location.get("landing_page_url")
                or work.get("id")
            )
            if not title or not link or not snippet:
                continue
            year = work.get("publication_year")
            out.append(
                WebResult(
                    id=_result_id(link),
                    title=title,
                    url=link,
                    snippet=_clean_text(snippet),
                    provider="OpenAlex",
                    year=int(year) if isinstance(year, int) else None,
                )
            )
            if len(out) >= limit:
                break
        return out


def _openalex_abstract(index: object) -> str:
    if not isinstance(index, dict):
        return ""
    positions: list[tuple[int, str]] = []
    for word, places in index.items():
        if not isinstance(places, list):
            continue
        for place in places:
            if isinstance(place, int):
                positions.append((place, str(word)))
    positions.sort()
    return " ".join(word for _, word in positions)


def from_env() -> WebSearchClient | None:
    """Build the search client, or return ``None`` when it is switched off."""

    raw_enabled = (os.environ.get("LABBOX_WEB_SEARCH") or "1").strip().lower()
    if raw_enabled in {"0", "false", "off", "no", "disabled"}:
        return None
    raw_providers = os.environ.get("LABBOX_WEB_SEARCH_PROVIDERS") or "bing,openalex"
    providers = [item.strip().lower() for item in raw_providers.split(",") if item.strip()]
    try:
        timeout = float(os.environ.get("LABBOX_WEB_SEARCH_TIMEOUT") or 10)
    except ValueError:
        timeout = 12.0
    try:
        limit = int(os.environ.get("LABBOX_WEB_SEARCH_LIMIT") or 5)
    except ValueError:
        limit = 5
    return WebSearchClient(
        providers=providers,
        timeout=timeout,
        limit=limit,
        contact=os.environ.get("LABBOX_WEB_SEARCH_CONTACT"),
    )


__all__ = ["WebResult", "WebSearchClient", "WebSearchOutcome", "from_env"]
