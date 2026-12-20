"""Core AI interpretation workflow: validation, normalization and persistence.

Gemini calls always execute *before* opening a SQLite write transaction so the
database is never locked while waiting on the network. All AI outputs
(interpretation, symbols, emotions) are saved together in one transaction.
"""
import math
from dataclasses import asdict, dataclass

from flask import current_app

from ..models import (
    MAX_INTERPRETATION_LENGTH,
    MAX_LABEL_LENGTH,
    MAX_MEANING_LENGTH,
    DreamEmotion,
    DreamSymbol,
    Interpretation,
    ValidationError,
    add_interpretation,
    get_dream,
    list_dream_emotions,
    list_dream_symbols,
    list_interpretations,
    set_dream_emotions,
    set_dream_symbols,
)
from .client import AIResponseError, get_gemini_client
from .prompts import build_dream_analysis_prompt, build_response_schema

# Common LLM emotion variations normalized to canonical EMOTION_CATEGORIES.
EMOTION_SYNONYMS = {
    "happy": "joy",
    "happiness": "joy",
    "joyful": "joy",
    "elation": "joy",
    "excitement": "joy",
    "excited": "joy",
    "delight": "joy",
    "scared": "fear",
    "afraid": "fear",
    "frightened": "fear",
    "terror": "fear",
    "dread": "fear",
    "panic": "fear",
    "sad": "sadness",
    "sorrow": "sadness",
    "grief": "sadness",
    "melancholy": "sadness",
    "loneliness": "sadness",
    "angry": "anger",
    "rage": "anger",
    "fury": "anger",
    "frustration": "anger",
    "frustrated": "anger",
    "irritated": "anger",
    "surprised": "surprise",
    "shock": "surprise",
    "shocked": "surprise",
    "amazement": "surprise",
    "awe": "surprise",
    "anxious": "anxiety",
    "worry": "anxiety",
    "worried": "anxiety",
    "nervous": "anxiety",
    "stress": "anxiety",
    "stressed": "anxiety",
    "unease": "anxiety",
    "tension": "anxiety",
    "peaceful": "calm",
    "peace": "calm",
    "serene": "calm",
    "serenity": "calm",
    "relaxed": "calm",
    "tranquil": "calm",
    "relief": "calm",
    "confused": "confusion",
    "bewildered": "confusion",
    "uncertain": "confusion",
    "disoriented": "confusion",
    "puzzled": "confusion",
}


@dataclass(frozen=True)
class ParsedAnalysis:
    """Validated and normalized structured output from Gemini."""

    summary: str | None
    interpretation: str
    reflection: str | None
    formatted_content: str
    symbols: list[dict]
    symbols_detail: list[dict]
    emotions: list[dict]


@dataclass(frozen=True)
class InterpretationResult:
    """Service result returned to routes for JSON serialization."""

    dream_id: int
    interpretation: Interpretation
    symbols: list[DreamSymbol]
    emotions: list[DreamEmotion]
    cached: bool
    analysis: dict | None = None

    def to_dict(self):
        data = {
            "dream_id": self.dream_id,
            "cached": self.cached,
            "interpretation": asdict(self.interpretation),
            "symbols": [asdict(item) for item in self.symbols],
            "emotions": [asdict(item) for item in self.emotions],
        }
        if self.analysis is not None:
            data["analysis"] = self.analysis
        return data


def validate_style(style, allowed_styles):
    """Validate and normalize an interpretation style against configured options."""
    if not allowed_styles:
        raise ValidationError("No interpretation styles are configured.", "style")
    if style is None:
        return allowed_styles[0]
    if not isinstance(style, str):
        raise ValidationError(
            f"Style must be one of: {', '.join(allowed_styles)}.", "style"
        )
    normalized = " ".join(style.strip().split()).lower()
    if normalized not in allowed_styles:
        raise ValidationError(
            f"Style must be one of: {', '.join(allowed_styles)}.", "style"
        )
    return normalized


def _clean_label(raw):
    if not isinstance(raw, str):
        return ""
    cleaned = " ".join(raw.strip().split()).lower()
    if len(cleaned) > MAX_LABEL_LENGTH:
        cleaned = cleaned[:MAX_LABEL_LENGTH].strip()
    return cleaned


def _clean_optional_prose(value, max_length=None):
    if value is None:
        return None
    if not isinstance(value, str):
        raise AIResponseError("AI response contained a non-text field where text was expected.")
    cleaned = value.strip()
    if not cleaned:
        return None
    if max_length is not None and len(cleaned) > max_length:
        cleaned = cleaned[:max_length].rstrip()
    return cleaned


def _clean_score(raw):
    if raw is None:
        return None
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        raise AIResponseError("Emotion score in AI response must be a number between 0 and 1.")
    score = float(raw)
    if not math.isfinite(score) or not 0.0 <= score <= 1.0:
        raise AIResponseError("Emotion score in AI response must be between 0 and 1.")
    return round(score, 4)


def _format_interpretation_text(summary, interpretation, reflection):
    """Combine structured sections into one clean text block for storage."""
    parts = []
    if summary and summary != interpretation and not interpretation.startswith(summary):
        parts.append(summary)
    parts.append(interpretation)
    if reflection and reflection != interpretation:
        parts.append(reflection)
    combined = "\n\n".join(parts)
    if len(combined) > MAX_INTERPRETATION_LENGTH:
        combined = combined[:MAX_INTERPRETATION_LENGTH].rstrip()
    return combined


def parse_analysis_payload(payload, emotion_categories):
    """Validate and normalize the raw JSON dict returned by Gemini."""
    if not isinstance(payload, dict):
        raise AIResponseError("The AI service response must be a JSON object.")

    interpretation = _clean_optional_prose(payload.get("interpretation"))
    if not interpretation:
        raise AIResponseError("The AI service response is missing an 'interpretation' text.")

    summary = _clean_optional_prose(payload.get("summary"))
    reflection = _clean_optional_prose(payload.get("reflection"))
    formatted_content = _format_interpretation_text(summary, interpretation, reflection)

    raw_symbols = payload.get("symbols")
    if not isinstance(raw_symbols, list):
        raise AIResponseError("The AI service response must include a 'symbols' list.")

    symbols_map = {}
    symbols_detail_map = {}
    for item in raw_symbols:
        if not isinstance(item, dict):
            raise AIResponseError("Each item in 'symbols' must be an object.")
        raw_name = item.get("symbol") if item.get("symbol") is not None else item.get("name")
        if not isinstance(raw_name, str) or not raw_name.strip():
            raise AIResponseError("Each symbol must include a non-empty 'symbol' name.")
        name = _clean_label(raw_name)
        if not name:
            continue
        raw_meaning = (
            item.get("meaning") if item.get("meaning") is not None else item.get("significance")
        )
        meaning = _clean_optional_prose(raw_meaning, max_length=MAX_MEANING_LENGTH)
        category = _clean_optional_prose(item.get("category"), max_length=MAX_LABEL_LENGTH)
        if category:
            category = category.lower()

        if name not in symbols_map:
            symbols_map[name] = meaning
            symbols_detail_map[name] = {
                "symbol": name,
                "meaning": meaning,
                "category": category,
            }
        elif symbols_map[name] is None and meaning is not None:
            symbols_map[name] = meaning
            symbols_detail_map[name]["meaning"] = meaning

    raw_emotions = payload.get("emotions")
    if not isinstance(raw_emotions, list):
        raise AIResponseError("The AI service response must include an 'emotions' list.")

    allowed_emotions = {e.lower() for e in emotion_categories}
    emotions_map = {}
    for item in raw_emotions:
        if not isinstance(item, dict):
            raise AIResponseError("Each item in 'emotions' must be an object.")
        raw_emotion = item.get("emotion") if item.get("emotion") is not None else item.get("category")
        if not isinstance(raw_emotion, str) or not raw_emotion.strip():
            raise AIResponseError("Each emotion must include a non-empty 'emotion' label.")
        normalized = _clean_label(raw_emotion)
        canonical = EMOTION_SYNONYMS.get(normalized, normalized)
        raw_score = item.get("score") if item.get("score") is not None else item.get("intensity")
        score = _clean_score(raw_score)

        if canonical not in allowed_emotions:
            continue
        existing = emotions_map.get(canonical)
        if canonical not in emotions_map or (
            score is not None and (existing is None or score > existing)
        ):
            emotions_map[canonical] = score

    symbols = [{"symbol": name, "meaning": meaning} for name, meaning in symbols_map.items()]
    emotions = [{"emotion": name, "score": score} for name, score in emotions_map.items()]

    return ParsedAnalysis(
        summary=summary,
        interpretation=interpretation,
        reflection=reflection,
        formatted_content=formatted_content,
        symbols=symbols,
        symbols_detail=list(symbols_detail_map.values()),
        emotions=emotions,
    )


def interpret_dream(db, user_id, dream_id, *, style=None, force=False,
                    client=None, config=None):
    """Interpret a user's dream using Gemini and persist all AI results atomically.

    - Returns `None` if the dream does not exist or does not belong to `user_id`.
    - When `force=False` and an up-to-date (`is_outdated=False`) interpretation
      already exists in the requested `style`, returns the cached interpretation
      without calling Gemini.
    - When the dream content was edited (`is_outdated=True`) or `force=True`,
      calls Gemini, adds a fresh interpretation, and replaces symbols & emotions.
    """
    if not isinstance(force, bool):
        raise ValidationError("force must be true or false.", "force")

    cfg = config if config is not None else current_app.config
    allowed_styles = tuple(cfg.get("INTERPRETATION_STYLES", ()))
    emotion_categories = tuple(cfg.get("EMOTION_CATEGORIES", ()))
    clean_style = validate_style(style, allowed_styles)

    dream = get_dream(db, user_id, dream_id)
    if dream is None:
        return None

    if not force:
        existing_interpretations = list_interpretations(db, user_id, dream.id)
        current_match = next(
            (item for item in existing_interpretations
             if not item.is_outdated and item.style == clean_style),
            None,
        )
        if current_match is not None:
            return InterpretationResult(
                dream_id=dream.id,
                interpretation=current_match,
                symbols=list_dream_symbols(db, user_id, dream.id),
                emotions=list_dream_emotions(db, user_id, dream.id),
                cached=True,
                analysis=None,
            )

    ai_client = client if client is not None else get_gemini_client(cfg)
    system_instruction, user_prompt = build_dream_analysis_prompt(
        dream, clean_style, emotion_categories
    )
    response_schema = build_response_schema(emotion_categories)

    # Call Gemini BEFORE starting the SQLite write transaction.
    payload, used_model = ai_client.generate_json(
        system_instruction=system_instruction,
        user_prompt=user_prompt,
        response_schema=response_schema,
    )
    parsed = parse_analysis_payload(payload, emotion_categories)

    with db:
        saved_interpretation = add_interpretation(
            db, user_id, dream.id, clean_style, parsed.formatted_content, model=used_model
        )
        if saved_interpretation is None:
            return None
        saved_symbols = set_dream_symbols(db, user_id, dream.id, parsed.symbols)
        saved_emotions = set_dream_emotions(db, user_id, dream.id, parsed.emotions)

    return InterpretationResult(
        dream_id=dream.id,
        interpretation=saved_interpretation,
        symbols=saved_symbols,
        emotions=saved_emotions,
        cached=False,
        analysis={
            "summary": parsed.summary,
            "interpretation": parsed.interpretation,
            "reflection": parsed.reflection,
            "symbols_detail": parsed.symbols_detail,
        },
    )
