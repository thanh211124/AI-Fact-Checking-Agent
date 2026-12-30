import logging
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, Field, HttpUrl, PrivateAttr
from sqlalchemy.exc import SQLAlchemyError
from . import database
from .config import Settings
from .context_notes import Note
from .evidence import Confidence, Coverage, Kind, Perspective

DB = Path(__file__).resolve().parent.parent / "factcheck-runs.sqlite3"
DSN = Settings().factcheck_postgres_dsn
STORAGE_ERRORS = (sqlite3.Error, SQLAlchemyError)
logger = logging.getLogger("uvicorn.error")

Verdict = Literal["true", "false", "partially_true", "misleading",
                  "insufficient_evidence", "unverifiable"]
CitationCheck = Literal["valid", "missing", "invalid", "no_sources", "not_required"]


class Span(BaseModel):
    stage: str
    claim_number: int | None = None
    duration_ms: int = 0
    status: Literal["ok", "error"] = "ok"
    http_status: int | None = None
    tokens: int | None = None


class ClaimEval(BaseModel):
    candidates: int | None = None
    page_passages: int | None = None
    extra_search: bool = False
    coverage: Coverage | None = None
    kind: Kind | None = None
    sensitive: bool | None = None
    confidence: Confidence | None = None
    qualifying: int | None = None
    conflict: bool = False
    adjusted: bool = False
    reviewed: bool = False
    verdict: Verdict
    citation_check: CitationCheck
    sources: int
    citations: int
    cited_hosts: int
    expected: Verdict | None = None


class Reference(BaseModel):
    id: int
    title: str
    url: HttpUrl
    quote: str
    from_page: bool
    counted: bool
    perspective: Perspective
    reason: str


class SavedFinding(BaseModel):
    calculated: bool = False
    claim: str
    kind: Kind
    sensitive: bool
    disputed_title: bool
    verdict: Verdict
    confidence: Confidence
    assessment: str
    explanation: str
    references: list[Reference]
    context_notes: list[Note]


class SavedCheck(BaseModel):
    kind: Literal["text", "url"]
    original: str
    read_method: str | None = None
    findings: list[SavedFinding] = Field(default_factory=list)
    pending: list[str] = Field(default_factory=list)


class Run(BaseModel):
    id: str = Field(default_factory=lambda: uuid4().hex)
    started_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    mode: Literal["live", "demo"]
    status: int = 200
    duration_ms: int = 0
    spans: list[Span] = Field(default_factory=list)
    evals: list[ClaimEval] = Field(default_factory=list)
    failure_stage: str | None = None
    record: SavedCheck | None = None
    _start: float = PrivateAttr(default_factory=perf_counter)
    _owner: str | None = PrivateAttr(default=None)

    @contextmanager
    def trace(self, stage, claim_number=None):
        span = Span(stage=stage, claim_number=claim_number)
        self.spans.append(span)
        start = perf_counter()
        try:
            yield span
        except Exception:
            span.status = "error"
            raise
        finally:
            span.duration_ms = round((perf_counter() - start) * 1000)

    def finish(self, status=200, failure_stage=None):
        self.status = status
        self.failure_stage = failure_stage
        self.duration_ms = round((perf_counter() - self._start) * 1000)
        logger.info("check_end id=%s status=%d duration_ms=%d calls=%d",
                    self.id, status, self.duration_ms, len(self.spans))
        try:
            if DSN:
                database.save(database.engine_for(DSN.get_secret_value()), self.id, self.model_dump_json(), self._owner)
                return
            with store() as db:
                db.execute("INSERT INTO runs VALUES (?, ?)", (self.id, self.model_dump_json()))
                db.execute("DELETE FROM runs WHERE rowid NOT IN "
                           "(SELECT rowid FROM runs ORDER BY rowid DESC LIMIT 100)")
        except STORAGE_ERRORS:
            logger.warning("Could not persist run %s", self.id)


@contextmanager
def store():
    with closing(sqlite3.connect(DB, timeout=2)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS runs (id TEXT PRIMARY KEY, data TEXT NOT NULL)")
        yield db


def for_viewer(run: Run, owner, viewer) -> Run:
    # Admins can inspect operational metrics, but only owners can see content.
    if not owner or owner != viewer:
        run.record = None
    return run


def recent_runs(owner=None, *, viewer=None) -> list[Run]:
    if DSN:
        return [for_viewer(Run.model_validate_json(data), account, viewer) for data, account in
                database.recent(database.engine_for(DSN.get_secret_value()), owner, viewer=viewer)]
    with store() as db:
        return [Run.model_validate_json(row[0]) for row in
                db.execute("SELECT data FROM runs ORDER BY rowid DESC LIMIT 100")]


def summarize(runs: list[Run]) -> dict:
    live = [r for r in runs if r.mode == "live"]
    completed = [r for r in live if r.status == 200 and not r.failure_stage]
    items = [item for r in completed for item in r.evals]
    graded = [item for item in items if item.expected is not None]
    correct = sum(item.verdict == item.expected for item in graded)
    negatives = [i for i in graded if i.expected == "false"]
    abstentions = [i for i in graded if i.verdict in {"insufficient_evidence", "unverifiable"}]
    groups = {}
    for level in ("low", "medium", "high"):
        group = [i for i in graded if i.confidence == level]
        groups[level] = {"total": len(group), "correct": sum(i.verdict == i.expected for i in group)}
    return {
        "reviewed": sum(i.reviewed for i in items),
        "sensitive": sum(bool(i.sensitive) for i in items),
        "adjusted": sum(i.adjusted for i in items),
        "conflicts": sum(i.conflict for i in items),
        "false_positives": sum(i.verdict == "true" for i in negatives),
        "negative_labels": len(negatives),
        "abstained": len(abstentions),
        "correct_abstentions": sum(i.verdict == i.expected for i in abstentions),
        "confidence_groups": groups,
        "runs": len(live), "completed": len(completed),
        "claims": len(items), "graded": len(graded), "correct": correct,
        "accuracy": correct / len(graded) if graded else None,
        "insufficient": sum(item.verdict == "insufficient_evidence" for item in items),
        "mean_ms": round(sum(r.duration_ms for r in live) / len(live)) if live else None,
    }


def review(run_id: str, labels: list[Verdict | None], owner=None, *, viewer=None) -> Run | None:
    def apply_labels(data):
        run = Run.model_validate_json(data)
        if not run.evals or len(labels) != len(run.evals):
            raise ValueError("Label count mismatch")
        for item, label in zip(run.evals, labels):
            item.expected = label
        return run

    if DSN:
        result = database.update(database.engine_for(DSN.get_secret_value()), run_id, apply_labels,
                                 owner, viewer=viewer)
        return for_viewer(*result, viewer) if result else None
    with store() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT data FROM runs WHERE id=?", (run_id,)).fetchone()
        if not row:
            return None
        run = apply_labels(row[0])
        db.execute("UPDATE runs SET data=? WHERE id=?", (run.model_dump_json(), run_id))
        return run
