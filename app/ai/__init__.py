"""Gemini interpretation, symbol and emotion analysis, statistics. Owner: Berra Ersoy.

This blueprint is already registered in create_app(); add routes to `bp`
(for example in a routes.py module imported at the bottom of this file).

Ready-made helpers (see README, "Team integration"):
- app.models: get_dream, add_interpretation, list_interpretations,
  set_dream_symbols, list_dream_symbols, set_dream_emotions, list_dream_emotions
  (results have is_outdated = True after the user edits the dream text;
  dreams.wake_mood is the user's own answer, not an AI result)
- current_app.config: GEMINI_API_KEY, INTERPRETATION_STYLES, EMOTION_CATEGORIES
"""
from flask import Blueprint

bp = Blueprint("ai", __name__)
