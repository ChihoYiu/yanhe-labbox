"""Small, allow-listed bibliographic resolver for DOI and arXiv links.

Only the DOI/arXiv identifier is sent to Crossref/arXiv; arbitrary URLs are not
fetched server-side, which keeps the endpoint out of SSRF territory.
"""

from __future__ import annotations

import os
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from typing import Any

import httpx

DOI_RE = re.compile(r"10\.\d{4,9}/[-._;()/:A-Z0-9]+", re.IGNORECASE)
ARXIV_RE = re.compile(r"arxiv\.org/(?:abs|pdf)/(\d{4}\.\d{4,5})(?:v\d+)?", re.IGNORECASE)


class ResolverUnavailable(RuntimeError):
    """The bibliographic provider could not be reached; not the same as "no match"."""


@dataclass
class LinkMetadata:
    title: str
    authors: list[str]
    year: int
    source_url: str
    doi: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "title": self.title,
            "authors": list(self.authors),
            "year": self.year,
            "source_url": self.source_url,
            "doi": self.doi,
        }


def extract_doi(url: str) -> str | None:
    match = DOI_RE.search(url or "")
    return match.group(0).rstrip(".,;)") if match else None


def extract_arxiv(url: str) -> str | None:
    match = ARXIV_RE.search(url or "")
    return match.group(1) if match else None


def _year(value: Any) -> int | None:
    match = re.search(r"(19|20)\d{2}", str(value or ""))
    return int(match.group(0)) if match else None


def _crossref(doi: str) -> LinkMetadata | None:
    mailto = (os.environ.get("LABBOX_CROSSREF_MAILTO") or "").strip()
    params = {"mailto": mailto} if mailto else None
    try:
        response = httpx.get(
            f"https://api.crossref.org/works/{doi}",
            params=params,
            timeout=12,
            trust_env=False,
            headers={"User-Agent": "LabBox/0.1 (bibliographic resolver)"},
        )
    except httpx.HTTPError as exc:
        raise ResolverUnavailable("Crossref unavailable") from exc
    if response.status_code >= 500:
        raise ResolverUnavailable("Crossref server error")
    if response.status_code != 200:
        return None
    try:
        item = response.json()["message"]
    except (ValueError, KeyError, TypeError):
        return None
    authors = [
        " ".join(part for part in (entry.get("given"), entry.get("family")) if part)
        for entry in item.get("author") or []
        if entry.get("family") or entry.get("given")
    ]
    date = (
        item.get("published-print")
        or item.get("published-online")
        or item.get("issued")
        or {}
    )
    parts = (date.get("date-parts") or [[None]])[0]
    year = _year(parts[0] if parts else None)
    title = " ".join((item.get("title") or [""])[0].split())
    if not title or year is None:
        return None
    return LinkMetadata(
        title=title,
        authors=authors,
        year=year,
        source_url=f"https://doi.org/{doi}",
        doi=doi,
    )


def _arxiv(arxiv_id: str) -> LinkMetadata | None:
    try:
        response = httpx.get(
            "https://export.arxiv.org/api/query",
            params={"id_list": arxiv_id},
            timeout=12,
            trust_env=False,
            headers={"User-Agent": "LabBox/0.1 (bibliographic resolver)"},
        )
    except httpx.HTTPError as exc:
        raise ResolverUnavailable("arXiv unavailable") from exc
    if response.status_code >= 500:
        raise ResolverUnavailable("arXiv server error")
    if response.status_code != 200:
        return None
    try:
        root = ET.fromstring(response.text)
    except ET.ParseError:
        return None
    ns = {"a": "http://www.w3.org/2005/Atom"}
    entry = root.find("a:entry", ns)
    if entry is None:
        return None
    title = " ".join((entry.findtext("a:title", default="", namespaces=ns) or "").split())
    authors = [
        name.text.strip()
        for name in entry.findall("a:author/a:name", ns)
        if name.text and name.text.strip()
    ]
    year = _year(entry.findtext("a:published", default="", namespaces=ns))
    if not title or year is None:
        return None
    return LinkMetadata(
        title=title,
        authors=authors,
        year=year,
        source_url=f"https://arxiv.org/abs/{arxiv_id}",
    )


def resolve_link(url: str) -> LinkMetadata | None:
    """Resolve a DOI or arXiv URL; other hosts are deliberately not fetched."""

    doi = extract_doi(url)
    if doi:
        return _crossref(doi)
    arxiv_id = extract_arxiv(url)
    if arxiv_id:
        return _arxiv(arxiv_id)
    return None
