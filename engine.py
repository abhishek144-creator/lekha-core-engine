"""
engine.py — Lekha Core Engine
==============================
High-precision subtitle synchronisation and formatting engine for
word-level captions. Supports Indic, Arabic, and Latin scripts.

Primary Innovation: Dynamic Pacing Algorithm (DPA)
    Groups transcribed words into caption segments based on local
    speech velocity (Words Per Second). This produces natural,
    reader-friendly captions regardless of the speaker's pace.

Agentic Motion Design Layer
    get_motion_design(transcript) analyses emotional tone and maps
    each caption group to one of 30 Creatively Placed Positions,
    selecting interleaved styles, word animations, and IMP treatments
    following the Master Position Library (IDs 1–30).

Author: Lekha Core Contributors
License: MIT
"""

import os
import math
import re
import tempfile
from typing import Optional

# ---------------------------------------------------------------------------
# Lazy imports — only instantiated when API keys are present
# ---------------------------------------------------------------------------
try:
    from openai import OpenAI as _OpenAI
except ImportError:
    _OpenAI = None

try:
    from sarvamai import SarvamAI as _SarvamAI
except ImportError:
    _SarvamAI = None

# ---------------------------------------------------------------------------
# Script / Font Mappings — Global Support
# ---------------------------------------------------------------------------

#: Maps BCP-47 language codes to preferred font families for each script.
INDIC_FONTS: dict[str, str] = {
    "hi": "Noto Sans Devanagari",   # Hindi        — Devanagari  U+0900–U+097F
    "ta": "Mukta Malar",            # Tamil        — Tamil       U+0B80–U+0BFF
    "te": "Noto Sans Telugu",       # Telugu       — Telugu      U+0C00–U+0C7F
    "kn": "Noto Sans Kannada",      # Kannada      — Kannada     U+0C80–U+0CFF
    "ml": "Manjari",                # Malayalam    — Malayalam   U+0D00–U+0D7F
    "ar": "Noto Sans Arabic",       # Arabic       — Arabic      U+0600–U+06FF
}

#: Unicode codepoint ranges for automatic script detection.
SCRIPT_RANGES: dict[str, tuple[int, int]] = {
    "hi": (0x0900, 0x097F),   # Devanagari (Hindi, Marathi, Sanskrit …)
    "ta": (0x0B80, 0x0BFF),   # Tamil
    "te": (0x0C00, 0x0C7F),   # Telugu
    "kn": (0x0C80, 0x0CFF),   # Kannada
    "ml": (0x0D00, 0x0D7F),   # Malayalam
    "ar": (0x0600, 0x06FF),   # Arabic / Urdu / Persian
}

# Default fallback font for Latin / unrecognised scripts
DEFAULT_FONT = "Arial"
SARVAM_LANGUAGES = {"hi", "ta", "te", "kn", "ml"}
PROVIDER_TIMEOUT_SECONDS = 60
ASS_LITERALS = str.maketrans({"\\": "＼", "{": "｛", "}": "｝"})


def ass_dialogue(text: str) -> str:
    return r"\N".join(text.translate(ASS_LITERALS).splitlines())

# ---------------------------------------------------------------------------
# WPS Pacing Thresholds
# ---------------------------------------------------------------------------
WPS_SLOW   = 2.0   # ≤ 2.0 wps  → deliberate speech   → 1 word/segment
WPS_MEDIUM = 4.0   # 2.0–4.0    → conversational pace  → 3 words/segment
#                  # > 4.0      → rapid speech          → 5 words/segment

# ---------------------------------------------------------------------------
# Agentic Motion Design — Master Position Library (IDs 1–30)
# ---------------------------------------------------------------------------

#: Complete catalogue of the 30 Creatively Placed Positions.
POSITION_LIBRARY: dict[int, dict] = {
    1:  {"name": "Serif Explosion Center",  "layout": "small-top-right + hero-center + small-bottom-right", "hero_anim": "Slam",    "support_anim": ["Rise", "Fade"]},
    2:  {"name": "Tight Mid Hero",          "layout": "small-top + hero-center + small-bottom",              "hero_anim": "Slam",    "support_anim": ["Fade", "Rise"]},
    3:  {"name": "Triline Equal Stack",     "layout": "three equal lines top-to-bottom right-aligned",       "hero_anim": "Rise",    "support_anim": ["Rise", "Rise"]},
    4:  {"name": "Inline Pop Three",        "layout": "small-top-right + hero-center + small-bottom-right",  "hero_anim": "Slam",    "support_anim": ["Fade", "Rise"]},
    5:  {"name": "Crown Label",             "layout": "small-top-left above hero",                           "hero_anim": "Elastic", "support_anim": ["Fade"]},
    6:  {"name": "Mid Explosion",           "layout": "top-small + mid-hero-neon + bottom-small",            "hero_anim": "Slam",    "support_anim": ["Rise", "Fade"]},
    7:  {"name": "Neon Giant Center",       "layout": "top-left-small + hero-neon-green + bottom-right-small","hero_anim": "Slam",   "support_anim": ["Fade", "Rise"]},
    8:  {"name": "Highlight Box Strip",     "layout": "single line neon-green box wipe reveal",              "hero_anim": "Wipe",    "support_anim": ["Wipe"]},
    9:  {"name": "Left Cascade Indent",     "layout": "three lines left-aligned staircase indent",           "hero_anim": "Rise",    "support_anim": ["Rise", "Rise"]},
    10: {"name": "Single Flow Line",        "layout": "single horizontal line center equal weight",          "hero_anim": "Fade",    "support_anim": ["Fade"]},
    11: {"name": "Triline Neon Center",     "layout": "top-small-yellow + hero-cyan + bottom-small-yellow",  "hero_anim": "Slam",    "support_anim": ["Fade", "Rise"]},
    12: {"name": "Right Align Sans Duo",    "layout": "mid-right top-small + bottom-hero right-aligned",     "hero_anim": "Fade",    "support_anim": ["Fade"]},
    13: {"name": "Quaternary Right Stack",  "layout": "four lines right-aligned alternating serif/sans",     "hero_anim": "Rise",    "support_anim": ["Rise", "Fade", "Rise"]},
    14: {"name": "Mid Impact Slam",         "layout": "single line large bold sans center",                  "hero_anim": "Slam",    "support_anim": ["Elastic"]},
    15: {"name": "Flat Left Align Duo",     "layout": "mid-left two lines top-normal bottom-bold",           "hero_anim": "Rise",    "support_anim": ["Rise"]},
    16: {"name": "Mid-Right Dual Block",    "layout": "mid-right top-small + bottom-hero left-aligned",      "hero_anim": "Wipe",    "support_anim": ["Fade"]},
    17: {"name": "Inline Pop Mixed",        "layout": "single top-center line POP-words neon",               "hero_anim": "Wipe",    "support_anim": ["Wipe"]},
    18: {"name": "Hero Only Stack",         "layout": "three centered top-small + mid-hero-neon + bottom-small","hero_anim":"Slam",  "support_anim": ["Fade", "Rise"]},
    19: {"name": "Script-Sans Right",       "layout": "mid-right large-script + bold-sans right-aligned",    "hero_anim": "Rise",    "support_anim": ["Fade"]},
    20: {"name": "Header Centered Hero",    "layout": "mid-frame small-top + hero-below elastic",            "hero_anim": "Elastic", "support_anim": ["Fade"]},
    21: {"name": "Quad Neon Italic",        "layout": "four center lines 1-3 white line-4 hero italic neon", "hero_anim": "Slam",    "support_anim": ["Rise", "Rise", "Fade"]},
    22: {"name": "Serif Whisper Center",    "layout": "single center small italic serif",                    "hero_anim": "Fade",    "support_anim": ["Fade"]},
    23: {"name": "Impact Mid-Line",         "layout": "single center medium-large bold sans",                "hero_anim": "Slam",    "support_anim": ["Slam"]},
    24: {"name": "Triple Script Cluster",   "layout": "right-aligned top-tiny + mid-large-script + bottom-small-bold","hero_anim":"Wipe","support_anim":["Fade","Rise"]},
    25: {"name": "Left Flow Hybrid",        "layout": "mid-left large-italic-serif + regular-sans left-aligned","hero_anim":"Rise",  "support_anim": ["Rise"]},
    26: {"name": "Hero Sub-Label Left",     "layout": "centered hero-slam + sub-label bottom-left",          "hero_anim": "Slam",    "support_anim": ["Fade"]},
    27: {"name": "Hybrid Triple Left",      "layout": "left bold-sans + italic-serif + bold-sans sandwich",  "hero_anim": "Rise",    "support_anim": ["Fade", "Rise"]},
    28: {"name": "Neon Sandwich Offset",    "layout": "line1-top-left + hero-neon-yellow-center + line3-bottom-right","hero_anim":"Slam","support_anim":["Rise","Fade"]},
    29: {"name": "Right Block Bold",        "layout": "four lines bold-sans all-caps right-aligned",         "hero_anim": "SlideR",  "support_anim": ["SlideR", "SlideR", "SlideR"]},
    30: {"name": "Dual Impact Center",      "layout": "two centered bold-sans lines wipe from center",       "hero_anim": "Wipe",    "support_anim": ["Wipe"]},
}

#: IMP (Important Word) methods as defined in the Master Prompt.
IMP_METHODS: dict[str, dict] = {
    "imp-bold":      {"color": "#FFFFFF",  "font_weight": 900, "entrance": "Drop"},
    "imp-gold":      {"color": "#d4af37",  "font_weight": 900, "entrance": "Wipe"},
    "imp-rose":      {"color": "#ff3d71",  "font_weight": 900, "entrance": "DiagonalWipe"},
    "imp-cyan":      {"color": "#00e5ff",  "font_weight": 900, "entrance": "SkewSnap"},
    "imp-green":     {"color": "#39ff14",  "font_weight": 900, "entrance": "SkewSnap"},
    "imp-purple":    {"color": "#a78bfa",  "font_weight": 700, "entrance": "Roll"},
    "imp-italic":    {"color": "#FFFFFF",  "font_weight": 700, "entrance": "RotateIn"},
    "imp-underline": {"color": "#d4af37",  "font_weight": 700, "entrance": "WipeUp"},
    "imp-box":       {"color": "#FFFFFF",  "font_weight": 700, "entrance": "Elastic"},
    "imp-stamp":     {"color": "#FFFFFF",  "font_weight": 900, "entrance": "Stamp"},
    "imp-wipeup":    {"color": "#FFFFFF",  "font_weight": 700, "entrance": "WipeUp"},
}

#: IMP Contrast Rule — sentence animation → valid IMP animations.
IMP_CONTRAST_RULE: dict[str, list[str]] = {
    "Rise":     ["Wipe", "Roll", "Flicker", "WipeUp", "Typewrite", "SkewSnap", "Stencil", "DiagonalWipe", "Drop"],
    "SlideL":   ["Roll", "WipeUp", "Flicker", "Typewrite", "Stencil", "RotateIn", "FlipDown"],
    "SlideR":   ["Roll", "WipeUp", "Flicker", "Typewrite", "Stencil", "RotateIn", "FlipDown"],
    "Fade":     ["Wipe", "Elastic", "SkewSnap", "Roll", "Slam", "FlipDown"],
    "Wipe":     ["Rise", "Drop", "RotateIn", "Bounce", "Flicker", "Typewrite"],
    "Roll":     ["Wipe", "Slam", "FlipDown", "SkewSnap", "Stencil"],
    "Bounce":   ["Wipe", "Roll", "Stencil", "FlipDown", "Typewrite"],
    "FlipDown": ["Wipe", "Roll", "SkewSnap", "Elastic", "Typewrite"],
    "SkewSnap": ["Roll", "WipeUp", "Flicker", "Stencil", "Typewrite"],
    "Diagonal": ["Wipe", "Roll", "Slam", "Flicker", "SkewSnap"],
    "Expand":   ["Wipe", "Roll", "FlipDown", "Flicker", "Typewrite"],
    "Stencil":  ["Rise", "Drop", "Roll", "Flicker", "SkewSnap"],
    "Elastic":  ["Wipe", "Roll", "FlipDown", "SkewSnap", "Typewrite"],
    "Slam":     ["Wipe", "Rise", "Drop", "Roll", "Flicker"],
}

#: Tone → animation selection guide.
TONE_ANIMATIONS: dict[str, list[str]] = {
    "punchy":      ["Bounce", "FlipDown", "SlideL", "SkewSnap", "Elastic"],
    "calm":        ["Fade", "Diagonal", "Rise", "RotateIn", "Expand"],
    "cinematic":   ["Wipe", "Roll", "WipeUp", "Stencil", "Drop"],
    "editorial":   ["SkewSnap", "Stencil", "Typewrite", "DiagonalWipe"],
    "tech":        ["Diagonal", "FlipDown", "Typewrite", "SkewSnap"],
    "motivational":["Elastic", "Wipe", "Rise", "Slam", "WipeUp"],
    "neutral":     ["Rise", "Wipe", "Fade", "SlideL", "SlideR"],
}

# Emotion keywords mapped to tone categories
_EMOTION_KEYWORDS: dict[str, list[str]] = {
    "punchy":      ["amazing", "incredible", "fire", "go", "now", "hit", "fast", "power", "win", "boom"],
    "calm":        ["peace", "slow", "breathe", "gentle", "soft", "rest", "quiet", "still", "reflect"],
    "cinematic":   ["story", "journey", "begin", "end", "life", "world", "dream", "truth", "moment"],
    "editorial":   ["design", "art", "luxury", "style", "fashion", "craft", "vision", "aesthetic"],
    "tech":        ["data", "code", "build", "deploy", "system", "network", "ai", "cloud", "api"],
    "motivational":["believe", "achieve", "rise", "grow", "push", "never", "always", "strength", "focus"],
}


# ===========================================================================
# LekhaEngine
# ===========================================================================

class LekhaEngine:
    """
    High-precision subtitle synchronisation and formatting engine for
    word-level captions, with an Agentic Motion Design layer.

    Responsibilities
    ----------------
    1. Transcribe audio/video to word-level timestamps via Whisper (OpenAI)
       or Sarvam AI (Indic languages).
    2. Group words into display segments using the Dynamic Pacing Algorithm
       (DPA) — driven by instantaneous speech velocity (WPS).
    3. Assign motion design parameters to each segment via
       :meth:`get_motion_design`, following the 30-position Master Library,
       interleaved sentence styles, and IMP Contrast rules.
    4. Render segments as .ASS subtitle files with per-style colour, font,
       and karaoke tags.
    5. Detect dominant script and select the correct Unicode-aware font.

    Environment Variables
    ---------------------
    OPENAI_API_KEY   — OpenAI Whisper / GPT access.
    SARVAM_API_KEY   — Sarvam AI (supported Indic languages) access.
    """

    def __init__(self, fonts_dir: str = "./assets/fonts"):
        self.fonts_dir = os.path.abspath(fonts_dir)
        os.makedirs(self.fonts_dir, exist_ok=True)

        # API clients — keys are read exclusively from environment variables.
        openai_key  = os.environ.get("OPENAI_API_KEY")
        sarvam_key  = os.environ.get("SARVAM_API_KEY")

        self._openai = _OpenAI(
            api_key=openai_key, timeout=PROVIDER_TIMEOUT_SECONDS, max_retries=0,
        ) if _OpenAI and openai_key else None
        self._sarvam = _SarvamAI(
            api_subscription_key=sarvam_key, timeout=PROVIDER_TIMEOUT_SECONDS,
        ) if _SarvamAI and sarvam_key else None

    # -----------------------------------------------------------------------
    # 1. Transcription
    # -----------------------------------------------------------------------

    def transcribe(self, audio_path: str, language: str = "en") -> list[dict]:
        """
        Transcribe an audio/video file and return word-level timestamps.

        Uses Sarvam AI for Hindi, Tamil, Telugu, Kannada and Malayalam.
        Other language codes use OpenAI Whisper.

        Parameters
        ----------
        audio_path : str
            Path to the audio/video file (MP3, MP4, WAV, …).
        language : str
            BCP-47 language code, e.g. ``"en"``, ``"hi"``, ``"ta"``.

        Returns
        -------
        list[dict]
            Each element: ``{"word": str, "start": float, "end": float}``
        """
        base_language = language.split("-", 1)[0].lower()
        if base_language in SARVAM_LANGUAGES:
            return self._transcribe_sarvam(audio_path, f"{base_language}-IN")
        return self._transcribe_whisper(audio_path, base_language)

    def _transcribe_whisper(self, audio_path: str, language: str) -> list[dict]:
        """Whisper word-level transcription via the OpenAI API."""
        if not self._openai:
            raise RuntimeError(
                "OpenAI client not initialised. "
                "Set the OPENAI_API_KEY environment variable."
            )
        with open(audio_path, "rb") as f:
            response = self._openai.audio.transcriptions.create(
                model="whisper-1",
                file=f,
                language=language,
                response_format="verbose_json",
                timestamp_granularities=["word"],
            )
        return [
            {"word": w.word.strip(), "start": w.start, "end": w.end}
            for w in (response.words or [])
        ]

    def _transcribe_sarvam(self, audio_path: str, language: str) -> list[dict]:
        """Sarvam AI transcription for Indic language audio."""
        if not self._sarvam:
            raise RuntimeError(
                "Sarvam AI client not initialised. "
                "Set the SARVAM_API_KEY environment variable."
            )
        with open(audio_path, "rb") as f:
            response = self._sarvam.speech_to_text.transcribe(
                file=f,
                language_code=language,
                model="saaras:v4",
                mode="transcribe",
                timestamp_granularity="word",
                request_options={"max_retries": 0},
            )
        return [
            {"word": w.text.strip(), "start": w.start, "end": w.end}
            for w in (response.words or [])
            if w.start is not None and w.end is not None
        ]

    # -----------------------------------------------------------------------
    # 2. Dynamic Pacing Algorithm — PRIMARY TECHNICAL INNOVATION
    # -----------------------------------------------------------------------

    def _group_words_by_speech_pace(
        self,
        words: list[dict],
        max_words: int = 5,
    ) -> list[dict]:
        """
        Dynamic Pacing Algorithm (DPA): group words into caption segments
        based on **local speech velocity** (Words Per Second).

        Algorithm
        ---------
        For each anchor word *i* the instantaneous WPS is computed from
        that word's own duration::

            wps = 1 / word_duration   (clamped to 5.0 when duration ≈ 0)

        WPS is then mapped to a *target group size* via three tiers:

        +-----------+------------+------------------------------------+
        | WPS range | Group size | Rationale                          |
        +===========+============+====================================+
        | ≤ 2.0     | 1 word     | Deliberate / dramatic speech       |
        +-----------+------------+------------------------------------+
        | 2.0–4.0   | 3 words    | Conversational / natural pace      |
        +-----------+------------+------------------------------------+
        | > 4.0     | 5 words    | Rapid speech / reduce flicker      |
        +-----------+------------+------------------------------------+

        Parameters
        ----------
        words : list[dict]
            Word-level timestamps from :meth:`transcribe`.
        max_words : int
            Hard ceiling on group size (default 5).

        Returns
        -------
        list[dict]
            ``{"text": str, "start": float, "end": float, "words": list[dict]}``
        """
        if not words:
            return []

        groups: list[dict] = []
        i = 0

        while i < len(words):
            anchor = words[i]

            # Instantaneous speech velocity at this anchor word
            duration = anchor["end"] - anchor["start"]
            wps = 1.0 / duration if duration > 0 else 5.0

            # Map velocity → target group size (WPS tiers)
            if wps <= WPS_SLOW:
                target_count = 1      # very slow / dramatic
            elif wps <= WPS_MEDIUM:
                target_count = 3      # conversational
            else:
                target_count = 5      # rapid speech

            target_count = min(target_count, max_words)

            # Collect words for this group
            group_words = [anchor]
            j = i + 1
            while j < len(words) and len(group_words) < target_count:
                group_words.append(words[j])
                j += 1

            groups.append({
                "text":  " ".join(w["word"] for w in group_words),
                "start": group_words[0]["start"],
                "end":   group_words[-1]["end"],
                "words": group_words,
            })
            i = j

        return groups

    # -----------------------------------------------------------------------
    # 3. Agentic Motion Design Layer
    # -----------------------------------------------------------------------

    def _detect_tone(self, text: str) -> str:
        """
        Classify the dominant emotional tone of *text* by keyword matching.

        Returns one of: ``"punchy"``, ``"calm"``, ``"cinematic"``,
        ``"editorial"``, ``"tech"``, ``"motivational"``, ``"neutral"``.
        """
        lowered = text.lower()
        scores: dict[str, int] = {tone: 0 for tone in _EMOTION_KEYWORDS}
        for tone, keywords in _EMOTION_KEYWORDS.items():
            for kw in keywords:
                if kw in lowered:
                    scores[tone] += 1
        best = max(scores, key=lambda k: scores[k])
        return best if scores[best] > 0 else "neutral"

    def _pick_imp_method(self, sentence_anim: str, used: set[str]) -> str:
        """
        Select an IMP method whose entrance animation contrasts
        *sentence_anim*, avoiding methods already *used* this template.
        """
        contrasting_anims = IMP_CONTRAST_RULE.get(sentence_anim, ["Wipe", "Roll"])
        # filter IMP methods to those with a contrasting entrance
        candidates = [
            name for name, cfg in IMP_METHODS.items()
            if cfg["entrance"] in contrasting_anims and name not in used
        ]
        if not candidates:
            candidates = [n for n in IMP_METHODS if n not in used] or list(IMP_METHODS)
        return candidates[0]

    def get_motion_design(self, transcript: str) -> list[dict]:
        """
        Agentic Motion Design: analyse *transcript* and produce a fully
        specified motion design plan for each caption segment.

        The method
        ----------
        1. Splits the transcript into sentences (caption groups).
        2. Detects the emotional tone of each sentence.
        3. Assigns a Creatively Placed Position (IDs 1–30) ensuring:
           - No two consecutive sentences share the same position.
           - Positions are cycled from the full 30-item library.
           - Styled, Animated Normal, and Plain Static types are
             interleaved (never consecutive of the same type).
        4. Selects word animations from :data:`TONE_ANIMATIONS`.
        5. Picks an IMP word (the longest meaningful word in the sentence)
           and assigns an IMP method that satisfies the IMP Contrast Rule.
        6. **No blur animations are ever assigned.**

        Parameters
        ----------
        transcript : str
            Raw transcript text. May be multi-sentence.

        Returns
        -------
        list[dict]
            One dict per sentence::

                {
                    "sentence":      str,
                    "tone":          str,
                    "sentence_type": "styled" | "animated_normal" | "plain_static",
                    "position_id":   int | None,        # None for plain_static
                    "position_name": str | None,
                    "word_animation":str,
                    "imp_word":      str,
                    "imp_method":    str,
                    "stagger_ms":    int,               # 200–320 ms
                    "hero_anim":     str | None,
                }
        """
        # Split into sentences on . \! ? or double newline
        raw_sentences = re.split(r"(?<=[.\!?])\s+|\n\n", transcript.strip())
        sentences = [s.strip() for s in raw_sentences if s.strip()]

        if not sentences:
            return []

        plan: list[dict] = []
        used_positions: set[int] = set()
        used_imp_methods: set[str] = set()
        position_cycle = list(range(1, 31))  # IDs 1–30

        # Interleaved type pattern: styled, animated_normal, plain_static, ...
        type_sequence = ["styled", "animated_normal", "plain_static"]
        prev_type = ""

        for idx, sentence in enumerate(sentences):
            tone = self._detect_tone(sentence)
            anim_pool = TONE_ANIMATIONS.get(tone, TONE_ANIMATIONS["neutral"])

            # Assign sentence type — interleave strictly
            # Choose a type different from previous
            available_types = [t for t in type_sequence if t != prev_type]
            # Rotate deterministically: idx mod 3
            stype = type_sequence[idx % 3]
            if stype == prev_type:
                stype = type_sequence[(idx + 1) % 3]
            prev_type = stype

            # Choose word animation
            word_anim = anim_pool[idx % len(anim_pool)]

            # Assign position for styled sentences
            pos_id   = None
            pos_name = None
            hero_anim = None
            if stype == "styled":
                # Pick next unused position
                remaining = [p for p in position_cycle if p not in used_positions]
                if not remaining:
                    used_positions.clear()
                    remaining = position_cycle[:]
                pos_id = remaining[idx % len(remaining)]
                pos = POSITION_LIBRARY[pos_id]
                pos_name  = pos["name"]
                hero_anim = pos["hero_anim"]
                used_positions.add(pos_id)

            # Pick IMP word — longest word with 4+ chars
            words_list = sentence.split()
            imp_word = max(
                (w.strip(".,!?;:\"'") for w in words_list if len(w.strip(".,!?;:\"'")) >= 4),
                key=len,
                default=words_list[-1] if words_list else "",
            )

            # IMP method satisfying Contrast Rule
            imp_method = self._pick_imp_method(word_anim, used_imp_methods)
            used_imp_methods.add(imp_method)
            if len(used_imp_methods) >= len(IMP_METHODS):
                used_imp_methods.clear()

            # Stagger: 200–320 ms (vary by position index)
            stagger = 200 + (idx % 4) * 40  # 200, 240, 280, 320

            plan.append({
                "sentence":      sentence,
                "tone":          tone,
                "sentence_type": stype,
                "position_id":   pos_id,
                "position_name": pos_name,
                "word_animation": word_anim,
                "imp_word":      imp_word,
                "imp_method":    imp_method,
                "stagger_ms":    stagger,
                "hero_anim":     hero_anim,
            })

        return plan

    # -----------------------------------------------------------------------
    # 4. Colour Conversion
    # -----------------------------------------------------------------------

    def _hex_to_ass(self, hex_color: str) -> str:
        """
        Convert a CSS hex colour string to ASS ``&HBBGGRR`` format.

        Handles 3-char shorthand (#RGB) and normalises missing ``#``.

        Examples
        --------
        >>> engine._hex_to_ass("#FF4500")
        '&H0045FF'
        >>> engine._hex_to_ass("#FFF")
        '&HFFFFFF'
        """
        if not hex_color:
            return "&HFFFFFF"
        hex_color = hex_color.strip().lstrip("#")
        if not re.fullmatch(r"[0-9A-Fa-f]{3}(?:[0-9A-Fa-f]{3})?", hex_color):
            return "&HFFFFFF"
        if len(hex_color) == 3:
            hex_color = "".join(c * 2 for c in hex_color)
        r, g, b = hex_color[0:2], hex_color[2:4], hex_color[4:6]
        return f"&H{b}{g}{r}"

    # -----------------------------------------------------------------------
    # 5. Script Detection
    # -----------------------------------------------------------------------

    def _detect_script(self, text: str) -> str:
        """
        Detect the dominant Unicode script in *text*.

        Returns a BCP-47 key from :data:`SCRIPT_RANGES`, or ``"latin"``.
        """
        counts: dict[str, int] = {lang: 0 for lang in SCRIPT_RANGES}
        for ch in text:
            cp = ord(ch)
            for lang, (lo, hi) in SCRIPT_RANGES.items():
                if lo <= cp <= hi:
                    counts[lang] += 1
        best = max(counts, key=lambda k: counts[k])
        return best if counts[best] > 0 else "latin"

    def _select_font(self, text: str, language: Optional[str] = None) -> str:
        """Return the best font family for *text* / *language*."""
        if language and language in INDIC_FONTS:
            return INDIC_FONTS[language]
        detected = self._detect_script(text)
        return INDIC_FONTS.get(detected, DEFAULT_FONT)

    # -----------------------------------------------------------------------
    # 6. ASS Generation
    # -----------------------------------------------------------------------

    def _seconds_to_ass_time(self, seconds: float) -> str:
        """Convert float seconds → ASS timestamp ``H:MM:SS.cs``."""
        h  = int(seconds // 3600)
        m  = int((seconds % 3600) // 60)
        s  = int(seconds % 60)
        cs = int(round((seconds - math.floor(seconds)) * 100))
        return f"{h}:{m:02d}:{s:02d}.{cs:02d}"

    def _create_styled_ass(self, groups: list[dict], style_config: dict) -> str:
        """
        Render caption groups as a complete .ASS subtitle file string.

        Parameters
        ----------
        groups : list[dict]
            Output of :meth:`_group_words_by_speech_pace`.
        style_config : dict
            Rendering options — see :meth:`generate_ass` for accepted keys.

        Returns
        -------
        str
            Complete ``.ass`` file content, ready to write to disk.
        """
        font_name       = style_config.get("font_name",        DEFAULT_FONT)
        if not isinstance(font_name, str) or re.search(r"[,\x00-\x1f]", font_name):
            font_name = DEFAULT_FONT
        font_size       = style_config.get("font_size",        24)
        primary_color   = self._hex_to_ass(style_config.get("primary_color",   "#FFFFFF"))
        secondary_color = self._hex_to_ass(style_config.get("secondary_color", "#FF4500"))
        outline_color   = self._hex_to_ass(style_config.get("outline_color",   "#000000"))
        bold            = 1 if style_config.get("bold", True) else 0
        alignment       = style_config.get("alignment", 2)    # bottom-centre
        margin_v        = style_config.get("margin_v",  40)
        use_karaoke     = style_config.get("karaoke",   True)

        header = (
            "[Script Info]\n"
            "Title: Lekha Core — Generated Subtitles\n"
            "ScriptType: v4.00+\n"
            "WrapStyle: 0\n"
            "ScaledBorderAndShadow: yes\n"
            "PlayResX: 1920\n"
            "PlayResY: 1080\n\n"
        )

        styles = (
            "[V4+ Styles]\n"
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
            "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, "
            "ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
            "Alignment, MarginL, MarginR, MarginV, Encoding\n"
            f"Style: Default,{font_name},{font_size},"
            f"{primary_color},{secondary_color},{outline_color},&H80000000,"
            f"{bold},0,0,0,100,100,0,0,1,2,1,{alignment},10,10,{margin_v},1\n\n"
        )

        events_header = (
            "[Events]\n"
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
        )

        dialogue_lines: list[str] = []
        for group in groups:
            t_start = self._seconds_to_ass_time(group["start"])
            t_end   = self._seconds_to_ass_time(group["end"])

            if use_karaoke and group.get("words"):
                parts = []
                for w in group["words"]:
                    dur_cs = max(1, int(round((w["end"] - w["start"]) * 100)))
                    parts.append(f"{{\\k{dur_cs}}}{ass_dialogue(w['word'])}")
                text = " ".join(parts)
            else:
                text = ass_dialogue(group["text"])

            dialogue_lines.append(
                f"Dialogue: 0,{t_start},{t_end},Default,,0,0,0,,{text}"
            )

        return header + styles + events_header + "\n".join(dialogue_lines) + "\n"

    # -----------------------------------------------------------------------
    # 7. Public: Full Pipeline
    # -----------------------------------------------------------------------

    def generate_ass(self, words: list[dict], style_config: dict) -> str:
        """
        Group words with the DPA, then render as a .ASS file string.

        Parameters
        ----------
        words : list[dict]
            Word-level timestamp dicts (``word``, ``start``, ``end``).
        style_config : dict
            Accepted keys:

            .. code-block:: python

                {
                    "font_name":       str,    # e.g. "Arial"
                    "font_size":       int,    # e.g. 24
                    "primary_color":   str,    # CSS hex "#FFFFFF"
                    "secondary_color": str,    # CSS hex "#FF4500"
                    "outline_color":   str,    # CSS hex "#000000"
                    "bold":            bool,
                    "alignment":       int,    # ASS numpad alignment 1–9
                    "margin_v":        int,    # vertical margin px
                    "karaoke":         bool,
                }

        Returns
        -------
        str
            Complete ``.ass`` subtitle file content.
        """
        groups = self._group_words_by_speech_pace(words)
        return self._create_styled_ass(groups, style_config)

    def process_video(
        self,
        video_path: str,
        language: str = "en",
        style_config: Optional[dict] = None,
        output_ass_path: Optional[str] = None,
    ) -> dict:
        """
        End-to-end pipeline: transcribe → DPA grouping → write .ass.

        Parameters
        ----------
        video_path : str
            Path to the source video or audio file.
        language : str
            BCP-47 language code (default ``"en"``).
        style_config : dict, optional
            Style overrides forwarded to :meth:`generate_ass`.
        output_ass_path : str, optional
            Where to write the ``.ass`` file. Uses a temp file if *None*.

        Returns
        -------
        dict
            ``{"words": [...], "groups": [...], "ass_path": str}``
        """
        if style_config is None:
            style_config = {}

        words = self.transcribe(video_path, language=language)

        if "font_name" not in style_config:
            style_config["font_name"] = self._select_font(
                " ".join(w["word"] for w in words),
                language=language,
            )

        groups = self._group_words_by_speech_pace(words)
        ass_content = self._create_styled_ass(groups, style_config)

        if output_ass_path is None:
            fd, output_ass_path = tempfile.mkstemp(suffix=".ass")
            os.close(fd)

        with open(output_ass_path, "w", encoding="utf-8") as f:
            f.write(ass_content)

        return {"words": words, "groups": groups, "ass_path": output_ass_path}
