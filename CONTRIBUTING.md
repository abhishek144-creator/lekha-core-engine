# Contributing to Lekha Core

Thank you for considering a contribution to **Lekha Core**. This project is open-source under the MIT licence and welcomes pull requests, bug reports, and discussion.

---

## Table of Contents

1. [Getting Started](#getting-started)
2. [Development Setup](#development-setup)
3. [Architecture Overview](#architecture-overview)
4. [Areas for Contribution](#areas-for-contribution)
5. [Pull Request Guidelines](#pull-request-guidelines)
6. [Code Style](#code-style)
7. [Commit Message Convention](#commit-message-convention)
8. [Issue Reporting](#issue-reporting)

---

## Getting Started

```bash
git clone https://github.com/abhishek144-creator/lekha-core-engine.git
cd lekha-core-engine
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # set LEKHA_API_KEY and any provider keys
uvicorn main:app --reload
```

For interactive API documentation, set `LEKHA_ENABLE_API_DOCS=1` before starting the local server and visit `http://localhost:8000/docs`.

---

## Development Setup

| Tool | Purpose |
|------|---------|
| Python ≥ 3.11 | Runtime |
| FastAPI + Uvicorn | API server |
| OpenAI SDK | Whisper transcription |
| Sarvam AI SDK | Indic language ASR |
| python-dotenv | Secret management |

Run the API tests with provider calls mocked:

```bash
python -m pip install pytest httpx2
python -m pytest -q
```

---

## Architecture Overview

```
lekha-core/
├── engine.py          # LekhaEngine class — all core logic
│   ├── transcribe()              Dispatch to Whisper or Sarvam AI
│   ├── _group_words_by_speech_pace()   Dynamic Pacing Algorithm (DPA)
│   ├── get_motion_design()       Agentic Motion Design layer
│   ├── generate_ass()            Public pipeline: words → .ass
│   └── process_video()           End-to-end: file → .ass
│
├── main.py            # FastAPI wrapper
│   ├── GET  /health
│   ├── POST /api/v1/design        Motion design plan
│   ├── POST /api/v1/sync          DPA grouping (JSON words in)
│   ├── POST /api/v1/sync/ass      DPA grouping → .ass file
│   ├── POST /api/v1/transcribe    Word-level timestamps
│   └── POST /api/v1/process       Full pipeline
│
├── styles/
│   └── captions.css   47 caption templates (core + premium)
│
└── assets/
    └── fonts/         Drop font files here (TTF/OTF)
```

### Primary Innovations

**Dynamic Pacing Algorithm (DPA)**
Groups transcribed words into caption segments based on instantaneous speech
velocity (Words Per Second). Three WPS tiers produce different group sizes,
ensuring readable timing regardless of pace.

**Agentic Motion Design**
`get_motion_design(transcript)` classifies each sentence's emotional tone,
selects a Creatively Placed Position from the 30-item Master Library, assigns
interleaved sentence types (styled / animated_normal / plain_static), and
picks IMP words with contrasting entrance animations. No blur is ever used.

---

## Areas for Contribution

- **New caption templates**: Add CSS to `styles/captions.css` using the
  word-state class conventions (`.word`, `.word.active`, `.word.current`,
  `.word.imp`).
- **New language support**: Extend `INDIC_FONTS` and `SCRIPT_RANGES` in
  `engine.py` with a new font mapping and Unicode range.
- **New ASR backends**: Implement a `_transcribe_<provider>()` method on
  `LekhaEngine` and wire it into `transcribe()`.
- **Position Library expansion**: Propose new Creatively Placed Positions
  (beyond IDs 1–30) with full animation specifications.
- **Test coverage**: Unit tests for `_group_words_by_speech_pace`,
  `_hex_to_ass`, `_detect_script`, and `get_motion_design`.
- **Frontend renderer**: A vanilla JS / React player that consumes the
  `/api/v1/process` response and renders animated word-level captions.
- **Performance**: Async transcription, streaming responses, or worker-based
  processing for large video files.

---

## Pull Request Guidelines

1. Fork the repository and create a feature branch:
   ```bash
   git checkout -b feat/my-feature
   ```
2. Keep commits focused — one logical change per commit.
3. Write a clear PR description explaining *what* and *why*.
4. Ensure the server starts and the `/health` endpoint returns 200 OK.
5. If you add a new endpoint, document it in the PR description.
6. No breaking changes to existing public API endpoints without a major
   version bump discussion.

---

## Code Style

- Python: follow PEP 8. Use type annotations. Maximum line length 100.
- CSS: two-space indentation. Group by template block with the existing
  comment format.
- No `filter: blur()` anywhere — this is a hard rule for the caption system.

---

## Commit Message Convention

```
type(scope): short description

feat(engine): add Bengali script detection
fix(api): handle empty word list in /api/v1/sync
docs(readme): update quickstart section
style(css): add t-glowpop premium template
test(engine): unit tests for DPA grouping
```

Types: `feat`, `fix`, `docs`, `style`, `refactor`, `test`, `chore`

---

## Issue Reporting

Please open a GitHub Issue with:
- A clear description of the bug or feature request.
- Steps to reproduce (for bugs).
- Expected vs. actual behaviour.
- Python version, OS, and relevant package versions.

---

We look forward to building Lekha Core with you.
