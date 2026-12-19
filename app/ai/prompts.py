"""Prompt templates, style metadata and JSON output schema for dream analysis."""

STYLE_CATALOG = {
    "psychological": {
        "label": "Psychological",
        "description": (
            "Analytical lens focusing on emotions, daily stressors, memory processing "
            "and practical self-awareness."
        ),
        "guidance": (
            "Analyze the dream through a psychological and cognitive-emotional lens. "
            "Explore underlying feelings, waking-life stressors, unresolved tensions, "
            "and practical self-reflection insights without making clinical diagnoses."
        ),
    },
    "symbolic": {
        "label": "Symbolic",
        "description": (
            "Archetypal and mythological lens exploring metaphors, recurring motifs "
            "and deeper narrative imagery."
        ),
        "guidance": (
            "Interpret the dream through a symbolic, metaphorical and archetypal lens. "
            "Highlight key imagery, transformations, contrasts and universal dream motifs."
        ),
    },
    "spiritual": {
        "label": "Spiritual",
        "description": (
            "Contemplative lens centered on intuition, inner growth, mindfulness "
            "and personal meaning."
        ),
        "guidance": (
            "Interpret the dream through a reflective, contemplative and spiritual lens. "
            "Focus on inner alignment, intuition, personal growth and gentle meaning-making."
        ),
    },
    "cultural": {
        "label": "Cultural",
        "description": (
            "Cross-cultural and folkloric lens drawing on traditional dream lore "
            "and historical symbolism."
        ),
        "guidance": (
            "Interpret the dream through a cross-cultural and folkloric lens. "
            "Reference traditional symbolic motifs from world dream lore while keeping "
            "the tone grounded, respectful and thoughtful."
        ),
    },
}


def get_style_metadata(allowed_styles):
    """Return user-facing metadata for each configured interpretation style."""
    items = []
    for code in allowed_styles:
        info = STYLE_CATALOG.get(code)
        if info:
            items.append({
                "code": code,
                "label": info["label"],
                "description": info["description"],
            })
        else:
            items.append({
                "code": code,
                "label": code.replace("_", " ").replace("-", " ").title(),
                "description": f"Dream interpretation in the '{code}' style.",
            })
    return items


def build_response_schema(emotion_categories):
    """JSON Schema for Gemini Structured Outputs."""
    emotions_enum = list(emotion_categories)
    return {
        "type": "object",
        "required": ["summary", "interpretation", "reflection", "symbols", "emotions"],
        "properties": {
            "summary": {
                "type": "string",
                "description": "1-2 sentence overview of the dream's central theme.",
            },
            "interpretation": {
                "type": "string",
                "description": "Detailed, empathetic interpretation in the requested style.",
            },
            "reflection": {
                "type": "string",
                "description": "One gentle reflective question or practical takeaway.",
            },
            "symbols": {
                "type": "array",
                "description": "Key recurring or salient symbols found in the dream (up to 8).",
                "items": {
                    "type": "object",
                    "required": ["symbol", "meaning"],
                    "properties": {
                        "symbol": {
                            "type": "string",
                            "description": "Short lowercase symbol name (1-3 words, max 50 chars).",
                        },
                        "meaning": {
                            "type": "string",
                            "description": "Contextual meaning of the symbol in this dream.",
                        },
                        "category": {
                            "type": "string",
                            "description": (
                                "Optional broad category such as nature, person, place, "
                                "object, action, animal or abstract."
                            ),
                        },
                    },
                },
            },
            "emotions": {
                "type": "array",
                "description": "Emotions expressed or evoked in the dream text.",
                "items": {
                    "type": "object",
                    "required": ["emotion", "score"],
                    "properties": {
                        "emotion": {
                            "type": "string",
                            "enum": emotions_enum,
                            "description": "Canonical emotion category from the allowed list.",
                        },
                        "score": {
                            "type": "number",
                            "minimum": 0,
                            "maximum": 1,
                            "description": "Intensity score from 0.0 (weak) to 1.0 (strong).",
                        },
                    },
                },
            },
        },
    }


def build_dream_analysis_prompt(dream, style, emotion_categories):
    """Build `(system_instruction, user_prompt)` for a single dream analysis call."""
    style_info = STYLE_CATALOG.get(style)
    guidance = (
        style_info["guidance"]
        if style_info
        else f"Interpret the dream in a thoughtful '{style}' style."
    )
    allowed_emotions = ", ".join(emotion_categories)

    system_instruction = (
        "You are an empathetic, insightful dream analyst for a personal dream journal.\n"
        f"Requested interpretation style: {style}.\n"
        f"Style guidance: {guidance}\n\n"
        "Output rules:\n"
        "1. Return ONLY a single valid JSON object matching the requested schema.\n"
        "2. Write 'summary', 'interpretation', 'reflection', and each symbol 'meaning' "
        "in the same language as the user's dream text.\n"
        "3. Keep each 'symbol' concise (1-3 words, max 50 characters, lowercase).\n"
        f"4. For 'emotions', choose ONLY from these canonical English labels: {allowed_emotions}. "
        "Assign a numeric 'score' between 0.0 and 1.0 representing emotional intensity in the dream text.\n"
        "5. If the user provided a 'wake_mood', treat it only as self-reported waking context — "
        "derive 'emotions' from the dream narrative itself.\n"
        "6. Never give medical, psychiatric, or diagnostic advice; keep the tone supportive and grounded."
    )

    context_lines = [f"Dream date: {dream.dream_date}"]
    if dream.title:
        context_lines.append(f"Title: {dream.title}")
    if dream.dream_type:
        context_lines.append(f"Dream type: {dream.dream_type}")
    if dream.wake_mood:
        context_lines.append(f"User's self-reported wake mood: {dream.wake_mood}")
    if dream.note:
        context_lines.append(f"User's personal note: {dream.note}")

    context_block = "\n".join(context_lines)
    user_prompt = (
        f"Context:\n{context_block}\n\n"
        f"Dream narrative:\n{dream.content}\n\n"
        f"Provide a structured {style} interpretation, extracted symbols, and emotion scores."
    )
    return system_instruction, user_prompt
