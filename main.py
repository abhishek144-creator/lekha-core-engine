"""FastAPI interface for the standalone Lekha captioning engine."""

import logging
import os
import shutil
import tempfile
from pathlib import Path
from typing import Annotated

from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field, FiniteFloat, StringConstraints, model_validator

from engine import LekhaEngine
from request_limits import MAX_UPLOAD_BYTES, RequestLimits

load_dotenv()
logger = logging.getLogger(__name__)
docs_enabled = os.environ.get("LEKHA_ENABLE_API_DOCS") == "1"

app = FastAPI(
    title="Lekha Core API",
    description="Motion design, word-level transcription and ASS subtitles. Processing requests require a bearer API key.",
    version="1.0.0",
    openapi_url="/openapi.json" if docs_enabled else None,
    license_info={"name": "MIT", "url": "https://opensource.org/licenses/MIT"},
)
app.add_middleware(RequestLimits, api_key=os.environ.get("LEKHA_API_KEY", ""))
origins = [origin.strip() for origin in os.environ.get("ALLOWED_ORIGINS", "").split(",") if origin.strip()]
if "*" in origins:
    raise RuntimeError("ALLOWED_ORIGINS requires an explicit list of trusted origins.")
if origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["Authorization", "Content-Type"],
    )

engine = LekhaEngine(fonts_dir="./assets/fonts")
MEDIA_SUFFIXES = {".aac", ".aiff", ".flac", ".m4a", ".mov", ".mp3", ".mp4", ".mpeg", ".mpga", ".oga", ".ogg", ".wav", ".webm"}
LANGUAGE_PATTERN = r"^[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*$"
COLOR_PATTERN = r"^#?(?:[A-Fa-f0-9]{3}|[A-Fa-f0-9]{6})$"
Language = Annotated[str, StringConstraints(max_length=32, pattern=LANGUAGE_PATTERN)]
LanguageForm = Annotated[str, Form(max_length=32, pattern=LANGUAGE_PATTERN)]
ColorForm = Annotated[str, Form(pattern=COLOR_PATTERN)]
FontSizeForm = Annotated[int, Form(ge=1, le=300)]


class DesignRequest(BaseModel):
    transcript: str = Field(min_length=1, max_length=30_000)
    language: Language | None = "en"


class DesignResponse(BaseModel):
    status: str
    sentence_count: int
    plan: list[dict]


class TimedWord(BaseModel):
    word: str = Field(min_length=1, max_length=1_000)
    start: FiniteFloat = Field(ge=0, le=86_400)
    end: FiniteFloat = Field(ge=0, le=86_400)

    @model_validator(mode="after")
    def check_timeline(self):
        if self.end < self.start:
            raise ValueError("End precedes start")
        return self


class SyncRequest(BaseModel):
    words: list[TimedWord] = Field(max_length=10_000)


@app.exception_handler(RequestValidationError)
async def invalid_request(_request, _exc):
    # FastAPI's default validation payload includes the rejected input.
    return JSONResponse({"detail": "Invalid request parameters."}, status_code=422)


@app.exception_handler(Exception)
async def unexpected_error(_request, exc):
    logger.error("API request failed (%s)", type(exc).__name__)
    return JSONResponse(
        {"detail": "Could not complete processing."},
        status_code=500,
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )


def save_upload(video: UploadFile, directory: str) -> Path:
    suffix = Path(video.filename or "").suffix.lower()
    if suffix not in MEDIA_SUFFIXES:
        raise HTTPException(status_code=415, detail="Unsupported audio or video format.")
    if not video.size:
        raise HTTPException(status_code=422, detail="The upload is empty.")
    if video.size > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Upload is too large.")
    target = Path(directory) / f"source{suffix}"
    with target.open("wb") as destination:
        shutil.copyfileobj(video.file, destination, length=64 * 1024)
    return target


def group_summary(groups: list[dict]) -> list[dict]:
    return [{"text": g["text"], "start": g["start"], "end": g["end"]} for g in groups]


@app.get("/health", tags=["system"], summary="Liveness probe")
async def health_check():
    return {"status": "ok", "service": "lekha-core", "version": app.version}


@app.post("/api/v1/design", tags=["motion-design"], response_model=DesignResponse)
def design(request: DesignRequest):
    plan = engine.get_motion_design(request.transcript)
    return DesignResponse(status="success", sentence_count=len(plan), plan=plan)


@app.post("/api/v1/sync", tags=["engine"])
def sync(request: SyncRequest):
    words = [word.model_dump() for word in request.words]
    groups = engine._group_words_by_speech_pace(words)
    return {
        "status": "success", "word_count": len(words), "group_count": len(groups),
        "groups": group_summary(groups),
    }


def transcribe_upload(tmp_input: Path, language: str):
    try:
        return engine.transcribe(str(tmp_input), language=language)
    except Exception as exc:
        # Provider errors can include request details or account identifiers.
        logger.warning("Transcription failed (%s)", type(exc).__name__)
        raise HTTPException(status_code=502, detail="Transcription is temporarily unavailable.") from None


@app.post("/api/v1/transcribe", tags=["engine"])
def transcribe(video: UploadFile = File(...), language: LanguageForm = "en"):
    with tempfile.TemporaryDirectory(prefix="lekha-") as directory:
        words = transcribe_upload(save_upload(video, directory), language)
    return {"status": "success", "language": language, "word_count": len(words), "words": words}


@app.post("/api/v1/sync/ass", tags=["engine"])
def sync_to_ass(
    video: UploadFile = File(...),
    language: LanguageForm = "en",
    font_size: FontSizeForm = 24,
    primary_color: ColorForm = "#FFFFFF",
    secondary_color: ColorForm = "#FF4500",
    outline_color: ColorForm = "#000000",
    bold: bool = Form(True),
    karaoke: bool = Form(True),
    alignment: Annotated[int, Form(ge=1, le=9)] = 2,
    margin_v: Annotated[int, Form(ge=0, le=1080)] = 40,
):
    with tempfile.TemporaryDirectory(prefix="lekha-") as directory:
        words = transcribe_upload(save_upload(video, directory), language)
    transcript = " ".join(word["word"] for word in words)
    subtitle = engine.generate_ass(words, {
        "font_name": engine._select_font(transcript, language),
        "font_size": font_size, "primary_color": primary_color,
        "secondary_color": secondary_color, "outline_color": outline_color,
        "bold": bold, "karaoke": karaoke, "alignment": alignment, "margin_v": margin_v,
    })
    return Response(subtitle, media_type="text/plain", headers={
        "Content-Disposition": 'attachment; filename="lekha_subtitles.ass"',
    })


@app.post("/api/v1/process", tags=["engine"])
def process(
    video: UploadFile = File(...),
    language: LanguageForm = "en",
    font_size: FontSizeForm = 24,
    primary_color: ColorForm = "#FFFFFF",
    secondary_color: ColorForm = "#FF4500",
    bold: bool = Form(True),
    karaoke: bool = Form(True),
):
    with tempfile.TemporaryDirectory(prefix="lekha-") as directory:
        words = transcribe_upload(save_upload(video, directory), language)
    groups = engine._group_words_by_speech_pace(words)
    transcript = " ".join(word["word"] for word in words)
    return {
        "status": "success", "language": language, "word_count": len(words),
        "group_count": len(groups), "words": words, "groups": group_summary(groups),
        "motion_design": engine.get_motion_design(transcript),
    }
