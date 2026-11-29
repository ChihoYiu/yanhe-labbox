from __future__ import annotations

import labbox.linkresolver as resolver


class FakeResponse:
    def __init__(self, status_code: int, *, payload=None, text: str = "") -> None:
        self.status_code = status_code
        self._payload = payload
        self.text = text

    def json(self):
        return self._payload


def test_doi_crossref_metadata(monkeypatch):
    payload = {
        "message": {
            "title": ["A synthetic paper"],
            "author": [{"given": "Wei", "family": "Zhang"}],
            "issued": {"date-parts": [[2024]]},
        }
    }
    monkeypatch.setattr(
        resolver.httpx,
        "get",
        lambda *args, **kwargs: FakeResponse(200, payload=payload),
    )
    item = resolver.resolve_link("https://doi.org/10.1000/xyz123")
    assert item is not None
    assert item.title == "A synthetic paper"
    assert item.authors == ["Wei Zhang"]
    assert item.year == 2024
    assert item.doi == "10.1000/xyz123"


def test_arxiv_atom_metadata(monkeypatch):
    atom = """<?xml version="1.0"?>
    <feed xmlns="http://www.w3.org/2005/Atom">
      <entry>
        <title>Synthetic arXiv Paper</title>
        <author><name>Lin Chen</name></author>
        <published>2023-05-01T00:00:00Z</published>
      </entry>
    </feed>"""
    monkeypatch.setattr(
        resolver.httpx,
        "get",
        lambda *args, **kwargs: FakeResponse(200, text=atom),
    )
    item = resolver.resolve_link("https://arxiv.org/abs/2305.00001")
    assert item is not None
    assert item.title == "Synthetic arXiv Paper"
    assert item.authors == ["Lin Chen"]
    assert item.year == 2023


def test_unknown_host_is_not_fetched(monkeypatch):
    def explode(*args, **kwargs):
        raise AssertionError("must not fetch arbitrary URLs")

    monkeypatch.setattr(resolver.httpx, "get", explode)
    assert resolver.resolve_link("https://example.com/paper") is None
