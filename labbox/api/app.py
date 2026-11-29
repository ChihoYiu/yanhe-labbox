"""HTTP integration layer matching ``docs/数据结构与接口字段约定.md``.

The routes are adapters only: parsing, metadata, experiment cards, box isolation,
retrieval, QA, tasks and analysis all keep living in their own modules. Every
response uses the section 10 envelope so member A can switch on
``processing_status`` without translating between five payload shapes.

Local demonstration mode uses the repository's explicitly labelled placeholder QA
and translation clients (``DevExtractiveClient`` / ``DevPlaceholderClient``); it
does not pretend to be a production model integration.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import sqlite3
import threading
import time
from collections import Counter
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import quote

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.utils import get_openapi
from fastapi.responses import FileResponse, JSONResponse, Response

from labbox.boxscope.context import resolve_box_context
from labbox.boxscope.index import BoxIndex
from labbox.boxscope.material import BoxMaterial
from labbox.boxscope.models import Dataset, ProjectBox
from labbox.boxscope.registry import BoxRegistry
from labbox.experiments.card import build_card
from labbox.experiments.extract import extract_experiment
from labbox.experiments.provenance import resolve_field
from labbox.experiments.reader import build_reader, merge_notes
from labbox.experiments.store import ExperimentStore
from labbox.extraction.extractor import extract_from_store as extract_full_experiments
from labbox.linkresolver import ResolverUnavailable, resolve_link
from labbox.metadata.errors import MetadataError
from labbox.metadata.extractor import extract_from_store
from labbox.metadata.models import FIELD_LABELS, METADATA_FIELDS
from labbox.metadata.review import apply_review
from labbox.notes.models import NOTE_SOURCES, new_note
from labbox.notes.store import NoteStore
from labbox.parsing.models import Paper, ProcessingStatus, new_id, utc_now
from labbox.parsing.parser import parse_pdf_bytes, parse_pasted_text
from labbox.parsing.caj import convert_caj_bytes
from labbox.parsing.errors import ParseError
from labbox.parsing.ocr import ocr_pdf_bytes
from labbox.parsing.store import PaperStore
from labbox.qa.dev_client import DevExtractiveClient
from labbox.qa.llm_client import OpenAICompatibleAnswerClient
from labbox.qa.llm_client import client_from_env as real_answer_client
from labbox.qa.service import GroundedAnswerService
from labbox.qa.store import QAStore
from labbox.qa.web_answer import client_from_env as real_web_answer_client
from labbox.qa.web_search import from_env as web_search_from_env
from labbox.retrieval.engine import retrieve
from labbox.tasks.analysis import (
    AnalysisResult,
    AnalysisStore,
    COMPARABILITY_CHECK,
    CURVE_FIT,
    SEPARATE_ANALYSIS,
    SUMMARY,
    run_data_analysis,
)
from labbox.tasks.comparability import run_comparability_check
from labbox.tasks.datasets import (
    MAX_BYTES as MAX_CSV_BYTES,
    DatasetError,
    DatasetStore,
    DatasetTable,
    read_csv,
)
from labbox.tasks.evidence import EvidenceBroker
from labbox.tasks.models import TaskRequest
from labbox.tasks.service import TaskService
from labbox.translation.dev_client import DevPlaceholderClient
from labbox.translation.llm_client import client_from_env as real_translation_client
from labbox.translation.service import TranslationService


PROJECT_ROOT = Path(__file__).resolve().parents[2]
LOCAL_USER_ID = "local-dev"
DEFAULT_MAX_UPLOAD_BYTES = 20 * 1024 * 1024
DEFAULT_MAX_CAJ_BYTES = 50 * 1024 * 1024
SAFE_FILE_NAME = re.compile(r"[^A-Za-z0-9._-]+")


class APIError(Exception):
    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        *,
        retryable: bool = False,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.retryable = retryable
        self.details = details


class Runtime:
    """All API state, persisted to one JSON file outside the CLI demo stores."""

    def __init__(self) -> None:
        configured = os.environ.get("LABBOX_DATA_DIR")
        self.data_dir = (
            Path(configured).expanduser() if configured else PROJECT_ROOT / "runtime" / "api"
        )
        self.files_dir = self.data_dir / "files"
        self.state_path = self.data_dir / "state.json"
        self.sqlite_path = self.data_dir / "state.db"
        self.backend = (os.environ.get("LABBOX_STORAGE_BACKEND") or "json").strip().lower()
        self.lock = threading.RLock()
        self.upload_tickets: dict[str, dict[str, Any]] = {}
        payload = self._load_payload()

        self.papers = PaperStore.load(payload.get("papers", {"papers": [], "spans": []}))
        self.registry = BoxRegistry.load(payload.get("boxes", {"boxes": [], "members": []}))
        self.experiments = ExperimentStore.load(
            payload.get("experiments", {"experiments": []}), self.papers
        )
        self.datasets = DatasetStore.load(payload.get("datasets", {"datasets": []}))
        self.analyses = AnalysisStore.load(payload.get("analyses", {"analyses": []}))
        self.qa = QAStore.load(payload.get("qa", {"records": []}))
        self.notes = NoteStore.load(payload.get("notes", {"notes": []}))
        self.whiteboards: dict[str, dict[str, Any]] = {
            str(box_id): dict(item)
            for box_id, item in (payload.get("whiteboards") or {}).items()
            if isinstance(item, dict)
        }
        self.mappings: list[dict[str, Any]] = [
            dict(item) for item in payload.get("mappings", [])
        ]
        self.compatibility: dict[str, dict[str, Any]] = {
            str(item["id"]): dict(item)
            for item in payload.get("compatibility", [])
            if item.get("id")
        }
        self.saved_analysis_ids: dict[str, list[str]] = {
            str(box_id): list(ids)
            for box_id, ids in payload.get("saved_analysis_ids", {}).items()
        }
        self.linked_papers: dict[str, Paper] = {
            str(item["id"]): _paper_from_payload(item)
            for item in payload.get("linked_papers", [])
            if item.get("id")
        }
        self.failed_papers: dict[str, dict[str, Any]] = {
            str(item["paper"]["id"]): dict(item)
            for item in payload.get("failed_papers", [])
            if item.get("paper", {}).get("id")
        }

    def _load_payload(self) -> dict[str, Any]:
        if self.backend == "sqlite" and self.sqlite_path.is_file():
            try:
                with sqlite3.connect(self.sqlite_path) as connection:
                    row = connection.execute(
                        "SELECT payload FROM state WHERE id = 1"
                    ).fetchone()
                if row:
                    return json.loads(row[0])
            except (OSError, sqlite3.Error, json.JSONDecodeError) as exc:
                raise RuntimeError(
                    f"无法读取 LabBox SQLite 状态文件：{self.sqlite_path}"
                ) from exc
        if self.state_path.is_file():
            try:
                return json.loads(self.state_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise RuntimeError(f"无法读取 LabBox API 状态文件：{self.state_path}") from exc
        return {}

    def _persist_sqlite(self, payload: dict[str, Any]) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.sqlite_path) as connection:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.execute("PRAGMA synchronous=NORMAL")
            connection.execute(
                "CREATE TABLE IF NOT EXISTS state ("
                "id INTEGER PRIMARY KEY CHECK (id = 1), "
                "payload TEXT NOT NULL, updated_at TEXT NOT NULL)"
            )
            connection.execute(
                "INSERT INTO state (id, payload, updated_at) VALUES (1, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET payload = excluded.payload, "
                "updated_at = excluded.updated_at",
                (json.dumps(payload, ensure_ascii=False), utc_now()),
            )
            connection.commit()

    def persist(self) -> None:
        with self.lock:
            self.data_dir.mkdir(parents=True, exist_ok=True)
            self.files_dir.mkdir(parents=True, exist_ok=True)
            payload = {
                "schema_version": "1.0",
                "boxes": self.registry.export(),
                "papers": self.papers.export(),
                "experiments": self.experiments.export(),
                "datasets": self.datasets.export(),
                "analyses": self.analyses.export(),
                "qa": self.qa.export(),
                "notes": self.notes.export(),
                "whiteboards": self.whiteboards,
                "mappings": self.mappings,
                "compatibility": list(self.compatibility.values()),
                "saved_analysis_ids": self.saved_analysis_ids,
                "linked_papers": [paper.to_dict() for paper in self.linked_papers.values()],
                "failed_papers": list(self.failed_papers.values()),
            }
            if self.backend == "sqlite":
                self._persist_sqlite(payload)
            temp_path = self.state_path.with_suffix(".json.tmp")
            temp_path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            temp_path.replace(self.state_path)

    def paper(self, paper_id: str) -> Paper | None:
        parsed = self.papers.paper_of(paper_id)
        if parsed:
            return parsed
        if paper_id in self.linked_papers:
            return self.linked_papers[paper_id]
        failed = self.failed_papers.get(paper_id)
        return _paper_from_payload(failed["paper"]) if failed else None

    def papers_for_box(self, box_id: str) -> list[Paper]:
        result = list(self.papers.papers(box_id))
        result.extend(
            paper for paper in self.linked_papers.values() if paper.box_id == box_id
        )
        result.extend(
            _paper_from_payload(item["paper"])
            for item in self.failed_papers.values()
            if item["paper"].get("box_id") == box_id
        )
        return sorted(result, key=lambda paper: paper.created_at)

    def file_path(self, file_id: str) -> Path:
        if not re.fullmatch(r"[A-Za-z0-9_-]{8,80}", file_id or ""):
            raise APIError(404, "NOT_FOUND", "找不到已上传文件。")
        return self.files_dir / file_id


runtime = Runtime()

app = FastAPI(title="LabBox API", version="0.1.0")
origins = [
    item.strip()
    for item in os.environ.get(
        "LABBOX_CORS_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173,http://localhost:5174,http://127.0.0.1:5174,http://localhost:4173,http://127.0.0.1:4173",
    ).split(",")
    if item.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=[
        "Accept",
        "Content-Type",
        "Authorization",
        "X-Request-Id",
        "X-Box-Id",
        "X-LLM-API-Key",
    ],
)

_PUBLIC_PATHS = {"/health", "/docs", "/openapi.json", "/redoc", "/favicon.ico"}
_RATE_LOCK = threading.Lock()
_RATE_BUCKETS: dict[str, list[float]] = {}
_MODEL_POST_SUFFIXES = ("/qa", "/translate", "/translate-segment", "/analyses", "/tasks")


def _cors_headers(origin: str | None) -> dict[str, str]:
    if origin and origin in origins:
        return {"Access-Control-Allow-Origin": origin, "Vary": "Origin"}
    return {}


def _guard_response(
    request: Request,
    *,
    status_code: int,
    code: str,
    message: str,
    retry_after: str | None = None,
) -> JSONResponse:
    headers = _cors_headers(request.headers.get("Origin"))
    if retry_after:
        headers["Retry-After"] = retry_after
    return JSONResponse(
        status_code=status_code,
        headers=headers,
        content=_envelope(
            request,
            None,
            status="failed",
            error={
                "code": code,
                "message": message,
                "details": None,
                "retryable": code == "RATE_LIMITED",
            },
        ),
    )


@app.middleware("http")
async def access_and_rate_guard(request: Request, call_next):
    """Optional shared access token plus a small model-endpoint rate limit."""

    if request.method == "OPTIONS" or request.url.path in _PUBLIC_PATHS:
        return await call_next(request)
    if request.url.path.startswith("/uploads/storage/"):
        # The signed upload URL is its own capability; the browser XHR does not
        # carry the API bearer token.
        return await call_next(request)

    required = (os.environ.get("LABBOX_ACCESS_TOKEN") or "").strip()
    supplied = ""
    if required:
        header = request.headers.get("Authorization", "")
        supplied = header[7:].strip() if header.lower().startswith("bearer ") else ""
        if not supplied or not secrets.compare_digest(supplied, required):
            return _guard_response(
                request,
                status_code=401,
                code="UNAUTHORIZED",
                message="需要访问码；请在页面中输入本次演示的访问码。",
            )

    if (os.environ.get("LABBOX_PUBLIC_DEMO") or "").strip().lower() in {"1", "true", "yes"}:
        public_write = (
            request.method == "POST"
            and re.fullmatch(r"/boxes/[^/]+/qa/?", request.url.path) is not None
        )
        if request.method not in {"GET", "HEAD", "OPTIONS"} and not public_write:
            return _guard_response(
                request,
                status_code=403,
                code="PUBLIC_DEMO_READ_ONLY",
                message="公开演示仅支持浏览和问答；新建、上传、编辑与删除已关闭。",
            )

    if request.method == "POST" and request.url.path.endswith(_MODEL_POST_SUFFIXES):
        limit = _as_int(os.environ.get("LABBOX_RATE_LIMIT_PER_MINUTE"), default=0)
        if limit > 0:
            forwarded = (
                request.headers.get("CF-Connecting-IP")
                or (request.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
                or (request.client.host if request.client else "unknown")
            )
            key = f"{forwarded}:{bool(supplied)}"
            now = time.monotonic()
            with _RATE_LOCK:
                bucket = [stamp for stamp in _RATE_BUCKETS.get(key, []) if now - stamp < 60]
                if len(bucket) >= limit:
                    _RATE_BUCKETS[key] = bucket
                    return _guard_response(
                        request,
                        status_code=429,
                        code="RATE_LIMITED",
                        message=f"请求过于频繁，每分钟最多 {limit} 次，请稍后再试。",
                        retry_after="60",
                    )
                bucket.append(now)
                _RATE_BUCKETS[key] = bucket
    return await call_next(request)


@app.exception_handler(APIError)
async def handle_api_error(request: Request, exc: APIError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content=_envelope(
            request,
            None,
            status="failed",
            error={
                "code": exc.code,
                "message": exc.message,
                "details": exc.details,
                "retryable": exc.retryable,
            },
        ),
    )


@app.exception_handler(HTTPException)
async def handle_http_error(request: Request, exc: HTTPException) -> JSONResponse:
    detail = exc.detail if isinstance(exc.detail, dict) else {}
    return JSONResponse(
        status_code=exc.status_code,
        content=_envelope(
            request,
            None,
            status="failed",
            error={
                "code": str(detail.get("code") or _http_code(exc.status_code)),
                "message": str(detail.get("message") or "请求无法完成。"),
                "details": detail.get("details"),
                "retryable": bool(detail.get("retryable", False)),
            },
        ),
    )


@app.exception_handler(Exception)
async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    # Never return stack traces or internal file paths to a client.
    return JSONResponse(
        status_code=500,
        content=_envelope(
            request,
            None,
            status="failed",
            error={
                "code": "INTERNAL",
                "message": "服务处理失败，请检查后端终端日志并稍后重试。",
                "details": None,
                "retryable": True,
            },
        ),
    )


# --- session and boxes ------------------------------------------------------


@app.get("/health")
async def health(request: Request) -> JSONResponse:
    return _ok(
        request,
        {
            "status": "ok",
            "service": "labbox-api",
            "llm_configured": bool((os.environ.get("LABBOX_LLM_API_KEY") or "").strip()),
            "qa_client": _qa_client_kind(),
            "web_search": bool(
                _web_search_client() is not None and _web_search_client().enabled
            ),
            "web_search_providers": list(_web_search_client().providers)
            if _web_search_client() is not None
            else [],
            "translation_client": _translation_client_kind(),
            "storage_backend": runtime.backend,
            "ocr_enabled": (os.environ.get("LABBOX_OCR_ENABLED") or "").strip().lower()
            in {"1", "true", "yes"},
            "access_token_required": bool(
                (os.environ.get("LABBOX_ACCESS_TOKEN") or "").strip()
            ),
        },
    )


STANDARD_VARIABLES_VERSION = "2026-11-26"

STANDARD_VARIABLES = [
    {"name": "组别", "label": "组别", "unit": None, "aliases": ["group", "分组"]},
    {"name": "温度", "label": "温度", "unit": "°C", "aliases": ["temperature", "℃"]},
    {"name": "初始浓度", "label": "初始浓度", "unit": "mg/L", "aliases": ["initial_concentration"]},
    {"name": "平衡吸附量", "label": "平衡吸附量", "unit": "mg/g", "aliases": ["equilibrium_capacity"]},
    {"name": "去除率", "label": "去除率", "unit": "%", "aliases": ["removal_rate"]},
    {"name": "吸附剂投加量", "label": "吸附剂投加量", "unit": "g", "aliases": ["adsorbent_dose"]},
    {"name": "接触时间", "label": "接触时间", "unit": "min", "aliases": ["contact_time"]},
    {"name": "转速", "label": "转速", "unit": "rpm", "aliases": ["agitation_speed"]},
    {"name": "pH", "label": "pH", "unit": None, "aliases": ["ph"]},
    {"name": "T80", "label": "T80 寿命", "unit": "h", "aliases": ["t80"]},
    {"name": "PCE", "label": "光电转换效率", "unit": "%", "aliases": ["pce"]},
    {"name": "相对湿度", "label": "相对湿度", "unit": "%", "aliases": ["relative_humidity"]},
]


@app.get("/standard-variables")
async def standard_variables(request: Request) -> JSONResponse:
    return _ok(
        request,
        {
            "schema_version": "1.0",
            "version": STANDARD_VARIABLES_VERSION,
            "variables": STANDARD_VARIABLES,
        },
    )


@app.get("/boxes/{box_id}/standard-variables")
async def box_standard_variables(box_id: str, request: Request) -> JSONResponse:
    _require_box(box_id)
    _require_header_box(request, box_id)
    return _ok(
        request,
        {
            "schema_version": "1.0",
            "version": STANDARD_VARIABLES_VERSION,
            "box_id": box_id,
            "variables": STANDARD_VARIABLES,
        },
    )


@app.get("/me")
async def get_me(request: Request) -> JSONResponse:
    return _ok(
        request,
        {
            "authenticated": False,
            "user_id": LOCAL_USER_ID,
            "display_name": "本地演示用户",
        },
    )


@app.post("/auth/logout")
async def logout(request: Request) -> JSONResponse:
    return _ok(request, None)


@app.get("/boxes")
async def list_boxes(request: Request) -> JSONResponse:
    boxes = runtime.registry.boxes_for_user(LOCAL_USER_ID)
    return _ok(
        request,
        [_box_payload(box) for box in sorted(boxes, key=lambda item: item.created_at)],
    )


@app.get("/boxes/{box_id}")
async def get_box(box_id: str, request: Request) -> JSONResponse:
    return _ok(request, _box_payload(_require_box(box_id)))


@app.post("/boxes")
async def create_box(request: Request, payload: dict[str, Any]) -> JSONResponse:
    name = _string(payload.get("name"))
    if not name:
        raise APIError(422, "BOX_NAME_REQUIRED", "盒子名称不能为空。")
    with runtime.lock:
        box = runtime.registry.create(
            name=name,
            description=_optional_string(payload.get("description")),
            owner_user_id=LOCAL_USER_ID,
        )
        runtime.persist()
    return _ok(request, _box_payload(box), http_status=201)


# --- papers -----------------------------------------------------------------


@app.get("/boxes/{box_id}/papers")
async def list_papers(box_id: str, request: Request) -> JSONResponse:
    _require_box(box_id)
    return _ok(request, [_paper_payload(paper) for paper in runtime.papers_for_box(box_id)])


@app.get("/papers/{paper_id}")
async def get_paper(paper_id: str, request: Request) -> JSONResponse:
    paper = _require_paper(paper_id)
    _require_header_box(request, paper.box_id)
    return _ok(request, _paper_payload(paper))


@app.get("/boxes/{box_id}/papers/{paper_id}")
async def get_box_paper(
    box_id: str, paper_id: str, request: Request
) -> JSONResponse:
    _require_box(box_id)
    paper = _require_paper_in_box(box_id, paper_id)
    payload = _paper_payload(paper)
    payload["spans"] = [
        span.to_dict() for span in runtime.papers.spans(box_id, paper_id=paper_id)
    ]
    payload["experiments"] = [
        item.to_dict()
        for item in runtime.experiments.list(box_id, paper_id=paper_id)
    ]
    return _ok(request, payload)


@app.post("/boxes/{box_id}/papers/file")
async def import_paper_file(
    box_id: str, request: Request, payload: dict[str, Any]
) -> JSONResponse:
    _require_box(box_id)
    file_id = _string(payload.get("file_id"))
    file_name = _string(payload.get("file_name")) or "paper.pdf"
    path = runtime.file_path(file_id)
    if not path.is_file():
        raise APIError(404, "NOT_FOUND", "上传文件不存在或上传凭证已过期，请重新上传。")
    suffix = Path(file_name).suffix.lower()
    if suffix not in {".pdf", ".caj"}:
        raise APIError(415, "UNSUPPORTED_TYPE", "论文导入目前支持 PDF 或 CAJ 文件。")
    payload = path.read_bytes()
    warnings: list[str] = []
    if suffix == ".caj":
        try:
            conversion = convert_caj_bytes(payload, file_name=file_name)
        except ParseError as exc:
            raise APIError(
                422,
                exc.code,
                exc.message,
                details=exc.details,
                retryable=exc.retryable,
            ) from exc
        payload = conversion.pdf
        warnings.extend(conversion.warnings)
        file_name = str(Path(file_name).with_suffix(".pdf"))
        path.write_bytes(payload)
    result = _parse_pdf_optional_ocr(
        payload,
        box_id=box_id,
        file_name=file_name,
        file_ref=file_id,
        file_size=len(payload),
    )
    result.warnings = [*warnings, *list(getattr(result, "warnings", []) or [])]
    paper = _finish_parse(
        result,
        box_id=box_id,
        source_type="pdf_upload",
        file_name=file_name,
        file_size=len(payload),
        file_ref=file_id,
    )
    return _ok(request, _paper_payload(paper), warnings=result.warnings)


@app.post("/boxes/{box_id}/papers/text")
async def import_paper_text(
    box_id: str, request: Request, payload: dict[str, Any]
) -> JSONResponse:
    _require_box(box_id)
    text = _string(payload.get("text"))
    source_url = _optional_string(payload.get("source_url") or payload.get("sourceUrl"))
    result = parse_pasted_text(text, box_id=box_id, source_url=source_url)
    paper = _finish_parse(
        result,
        box_id=box_id,
        source_type="pasted_text",
        file_name=None,
        file_size=len(text.encode("utf-8")),
        file_ref=None,
    )
    requested_title = _optional_string(payload.get("title"))
    if requested_title and paper.title != requested_title:
        paper.title = requested_title
        paper.updated_at = utc_now()
        runtime.persist()
    return _ok(request, _paper_payload(paper), warnings=result.warnings)


@app.post("/papers/resolve-link")
async def resolve_paper_link(request: Request, payload: dict[str, Any]) -> JSONResponse:
    url = _string(payload.get("url"))
    if not url.startswith(("https://", "http://")):
        raise APIError(422, "INVALID_URL", "请提供以 http:// 或 https:// 开头的论文链接。")
    try:
        metadata = resolve_link(url)
    except ResolverUnavailable:
        raise APIError(
            503,
            "UPSTREAM_UNAVAILABLE",
            "题录服务暂时不可用，请稍后重试，或手动填写题名、作者和年份。",
            retryable=True,
        ) from None
    if metadata is None:
        raise APIError(
            404,
            "NOT_FOUND",
            "没有从该链接识别到题录。目前支持 DOI 与 arXiv 链接；其他链接请手动填写题名、作者和年份。",
        )
    return _ok(request, metadata.to_dict())


@app.post("/boxes/{box_id}/papers/link")
async def create_paper_link(
    box_id: str, request: Request, payload: dict[str, Any]
) -> JSONResponse:
    _require_box(box_id)
    url = _string(payload.get("url"))
    title = _string(payload.get("title"))
    if not url.startswith(("https://", "http://")) or not title:
        raise APIError(422, "INVALID_PAPER_LINK", "论文链接和题名均为必填项。")
    now = utc_now()
    paper = Paper(
        id=new_id(),
        box_id=box_id,
        title=title,
        authors=[
            str(item).strip()
            for item in payload.get("authors", [])
            if str(item).strip()
        ],
        year=_valid_year(payload.get("year")),
        source_type="doi" if "doi.org/" in url.lower() else "url",
        source_url=url,
        doi=_doi_from_url(url),
        processing_status=ProcessingStatus.PARTIAL.value,
        warnings=[
            "已登记题录链接；当前未自动获取全文，请导入 PDF 或粘贴正文后再参与检索和实验提取。"
        ],
        created_at=now,
        updated_at=now,
    )
    runtime.linked_papers[paper.id] = paper
    runtime.registry.touch(box_id)
    runtime.persist()
    return _ok(request, _paper_payload(paper), warnings=paper.warnings, http_status=201)


@app.post("/papers/{paper_id}/reparse")
async def reparse_paper(paper_id: str, request: Request) -> JSONResponse:
    paper = _require_paper(paper_id)
    _require_header_box(request, paper.box_id)
    if not paper.file_ref:
        raise APIError(422, "PARSE_FAILED", "这篇论文没有可重新解析的原始 PDF。")
    path = runtime.file_path(paper.file_ref)
    if not path.is_file():
        raise APIError(404, "NOT_FOUND", "原 PDF 文件不存在，请重新上传。")
    result = _parse_pdf_optional_ocr(
        path.read_bytes(),
        box_id=paper.box_id,
        file_name=paper.file_name,
        file_ref=paper.file_ref,
        file_size=path.stat().st_size,
        source_url=paper.source_url,
        doi=paper.doi,
    )
    _remove_paper_records(paper.id)
    updated = _finish_parse(
        result,
        box_id=paper.box_id,
        source_type="pdf_upload",
        file_name=paper.file_name,
        file_size=path.stat().st_size,
        file_ref=paper.file_ref,
        paper_id=paper.id,
    )
    return _ok(request, _paper_payload(updated), warnings=result.warnings)


@app.patch("/papers/{paper_id}")
async def rename_paper(
    paper_id: str, request: Request, payload: dict[str, Any]
) -> JSONResponse:
    paper = _require_paper(paper_id)
    _require_header_box(request, paper.box_id)
    title = _string(payload.get("title"))
    if not title:
        raise APIError(422, "PAPER_TITLE_REQUIRED", "论文标题不能为空。")
    paper.title = title
    paper.updated_at = utc_now()
    runtime.persist()
    return _ok(request, _paper_payload(paper))


@app.delete("/papers/{paper_id}")
async def delete_paper(paper_id: str, request: Request) -> JSONResponse:
    paper = _require_paper(paper_id)
    _require_header_box(request, paper.box_id)
    _remove_paper_records(paper_id)
    runtime.linked_papers.pop(paper_id, None)
    runtime.failed_papers.pop(paper_id, None)
    for box_id in list(runtime.saved_analysis_ids):
        runtime.saved_analysis_ids[box_id] = [
            item
            for item in runtime.saved_analysis_ids[box_id]
            if not any(
                analysis.id == item and paper_id in analysis.paper_ids
                for analysis in runtime.analyses.list(box_id)
            )
        ]
    runtime.registry.touch(paper.box_id)
    runtime.persist()
    return _ok(request, None)


@app.post("/papers/{paper_id}/reextract")
async def reextract_paper_experiments(paper_id: str, request: Request) -> JSONResponse:
    paper = _require_paper(paper_id, parsed=True)
    _require_header_box(request, paper.box_id)
    payload = runtime.experiments.export()
    payload["experiments"] = [
        item for item in payload.get("experiments", []) if item.get("paper_id") != paper_id
    ]
    runtime.experiments = ExperimentStore.load(payload, runtime.papers)
    records = _experiment_records(paper.box_id, paper)
    for record in records:
        runtime.experiments.add(record)
    runtime.registry.touch(paper.box_id)
    runtime.persist()
    return _ok(request, [record.to_dict() for record in records])


@app.post("/boxes/{box_id}/experiments/reextract")
async def reextract_box_experiments(box_id: str, request: Request) -> JSONResponse:
    _require_box(box_id)
    _require_header_box(request, box_id)
    payload = runtime.experiments.export()
    payload["experiments"] = [
        item for item in payload.get("experiments", []) if item.get("box_id") != box_id
    ]
    runtime.experiments = ExperimentStore.load(payload, runtime.papers)
    extracted = 0
    for paper in runtime.papers_for_box(box_id):
        if runtime.papers.paper_in_box(paper.id, box_id) is None:
            continue
        records = _experiment_records(box_id, paper)
        for record in records:
            runtime.experiments.add(record)
            extracted += 1
    runtime.registry.touch(box_id)
    runtime.persist()
    return _ok(request, {"experiments": extracted})


@app.delete("/boxes/{box_id}")
async def delete_box(box_id: str, request: Request, confirm: bool = False) -> JSONResponse:
    _require_box(box_id)
    _require_header_box(request, box_id)
    if not confirm:
        raise APIError(
            422,
            "CONFIRM_REQUIRED",
            "删除盒子需要 confirm=true，避免误删论文、数据与分析记录。",
        )
    removed = _delete_box_records(box_id)
    runtime.persist()
    return _ok(request, removed)


@app.get("/papers/{paper_id}/translations")
async def list_translations(
    paper_id: str, request: Request, page: int | None = None
) -> JSONResponse:
    paper = _require_paper(paper_id)
    _require_header_box(request, paper.box_id)
    spans = runtime.papers.spans(paper.box_id, paper_id=paper_id)
    segments = [_translation_payload(paper, span) for span in spans]
    if page is not None:
        segments = [item for item in segments if item["page_number"] == page]
    warnings = (
        ["当前还没有已完成的译文片段；请先调用翻译接口，或检查目标语言是否与原文相同。"]
        if segments and all(item["status"] == "pending" for item in segments)
        else []
    )
    return _ok(request, segments, warnings=warnings)


@app.post("/papers/{paper_id}/translate")
async def translate_paper(paper_id: str, request: Request) -> JSONResponse:
    paper = _require_paper(paper_id, parsed=True)
    _require_header_box(request, paper.box_id)
    language = os.environ.get("LABBOX_TRANSLATION_TARGET", "zh").strip() or "zh"
    service = TranslationService(runtime.papers, _translation_client())
    task = service.start(paper_id, box_id=paper.box_id, target_language=language)
    runtime.persist()
    if task.error is not None:
        return _fail(request, task.error.to_dict(), warnings=task.warnings)
    spans = {
        span.id: span
        for span in runtime.papers.spans(paper.box_id, paper_id=paper_id)
    }
    data = [
        _translation_payload(paper, spans[item.evidence_id], item)
        for item in task.segments
        if item.evidence_id in spans
    ]
    if not data:
        return _fail(
            request,
            {
                "code": "TRANSLATION_NO_USABLE_OUTPUT",
                "message": "本次没有生成可用译文。",
                "details": None,
                "retryable": True,
            },
            warnings=task.warnings,
        )
    return _ok(request, data, warnings=task.warnings)


@app.post("/papers/{paper_id}/translate-segment")
async def translate_segment(
    paper_id: str, request: Request, payload: dict[str, Any]
) -> JSONResponse:
    paper = _require_paper(paper_id, parsed=True)
    _require_header_box(request, paper.box_id)
    page_number = _as_int(payload.get("page_number"), default=1)
    paragraph_index = _as_int(payload.get("paragraph_index"), default=0)
    spans = runtime.papers.spans(paper.box_id, paper_id=paper_id)
    selected = _span_for_page_paragraph(spans, page_number, paragraph_index)
    if selected is None:
        raise APIError(404, "NOT_FOUND", "找不到这一页的段落。")
    language = os.environ.get("LABBOX_TRANSLATION_TARGET", "zh").strip() or "zh"
    service = TranslationService(runtime.papers, _translation_client())
    task = service.start(
        paper_id,
        box_id=paper.box_id,
        target_language=language,
        evidence_ids=[selected.id],
        overwrite_existing=True,
    )
    runtime.persist()
    if task.error is not None:
        return _fail(request, task.error.to_dict(), warnings=task.warnings)
    segment = task.segment(selected.id)
    return _ok(
        request,
        _translation_payload(paper, selected, segment),
        warnings=task.warnings,
    )


@app.get("/papers/{paper_id}/pdf")
async def get_paper_pdf(paper_id: str, request: Request) -> JSONResponse:
    paper = _require_paper(paper_id)
    _require_header_box(request, paper.box_id)
    stored = runtime.papers.get(paper_id)
    pages = (
        sorted({span.page_start for span in stored.spans if span.page_start is not None})
        if stored
        else []
    )
    has_pdf = bool(paper.file_ref and runtime.file_path(paper.file_ref).is_file())
    url = (
        f"{str(request.base_url).rstrip('/')}/papers/{quote(paper_id)}/pdf/content"
        if has_pdf
        else None
    )
    return _ok(request, {"url": url, "page_count": len(pages) or None})


@app.get("/papers/{paper_id}/pdf/content")
async def paper_pdf_content(paper_id: str) -> Response:
    paper = _require_paper(paper_id)
    if not paper.file_ref:
        raise APIError(404, "NOT_FOUND", "这篇论文没有可访问的 PDF 原件。")
    path = runtime.file_path(paper.file_ref)
    if not path.is_file():
        raise APIError(404, "NOT_FOUND", "原 PDF 文件不存在，请重新上传。")
    return FileResponse(
        path, media_type="application/pdf", filename=paper.file_name or "paper.pdf"
    )


@app.get("/boxes/{box_id}/evidence")
async def list_evidence(box_id: str, request: Request) -> JSONResponse:
    _require_box(box_id)
    return _ok(request, [span.to_dict() for span in runtime.papers.spans(box_id)])


@app.get("/evidence/{evidence_id}")
async def get_evidence(evidence_id: str, request: Request) -> JSONResponse:
    box_id = runtime.papers.span_owner_box(evidence_id)
    if not box_id:
        raise APIError(404, "NOT_FOUND", "找不到这段证据。")
    _require_box(box_id)
    _require_header_box(request, box_id)
    span = runtime.papers.span_in_box(evidence_id, box_id)
    if span is None:
        raise APIError(404, "NOT_FOUND", "找不到这段证据。")
    return _ok(request, span.to_dict())


@app.get("/papers/{paper_id}/experiment")
async def get_experiment(paper_id: str, request: Request) -> JSONResponse:
    paper = _require_paper(paper_id, parsed=True)
    _require_header_box(request, paper.box_id)
    found = next(
        (item for item in runtime.experiments.list(paper.box_id, paper_id=paper_id)),
        None,
    )
    if found is None:
        found = _ensure_experiment(paper)
    return _ok(request, found.to_dict())


# --- metadata review (task 3.3) ---------------------------------------------


@app.get("/boxes/{box_id}/papers/{paper_id}/metadata")
async def get_paper_metadata(
    box_id: str, paper_id: str, request: Request
) -> JSONResponse:
    _require_box(box_id)
    paper = _require_paper_in_box(box_id, paper_id)
    return _ok(request, _metadata_report(paper))


@app.post("/boxes/{box_id}/papers/{paper_id}/metadata")
async def extract_paper_metadata(
    box_id: str,
    paper_id: str,
    request: Request,
    payload: dict[str, Any] | None = None,
) -> JSONResponse:
    _require_box(box_id)
    paper = _require_paper_in_box(box_id, paper_id)
    if runtime.papers.paper_in_box(paper_id, box_id) is None:
        raise APIError(422, "PARSE_FAILED", "论文正文尚未解析，请先导入 PDF 或粘贴正文。")
    body = payload or {}
    result = extract_from_store(
        runtime.papers,
        paper_id,
        doi=_optional_string(body.get("doi")) or paper.doi,
        source_url=_optional_string(body.get("source_url")) or paper.source_url,
    )
    if result.failed or result.paper is None:
        error = result.error.to_dict() if result.error else {
            "code": "META_NO_METADATA",
            "message": "未能从论文中识别出任何可用的元信息。",
            "details": {"paper_id": paper_id},
            "retryable": False,
        }
        return _fail(request, error, warnings=result.warnings, http_status=422)
    runtime.persist()
    return _ok(request, result.to_report(), warnings=result.warnings)


@app.patch("/boxes/{box_id}/papers/{paper_id}/metadata")
async def review_paper_metadata(
    box_id: str, paper_id: str, request: Request, payload: dict[str, Any]
) -> JSONResponse:
    _require_box(box_id)
    paper = _require_paper_in_box(box_id, paper_id)
    decisions, values, evidence_ids = _metadata_review_input(payload)
    try:
        apply_review(
            paper,
            decisions,
            values=values or None,
            evidence_ids=evidence_ids or None,
        )
    except MetadataError as exc:
        raise APIError(
            422, exc.code, exc.message, details=exc.details, retryable=exc.retryable
        ) from exc
    paper.updated_at = utc_now()
    runtime.persist()
    return _ok(request, _metadata_report(paper))


# --- experiment cards and reading view (tasks 3.6 / 3.7) ---------------------


@app.get("/boxes/{box_id}/experiments")
async def list_experiments(box_id: str, request: Request) -> JSONResponse:
    _require_box(box_id)
    return _ok(
        request,
        [item.to_dict() for item in runtime.experiments.list(box_id)],
    )


@app.get("/boxes/{box_id}/papers/{paper_id}/experiments")
async def list_paper_experiments(
    box_id: str, paper_id: str, request: Request
) -> JSONResponse:
    _require_box(box_id)
    paper = _require_paper_in_box(box_id, paper_id)
    items = runtime.experiments.list(box_id, paper_id=paper_id)
    if not items and runtime.papers.paper_in_box(paper_id, box_id) is not None:
        items = [_ensure_experiment(paper)]
    return _ok(request, [item.to_dict() for item in items])


@app.get("/boxes/{box_id}/experiments/{experiment_id}/card")
async def get_experiment_card(
    box_id: str, experiment_id: str, request: Request
) -> JSONResponse:
    _require_box(box_id)
    experiment = _require_experiment(box_id, experiment_id)
    return _ok(request, build_card(runtime.papers, experiment).to_dict())


@app.get("/boxes/{box_id}/experiments/{experiment_id}/evidence")
async def get_experiment_field_evidence(
    box_id: str, experiment_id: str, request: Request, field: str = ""
) -> JSONResponse:
    _require_box(box_id)
    experiment = _require_experiment(box_id, experiment_id)
    if not field.strip():
        raise APIError(
            422,
            "FIELD_KEY_REQUIRED",
            "请通过 field 参数指定要定位的字段，例如 conditions[0] 或 research_object。",
        )
    return _ok(
        request,
        resolve_field(runtime.papers, experiment, field.strip()).to_dict(),
    )


@app.get("/boxes/{box_id}/papers/{paper_id}/reader")
async def get_paper_reader(
    box_id: str, paper_id: str, request: Request
) -> JSONResponse:
    _require_box(box_id)
    _require_paper_in_box(box_id, paper_id)
    if runtime.papers.paper_in_box(paper_id, box_id) is None:
        raise APIError(422, "PARSE_FAILED", "论文正文尚未解析，请先导入 PDF 或粘贴正文。")
    cards = [
        build_card(runtime.papers, experiment)
        for experiment in runtime.experiments.list(box_id, paper_id=paper_id)
    ]
    notes = merge_notes(card.notes() for card in cards)
    document = build_reader(
        runtime.papers, box_id=box_id, paper_id=paper_id, notes=notes
    )
    return _ok(request, document.to_dict())


# --- notes (task 4.1) -------------------------------------------------------


@app.get("/boxes/{box_id}/notes")
async def list_notes(box_id: str, request: Request) -> JSONResponse:
    _require_box(box_id)
    notes = sorted(runtime.notes.list(box_id), key=lambda item: item.created_at)
    return _ok(request, [note.to_dict() for note in notes])


@app.post("/boxes/{box_id}/notes")
async def create_note(
    box_id: str, request: Request, payload: dict[str, Any]
) -> JSONResponse:
    _require_box(box_id)
    content = _string(payload.get("content"))
    if not content:
        raise APIError(422, "NOTE_CONTENT_REQUIRED", "笔记正文不能为空。")
    source = _string(payload.get("source")) or "manual"
    if source not in NOTE_SOURCES:
        raise APIError(
            422,
            "NOTE_SOURCE_INVALID",
            f"笔记来源只能是 {'、'.join(NOTE_SOURCES)}。",
        )
    note = new_note(
        box_id,
        content,
        title=_optional_string(payload.get("title")),
        source=source,
    )
    runtime.notes.add(note)
    runtime.registry.touch(box_id)
    runtime.persist()
    return _ok(request, note.to_dict(), http_status=201)


@app.patch("/notes/{note_id}")
async def update_note(
    note_id: str, request: Request, payload: dict[str, Any]
) -> JSONResponse:
    note = _require_note(note_id)
    content = payload.get("content")
    title = payload.get("title")
    if content is None and title is None:
        raise APIError(422, "NOTE_UPDATE_REQUIRED", "请提供要修改的标题或正文。")
    if content is not None and not _string(content):
        raise APIError(
            422, "NOTE_CONTENT_REQUIRED", "笔记正文不能为空；如需删除请调用 DELETE。"
        )
    updated = runtime.notes.update(
        note.id,
        note.box_id,
        content=_string(content) if content is not None else None,
        title=_string(title) if title is not None else None,
    )
    runtime.registry.touch(note.box_id)
    runtime.persist()
    return _ok(request, updated.to_dict())


@app.delete("/notes/{note_id}")
async def delete_note(note_id: str, request: Request) -> JSONResponse:
    note = _require_note(note_id)
    runtime.notes.delete(note.id, note.box_id)
    runtime.registry.touch(note.box_id)
    runtime.persist()
    return _ok(request, None)


# --- whiteboard (shared persistence + polling) ------------------------------


def _whiteboard_payload(box_id: str, board: dict[str, Any] | None) -> dict[str, Any]:
    data = board or {}
    return {
        "schema_version": "1.0",
        "box_id": box_id,
        "version": int(data.get("version") or 0),
        "nodes": list(data.get("nodes") or []),
        "edges": list(data.get("edges") or []),
        "updated_at": data.get("updated_at"),
    }


@app.get("/boxes/{box_id}/whiteboard")
async def get_whiteboard(box_id: str, request: Request) -> JSONResponse:
    _require_box(box_id)
    _require_header_box(request, box_id)
    return _ok(request, _whiteboard_payload(box_id, runtime.whiteboards.get(box_id)))


@app.put("/boxes/{box_id}/whiteboard")
async def save_whiteboard(
    box_id: str, request: Request, payload: dict[str, Any]
) -> JSONResponse:
    _require_box(box_id)
    _require_header_box(request, box_id)
    nodes = payload.get("nodes")
    edges = payload.get("edges")
    if not isinstance(nodes, list) or not isinstance(edges, list):
        raise APIError(422, "WHITEBOARD_INVALID", "白板必须包含 nodes[] 与 edges[]。")
    if len(nodes) > 200 or len(edges) > 1000:
        raise APIError(422, "WHITEBOARD_TOO_LARGE", "白板节点或连线数量超过上限。")
    size = len(json.dumps({"nodes": nodes, "edges": edges}, ensure_ascii=False))
    if size > 1_000_000:
        raise APIError(413, "WHITEBOARD_TOO_LARGE", "白板数据超过 1 MB 上限。")
    current = runtime.whiteboards.get(box_id) or {"version": 0}
    base_version = payload.get("base_version")
    if base_version is not None and _as_int(base_version, default=-1) != int(
        current.get("version") or 0
    ):
        raise APIError(
            409,
            "WHITEBOARD_VERSION_CONFLICT",
            "白板已被其他会话更新，请刷新后再保存。",
            details={"version": int(current.get("version") or 0)},
        )
    version = int(current.get("version") or 0) + 1
    runtime.whiteboards[box_id] = {
        "version": version,
        "nodes": nodes,
        "edges": edges,
        "updated_at": utc_now(),
    }
    runtime.registry.touch(box_id)
    runtime.persist()
    return _ok(request, _whiteboard_payload(box_id, runtime.whiteboards[box_id]))


# --- retrieval, search and box index (tasks 4.1 / 4.2) -----------------------


@app.post("/boxes/{box_id}/retrieval")
async def box_retrieval(
    box_id: str, request: Request, payload: dict[str, Any]
) -> JSONResponse:
    _require_box(box_id)
    result = retrieve(
        box_id=box_id,
        question=_string(payload.get("question")),
        papers=runtime.papers,
        cards=runtime.experiments,
        notes=runtime.notes,
        user_id=LOCAL_USER_ID,
        registry=runtime.registry,
        config=_retrieval_config(payload),
    )
    return JSONResponse(
        status_code=200,
        content=result.to_response(request_id=_request_id(request)),
    )


@app.get("/boxes/{box_id}/search")
async def search_box_material(
    box_id: str,
    request: Request,
    query: str = "",
    limit: int = 10,
    source_types: str | None = None,
) -> JSONResponse:
    _require_box(box_id)
    result = retrieve(
        box_id=box_id,
        question=query,
        papers=runtime.papers,
        cards=runtime.experiments,
        notes=runtime.notes,
        user_id=LOCAL_USER_ID,
        registry=runtime.registry,
        config={"limit": limit, "sources": _search_sources(source_types)},
    )
    if result.failed and result.error is not None:
        return _fail(request, result.error.to_dict(), warnings=result.warnings)
    hits = []
    for item in result.items:
        row = item.to_dict()
        row["locator"] = item.locator
        row["score"] = row.get("relevance")
        hits.append(row)
    return _ok(
        request,
        {
            "box_id": box_id,
            "query": query,
            "results": hits,
            "count": len(hits),
            "no_evidence_reason": result.no_evidence_reason,
            "sources_searched": list(result.sources_searched),
            "sources_unavailable": list(result.sources_unavailable),
        },
        warnings=result.warnings,
    )


@app.get("/boxes/{box_id}/index")
async def get_box_index(box_id: str, request: Request) -> JSONResponse:
    _require_box(box_id)
    index = _build_box_index(box_id)
    records = index.records(box_id)
    quarantined = [
        item.to_dict()
        for item in index.quarantine
        if item.expected_box_id == box_id or item.record_box_id == box_id
    ]
    return _ok(
        request,
        {
            "box_id": box_id,
            "status": "needs_reindex" if quarantined else "ok",
            "record_count": len(records),
            "by_source_type": dict(Counter(record.source_type for record in records)),
            "sources": [
                {"source_type": source_type, "source_id": source_id}
                for source_type, source_id in index.sources(box_id)
            ],
            "quarantined": quarantined,
        },
    )


@app.get("/boxes/{box_id}/audit")
async def audit_box_material(box_id: str, request: Request) -> JSONResponse:
    _require_box(box_id)
    context = resolve_box_context(
        box_id, user_id=LOCAL_USER_ID, registry=runtime.registry
    )
    material = BoxMaterial(
        index=_build_box_index(box_id),
        store=runtime.papers,
        note_store=runtime.notes,
        dataset_store=runtime.datasets,
    )
    return _ok(request, material.audit(context))


# --- task mode (task 4.5) ---------------------------------------------------


@app.post("/boxes/{box_id}/tasks")
async def run_box_task(
    box_id: str, request: Request, payload: dict[str, Any]
) -> JSONResponse:
    _require_box(box_id)
    task_request = TaskRequest(
        box_id=box_id,
        question=_string(payload.get("question")),
        task_type=_optional_string(payload.get("task_type")),
        paper_ids=[str(item) for item in payload.get("paper_ids") or []],
        dataset_ids=[str(item) for item in payload.get("dataset_ids") or []],
        experiment_info_ids=[
            str(item) for item in payload.get("experiment_info_ids") or []
        ],
        variable_mappings=_dict_list(payload.get("variable_mappings")),
        method=_optional_string(payload.get("method")),
        data_context=(
            dict(payload["data_context"])
            if isinstance(payload.get("data_context"), dict)
            else None
        ),
        unit_conversions=_dict_list(payload.get("unit_conversions")),
        fit_options=(
            dict(payload["fit_options"])
            if isinstance(payload.get("fit_options"), dict)
            else {}
        ),
        analysis_id=_optional_string(payload.get("analysis_id")),
        fit_confirmation=(
            dict(payload["fit_confirmation"])
            if isinstance(payload.get("fit_confirmation"), dict)
            else None
        ),
        user_id=LOCAL_USER_ID,
        request_id=_request_id(request),
    )
    result = _task_service(box_id).run(task_request)
    runtime.persist()
    return JSONResponse(status_code=200, content=result.to_envelope())


@app.post("/boxes/{box_id}/analyses/{analysis_id}/fit/confirm")
async def confirm_fit(
    box_id: str,
    analysis_id: str,
    request: Request,
    payload: dict[str, Any],
) -> JSONResponse:
    _require_box(box_id)
    analysis = _require_analysis(analysis_id)
    if analysis.box_id != box_id:
        raise APIError(404, "NOT_FOUND", "找不到这条分析结果。")
    result = _task_service(box_id).confirm_fit(
        box_id,
        analysis_id,
        dict(payload),
        user_id=LOCAL_USER_ID,
        request_id=_request_id(request),
    )
    runtime.persist()
    return JSONResponse(status_code=200, content=result.to_envelope())


# --- question answering (task 4.3) ------------------------------------------


@app.get("/boxes/{box_id}/qa/messages")
async def list_qa(box_id: str, request: Request) -> JSONResponse:
    _require_box(box_id)
    records = sorted(runtime.qa.for_box(box_id), key=lambda item: item.created_at)
    return _ok(request, [item.to_dict() for item in records])


@app.delete("/boxes/{box_id}/qa/messages")
async def clear_qa(box_id: str, request: Request, confirm: bool = False) -> JSONResponse:
    _require_box(box_id)
    _require_header_box(request, box_id)
    if not confirm:
        raise APIError(
            422,
            "CONFIRM_REQUIRED",
            "清空问答历史需要 confirm=true，避免误删。",
        )
    payload = runtime.qa.export()
    before = len(payload.get("records", []))
    payload["records"] = [
        item for item in payload.get("records", []) if item.get("box_id") != box_id
    ]
    runtime.qa = QAStore.load(payload)
    runtime.persist()
    return _ok(request, {"removed": before - len(payload["records"])})


@app.post("/boxes/{box_id}/qa")
async def ask_box(box_id: str, request: Request, payload: dict[str, Any]) -> JSONResponse:
    _require_box(box_id)
    question = _string(payload.get("question"))
    if not question:
        raise APIError(422, "QUESTION_EMPTY", "请输入问题后再发送。")
    answer_type = _string(payload.get("answer_type")) or "box_qa"
    context = payload.get("context") if isinstance(payload.get("context"), dict) else {}
    hint_parts = [
        _string(context.get("paper_title")),
        _string(context.get("excerpt")),
        f"第 {context.get('page_number')} 页"
        if context.get("page_number") is not None
        else "",
    ]
    retrieval_query = (
        f"{question}\n" + "\n".join(part for part in hint_parts if part)
        if any(hint_parts)
        else None
    )
    client = _answer_client_for_request(request)
    if client is None:
        return _fail(
            request,
            {
                "code": "LLM_API_KEY_REQUIRED",
                "message": "请先在 Agent 设置中提交 LLM API Key，再使用问答。",
                "details": None,
                "retryable": False,
            },
            http_status=422,
        )
    answers = GroundedAnswerService(
        store=runtime.papers,
        client=client,
        notes=runtime.notes,
        cards=runtime.experiments,
        registry=runtime.registry,
        min_relevance=_qa_min_relevance(),
        web_search=_web_search_client(),
        web_answer=_web_answer_client(),
    )
    result = answers.ask(
        box_id=box_id,
        question=question,
        answer_type=answer_type,
        user_id=LOCAL_USER_ID,
        records=runtime.qa,
        request_id=_request_id(request),
        retrieval_query=retrieval_query,
        context_paper_id=_optional_string(context.get("paper_id")),
    )
    runtime.persist()
    if result.record is None:
        if result.error:
            return _fail(
                request, result.error.to_dict(), warnings=result.warnings, http_status=422
            )
        raise APIError(500, "INTERNAL", "问答没有产生可保存的记录。", retryable=True)
    warnings = list(result.warnings)
    if getattr(client, "warning", None) and client.warning not in warnings:
        warnings.append(client.warning)
    return _ok(
        request,
        result.record.to_dict(),
        warnings=warnings,
        status=result.record.processing_status,
    )


# --- datasets, mappings and compatibility (tasks 5.2 / 5.4) -----------------


@app.get("/boxes/{box_id}/datasets")
async def list_datasets(box_id: str, request: Request) -> JSONResponse:
    _require_box(box_id)
    return _ok(
        request, [_dataset_payload(item) for item in runtime.datasets.list(box_id)]
    )


@app.get("/datasets/{dataset_id}")
async def get_dataset(dataset_id: str, request: Request) -> JSONResponse:
    table = _require_dataset(dataset_id)
    _require_header_box(request, table.dataset.box_id)
    return _ok(request, _dataset_payload(table.dataset))


@app.post("/boxes/{box_id}/datasets")
async def create_dataset(
    box_id: str, request: Request, payload: dict[str, Any]
) -> JSONResponse:
    _require_box(box_id)
    file_id = _string(payload.get("file_id"))
    file_name = _string(payload.get("file_name")) or "dataset.csv"
    if Path(file_name).suffix.lower() != ".csv":
        raise APIError(415, "UNSUPPORTED_TYPE", "数据集目前只支持 CSV 文件。")
    path = runtime.file_path(file_id)
    if not path.is_file():
        raise APIError(404, "NOT_FOUND", "上传文件不存在或上传凭证已过期，请重新上传。")
    try:
        table = read_csv(
            path.read_bytes(),
            box_id=box_id,
            name=_optional_string(payload.get("name")),
            file_name=file_name,
            data_ref=file_id,
        )
    except DatasetError as exc:
        status_code = 413 if exc.code == "DATASET_FILE_TOO_LARGE" else 422
        raise APIError(status_code, exc.code, str(exc), details=exc.details) from exc
    runtime.datasets.add(table)
    runtime.registry.touch(box_id)
    runtime.persist()
    return _ok(
        request,
        _dataset_payload(table.dataset),
        warnings=table.dataset.warnings,
        http_status=201,
    )


@app.patch("/datasets/{dataset_id}")
async def rename_dataset(
    dataset_id: str, request: Request, payload: dict[str, Any]
) -> JSONResponse:
    table = _require_dataset(dataset_id)
    _require_header_box(request, table.dataset.box_id)
    file_name = _string(payload.get("file_name"))
    if not file_name:
        raise APIError(422, "DATASET_NAME_REQUIRED", "数据集名称不能为空。")
    table.dataset.name = Path(file_name).stem or file_name
    table.dataset.file_name = file_name
    table.dataset.updated_at = utc_now()
    runtime.persist()
    return _ok(request, _dataset_payload(table.dataset))


@app.delete("/datasets/{dataset_id}")
async def delete_dataset(dataset_id: str, request: Request) -> JSONResponse:
    table = _require_dataset(dataset_id)
    box_id = table.dataset.box_id
    _require_header_box(request, box_id)
    export = runtime.datasets.export()
    runtime.datasets = DatasetStore.load(
        {
            "datasets": [
                item
                for item in export.get("datasets", [])
                if item.get("id") != dataset_id
            ]
        }
    )
    runtime.mappings = [
        item for item in runtime.mappings if item.get("dataset_id") != dataset_id
    ]
    runtime.compatibility = {
        key: value
        for key, value in runtime.compatibility.items()
        if value.get("dataset_id") != dataset_id
    }
    for analysis in list(runtime.analyses.list(box_id)):
        if dataset_id in analysis.dataset_ids:
            _delete_analysis_record(analysis.id)
    runtime.saved_analysis_ids[box_id] = [
        item
        for item in runtime.saved_analysis_ids.get(box_id, [])
        if runtime.analyses.get(item, box_id) is not None
    ]
    runtime.registry.touch(box_id)
    runtime.persist()
    return _ok(request, None)


@app.get("/datasets/{dataset_id}/mappings")
async def list_mappings(dataset_id: str, request: Request) -> JSONResponse:
    table = _require_dataset(dataset_id)
    _require_header_box(request, table.dataset.box_id)
    return _ok(
        request,
        [
            item
            for item in runtime.mappings
            if item.get("dataset_id") == dataset_id
            and item.get("box_id") == table.dataset.box_id
        ],
    )


@app.post("/datasets/{dataset_id}/mappings")
async def create_mapping(
    dataset_id: str, request: Request, payload: dict[str, Any]
) -> JSONResponse:
    table = _require_dataset(dataset_id)
    value = dict(payload)
    value["dataset_id"] = dataset_id
    value.setdefault("box_id", table.dataset.box_id)
    return _save_mapping(request, value)


@app.patch("/mappings/{mapping_id}")
async def update_mapping(
    mapping_id: str, request: Request, payload: dict[str, Any]
) -> JSONResponse:
    found = next(
        (item for item in runtime.mappings if item.get("id") == mapping_id), None
    )
    if found is None:
        raise APIError(404, "NOT_FOUND", "找不到该变量映射。")
    _require_box(_string(found.get("box_id")))
    allowed = {"pending", "confirmed", "needs_review", "suggested", "rejected"}
    status = _string(payload.get("review_status") or payload.get("status"))
    if status not in allowed:
        raise APIError(422, "MAPPING_STATUS_INVALID", "映射状态无效。")
    found["review_status"] = "confirmed" if status == "suggested" else status
    runtime.persist()
    return _ok(request, found)


@app.post("/boxes/{box_id}/datasets/{dataset_id}/compatibility")
async def compatibility_alias(
    box_id: str, dataset_id: str, request: Request, payload: dict[str, Any]
) -> JSONResponse:
    merged = dict(payload)
    merged.setdefault("box_id", box_id)
    return await check_compatibility(dataset_id, request, merged)


@app.post("/datasets/{dataset_id}/compatibility")
async def check_compatibility(
    dataset_id: str, request: Request, payload: dict[str, Any]
) -> JSONResponse:
    table = _require_dataset(dataset_id)
    box_id = _string(payload.get("box_id"))
    if box_id != table.dataset.box_id:
        raise APIError(403, "FORBIDDEN", "数据集不属于当前课题盒子。")
    _require_box(box_id)
    paper_ids = [str(item) for item in payload.get("paper_ids", [])]
    for paper_id in paper_ids:
        paper = _require_paper(paper_id)
        if paper.box_id != box_id:
            raise APIError(404, "NOT_FOUND", "有论文不属于当前课题盒子。")
    raw_mappings = [
        dict(item)
        for item in runtime.mappings
        if item.get("dataset_id") == dataset_id and item.get("box_id") == box_id
    ]
    analysis = _run_comparability(box_id, dataset_id, paper_ids, raw_mappings)
    if analysis is None:
        raise APIError(
            422,
            "COMPATIBILITY_INPUT_REQUIRED",
            "请先保存数据列与论文变量的映射，再检查条件可比性。",
        )
    compatibility = _compatibility_payload(analysis, dataset_id, paper_ids)
    runtime.compatibility[compatibility["id"]] = compatibility
    runtime.persist()
    return _ok(request, compatibility, warnings=analysis.warnings)


@app.get("/compatibility/{compatibility_id}")
async def get_compatibility(
    compatibility_id: str, request: Request
) -> JSONResponse:
    item = runtime.compatibility.get(compatibility_id)
    if item is None:
        raise APIError(404, "NOT_FOUND", "找不到这条可比性检查记录。")
    _require_box(item["box_id"])
    _require_header_box(request, item["box_id"])
    return _ok(request, item)


# --- analysis records (tasks 4.5 / 5.5 / 5.7) -------------------------------


@app.get("/boxes/{box_id}/analyses")
async def list_analyses(box_id: str, request: Request) -> JSONResponse:
    _require_box(box_id)
    allowed = set(runtime.saved_analysis_ids.get(box_id, []))
    records = [item for item in runtime.analyses.list(box_id) if item.id in allowed]
    return _ok(request, [_analysis_payload(item, box_id) for item in records])


@app.get("/analyses/{analysis_id}")
async def get_analysis(analysis_id: str, request: Request) -> JSONResponse:
    analysis = _require_analysis(analysis_id)
    _require_header_box(request, analysis.box_id)
    return _ok(request, _analysis_payload(analysis, analysis.box_id))


@app.get("/boxes/{box_id}/analyses/{analysis_id}")
async def get_box_analysis(
    box_id: str, analysis_id: str, request: Request
) -> JSONResponse:
    _require_box(box_id)
    analysis = _require_analysis(analysis_id)
    if analysis.box_id != box_id:
        raise APIError(404, "NOT_FOUND", "找不到这条分析结果。")
    return _ok(request, _analysis_payload(analysis, box_id))


@app.post("/boxes/{box_id}/analyses")
async def create_analysis(
    box_id: str, request: Request, payload: dict[str, Any]
) -> JSONResponse:
    _require_box(box_id)
    dataset_id = _string(payload.get("dataset_id"))
    if not dataset_id:
        raise APIError(422, "TASK_INPUT_REQUIRED", "请选择一个数据集。")
    table = _require_dataset(dataset_id)
    if table.dataset.box_id != box_id:
        raise APIError(404, "NOT_FOUND", "数据集不属于当前课题盒子。")
    paper_ids = [str(item) for item in payload.get("paper_ids", [])]
    analysis_type = _string(payload.get("analysis_type")) or "data_summary"
    raw_mappings = [
        dict(item)
        for item in runtime.mappings
        if item.get("dataset_id") == dataset_id and item.get("box_id") == box_id
    ]
    if payload.get("variable_mappings"):
        raw_mappings = list(payload["variable_mappings"])
    if analysis_type == COMPARABILITY_CHECK:
        analysis = _run_comparability(box_id, dataset_id, paper_ids, raw_mappings)
        if analysis is None:
            raise APIError(
                422,
                "COMPATIBILITY_INPUT_REQUIRED",
                "请先保存变量映射，再检查条件可比性。",
            )
    else:
        method = {
            "curve_fit": CURVE_FIT,
            "separate_analysis": SEPARATE_ANALYSIS,
            "data_summary": SUMMARY,
            "group_comparison": "group_comparison",
        }.get(analysis_type, analysis_type)
        context = resolve_box_context(
            box_id, user_id=LOCAL_USER_ID, registry=runtime.registry
        )
        broker = EvidenceBroker(
            context=context, papers=runtime.papers, datasets=runtime.datasets
        )
        task_request = TaskRequest(
            box_id=box_id,
            question=_string(payload.get("question")) or "分析当前数据集",
            task_type="data_analysis",
            paper_ids=paper_ids,
            dataset_ids=[dataset_id],
            variable_mappings=raw_mappings,
            method=method,
            fit_options=dict(payload.get("fit_options") or {}),
            fit_confirmation=(
                dict(payload["fit_confirmation"])
                if payload.get("fit_confirmation")
                else None
            ),
            analysis_id=_optional_string(payload.get("source_analysis_id")),
            user_id=LOCAL_USER_ID,
            request_id=_request_id(request),
        )
        task = run_data_analysis(
            task_request,
            context=context,
            broker=broker,
            datasets=runtime.datasets,
            experiments=runtime.experiments,
            store=runtime.analyses,
        )
        analysis_data = task.data.get("analysis") if isinstance(task.data, dict) else None
        if not analysis_data:
            error = task.error.to_dict() if task.error else {
                "code": "ANALYSIS_INPUT_REQUIRED",
                "message": task.answer or "分析暂时无法执行，请检查变量映射和分析条件。",
                "details": {
                    "needs_input": [item.to_dict() for item in task.needs_input]
                },
                "retryable": False,
            }
            return _fail(request, error, warnings=task.warnings)
        analysis = runtime.analyses.get(str(analysis_data.get("id")), box_id)
        if analysis is None:
            analysis = AnalysisResult.from_dict(analysis_data)
            runtime.analyses.add(analysis)
    runtime.registry.touch(box_id)
    runtime.persist()
    result = _analysis_payload(analysis, box_id)
    warnings = list(analysis.warnings)
    compatibility_id = _optional_string(payload.get("compatibility_id"))
    if compatibility_id and compatibility_id in runtime.compatibility:
        compatibility = runtime.compatibility[compatibility_id]
        if (
            compatibility.get("comparability_status") != "comparable"
            and analysis_type == "curve_fit"
        ):
            _delete_analysis_record(analysis.id)
            runtime.persist()
            raise APIError(
                200,
                "INCOMPATIBLE_DATA",
                "数据条件尚未确认可比，不能合并拟合；请先处理差异，或改为分开分析。",
                details={"compatibility_id": compatibility_id},
            )
    return _ok(request, result, warnings=warnings, http_status=201)


@app.post("/analyses/{analysis_id}/comparability-confirmation")
async def confirm_comparability(
    analysis_id: str, request: Request, payload: dict[str, Any]
) -> JSONResponse:
    analysis = _require_analysis(analysis_id)
    _require_header_box(request, analysis.box_id)
    if analysis.analysis_type != COMPARABILITY_CHECK:
        raise APIError(422, "ANALYSIS_TYPE_INVALID", "该记录不是可比性检查结果。")
    confirmed = set(str(item) for item in payload.get("confirmed_dimensions", []))
    unknown = {
        str(item.get("dimension"))
        for item in analysis.comparability_checks
        if item.get("status")
        in {"needs_confirmation", "not_reported", "conversion_required"}
    }
    if not unknown.issubset(confirmed):
        raise APIError(422, "INCOMPATIBLE_DATA", "仍有待确认维度，暂不能确认可比。")
    analysis.comparability_status = "comparable"
    analysis.summary = (
        "用户已确认待定可比性维度；原始依据、差异说明与确认责任仍保留在记录中。"
    )
    analysis.warnings.append(
        "用户确认了待定可比性维度；确认责任与原始依据仍保留在记录中。"
    )
    for item in analysis.comparability_checks:
        if item.get("dimension") in confirmed and item.get("status") in {
            "needs_confirmation",
            "not_reported",
            "conversion_required",
        }:
            item["status"] = "match"
            item["status_label"] = "用户确认"
    runtime.persist()
    return _ok(
        request,
        _analysis_payload(analysis, analysis.box_id),
        warnings=analysis.warnings,
    )


@app.post("/analyses/{analysis_id}/save-to-box")
async def save_analysis_to_box(analysis_id: str, request: Request) -> JSONResponse:
    analysis = _require_analysis(analysis_id)
    _require_header_box(request, analysis.box_id)
    ids = runtime.saved_analysis_ids.setdefault(analysis.box_id, [])
    if analysis.id not in ids:
        ids.append(analysis.id)
        runtime.registry.touch(analysis.box_id)
    runtime.persist()
    return _ok(request, _analysis_payload(analysis, analysis.box_id))


@app.patch("/analyses/{analysis_id}")
async def rename_analysis(
    analysis_id: str, request: Request, payload: dict[str, Any]
) -> JSONResponse:
    analysis = _require_analysis(analysis_id)
    _require_header_box(request, analysis.box_id)
    title = _string(payload.get("title"))
    if not title:
        raise APIError(422, "ANALYSIS_TITLE_REQUIRED", "分析记录名称不能为空。")
    analysis.title = title
    runtime.persist()
    return _ok(request, _analysis_payload(analysis, analysis.box_id))


@app.delete("/analyses/{analysis_id}")
async def delete_analysis(analysis_id: str, request: Request) -> JSONResponse:
    analysis = _require_analysis(analysis_id)
    _require_header_box(request, analysis.box_id)
    _delete_analysis_record(analysis_id)
    runtime.saved_analysis_ids[analysis.box_id] = [
        item
        for item in runtime.saved_analysis_ids.get(analysis.box_id, [])
        if item != analysis_id
    ]
    runtime.registry.touch(analysis.box_id)
    runtime.persist()
    return _ok(request, None)


# --- uploads ----------------------------------------------------------------


@app.post("/uploads/tickets")
async def create_upload_ticket(
    request: Request, payload: dict[str, Any]
) -> JSONResponse:
    file_name = _string(payload.get("file_name")) or "upload.bin"
    size = _as_int(payload.get("size"), default=0)
    mime = _string(payload.get("mime")) or "application/octet-stream"
    extension = Path(file_name).suffix.lower()
    if extension not in {".pdf", ".caj", ".csv"}:
        raise APIError(415, "UNSUPPORTED_TYPE", "仅支持上传 PDF、CAJ 或 CSV 文件。")
    if size <= 0:
        raise APIError(422, "EMPTY_FILE", "文件为空，无法上传。")
    if extension == ".csv":
        max_bytes = MAX_CSV_BYTES
    elif extension == ".caj":
        max_bytes = DEFAULT_MAX_CAJ_BYTES
    else:
        max_bytes = DEFAULT_MAX_UPLOAD_BYTES
    if size > max_bytes:
        raise APIError(
            413,
            "FILE_TOO_LARGE",
            f"文件超过 {max_bytes // (1024 * 1024)} MB 上限。",
            details={"max_bytes": max_bytes},
        )
    if extension == ".pdf" and mime not in {
        "application/pdf",
        "application/octet-stream",
    }:
        raise APIError(415, "UNSUPPORTED_TYPE", "PDF 文件类型不匹配。")
    if extension == ".caj" and mime not in {
        "application/caj",
        "application/x-caj",
        "application/pdf",
        "application/octet-stream",
    }:
        raise APIError(415, "UNSUPPORTED_TYPE", "CAJ 文件类型不匹配。")
    if extension == ".csv" and mime not in {
        "text/csv",
        "application/vnd.ms-excel",
        "application/octet-stream",
    }:
        raise APIError(415, "UNSUPPORTED_TYPE", "CSV 文件类型不匹配。")
    file_id = secrets.token_urlsafe(18).replace("-", "_")
    token = secrets.token_urlsafe(24)
    expires = datetime.now(timezone.utc) + timedelta(minutes=15)
    runtime.upload_tickets[file_id] = {
        "token": token,
        "expires_at": expires,
        "file_name": file_name,
        "size": size,
        "mime": mime,
    }
    upload_url = (
        f"{str(request.base_url).rstrip('/')}/uploads/storage/{file_id}?token={quote(token)}"
    )
    data = {
        "upload_url": upload_url,
        "file_id": file_id,
        "expires_at": expires.isoformat().replace("+00:00", "Z"),
        "max_bytes": max_bytes,
        "allowed_mime": ["text/csv", "application/pdf", "application/caj"],
    }
    return _ok(request, data, http_status=201)


@app.put("/uploads/storage/{file_id}")
async def upload_file(file_id: str, request: Request, token: str = "") -> Response:
    ticket = runtime.upload_tickets.get(file_id)
    if not ticket or not secrets.compare_digest(
        str(ticket.get("token", "")), token
    ):
        raise APIError(403, "FORBIDDEN", "上传凭证无效或已过期。")
    if ticket["expires_at"] < datetime.now(timezone.utc):
        runtime.upload_tickets.pop(file_id, None)
        raise APIError(403, "FORBIDDEN", "上传凭证已过期，请重新获取。")
    body = await request.body()
    if len(body) != ticket["size"]:
        raise APIError(422, "UPLOAD_SIZE_MISMATCH", "上传内容大小与凭证不一致。")
    runtime.files_dir.mkdir(parents=True, exist_ok=True)
    safe_name = SAFE_FILE_NAME.sub("_", Path(ticket["file_name"]).name)[:180] or "upload.bin"
    destination = runtime.file_path(file_id)
    destination.write_bytes(body)
    ticket["stored_name"] = safe_name
    return JSONResponse({"file_id": file_id}, status_code=201)


# --- helpers ----------------------------------------------------------------


def _delete_box_records(box_id: str) -> dict[str, int]:
    runtime.whiteboards.pop(box_id, None)
    papers_payload = runtime.papers.export()
    removed_papers = {
        str(item.get("id"))
        for item in papers_payload.get("papers", [])
        if item.get("box_id") == box_id
    }
    papers_payload["papers"] = [
        item for item in papers_payload.get("papers", []) if item.get("box_id") != box_id
    ]
    papers_payload["spans"] = [
        item for item in papers_payload.get("spans", []) if item.get("box_id") != box_id
    ]
    papers_payload["pages"] = [
        item
        for item in papers_payload.get("pages", [])
        if str(item.get("paper_id")) not in removed_papers
    ]
    runtime.papers = PaperStore.load(papers_payload)

    experiments_payload = runtime.experiments.export()
    experiments_payload["experiments"] = [
        item
        for item in experiments_payload.get("experiments", [])
        if item.get("box_id") != box_id
    ]
    runtime.experiments = ExperimentStore.load(experiments_payload, runtime.papers)

    datasets_payload = runtime.datasets.export()
    datasets_before = len(datasets_payload.get("datasets", []))
    datasets_payload["datasets"] = [
        item for item in datasets_payload.get("datasets", []) if item.get("box_id") != box_id
    ]
    runtime.datasets = DatasetStore.load(datasets_payload)

    analyses_payload = runtime.analyses.export()
    analyses_before = len(analyses_payload.get("analyses", []))
    analyses_payload["analyses"] = [
        item for item in analyses_payload.get("analyses", []) if item.get("box_id") != box_id
    ]
    runtime.analyses = AnalysisStore.load(analyses_payload)

    qa_payload = runtime.qa.export()
    qa_before = len(qa_payload.get("records", []))
    qa_payload["records"] = [
        item for item in qa_payload.get("records", []) if item.get("box_id") != box_id
    ]
    runtime.qa = QAStore.load(qa_payload)

    notes_payload = runtime.notes.export()
    notes_before = len(notes_payload.get("notes", []))
    notes_payload["notes"] = [
        item for item in notes_payload.get("notes", []) if item.get("box_id") != box_id
    ]
    runtime.notes = NoteStore.load(notes_payload)

    runtime.mappings = [item for item in runtime.mappings if item.get("box_id") != box_id]
    runtime.compatibility = {
        key: value
        for key, value in runtime.compatibility.items()
        if value.get("box_id") != box_id
    }
    runtime.saved_analysis_ids.pop(box_id, None)
    runtime.linked_papers = {
        key: paper for key, paper in runtime.linked_papers.items() if paper.box_id != box_id
    }
    runtime.failed_papers = {
        key: value
        for key, value in runtime.failed_papers.items()
        if value.get("paper", {}).get("box_id") != box_id
    }
    runtime.registry.delete(box_id)
    return {
        "papers": len(removed_papers),
        "datasets": datasets_before - len(datasets_payload.get("datasets", [])),
        "analyses": analyses_before - len(analyses_payload.get("analyses", [])),
        "notes": notes_before - len(notes_payload.get("notes", [])),
        "qa": qa_before - len(qa_payload.get("records", [])),
    }


def _experiment_records(box_id: str, paper: Paper) -> list[Any]:
    """Prefer task 3.6's full extractor; keep the demo extractor as a fallback."""

    try:
        outcome = extract_full_experiments(
            runtime.papers, box_id=box_id, paper_id=paper.id
        )
        if not outcome.failed and outcome.records:
            return list(outcome.records)
    except Exception:
        pass
    return [
        extract_experiment(
            box_id=box_id,
            paper_id=paper.id,
            spans=runtime.papers.spans(box_id, paper_id=paper.id),
        )
    ]


def _ensure_experiment(paper: Paper) -> Any:
    records = _experiment_records(paper.box_id, paper)
    for record in records:
        runtime.experiments.add(record)
    runtime.registry.touch(paper.box_id)
    runtime.persist()
    return records[0]


def _run_comparability(
    box_id: str, dataset_id: str, paper_ids: list[str], raw_mappings: list[dict[str, Any]]
) -> AnalysisResult | None:
    if not raw_mappings:
        return None
    context = resolve_box_context(
        box_id, user_id=LOCAL_USER_ID, registry=runtime.registry
    )
    request = TaskRequest(
        box_id=box_id,
        question="检查用户数据与论文实验条件的可比性",
        task_type="data_analysis",
        paper_ids=paper_ids,
        dataset_ids=[dataset_id],
        variable_mappings=raw_mappings,
        method=COMPARABILITY_CHECK,
        user_id=LOCAL_USER_ID,
    )
    broker = EvidenceBroker(
        context=context, papers=runtime.papers, datasets=runtime.datasets
    )
    outcome = run_comparability_check(
        request,
        context=context,
        broker=broker,
        datasets=runtime.datasets,
        experiments=runtime.experiments,
        analyses=runtime.analyses,
        store=runtime.analyses,
    )
    raw = outcome.data.get("analysis") if isinstance(outcome.data, dict) else None
    if raw:
        found = runtime.analyses.get(str(raw.get("id")), box_id)
        if found:
            return found
        found = AnalysisResult.from_dict(raw)
        runtime.analyses.add(found)
        return found
    return None


def _save_mapping(request: Request, value: dict[str, Any]) -> JSONResponse:
    dataset_id = _string(value.get("dataset_id"))
    table = _require_dataset(dataset_id)
    box_id = _string(value.get("box_id")) or table.dataset.box_id
    if box_id != table.dataset.box_id:
        raise APIError(403, "FORBIDDEN", "变量映射与数据集的课题盒子不一致。")
    _require_box(box_id)
    column_name = _string(value.get("column_name"))
    column = next(
        (item for item in table.dataset.columns if item.get("name") == column_name),
        None,
    )
    if column is None:
        raise APIError(404, "NOT_FOUND", "数据集中找不到该列。")
    paper_id = _string(value.get("paper_id"))
    if paper_id:
        paper = _require_paper(paper_id)
        if paper.box_id != box_id:
            raise APIError(404, "NOT_FOUND", "映射引用的论文不属于当前盒子。")
    standard_name = _string(value.get("standard_name"))
    if not standard_name:
        raise APIError(422, "MAPPING_NAME_REQUIRED", "标准变量名称不能为空。")
    existing = next(
        (
            item
            for item in runtime.mappings
            if item.get("dataset_id") == dataset_id
            and item.get("column_name") == column_name
            and (not value.get("id") or item.get("id") == value.get("id"))
        ),
        None,
    )
    if value.get("id") and existing is None:
        raise APIError(404, "NOT_FOUND", "找不到要更新的变量映射。")
    saved = {
        **(existing or {}),
        **value,
        "id": (existing or {}).get("id") or _string(value.get("id")) or new_id(),
        "box_id": box_id,
        "dataset_id": dataset_id,
        "column_name": column_name,
        "standard_name": standard_name,
        "dataset_unit": (
            value.get("dataset_unit")
            if value.get("dataset_unit") is not None
            else column.get("unit")
        ),
        "paper_variable_name": _string(value.get("paper_variable_name"))
        or standard_name,
        "paper_unit": value.get("paper_unit"),
        "paper_id": paper_id,
        "confidence": float(value.get("confidence") or 0),
        "review_status": _string(value.get("review_status")) or "pending",
    }
    if existing:
        existing.clear()
        existing.update(saved)
        saved = existing
    else:
        runtime.mappings.append(saved)
    runtime.registry.touch(box_id)
    runtime.persist()
    return _ok(request, saved, http_status=201)


def _parse_pdf_optional_ocr(
    payload: bytes,
    *,
    box_id: str,
    file_name: str | None,
    file_ref: str | None,
    file_size: int,
    source_url: str | None = None,
    doi: str | None = None,
) -> Any:
    result = parse_pdf_bytes(
        payload,
        box_id=box_id,
        file_name=file_name,
        file_ref=file_ref,
        source_url=source_url,
        doi=doi,
    )
    enabled = (os.environ.get("LABBOX_OCR_ENABLED") or "").strip().lower() in {
        "1",
        "true",
        "yes",
    }
    api_key = (os.environ.get("LABBOX_LLM_API_KEY") or "").strip()
    if not result.failed or not enabled or not api_key:
        return result
    ocr_result = ocr_pdf_bytes(
        payload,
        box_id=box_id,
        file_name=file_name,
        file_ref=file_ref,
        file_size=file_size,
        api_key=api_key,
        base_url=os.environ.get("LABBOX_LLM_BASE_URL", "https://api.deepseek.com"),
        model=os.environ.get(
            "LABBOX_OCR_MODEL",
            os.environ.get("LABBOX_LLM_MODEL", "deepseek-flash"),
        ),
        timeout=float(os.environ.get("LABBOX_LLM_TIMEOUT", "90") or 90),
        max_pages=_as_int(os.environ.get("LABBOX_OCR_MAX_PAGES"), default=20),
    )
    return ocr_result or result


def _finish_parse(
    result: Any,
    *,
    box_id: str,
    source_type: str,
    file_name: str | None,
    file_size: int,
    file_ref: str | None,
    paper_id: str | None = None,
) -> Paper:
    if result.paper is None:
        paper = Paper(
            id=paper_id or new_id(),
            box_id=box_id,
            title=file_name,
            source_type=source_type,
            file_name=file_name,
            file_size_bytes=file_size,
            file_ref=file_ref,
            processing_status=ProcessingStatus.FAILED.value,
            warnings=list(result.warnings),
        )
        runtime.failed_papers[paper.id] = {
            "paper": paper.to_dict(),
            "error": result.error.to_dict() if result.error else None,
        }
        runtime.persist()
        return paper
    paper = result.paper
    if paper_id:
        paper.id = paper_id
        for span in result.spans:
            span.paper_id = paper_id
    paper.source_type = source_type
    paper.file_name = file_name
    paper.file_size_bytes = file_size
    paper.file_ref = file_ref
    paper.processing_status = result.status.value
    paper.warnings = list(result.warnings)
    runtime.failed_papers.pop(paper.id, None)
    runtime.linked_papers.pop(paper.id, None)
    runtime.papers.add(result)
    try:
        extract_from_store(
            runtime.papers,
            paper.id,
            doi=paper.doi,
            source_url=paper.source_url,
        )
    except Exception:
        # Optional metadata rules must not make a successful parse unusable.
        pass
    experiment = _experiment_records(box_id, paper)
    for record in experiment:
        runtime.experiments.add(record)
    runtime.registry.touch(box_id)
    runtime.persist()
    return paper


def _remove_paper_records(paper_id: str) -> None:
    stored = runtime.papers.get(paper_id)
    if stored:
        box_id = stored.paper.box_id
        payload = runtime.papers.export()
        payload["papers"] = [
            item for item in payload.get("papers", []) if item.get("id") != paper_id
        ]
        payload["spans"] = [
            item
            for item in payload.get("spans", [])
            if item.get("paper_id") != paper_id
        ]
        payload["pages"] = [
            item
            for item in payload.get("pages", [])
            if item.get("paper_id") != paper_id
        ]
        runtime.papers = PaperStore.load(payload)
        exp_payload = runtime.experiments.export()
        exp_payload["experiments"] = [
            item
            for item in exp_payload.get("experiments", [])
            if item.get("paper_id") != paper_id
        ]
        runtime.experiments = ExperimentStore.load(exp_payload, runtime.papers)
        runtime.registry.touch(box_id)


def _delete_analysis_record(analysis_id: str) -> None:
    analysis = runtime.analyses._items.get(analysis_id)
    if analysis is None:
        return
    payload = runtime.analyses.export()
    payload["analyses"] = [
        item for item in payload.get("analyses", []) if item.get("id") != analysis_id
    ]
    runtime.analyses = AnalysisStore.load(payload)


def _metadata_report(paper: Paper) -> dict[str, Any]:
    fields: list[dict[str, Any]] = []
    extracted: list[str] = []
    needs_review: list[str] = []
    missing: list[str] = []
    for name in METADATA_FIELDS:
        value = getattr(paper, name, None)
        evidence_ids = list(paper.metadata_evidence_ids.get(name, []))
        status = paper.metadata_review.get(name)
        empty = value is None or value == "" or value == []
        if empty:
            status = status or "needs_review"
            missing.append(name)
        else:
            status = status or "pending"
            if status in {"pending", "confirmed"}:
                extracted.append(name)
            else:
                needs_review.append(name)
        if evidence_ids:
            origin = "paper_text"
        elif name in {"doi", "source_url"} and not empty:
            origin = "import"
        else:
            origin = "none"
        fields.append(
            {
                "field": name,
                "label": FIELD_LABELS.get(name, name),
                "value": list(value) if isinstance(value, list) else value,
                "review_status": status,
                "evidence_ids": evidence_ids,
                "origin": origin,
                "note": None,
            }
        )
    processing_status = (
        "failed"
        if len(missing) == len(METADATA_FIELDS)
        else ("partial" if missing or needs_review else "completed")
    )
    return {
        "schema_version": "1.0",
        "paper_id": paper.id,
        "box_id": paper.box_id,
        "processing_status": processing_status,
        "fields": fields,
        "extracted": extracted,
        "needs_review": needs_review,
        "missing": missing,
        "new_evidence_ids": [],
        "warnings": list(paper.warnings),
    }


def _metadata_review_input(
    payload: dict[str, Any],
) -> tuple[dict[str, str], dict[str, Any], dict[str, list[str]]]:
    source = payload.get("fields")
    source = source if isinstance(source, dict) else payload
    values = dict(payload.get("values") or {})
    evidence_ids = {
        str(key): [str(item) for item in value]
        for key, value in dict(payload.get("evidence_ids") or {}).items()
        if isinstance(value, list)
    }
    decisions: dict[str, str] = {}
    for name, item in source.items():
        if name not in METADATA_FIELDS:
            continue
        if isinstance(item, dict):
            status = item.get("review_status") or item.get("status")
            if "value" in item:
                values[name] = item["value"]
            if isinstance(item.get("evidence_ids"), list):
                evidence_ids[name] = [str(value) for value in item["evidence_ids"]]
            if not status and "value" in item:
                status = "confirmed"
        else:
            status = item
        if status in (None, ""):
            continue
        decisions[name] = str(status)
    if not decisions:
        raise APIError(
            422,
            "META_REVIEW_INVALID",
            "请提供要核对的元信息字段与目标状态，例如 {\"fields\": {\"title\": \"confirmed\"}}。",
        )
    return decisions, values, evidence_ids


def _retrieval_config(payload: dict[str, Any]) -> dict[str, Any]:
    config: dict[str, Any] = {}
    for key in ("min_relevance", "limit", "per_source_limit"):
        if payload.get(key) is not None:
            config[key] = payload[key]
    if payload.get("sources") is not None:
        config["sources"] = payload["sources"]
    return config


def _search_sources(source_types: str | None) -> list[str]:
    aliases = {
        "paper": "paper_span",
        "paper_span": "paper_span",
        "experiment": "experiment_card",
        "experiment_card": "experiment_card",
        "experiment_info": "experiment_card",
        "note": "note",
    }
    if not source_types:
        return ["paper_span", "experiment_card", "note"]
    resolved: list[str] = []
    for raw in source_types.split(","):
        key = raw.strip().lower()
        if not key:
            continue
        mapped = aliases.get(key)
        if mapped is None:
            raise APIError(
                422,
                "RETRIEVAL_CONFIG_INVALID",
                "未知的检索来源类型；可选 paper、experiment_card、note。",
                details={"received": key[:40]},
            )
        if mapped not in resolved:
            resolved.append(mapped)
    return resolved or ["paper_span", "experiment_card", "note"]


def _build_box_index(box_id: str) -> BoxIndex:
    index = BoxIndex()
    for paper in runtime.papers.papers(box_id):
        index.add_paper(paper, runtime.papers.spans(box_id, paper_id=paper.id))
    for experiment in runtime.experiments.list(box_id):
        index.add_experiment_info(experiment)
    for note in runtime.notes.list(box_id):
        index.add_note(note)
    for dataset in runtime.datasets.list(box_id):
        index.add_dataset(dataset)
    return index


def _task_service(box_id: str) -> TaskService:
    answers = GroundedAnswerService(
        store=runtime.papers,
        client=real_answer_client() or DevExtractiveClient(),
        notes=runtime.notes,
        cards=runtime.experiments,
        registry=runtime.registry,
        min_relevance=_qa_min_relevance(),
        web_search=_web_search_client(),
        web_answer=_web_answer_client(),
    )
    return TaskService(
        papers=runtime.papers,
        datasets=runtime.datasets,
        experiments=runtime.experiments,
        analyses=runtime.analyses,
        records=runtime.qa,
        registry=runtime.registry,
        answers=answers,
    )


def _dict_list(value: Any) -> list[dict[str, Any]]:
    return [dict(item) for item in value or [] if isinstance(item, dict)]


def _require_box(box_id: str) -> ProjectBox:
    box = runtime.registry.get(box_id)
    if box is None or not runtime.registry.user_can_access(box_id, LOCAL_USER_ID):
        raise APIError(404, "NOT_FOUND", "找不到这个课题盒子。")
    return box


def _require_header_box(request: Request, box_id: str) -> None:
    """Optional box-scope header used by the web client on id-addressed routes.

    The path already scopes box collections; object ids are global. When the
    client sends ``X-Box-Id`` (the box it is currently working in), a mismatch is
    answered as a plain 404 so another box's id cannot be confirmed.
    """

    header = _string(request.headers.get("X-Box-Id"))
    if header and header != box_id:
        raise APIError(404, "NOT_FOUND", "找不到这篇资料。")


def _require_paper(paper_id: str, *, parsed: bool = False) -> Paper:
    paper = runtime.paper(paper_id)
    if paper is None:
        raise APIError(404, "NOT_FOUND", "找不到这篇论文。")
    _require_box(paper.box_id)
    if parsed and runtime.papers.paper_in_box(paper_id, paper.box_id) is None:
        raise APIError(422, "PARSE_FAILED", "论文正文尚未解析，请先导入 PDF 或粘贴正文。")
    return paper


def _require_paper_in_box(box_id: str, paper_id: str) -> Paper:
    paper = _require_paper(paper_id)
    if paper.box_id != box_id:
        raise APIError(404, "NOT_FOUND", "找不到这篇论文。")
    return paper


def _require_experiment(box_id: str, experiment_id: str) -> Any:
    experiment = runtime.experiments.get(experiment_id, box_id)
    if experiment is None:
        raise APIError(404, "NOT_FOUND", "找不到这张实验卡片。")
    return experiment


def _require_note(note_id: str) -> Any:
    note = runtime.notes._items.get(note_id)
    if note is None:
        raise APIError(404, "NOT_FOUND", "找不到这条笔记。")
    _require_box(note.box_id)
    return note


def _require_dataset(dataset_id: str) -> DatasetTable:
    table = runtime.datasets._items.get(dataset_id)
    if table is None:
        raise APIError(404, "NOT_FOUND", "找不到这个数据集。")
    _require_box(table.dataset.box_id)
    return table


def _require_analysis(analysis_id: str) -> AnalysisResult:
    analysis = runtime.analyses._items.get(analysis_id)
    if analysis is None:
        raise APIError(404, "NOT_FOUND", "找不到这条分析结果。")
    _require_box(analysis.box_id)
    return analysis


def _box_payload(box: ProjectBox) -> dict[str, Any]:
    papers = runtime.papers_for_box(box.id)
    datasets = runtime.datasets.list(box.id)
    saved_ids = [
        item
        for item in runtime.saved_analysis_ids.get(box.id, [])
        if runtime.analyses.get(item, box.id) is not None
    ]
    return {
        **box.to_dict(),
        "paper_ids": [item.id for item in papers],
        "dataset_ids": [item.id for item in datasets],
        "analysis_ids": saved_ids,
    }


def _paper_payload(paper: Paper) -> dict[str, Any]:
    payload = paper.to_dict()
    stored = runtime.papers.get(paper.id)
    payload["pages"] = _paper_pages(stored.spans, stored.pages) if stored else []
    failure = runtime.failed_papers.get(paper.id, {}).get("error")
    payload["error"] = (
        {
            "code": failure.get("code", "PARSE_FAILED"),
            "message": failure.get("message", "解析失败。"),
        }
        if failure
        else None
    )
    return payload


def _paper_pages(spans: list[Any], page_texts: list[Any]) -> list[dict[str, Any]]:
    by_page: dict[int, list[str]] = {}
    for span in spans:
        page = int(span.page_start or 1)
        by_page.setdefault(page, []).append(span.text)
    if not by_page and page_texts:
        for index, page in enumerate(page_texts, start=1):
            lines = [line.strip() for line in page.lines if line.strip()]
            by_page[int(page.page_number or index)] = lines
    return [
        {"page_number": page, "paragraphs": paragraphs}
        for page, paragraphs in sorted(by_page.items())
    ]


def _translation_payload(paper: Paper, span: Any, segment: Any = None) -> dict[str, Any]:
    page_number = int(span.page_start or 1)
    page_spans = sorted(
        [
            item
            for item in runtime.papers.spans(paper.box_id, paper_id=paper.id)
            if int(item.page_start or 1) == page_number
        ],
        key=lambda item: (
            item.paragraph_index if item.paragraph_index is not None else 10**9
        ),
    )
    local_index = next(
        (i for i, item in enumerate(page_spans) if item.id == span.id), 0
    )
    translated = segment.translated_text if segment is not None else span.translated_text
    state = segment.processing_status if segment is not None else span.translation_status
    return {
        "id": span.id,
        "paper_id": paper.id,
        "page_number": page_number,
        "paragraph_index": local_index,
        "original_text": span.text,
        "translated_text": translated or "",
        "status": (
            "translated" if translated else ("failed" if state == "failed" else "pending")
        ),
    }


def _span_for_page_paragraph(
    spans: list[Any], page_number: int, paragraph_index: int
) -> Any | None:
    page_spans = sorted(
        [item for item in spans if int(item.page_start or 1) == page_number],
        key=lambda item: (
            item.paragraph_index if item.paragraph_index is not None else 10**9
        ),
    )
    return page_spans[paragraph_index] if 0 <= paragraph_index < len(page_spans) else None


def _dataset_payload(dataset: Dataset) -> dict[str, Any]:
    summary_data = dataset.summary if isinstance(dataset.summary, dict) else {}
    summary_text = (
        f"{dataset.row_count or 0} 行 × {dataset.column_count or 0} 列；"
        f"编码 {dataset.encoding or '未知'}；"
        f"字段：{', '.join(str(item.get('display_name') or item.get('name')) for item in dataset.columns[:8])}"
    ).rstrip("；")
    return {
        **dataset.to_dict(),
        "summary_text": summary_text,
        "error": None,
    }


def _compatibility_payload(
    analysis: AnalysisResult, dataset_id: str, paper_ids: list[str]
) -> dict[str, Any]:
    dimensions = {
        "variable_meaning": "meaning",
        "unit": "unit",
        "experimental_conditions": "condition",
        "measurement_method": "method",
        "sample_scope": "sample",
    }
    items = []
    for item in analysis.comparability_checks:
        left, right = item.get("left") or {}, item.get("right") or {}
        status = item.get("status")
        verdict = "match" if status == "match" else "unknown"
        if status in {"mismatch", "not_reported"}:
            verdict = "unknown"
        items.append(
            {
                "dimension": dimensions.get(str(item.get("dimension")), "condition"),
                "user_value": _display_value(left),
                "paper_value": _display_value(right),
                "verdict": verdict,
                "reason": str(
                    item.get("difference")
                    or item.get("display", {}).get("detail")
                    or item.get("status_label")
                    or ""
                ),
            }
        )
    return {
        "id": new_id(),
        "schema_version": "1.0",
        "box_id": analysis.box_id,
        "dataset_id": dataset_id,
        "paper_ids": list(paper_ids),
        "comparability_status": analysis.comparability_status or "needs_confirmation",
        "items": items,
        "summary": analysis.summary or "可比性检查已完成。",
        "created_at": analysis.created_at,
    }


def _analysis_payload(analysis: AnalysisResult, box_id: str) -> dict[str, Any]:
    mappings_by_key = {
        (item.get("dataset_id"), item.get("column_name")): item
        for item in runtime.mappings
        if item.get("box_id") == box_id
    }
    mappings: list[dict[str, Any]] = []
    for item in analysis.variable_mappings:
        raw = item.to_dict()
        saved = mappings_by_key.get(
            (raw.get("dataset_id"), raw.get("column_name")), {}
        )
        mappings.append(
            {
                **saved,
                **raw,
                "id": saved.get("id")
                or f"{raw.get('dataset_id')}:{raw.get('column_name')}",
                "box_id": box_id,
                "standard_name": saved.get("standard_name")
                or raw.get("standard_name")
                or raw.get("column_name"),
                "paper_variable_name": saved.get("paper_variable_name")
                or raw.get("paper_variable_name")
                or raw.get("standard_name"),
                "paper_id": saved.get("paper_id")
                or (analysis.paper_ids[0] if analysis.paper_ids else ""),
                "confidence": saved.get("confidence", 0),
                "review_status": saved.get("review_status")
                or raw.get("review_status")
                or "pending",
            }
        )
    charts = []
    for chart in analysis.charts:
        raw = chart.to_dict()
        x_axis = raw.get("x_axis") or {}
        y_axis = raw.get("y_axis") or {}
        series = []
        for index, item in enumerate(raw.get("series") or []):
            points = item.get("points")
            categories = item.get("categories")
            values = item.get("values")
            if points is None:
                xs = (
                    item.get("x_values")
                    or item.get("x")
                    or categories
                    or []
                )
                ys = item.get("y_values") or values or item.get("y") or []
                points = [{"x": x, "y": y} for x, y in zip(xs, ys)]
            entry = {
                "key": str(item.get("key") or item.get("label") or index),
                "label": str(
                    item.get("label") or item.get("name") or f"系列 {index + 1}"
                ),
                "points": [
                    (
                        {
                            "x": point.get("x"),
                            "y": point.get("y"),
                        }
                        if isinstance(point, dict)
                        else {"x": point[0], "y": point[1]}
                    )
                    for point in points
                    if isinstance(point, dict)
                    or (isinstance(point, (list, tuple)) and len(point) >= 2)
                ],
            }
            if categories:
                entry["categories"] = [str(category) for category in categories]
            if values:
                entry["values"] = list(values)
            series.append(entry)
        chart_type = raw.get("chart_type", "scatter")
        if chart_type in ("group_boxplot", "grouped_bar", "boxplot"):
            chart_type = "bar"
        charts.append(
            {
                "kind": chart_type,
                "title": raw.get("title", "分析图表"),
                "x_label": x_axis.get("label") or x_axis.get("name") or "",
                "y_label": y_axis.get("label") or y_axis.get("name") or "",
                "x_unit": x_axis.get("unit"),
                "y_unit": y_axis.get("unit"),
                "series": series,
                "point_count": raw.get("point_count"),
                "note": raw.get("description")
                or "; ".join(raw.get("notes") or [])
                or None,
            }
        )
    return {
        **analysis.to_dict(),
        "variable_mappings": mappings,
        "charts": charts,
        "warnings": list(analysis.warnings),
        "error": None,
    }


def _display_value(value: dict[str, Any]) -> str:
    pieces = [
        str(value.get(key))
        for key in ("value", "raw_value", "name", "method", "source_title")
        if value.get(key) not in (None, "")
    ]
    if value.get("unit"):
        pieces.append(str(value["unit"]))
    return "；".join(pieces) or "未报告"


def _paper_from_payload(raw: dict[str, Any]) -> Paper:
    known = {
        key: value for key, value in raw.items() if key in Paper.__dataclass_fields__
    }
    known.setdefault("id", new_id())
    known.setdefault("box_id", "")
    return Paper(**known)


def _ok(
    request: Request,
    data: Any,
    *,
    warnings: list[str] | None = None,
    http_status: int = 200,
    status: str | None = None,
) -> JSONResponse:
    resolved = status or ("partial" if warnings else "completed")
    return JSONResponse(
        status_code=http_status,
        content=_envelope(request, data, status=resolved, warnings=warnings or []),
    )


def _fail(
    request: Request,
    error: dict[str, Any],
    *,
    warnings: list[str] | None = None,
    http_status: int = 200,
) -> JSONResponse:
    return JSONResponse(
        status_code=http_status,
        content=_envelope(
            request, None, status="failed", error=error, warnings=warnings or []
        ),
    )


def _envelope(
    request: Request,
    data: Any,
    *,
    status: str,
    error: dict[str, Any] | None = None,
    warnings: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "request_id": _request_id(request),
        "server_time": utc_now(),
        "processing_status": status,
        "data": data,
        "warnings": warnings or [],
        "error": error,
    }


def _request_id(request: Request) -> str:
    return request.headers.get("X-Request-Id") or new_id()


def _http_code(status_code: int) -> str:
    return {
        401: "UNAUTHORIZED",
        403: "FORBIDDEN",
        404: "NOT_FOUND",
        413: "FILE_TOO_LARGE",
        415: "UNSUPPORTED_TYPE",
        422: "INVALID_INPUT",
    }.get(status_code, "INTERNAL")


def _string(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _qa_min_relevance() -> float:
    """Natural-language questions score lower than keyword lookups.

    ``/boxes/{id}/retrieval`` keeps the contract default (0.3); Q&A uses a lower
    floor so a plain question still reaches the box's own material. The returned
    ``relevance`` remains a ranking score, not a confidence.
    """

    raw = os.environ.get("LABBOX_QA_MIN_RELEVANCE", "0.1")
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return 0.1
    return min(max(value, 0.0), 1.0)


def _translation_client() -> Any:
    return real_translation_client() or DevPlaceholderClient()


def _qa_client_kind() -> str:
    if (os.environ.get("LABBOX_LLM_API_KEY") or "").strip():
        return os.environ.get("LABBOX_LLM_MODEL", "deepseek-flash")
    if (os.environ.get("LABBOX_ALLOW_DEV_QA") or "").strip().lower() in {"1", "true", "yes"}:
        return "dev_extractive"
    return "byok_required"


def _answer_client_for_request(request: Request):
    supplied = (request.headers.get("X-LLM-API-Key") or "").strip()
    if supplied:
        return OpenAICompatibleAnswerClient(
            api_key=supplied,
            base_url=os.environ.get("LABBOX_LLM_BASE_URL", "https://api.deepseek.com"),
            model=os.environ.get("LABBOX_LLM_MODEL", "deepseek-flash"),
            timeout=float(os.environ.get("LABBOX_LLM_TIMEOUT", "90") or 90),
            temperature=float(os.environ.get("LABBOX_LLM_TEMPERATURE", "0.1") or 0.1),
        )
    client = real_answer_client()
    if client is not None:
        return client
    if (os.environ.get("LABBOX_ALLOW_DEV_QA") or "").strip().lower() in {"1", "true", "yes"}:
        return DevExtractiveClient()
    return None


@lru_cache(maxsize=1)
def _web_search_client():
    return web_search_from_env()


@lru_cache(maxsize=1)
def _web_answer_client():
    return real_web_answer_client()


def _translation_client_kind() -> str:
    if not (os.environ.get("LABBOX_LLM_API_KEY") or "").strip():
        return "dev_placeholder"
    return os.environ.get(
        "LABBOX_LLM_TRANSLATION_MODEL",
        os.environ.get("LABBOX_LLM_MODEL", "deepseek-flash"),
    )


def _optional_string(value: Any) -> str | None:
    cleaned = _string(value)
    return cleaned or None


def _as_int(value: Any, *, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _valid_year(value: Any) -> int | None:
    year = _as_int(value, default=0)
    return year if 1500 <= year <= 2100 else None


def _doi_from_url(url: str) -> str | None:
    match = re.search(r"10\.\d{4,9}/[-._;()/:A-Z0-9]+", url, re.IGNORECASE)
    return match.group(0).rstrip(".,;)") if match else None


_OPENAPI_BODIES = {
    ("/boxes", "post"): ("BoxCreate", {"name": "string", "description": "string|null"}, ["name"]),
    ("/boxes/{box_id}/papers/text", "post"): (
        "PaperTextCreate",
        {"title": "string|null", "text": "string", "source_url": "string|null"},
        ["text"],
    ),
    ("/boxes/{box_id}/papers/file", "post"): (
        "PaperFileCreate",
        {"file_id": "string", "file_name": "string"},
        ["file_id", "file_name"],
    ),
    ("/boxes/{box_id}/qa", "post"): (
        "QAAsk",
        {"question": "string", "answer_type": "string", "context": "object|null"},
        ["question"],
    ),
    ("/uploads/tickets", "post"): (
        "UploadTicketCreate",
        {"file_name": "string", "size": "integer", "mime": "string"},
        ["file_name", "size", "mime"],
    ),
    ("/boxes/{box_id}/datasets", "post"): (
        "DatasetCreate",
        {"file_id": "string", "file_name": "string", "name": "string|null"},
        ["file_id", "file_name"],
    ),
    ("/boxes/{box_id}/notes", "post"): (
        "NoteCreate",
        {"title": "string|null", "content": "string", "source": "string"},
        ["content"],
    ),
}
_OPENAPI_CREATED = {
    ("/boxes", "post"),
    ("/boxes/{box_id}/papers/link", "post"),
    ("/boxes/{box_id}/datasets", "post"),
    ("/datasets/{dataset_id}/mappings", "post"),
    ("/uploads/tickets", "post"),
    ("/boxes/{box_id}/notes", "post"),
    ("/boxes/{box_id}/analyses", "post"),
}


def custom_openapi():
    if app.openapi_schema:
        return app.openapi_schema
    schema = get_openapi(title=app.title, version=app.version, routes=app.routes)
    schemas = schema.setdefault("components", {}).setdefault("schemas", {})
    schemas["ApiEnvelope"] = {
        "type": "object",
        "properties": {
            "request_id": {"type": "string"},
            "server_time": {"type": "string"},
            "processing_status": {"type": "string"},
            "data": {"nullable": True},
            "warnings": {"type": "array", "items": {"type": "string"}},
            "error": {"type": "object", "nullable": True},
        },
    }
    for (path, method), (name, properties, required) in _OPENAPI_BODIES.items():
        operation = schema.get("paths", {}).get(path, {}).get(method)
        if operation is None:
            continue
        schemas[name] = {
            "type": "object",
            "required": required,
            "additionalProperties": False,
            "properties": {
                key: ({"type": "object", "nullable": True} if value == "object|null" else
                      {"type": "string", "nullable": True} if value == "string|null" else
                      {"type": "integer"} if value == "integer" else
                      {"type": "string"})
                for key, value in properties.items()
            },
        }
        operation["requestBody"] = {
            "required": True,
            "content": {"application/json": {"schema": {"$ref": f"#/components/schemas/{name}"}}},
        }
    for path, method in _OPENAPI_CREATED:
        operation = schema.get("paths", {}).get(path, {}).get(method)
        if operation is None:
            continue
        responses = operation.setdefault("responses", {})
        responses.pop("200", None)
        responses["201"] = {
            "description": "Created",
            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/ApiEnvelope"}}},
        }
    for path, item in schema.get("paths", {}).items():
        if path.startswith("/uploads/storage/"):
            continue
        for method, operation in item.items():
            if method not in {"get", "post", "put", "patch", "delete"}:
                continue
            for code, response in operation.get("responses", {}).items():
                if str(code).startswith("2"):
                    response.setdefault("content", {})["application/json"] = {
                        "schema": {"$ref": "#/components/schemas/ApiEnvelope"}
                    }
    app.openapi_schema = schema
    return schema


app.openapi = custom_openapi


def main() -> None:
    import uvicorn

    if not (os.environ.get("LABBOX_LLM_API_KEY") or "").strip():
        print(
            "WARNING: LABBOX_LLM_API_KEY 未配置，问答与翻译将回退到占位客户端；"
            "如需真实模型，请先加载 runtime/llm.env。",
            flush=True,
        )
    host = os.environ.get("LABBOX_API_HOST", "127.0.0.1")
    port = int(os.environ.get("LABBOX_API_PORT", "8787"))
    uvicorn.run("labbox.api.app:app", host=host, port=port, reload=False)


if __name__ == "__main__":
    main()
