"""Per-user dream analytics and statistics queries.

Every SQL query joins through `dreams` and filters by `d.user_id = ?`, so no
user can ever observe another user's statistics. By default, outdated AI
results (`is_outdated = 1`) are excluded so numbers match current dream texts.
"""
from datetime import datetime

from ..models import ValidationError

VALID_GRANULARITIES = ("month", "day")
DEFAULT_TOP_N = 10
MAX_TOP_N = 50


def _clean_date(value, field, label):
    if value is None or value == "":
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d").date().isoformat()
    except (TypeError, ValueError):
        raise ValidationError(
            f"{label} must be a valid date in YYYY-MM-DD format.", field
        ) from None


def _clean_granularity(value):
    if value is None or value == "":
        return "month"
    if isinstance(value, str) and value.strip().lower() in VALID_GRANULARITIES:
        return value.strip().lower()
    raise ValidationError(
        f"Granularity must be one of: {', '.join(VALID_GRANULARITIES)}.",
        "granularity",
    )


def _clean_top_n(value):
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= MAX_TOP_N:
        raise ValidationError(
            f"top_n must be a whole number from 1 to {MAX_TOP_N}.", "top_n"
        )
    return value


def _date_filter_sql(date_from, date_to):
    clauses = []
    params = []
    if date_from is not None:
        clauses.append("AND d.dream_date >= ?")
        params.append(date_from)
    if date_to is not None:
        clauses.append("AND d.dream_date <= ?")
        params.append(date_to)
    return "".join(f" {clause}" for clause in clauses), params


def get_user_analytics(db, user_id, *, date_from=None, date_to=None,
                       include_outdated=False, granularity="month",
                       top_n=DEFAULT_TOP_N):
    """Compute personal dream and AI analytics strictly scoped to `user_id`."""
    if not isinstance(include_outdated, bool):
        raise ValidationError("include_outdated must be true or false.", "include_outdated")
    date_from = _clean_date(date_from, "date_from", "Start date")
    date_to = _clean_date(date_to, "date_to", "End date")
    if date_from and date_to and date_from > date_to:
        raise ValidationError("End date cannot be before the start date.", "date_to")
    granularity = _clean_granularity(granularity)
    top_n = _clean_top_n(top_n)

    date_sql, date_params = _date_filter_sql(date_from, date_to)
    base_params = (user_id, *date_params)
    outdated_interp_sql = "" if include_outdated else " AND i.is_outdated = 0"
    outdated_symbol_sql = "" if include_outdated else " AND s.is_outdated = 0"
    outdated_emotion_sql = "" if include_outdated else " AND e.is_outdated = 0"

    # 1. High-level summary counts
    dream_counts = db.execute(
        f"""SELECT
                COUNT(*) AS total_dreams,
                COALESCE(SUM(CASE WHEN d.is_favorite = 1 THEN 1 ELSE 0 END), 0) AS favorite_dreams
            FROM dreams AS d
            WHERE d.user_id = ?{date_sql}""",
        base_params,
    ).fetchone()
    total_dreams = dream_counts["total_dreams"]
    favorite_dreams = dream_counts["favorite_dreams"]

    interp_counts = db.execute(
        f"""SELECT
                COUNT(DISTINCT i.dream_id) AS interpreted_dreams,
                COUNT(*) AS total_interpretations
            FROM interpretations AS i
            JOIN dreams AS d ON d.id = i.dream_id
            WHERE d.user_id = ?{date_sql}{outdated_interp_sql}""",
        base_params,
    ).fetchone()
    interpreted_dreams = interp_counts["interpreted_dreams"]
    total_interpretations = interp_counts["total_interpretations"]

    outdated_row = db.execute(
        f"""SELECT COUNT(DISTINCT d.id) AS outdated_dreams
            FROM dreams AS d
            WHERE d.user_id = ?{date_sql}
              AND EXISTS (
                  SELECT 1 FROM interpretations AS i_old
                  WHERE i_old.dream_id = d.id AND i_old.is_outdated = 1
              )
              AND NOT EXISTS (
                  SELECT 1 FROM interpretations AS i_cur
                  WHERE i_cur.dream_id = d.id AND i_cur.is_outdated = 0
              )""",
        base_params,
    ).fetchone()
    outdated_dreams = outdated_row["outdated_dreams"]

    # 2. Most frequent recurring symbols
    symbol_rows = db.execute(
        f"""SELECT s.symbol, COUNT(*) AS times
            FROM dream_symbols AS s
            JOIN dreams AS d ON d.id = s.dream_id
            WHERE d.user_id = ?{date_sql}{outdated_symbol_sql}
            GROUP BY s.symbol
            ORDER BY times DESC, s.symbol ASC
            LIMIT ?""",
        (*base_params, top_n),
    ).fetchall()
    top_symbols = [
        {
            "symbol": row["symbol"],
            "count": row["times"],
            "dream_percentage": round((row["times"] / total_dreams) * 100, 1)
            if total_dreams > 0
            else 0.0,
        }
        for row in symbol_rows
    ]

    # 3. Emotion distribution & average intensity
    emotion_rows = db.execute(
        f"""SELECT
                e.emotion,
                COUNT(*) AS times,
                AVG(e.score) AS avg_score,
                MAX(e.score) AS max_score
            FROM dream_emotions AS e
            JOIN dreams AS d ON d.id = e.dream_id
            WHERE d.user_id = ?{date_sql}{outdated_emotion_sql}
            GROUP BY e.emotion
            ORDER BY times DESC, avg_score DESC, e.emotion ASC""",
        base_params,
    ).fetchall()
    emotions = [
        {
            "emotion": row["emotion"],
            "count": row["times"],
            "average_score": round(row["avg_score"], 3) if row["avg_score"] is not None else None,
            "max_score": round(row["max_score"], 3) if row["max_score"] is not None else None,
        }
        for row in emotion_rows
    ]

    # 4. Dream type distribution
    type_rows = db.execute(
        f"""SELECT COALESCE(d.dream_type, 'unspecified') AS dream_type, COUNT(*) AS times
            FROM dreams AS d
            WHERE d.user_id = ?{date_sql}
            GROUP BY COALESCE(d.dream_type, 'unspecified')
            ORDER BY times DESC, dream_type ASC""",
        base_params,
    ).fetchall()
    dream_types = [{"dream_type": row["dream_type"], "count": row["times"]} for row in type_rows]

    # 5. Interpretation style usage
    style_rows = db.execute(
        f"""SELECT i.style, COUNT(*) AS times
            FROM interpretations AS i
            JOIN dreams AS d ON d.id = i.dream_id
            WHERE d.user_id = ?{date_sql}{outdated_interp_sql}
            GROUP BY i.style
            ORDER BY times DESC, i.style ASC""",
        base_params,
    ).fetchall()
    styles = [{"style": row["style"], "count": row["times"]} for row in style_rows]

    # 6. Wake mood comparison against dream types and AI-detected emotions
    mood_rows = db.execute(
        f"""SELECT d.wake_mood, COUNT(*) AS dream_count
            FROM dreams AS d
            WHERE d.user_id = ?{date_sql} AND d.wake_mood IS NOT NULL
            GROUP BY d.wake_mood
            ORDER BY dream_count DESC, d.wake_mood ASC""",
        base_params,
    ).fetchall()

    mood_type_rows = db.execute(
        f"""SELECT
                d.wake_mood,
                COALESCE(d.dream_type, 'unspecified') AS dream_type,
                COUNT(*) AS times
            FROM dreams AS d
            WHERE d.user_id = ?{date_sql} AND d.wake_mood IS NOT NULL
            GROUP BY d.wake_mood, COALESCE(d.dream_type, 'unspecified')
            ORDER BY d.wake_mood ASC, times DESC, dream_type ASC""",
        base_params,
    ).fetchall()
    mood_types_map = {}
    for row in mood_type_rows:
        mood_types_map.setdefault(row["wake_mood"], {})[row["dream_type"]] = row["times"]

    mood_emotion_rows = db.execute(
        f"""SELECT
                d.wake_mood,
                e.emotion,
                COUNT(*) AS times,
                AVG(e.score) AS avg_score
            FROM dream_emotions AS e
            JOIN dreams AS d ON d.id = e.dream_id
            WHERE d.user_id = ?{date_sql}
              AND d.wake_mood IS NOT NULL{outdated_emotion_sql}
            GROUP BY d.wake_mood, e.emotion
            ORDER BY d.wake_mood ASC, times DESC, avg_score DESC, e.emotion ASC""",
        base_params,
    ).fetchall()
    mood_emotions_map = {}
    for row in mood_emotion_rows:
        mood_emotions_map.setdefault(row["wake_mood"], []).append({
            "emotion": row["emotion"],
            "count": row["times"],
            "average_score": round(row["avg_score"], 3) if row["avg_score"] is not None else None,
        })

    wake_mood_comparison = [
        {
            "wake_mood": row["wake_mood"],
            "dream_count": row["dream_count"],
            "dream_types": mood_types_map.get(row["wake_mood"], {}),
            "emotions": mood_emotions_map.get(row["wake_mood"], []),
        }
        for row in mood_rows
    ]

    # 7. Period-based timeline summary (YYYY-MM or YYYY-MM-DD)
    period_expr = "substr(d.dream_date, 1, 7)" if granularity == "month" else "d.dream_date"
    timeline_rows = db.execute(
        f"""SELECT
                {period_expr} AS period,
                COUNT(*) AS dream_count,
                COALESCE(SUM(CASE WHEN d.dream_type = 'nightmare' THEN 1 ELSE 0 END), 0)
                    AS nightmare_count,
                COALESCE(SUM(CASE WHEN d.is_favorite = 1 THEN 1 ELSE 0 END), 0)
                    AS favorite_count,
                COALESCE(SUM(CASE WHEN EXISTS (
                    SELECT 1 FROM interpretations AS i
                    WHERE i.dream_id = d.id{outdated_interp_sql}
                ) THEN 1 ELSE 0 END), 0) AS interpreted_count
            FROM dreams AS d
            WHERE d.user_id = ?{date_sql}
            GROUP BY {period_expr}
            ORDER BY period ASC""",
        base_params,
    ).fetchall()
    timeline = [
        {
            "period": row["period"],
            "dream_count": row["dream_count"],
            "interpreted_count": row["interpreted_count"],
            "nightmare_count": row["nightmare_count"],
            "favorite_count": row["favorite_count"],
        }
        for row in timeline_rows
    ]

    return {
        "summary": {
            "total_dreams": total_dreams,
            "interpreted_dreams": interpreted_dreams,
            "uninterpreted_dreams": total_dreams - interpreted_dreams,
            "total_interpretations": total_interpretations,
            "outdated_dreams": outdated_dreams,
            "favorite_dreams": favorite_dreams,
        },
        "top_symbols": top_symbols,
        "emotions": emotions,
        "dream_types": dream_types,
        "styles": styles,
        "wake_mood_comparison": wake_mood_comparison,
        "timeline": timeline,
        "filters": {
            "date_from": date_from,
            "date_to": date_to,
            "include_outdated": include_outdated,
            "granularity": granularity,
            "top_n": top_n,
        },
    }
