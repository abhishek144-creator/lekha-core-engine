<div align="center">

# Lekha Core

**High-performance video captioning engine with Agentic Motion Design and Emotional Intelligence.**

[\![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[\![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/)
[\![FastAPI](https://img.shields.io/badge/FastAPI-0.111+-009688?logo=fastapi)](https://fastapi.tiangolo.com/)

[Quickstart](#quickstart) · [API Reference](#api-reference) · [Architecture](#architecture) · [Contributing](CONTRIBUTING.md)

</div>

---

## What Is Lekha Core?

Lekha Core is an open-source Python library and REST API for generating
**emotionally intelligent, motion-designed word-level captions** from
audio and video content.

It ships two primary innovations:

### Dynamic Pacing Algorithm (DPA)

Standard subtitle tools divide transcripts by fixed word counts or time
windows. Lekha Core instead measures **instantaneous speech velocity**
(Words Per Second) at each anchor word and dynamically adjusts segment
size:

| WPS range | Words per segment | Rationale |
|-----------|------------------|-----------|
| ≤ 2.0 wps | 1 word | Deliberate / dramatic speech |
| 2.0–4.0   | 3 words | Conversational / natural pace |
| > 4.0     | 5 words | Rapid speech — reduce flicker |

The result is captions that breathe with the speaker, staying readable at
slow speech and stable at high pace — without any manual tuning.

### Agentic Motion Design

`LekhaEngine.get_motion_design(transcript)` analyses each sentence and
returns a fully-specified motion design plan:

- **Tone detection** — classifies each sentence as punchy, calm,
  cinematic, editorial, tech, motivational, or neutral.
- **Position assignment** — selects a *Creatively Placed Position* from
  a 30-entry Master Library (IDs 1–30), cycling without repetition.
- **Sentence type interleaving** — alternates `styled`,
  `animated_normal`, and `plain_static` types so captions never feel
  monotonous.
- **IMP word selection** — identifies the most important word per
  sentence and assigns an entrance animation that *contrasts* the
  sentence's primary animation (the IMP Contrast Rule).
- **Zero blur** — every animation uses crisp translate, clip-path,
  rotate, or scale. `filter: blur()` is banned by design.

---

## Language Support

| Language | Code | Script | Font |
|----------|------|--------|------|
| English (and others) | en | Latin | Arial / system |
| Hindi | hi | Devanagari | Noto Sans Devanagari |
| Tamil | ta | Tamil | Mukta Malar |
| Telugu | te | Telugu | Noto Sans Telugu |
| Kannada | kn | Kannada | Noto Sans Kannada |
| Malayalam | ml | Malayalam | Manjari |
| Arabic / Urdu / Persian | ar | Arabic | Noto Sans Arabic |

Script detection is automatic — the engine reads Unicode codepoint ranges
and selects the correct font even without an explicit language hint.

---

## Quickstart

### 1. Install

```bash
git clone https://github.com/abhishek144-creator/lekha-core-engine.git
cd lekha-core-engine
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # add your API keys
```

### 2. Start the server

```bash
uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

Interactive docs: `http://localhost:8000/docs`

### 3. Get a motion design plan

```bash
curl -X POST http://localhost:8000/api/v1/design \
  -H "Content-Type: application/json" \
  -d '{"transcript": "The future belongs to those who believe in beauty. Every word matters. Start now."}'
```

### 4. Transcribe and get caption groups

```bash
curl -X POST http://localhost:8000/api/v1/transcribe \
  -F "video=@clip.mp4" \
  -F "language=en"
```

### 5. Full pipeline → .ass subtitle file

```bash
curl -X POST http://localhost:8000/api/v1/sync/ass \
  -F "video=@clip.mp4" \
  -F "language=en" \
  -F "karaoke=true" \
  --output subtitles.ass
```

### 6. Use the engine directly in Python

```python
from engine import LekhaEngine

engine = LekhaEngine()

# Agentic Motion Design from a raw transcript
plan = engine.get_motion_design(
    "The future belongs to those who believe. Start now."
)
for sentence in plan:
    print(sentence["sentence_type"], "→", sentence["position_name"],
          "| anim:", sentence["word_animation"],
          "| IMP:", sentence["imp_word"], sentence["imp_method"])

# Full pipeline from a video file
result = engine.process_video("clip.mp4", language="en")
print(f"Generated {len(result['groups'])} caption groups")
print(f"ASS file saved to: {result['ass_path']}")
```

---

## API Reference

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/health` | Liveness probe |
| POST | `/api/v1/design` | Agentic Motion Design plan for a transcript |
| POST | `/api/v1/sync` | DPA grouping (JSON word list → caption groups) |
| POST | `/api/v1/sync/ass` | Full pipeline → downloadable `.ass` subtitle file |
| POST | `/api/v1/transcribe` | Audio/video → word-level timestamps |
| POST | `/api/v1/process` | Full pipeline → words + groups + motion design |

Full OpenAPI schema: `http://localhost:8000/openapi.json`

---

## Architecture

```
lekha-core/
├── engine.py          # LekhaEngine — all core logic
├── main.py            # FastAPI REST API wrapper
├── styles/
│   └── captions.css   # 47 caption templates (32 core + 15 premium)
├── assets/
│   └── fonts/         # Drop TTF/OTF font files here
├── requirements.txt
├── .env.example
├── LICENSE
└── CONTRIBUTING.md
```

### engine.py public surface

```python
class LekhaEngine:
    def transcribe(audio_path, language) -> list[dict]
    def get_motion_design(transcript) -> list[dict]
    def generate_ass(words, style_config) -> str
    def process_video(video_path, language, style_config, output_ass_path) -> dict
```

---

## Caption Template Library

`styles/captions.css` ships 47 templates covering:

**Core templates** (32): 3D Shadow, Bold Stroke, Clarity, Color Flash,
Daze, Fire Words, Ghost Echo, Ghost Focus, Glow Dot, Gradient Box,
Horror, Iman, Light Streak, Nightfall, Pink Gradient, Pulse, Red Tape,
Sentence Box, Speed Lines, Stack & Flow, Study With Me, Underline,
Underline Fade, VHS Glitch, Wipe Mask, Green Neon Pulse, Bold Impact,
Slide Reveal, Outline Pop, Box Karaoke, Elastic Rise, Minimal White.

**Premium templates** (15): Neon Cyber, Luxury Gold, Street Graffiti,
Retro Pixel, Minimal Zen, Comic Pop, Typewriter, Sunset Blaze,
Ice Crystal, Dark Academia, K-Pop Burst, Smoke & Mirrors,
Glitch Matrix, Royal Purple, Candy Pop.

Every template uses the four word-state classes:
- `.word` — inactive
- `.word.active` — spoken (stays lit)
- `.word.current` — currently being spoken
- `.word.imp` — important word (auto-detected or manual)

---

## Environment Variables

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `OPENAI_API_KEY` | For Latin ASR | — | OpenAI Whisper access |
| `SARVAM_API_KEY` | For Indic ASR | — | Sarvam AI access |
| `ALLOWED_ORIGINS` | No | `*` | CORS origins (comma-separated) |

---

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for setup, architecture, code
style, and pull request guidelines.

Areas especially welcome: new caption templates, additional language
support, new ASR backends, test coverage, and a frontend renderer.

---

## License

MIT — see [LICENSE](LICENSE).
