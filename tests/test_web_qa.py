import unittest
from unittest.mock import patch

from labbox.parsing.models import Paper, ProcessingStatus
from labbox.qa.models import KIND_WEB_FACT, SOURCE_PAPER_METADATA, SOURCE_WEB
from labbox.qa.service import GroundedAnswerService, _metadata_fields
from labbox.qa.sources import RetrievalBundle, RetrievedSource
from labbox.qa.store import QAStore
from labbox.qa.verify import gate_sources
from labbox.retrieval.scoring import BoxScorer
from labbox.qa.web_answer import (
    WebAnswerDraft,
    WebClaimDraft,
    extractive_web_answer,
)
from labbox.qa.web_search import (
    WebResult,
    WebSearchClient,
    WebSearchOutcome,
    _focus_term,
    _openalex_abstract,
)

RSS = """<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0"><channel>
  <item>
    <title>MACM_化工百科</title>
    <link>https://example.org/macm</link>
    <description>MACM - 简介 3,3'-二甲基-4,4'-二氨基二环己基甲烷。</description>
  </item>
  <item>
    <title>Unrelated result</title>
    <link>https://example.org/other</link>
    <description>This page never mentions the acronym.</description>
  </item>
</channel></rss>"""


class FakePaperStore:
    def __init__(self, paper):
        self.paper = paper

    def paper_in_box(self, paper_id, box_id):
        return self.paper if paper_id == self.paper.id and box_id == self.paper.box_id else None

    def papers(self, box_id):
        return [self.paper] if box_id == self.paper.box_id else []


class FakeRetrieval:
    def __init__(self):
        self.calls = []

    def fetch(self, *, box_id, question, user_id=None, limit=None):
        self.calls.append((box_id, question))
        return RetrievalBundle(
            box_id=box_id,
            question=question,
            status=ProcessingStatus.COMPLETED,
        )


class FakeWebSearch:
    enabled = True

    def search(self, question):
        return WebSearchOutcome(
            results=[
                WebResult(
                    id="web-1",
                    title="MACM_化工百科",
                    url="https://example.org/macm",
                    snippet="MACM - 简介 3,3'-二甲基-4,4'-二氨基二环己基甲烷。",
                    provider="Bing",
                )
            ],
            warnings=[],
            providers=["Bing"],
        )


class FakeWebAnswer:
    client_name = "fake-web"

    def answer(self, question, results, **kwargs):
        return WebAnswerDraft(
            claims=[
                WebClaimDraft(
                    text="MACM 是 3,3'-二甲基-4,4'-二氨基二环己基甲烷的英文别名。",
                    evidence_ids=["web-1"],
                    quotes=["MACM - 简介 3,3'-二甲基-4,4'-二氨基二环己基甲烷。"],
                )
            ],
            unanswered=[],
        )


class WebSearchTests(unittest.TestCase):
    def test_focus_term_strips_definition_words(self):
        self.assertEqual(_focus_term("MACM是什么"), "macm")
        self.assertEqual(_focus_term("MACM"), "macm")
        self.assertIsNone(_focus_term("钙钛矿稳定性如何"))

    def test_openalex_abstract_rebuild(self):
        self.assertEqual(
            _openalex_abstract({"MACM": [0], "framework": [1]}),
            "MACM framework",
        )

    def test_bing_result_filter_and_cache(self):
        client = WebSearchClient(providers=("bing",), limit=5)
        with patch.object(client, "_fetch", return_value=RSS.encode("utf-8")):
            first = client.search("MACM是什么")
            second = client.search("MACM是什么")
        self.assertEqual(len(first.results), 1)
        self.assertEqual(first.results[0].title, "MACM_化工百科")
        self.assertIs(first, second)

    def test_acronym_question_is_not_diluted_by_chinese_question_words(self):
        text = "We propose MACM, a task-oriented multimodal framework for tomato leaf disease diagnosis."
        self.assertGreaterEqual(BoxScorer("MACM是什么", [text]).score(text).relevance, 0.5)
        source = RetrievedSource(
            source_type="paper_span",
            source_id="span-1",
            box_id="box-test",
            text=text,
            matched_terms=["macm"],
            paper_id="paper-1",
        )
        gate = gate_sources([source], box_id="box-test", query="MACM是什么")
        self.assertTrue(gate.usable)

    def test_extractive_fallback_keeps_snippets(self):
        draft = extractive_web_answer(
            [
                WebResult(
                    id="web-1",
                    title="Title",
                    url="https://example.org",
                    snippet="Snippet text",
                    provider="Bing",
                )
            ]
        )
        self.assertEqual(draft.claims[0].evidence_ids, ["web-1"])
        self.assertEqual(draft.claims[0].quotes, ["Snippet text"])


class WebFallbackTests(unittest.TestCase):
    def test_metadata_fields_only_for_short_lookups(self):
        self.assertEqual(_metadata_fields("当前论文的作者都是谁"), ["authors"])
        self.assertEqual(_metadata_fields("这篇论文的标题是什么"), ["title"])
        self.assertEqual(_metadata_fields("这篇论文的摘要是什么"), ["abstract"])
        self.assertEqual(_metadata_fields("关键词有哪些"), ["keywords"])
        self.assertEqual(_metadata_fields("作者为什么选择这个温度"), [])

    def test_abstract_question_uses_box_metadata(self):
        paper = Paper(
            id="paper-2",
            box_id="box-test",
            title="Metadata Paper",
            authors=["Alice"],
            abstract="This paper studies metadata questions.",
            keywords=["metadata", "QA"],
            language="en",
        )
        records = QAStore.load({"records": []})
        retrieval = FakeRetrieval()
        service = GroundedAnswerService(
            store=FakePaperStore(paper),
            client=object(),
            retrieval=retrieval,
            resolvers=[],
        )
        result = service.ask(
            box_id="box-test",
            question="这篇论文的摘要是什么",
            records=records,
        )
        self.assertEqual(len(retrieval.calls), 1)
        record = result.record
        self.assertEqual(record.client_kind, "paper_metadata")
        self.assertIn("metadata questions", record.answer or "")
        self.assertEqual(record.citations[0].source_ref.source_type, SOURCE_PAPER_METADATA)

    def test_author_question_uses_box_metadata_not_web(self):
        paper = Paper(
            id="paper-1",
            box_id="box-test",
            title="A Paper",
            authors=["Lin, Y.", "Chen, R."],
            year=2024,
            doi="10.1000/test",
        )
        records = QAStore.load({"records": []})
        retrieval = FakeRetrieval()
        service = GroundedAnswerService(
            store=FakePaperStore(paper),
            client=object(),
            retrieval=retrieval,
            resolvers=[],
        )
        result = service.ask(
            box_id="box-test",
            question="当前论文的作者都是谁",
            context_paper_id="paper-1",
            records=records,
        )
        self.assertEqual(len(retrieval.calls), 1)
        record = result.record
        self.assertEqual(result.status, ProcessingStatus.COMPLETED)
        self.assertEqual(record.client_kind, "paper_metadata")
        self.assertIn("Lin, Y.", record.answer or "")
        self.assertEqual(record.citations[0].source_ref.source_type, SOURCE_PAPER_METADATA)

    def test_empty_box_uses_web_and_saves_citation(self):
        records = QAStore.load({"records": []})
        service = GroundedAnswerService(
            store=None,
            client=object(),
            retrieval=FakeRetrieval(),
            resolvers=[],
            web_search=FakeWebSearch(),
            web_answer=FakeWebAnswer(),
        )
        result = service.ask(
            box_id="box-test",
            question="MACM是什么",
            records=records,
        )
        self.assertEqual(result.status, ProcessingStatus.COMPLETED)
        record = result.record
        self.assertIsNotNone(record)
        self.assertEqual(record.client_kind, "fake-web")
        self.assertIn("网络检索", record.answer or "")
        self.assertEqual(record.citations[0].source_ref.source_type, SOURCE_WEB)
        self.assertEqual(record.claims[0].kind, KIND_WEB_FACT)
        self.assertEqual(len(records.for_box("box-test")), 1)


if __name__ == "__main__":
    unittest.main()
