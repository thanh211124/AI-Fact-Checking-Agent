import logging
from pathlib import Path
import sqlite3

import httpx

from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, model_validator

from .agent import Report, verify
from .config import Settings
from .providers import Providers, VerificationError
from .observability import Run, Verdict, recent_runs, review, summarize

app = FastAPI(title="AI Fact-Checking Agent", version="0.1.0")
settings = Settings()
logger = logging.getLogger("uvicorn.error")


class Input(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    text: str | None = Field(None, min_length=1, max_length=12000)
    url: HttpUrl | None = None

    @model_validator(mode="after")
    def validate_input(self):
        if bool(self.text) == bool(self.url):
            raise ValueError("Chọn văn bản hoặc URL.")
        if self.url and (self.url.username or self.url.password):
            raise ValueError("URL không được chứa tài khoản.")
        return self


@app.get("/health")
def health():
    return {"status": "ok", "mode": settings.factcheck_mode}


@app.get("/api/v1/runs")
def history():
    try:
        runs = recent_runs()
        return {"runs": runs, "summary": summarize(runs)}
    except sqlite3.Error:
        raise HTTPException(503, "Không đọc được lịch sử.") from None


@app.put("/api/v1/runs/{run_id}/evals")
def grade(run_id: str, labels: list[Verdict | None]) -> Run:
    try:
        run = review(run_id, labels)
    except ValueError:
        raise HTTPException(422, "Số nhãn không khớp với số luận điểm.") from None
    except sqlite3.Error:
        raise HTTPException(503, "Không lưu được đánh giá.") from None
    if run is None:
        raise HTTPException(404, "Không tìm thấy lượt kiểm chứng.")
    return run


def failed(run, status, stage, detail):
    run.finish(status, stage)
    return JSONResponse(status_code=status, content={
        "detail": f"{detail} (Mã lỗi {run.id})", "run": run.model_dump(mode="json")
    })


@app.post("/api/v1/check", response_model=Report)
def check(data: Input):
    run = Run(mode=settings.factcheck_mode)
    original = data.text or str(data.url)
    if settings.factcheck_mode == "demo":
        run.finish()
        return Report(mode="demo", original=original, findings=[], run=run)
    if not settings.tavily_api_key or not settings.llm_api_key:
        return failed(run, 503, "Cấu hình", "Thiếu TAVILY_API_KEY hoặc LLM_API_KEY trong .env.")
    with httpx.Client(timeout=45) as client:
        providers = Providers(settings, client, run)
        try:
            report = verify(original, bool(data.url), providers)
            run.finish(failure_stage=run.failure_stage)
            return report
        except (VerificationError, httpx.HTTPError, ValueError, KeyError, IndexError,
                TypeError, AttributeError) as exc:
            status = 502
            if isinstance(exc, VerificationError):
                detail = str(exc)
            elif isinstance(exc, httpx.TimeoutException):
                status = 504
                detail = f"{providers.stage} phản hồi quá hạn."
            else:
                detail = f"Lỗi xử lý dữ liệu ở bước {providers.stage}."
            logger.warning("check_failed id=%s status=%d stage=%s error=%s detail=%s",
                           run.id, status, providers.stage, type(exc).__name__, detail)
            return failed(run, status, providers.stage, detail)


frontend = Path(__file__).resolve().parents[1] / "frontend" / "dist"
if (frontend / "index.html").is_file():
    app.mount("/", StaticFiles(directory=frontend, html=True), name="frontend")
