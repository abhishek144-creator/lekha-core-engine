"""
main.py — Lekha Core API
=========================
FastAPI application exposing the LekhaEngine over HTTP.

Endpoints
---------
GET  /health                  — liveness probe
POST /api/v1/transcribe       — word-level timestamps only
POST /api/v1/sync             — DPA grouping → caption groups as JSON
POST /api/v1/sync/ass         — DPA grouping → downloadable .ass file
POST /api/v1/design           — Agentic Motion Design plan for a transcript
POST /api/v1/process          — full pipeline (transcribe + sync + design)

Start the server
----------------
    uvicorn main:app --reload --host 0.0.0.0 --port 8000

Environment variables (set in .env or shell)
--------------------------------------------
    OPENAI_API_KEY   — required for Whisper transcription
    SARVAM_API_KEY   — required for Indic language transcription
    ALLOWED_ORIGINS  — comma-separated CORS origins (default: "*")
"""

import os
import uuid
import tempfile
from typing import Optional

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel
from dotenv import load_dotenv

from engine import LekhaEngine

# ---------------------------------------------------------------------------
# Bootstrap
# ---------------------------------------------------------------------------

load_dotenv()

app = FastAPI(
    title="Lekha Core API",
    description=(
        "High-performance video captioning engine with Dynamic Pacing Algorithm "
        "and Agentic Motion Design. Supports Indic, Arabic, and Latin scripts.\n\n"
        "Open-source under the MIT licence — https://github.com/abhishek144-creator/lekha-core-engine"
    ),
    version="1.0.0",
    license_info={"name": "MIT", "url": "https://opensource.org/licenses/MIT"},
    contact={"name": "Lekha Core Contributors"},
)

# CORS — restrict via ALLOWED_ORIGINS in production
_raw_origins = os.environ.get("ALLOWED_ORIGINS", "*")
origins = [o.strip() for o in _raw_origins.split(",")] if _raw_origins \!= "*" else ["*"]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Single shared engine instance
engine = LekhaEngine(fonts_dir="./assets/fonts")


# ---------------------------------------------------------------------------
# Pydantic schemas
# ---------------------------------------------------------------------------

class DesignRequest(BaseModel):
    transcript: str
    language: Optional[str] = "en"

class DesignResponse(BaseModel):
    status: str
    sentence_count: int
    plan: list[dict]

class SyncRequest(BaseModel):
    words: list[dict]

class StyleParams(BaseModel):
    font_name:       Optional[str]  = None
    font_size:       int            = 24
    primary_color:   str            = "#FFFFFF"
    secondary_color: str            = "#FF4500"
    outline_color:   str            = "#000000"
    bold:            bool           = True
    alignment:       int            = 2
    margin_v:        int            = 40
    karaoke:         bool           = True


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _save_upload(video: UploadFile, content: bytes) -> str:
    suffix = os.path.splitext(video.filename or "upload")[1] or ".mp4"
    tmp    = os.path.join(tempfile.gettempdir(), f"lekha_{uuid.uuid4()}{suffix}")
    with open(tmp, "wb") as f:
        f.write(content)
    return tmp


def _remove(*paths: str) -> None:
    for p in paths:
        try:
            if p and os.path.exists(p):
                os.remove(p)
        except OSError:
            pass


# ---------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------

@app.get("/health", tags=["system"], summary="Liveness probe")
async def health_check():
    """Returns 200 OK when the service is running."""
    return {"status": "ok", "service": "lekha-core", "version": app.version}


# ---------------------------------------------------------------------------
# /api/v1/design — Agentic Motion Design
# ---------------------------------------------------------------------------

@app.post(
    "/api/v1/design",
    tags=["motion-design"],
    summary="Generate an Agentic Motion Design plan for a transcript",
    response_model=DesignResponse,
)
async def design(request: DesignRequest):
    """
    Analyse *transcript* and return a per-sentence motion design plan.

    The plan specifies:
    - **sentence_type**: ``styled`` | ``animated_normal`` | ``plain_static``
    - **position_id / position_name**: Creatively Placed Position (IDs 1–30)
    - **word_animation**: entrance animation from the full library
    - **imp_word / imp_method**: Important Word highlight satisfying the IMP Contrast Rule
    - **stagger_ms**: inter-word stagger (200–320 ms)
    - **hero_anim**: hero-word entrance animation (styled sentences only)

    No blur animations are ever assigned.
    """
    try:
        plan = engine.get_motion_design(request.transcript)
        return DesignResponse(
            status="success",
            sentence_count=len(plan),
            plan=plan,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


# ---------------------------------------------------------------------------
# /api/v1/sync — DPA grouping (words → caption groups)
# ---------------------------------------------------------------------------

@app.post(
    "/api/v1/sync",
    tags=["engine"],
    summary="Group word-level timestamps into caption segments via the DPA",
)
async def sync(request: SyncRequest):
    """
    Apply the **Dynamic Pacing Algorithm** to a list of word timestamps
    and return caption groups with start/end times.

    Accepts JSON body::

        {"words": [{"word": "Hello", "start": 0.0, "end": 0.4}, ...]}

    Returns grouped segments with the text, timings, and constituent words.
    """
    try:
        groups = engine._group_words_by_speech_pace(request.words)
        return {
            "status":      "success",
            "word_count":  len(request.words),
            "group_count": len(groups),
            "groups": [
                {"text": g["text"], "start": g["start"], "end": g["end"]}
                for g in groups
            ],
        }
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


# ---------------------------------------------------------------------------
# /api/v1/transcribe — word-level timestamps from audio
# ---------------------------------------------------------------------------

@app.post(
    "/api/v1/transcribe",
    tags=["engine"],
    summary="Transcribe audio/video to word-level timestamps",
)
async def transcribe(
    video:    UploadFile = File(..., description="Audio or video file to transcribe."),
    language: str        = Form("en", description="BCP-47 language code, e.g. 'hi', 'ta', 'en'."),
):
    """
    Transcribe an audio or video file and return raw word-level timestamps.

    Dispatches to **Sarvam AI** for Indic languages (hi, ta, te, kn, ml, ar)
    and **OpenAI Whisper** for all others.
    """
    content  = await video.read()
    tmp_path = _save_upload(video, content)
    try:
        words = engine.transcribe(tmp_path, language=language)
        return {
            "status":     "success",
            "language":   language,
            "word_count": len(words),
            "words":      words,
        }
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))
    finally:
        _remove(tmp_path)


# ---------------------------------------------------------------------------
# /api/v1/sync/ass — DPA grouping → .ass subtitle file download
# ---------------------------------------------------------------------------

@app.post(
    "/api/v1/sync/ass",
    tags=["engine"],
    summary="Transcribe audio and return a ready-to-use .ass subtitle file",
)
async def sync_to_ass(
    video:           UploadFile = File(...),
    language:        str        = Form("en"),
    font_size:       int        = Form(24),
    primary_color:   str        = Form("#FFFFFF"),
    secondary_color: str        = Form("#FF4500"),
    outline_color:   str        = Form("#000000"),
    bold:            bool       = Form(True),
    karaoke:         bool       = Form(True),
    alignment:       int        = Form(2),
    margin_v:        int        = Form(40),
):
    """
    Full pipeline → returns a ``.ass`` subtitle file download.

    The file embeds per-word ``\\k`` karaoke timing tags when *karaoke* is
    ``true``, enabling downstream players to highlight the active word.
    """
    content   = await video.read()
    tmp_input = _save_upload(video, content)
    tmp_ass   = os.path.join(tempfile.gettempdir(), f"lekha_out_{uuid.uuid4()}.ass")

    try:
        style_config = {
            "font_size":       font_size,
            "primary_color":   primary_color,
            "secondary_color": secondary_color,
            "outline_color":   outline_color,
            "bold":            bold,
            "karaoke":         karaoke,
            "alignment":       alignment,
            "margin_v":        margin_v,
        }
        engine.process_video(
            tmp_input,
            language=language,
            style_config=style_config,
            output_ass_path=tmp_ass,
        )
        return FileResponse(
            path=tmp_ass,
            media_type="text/plain",
            filename="lekha_subtitles.ass",
        )
    except Exception as exc:
        _remove(tmp_ass)
        raise HTTPException(status_code=500, detail=str(exc))
    finally:
        _remove(tmp_input)
        # tmp_ass intentionally kept alive for FileResponse streaming.
        # In production, clean up via a BackgroundTask or object storage.


# ---------------------------------------------------------------------------
# /api/v1/process — full pipeline (transcribe + sync + design)
# ---------------------------------------------------------------------------

@app.post(
    "/api/v1/process",
    tags=["engine"],
    summary="Full pipeline: transcribe + DPA sync + motion design plan",
)
async def process(
    video:           UploadFile = File(...),
    language:        str        = Form("en"),
    font_size:       int        = Form(24),
    primary_color:   str        = Form("#FFFFFF"),
    secondary_color: str        = Form("#FF4500"),
    bold:            bool       = Form(True),
    karaoke:         bool       = Form(True),
):
    """
    Full end-to-end pipeline:

    1. Transcribe audio/video to word-level timestamps.
    2. Apply the Dynamic Pacing Algorithm to group words into caption segments.
    3. Run Agentic Motion Design on the full transcript.

    Returns the raw words, DPA groups, and the complete motion design plan.
    """
    content  = await video.read()
    tmp_path = _save_upload(video, content)

    try:
        style_config = {
            "font_size":       font_size,
            "primary_color":   primary_color,
            "secondary_color": secondary_color,
            "bold":            bold,
            "karaoke":         karaoke,
        }
        result = engine.process_video(tmp_path, language=language, style_config=style_config)
        transcript = " ".join(w["word"] for w in result["words"])
        design_plan = engine.get_motion_design(transcript)

        return {
            "status":       "success",
            "language":     language,
            "word_count":   len(result["words"]),
            "group_count":  len(result["groups"]),
            "words":        result["words"],
            "groups": [
                {"text": g["text"], "start": g["start"], "end": g["end"]}
                for g in result["groups"]
            ],
            "motion_design": design_plan,
        }
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))
    finally:
        _remove(tmp_path)
