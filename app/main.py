import logging
from pathlib import Path

import httpx

from fastapi import Depends, FastAPI, HTTPException, Response
from fastapi.exceptions import RequestValidationError
from sqlalchemy.exc import SQLAlchemyError
from . import auth
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, model_validator

from .agent import Report, verify
from .direct import local_claims
from .config import Settings
from .providers import Providers, VerificationError
from .observability import STORAGE_ERRORS, Run, SavedCheck, Verdict, recent_runs, review, summarize

app = FastAPI(title="AI Fact-Checking Agent", version="0.1.0")
settings = Settings()
app.include_router(auth.router)


@app.exception_handler(RequestValidationError)
async def invalid_input(request, exc):
    # Never echo credentials from validation errors.
    return JSONResponse(status_code=422, content={"detail": "Dữ liệu nhập không hợp lệ."})


@app.exception_handler(SQLAlchemyError)
async def db_error(request, exc):
    return JSONResponse(status_code=503, content={"detail": "Không kết nối được cơ sở dữ liệu."})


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
def history(response: Response, user: auth.Access = Depends(auth.require)):
    response.headers["Cache-Control"] = "private, no-store"
    try:
        runs = recent_runs(user.scope, viewer=user.username)
        return {"runs": runs, "summary": summarize(runs)}
    except STORAGE_ERRORS:
        raise HTTPException(503, "Không đọc được lịch sử.") from None


@app.put("/api/v1/runs/{run_id}/evals")
def grade(run_id: str, labels: list[Verdict | None], user: auth.Access = Depends(auth.require)) -> Run:
    if user.role == "user":
        raise HTTPException(403, "Chỉ Reviewer và Admin được chấm đáp án.")
    try:
        run = review(run_id, labels, user.scope, viewer=user.username)
    except ValueError:
        raise HTTPException(422, "Số nhãn không khớp với số luận điểm.") from None
    except STORAGE_ERRORS:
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
def check(data: Input, user: auth.Access = Depends(auth.require)):
    run = Run(mode=settings.factcheck_mode)
    run._owner = user.username
    original = data.text or str(data.url)
    if user.username:
        run.record = SavedCheck(kind="url" if data.url else "text", original=original)
    if settings.factcheck_mode == "demo":
        run.finish()
        return Report(mode="demo", original=original, findings=[], run=run)
    if (not settings.tavily_api_key or not settings.llm_api_key) and not (data.text and local_claims(original)):
        return failed(run, 503, "Cấu hình", "Thiếu TAVILY_API_KEY hoặc LLM_API_KEY trong .env.")
    with httpx.Client(timeout=45) as client:
        providers = Providers(settings, client, run)
        try:
            report = verify(original, bool(data.url), providers)
            if run.record is not None:
                run.record.read_method = report.read_method
                run.record.pending = report.pending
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
