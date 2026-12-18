"""Data models and database access functions.

Conventions (see README, "Team integration"):

* Every function takes an open connection `db` as its first argument, so the
  same code works in routes (`get_db()`), CLI commands and tests.
* Functions never commit. Wrap writes in `with db:`: the block commits when it
  succeeds and rolls back every change when an exception is raised.
* Every function that touches a dream also takes `user_id` and only sees that
  user's dreams. Another user's dream behaves exactly like a missing one
  (None, False or an empty list), so dream ids reveal nothing.
* Ids are whole numbers from 1 to SQLITE_MAX_INTEGER. Any other value (too
  large, negative, True, "1", None) can never exist, so it is treated exactly
  like a missing id instead of reaching SQLite.
* Invalid input raises ValidationError (a ValueError) with a readable message
  and the name of the offending field.
* When the content of a dream is edited, its interpretations, symbols and
  emotions get is_outdated = True. New AI results are always current.
* SQL values are always passed as `?` parameters. The column lists below are
  constants written in this file, never user input.
"""
import re
import sqlite3
from dataclasses import dataclass, fields
from datetime import date, datetime

MAX_DREAM_LENGTH = 10_000
MAX_TITLE_LENGTH = 120
MAX_NOTE_LENGTH = 5_000
MAX_INTERPRETATION_LENGTH = 20_000
MAX_MEANING_LENGTH = 1_000
MAX_MODEL_NAME_LENGTH = 100
MAX_LABEL_LENGTH = 50           # styles, symbols and emotions
DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100
MAX_SEARCH_LENGTH = 100        # journal search text
SQLITE_MAX_INTEGER = 2**63 - 1  # largest value an SQLite INTEGER column can hold

# Choices the user picks in forms, stored as these English codes (the frontend
# shows translated labels). To support a new choice, add it here: the database
# accepts any short text, so no schema change is needed.
DREAM_TYPES = ("normal", "nightmare", "lucid", "recurring")
WAKE_MOODS = ("happy", "sad", "scared", "peaceful", "anxious", "confused")

# Fields the user may change with update_dream().
EDITABLE_DREAM_FIELDS = ("title", "content", "dream_date", "dream_type", "wake_mood", "note")

NOW_SQL = "strftime('%Y-%m-%dT%H:%M:%SZ', 'now')"  # current UTC time, ISO 8601

USERNAME_PATTERN = re.compile(r"[\w.-]{3,30}")             # letters, digits, _ . -
EMAIL_PATTERN = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")    # basic shape: a@b.c


class ValidationError(ValueError):
    """Invalid input. `field` names the input that caused the problem."""

    def __init__(self, message, field=None):
        super().__init__(message)
        self.field = field


class DuplicateUserError(ValidationError):
    """The username or e-mail address is already registered."""


# --------------------------------------------------------------------------
# Data classes: what the rest of the app receives instead of raw rows.
# dataclasses.asdict(obj) turns any of them into a JSON-ready dict.
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class User:
    """A user without the password hash, so it is safe to return as JSON."""
    id: int
    username: str
    email: str
    created_at: str


@dataclass(frozen=True)
class Dream:
    id: int
    user_id: int
    title: str | None
    content: str
    dream_date: str
    dream_type: str | None   # one of DREAM_TYPES
    wake_mood: str | None    # one of WAKE_MOODS, chosen by the user (not the AI)
    note: str | None         # the user's own private thoughts about the dream
    is_favorite: bool
    created_at: str
    updated_at: str | None   # None until the user edits the dream


@dataclass(frozen=True)
class Interpretation:
    id: int
    dream_id: int
    style: str
    content: str
    model: str | None
    created_at: str
    is_outdated: bool = False  # True: the dream text changed after it was made


@dataclass(frozen=True)
class DreamSymbol:
    symbol: str
    meaning: str | None
    is_outdated: bool = False


@dataclass(frozen=True)
class DreamEmotion:
    emotion: str
    score: float | None
    is_outdated: bool = False


USER_COLUMNS = "id, username, email, created_at"
DREAM_COLUMNS = ("id, user_id, title, content, dream_date, dream_type, wake_mood, note, "
                 "is_favorite, created_at, updated_at")
INTERPRETATION_COLUMNS = "id, dream_id, style, content, model, created_at, is_outdated"
FAVORITES_ONLY_SQL = "AND is_favorite = 1"


def _from_row(cls, row):
    """Build a dataclass from a database row. SQLite stores booleans as 0/1."""
    values = dict(row)
    for field in fields(cls):
        if field.type is bool:
            values[field.name] = bool(values[field.name])
    return cls(**values)


# --------------------------------------------------------------------------
# Input validation helpers
# --------------------------------------------------------------------------

def _required_text(value, field, max_length, label):
    """Return the trimmed text, or raise if it is missing or too long."""
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= max_length:
        raise ValidationError(f"{label} must contain 1 to {max_length} characters.", field)
    return value.strip()


def _optional_text(value, field, max_length, label):
    """Like _required_text, but None or blank text becomes None."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    return _required_text(value, field, max_length, label)


def normalize_label(value, field):
    """Normalize a style, symbol or emotion name: '  Flying  Snake ' -> 'flying snake'."""
    text = _required_text(value, field, MAX_LABEL_LENGTH, field.capitalize())
    return " ".join(text.split()).lower()


def _clean_username(username):
    if not isinstance(username, str) or not USERNAME_PATTERN.fullmatch(username.strip()):
        raise ValidationError(
            "Username must be 3 to 30 characters: letters, digits, '_', '.' or '-'.",
            "username",
        )
    return username.strip()


def _clean_email(email):
    if not isinstance(email, str):
        raise ValidationError("Enter a valid e-mail address.", "email")
    email = email.strip().lower()
    if len(email) > 254 or not EMAIL_PATTERN.fullmatch(email):
        raise ValidationError("Enter a valid e-mail address.", "email")
    return email


def _clean_password_hash(password_hash):
    if not isinstance(password_hash, str) or not password_hash:
        raise ValidationError("A password hash is required.", "password")
    return password_hash


def _clean_dream_date(value, *, default_today=True):
    """Accept 'YYYY-MM-DD' and reject future dates.

    A missing date means today (server date) for a new dream; when editing,
    the date cannot be removed (default_today=False).
    """
    if value is None or value == "":
        if default_today:
            return date.today().isoformat()
        raise ValidationError("Dream date cannot be empty.", "dream_date")
    try:
        parsed = datetime.strptime(value, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        raise ValidationError("Dream date must be a valid date in YYYY-MM-DD format.",
                              "dream_date") from None
    if parsed > date.today():
        raise ValidationError("Dream date cannot be in the future.", "dream_date")
    return parsed.isoformat()


def _clean_choice(value, choices, field, label):
    """None or blank -> None; otherwise one of `choices` (case-insensitive)."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if isinstance(value, str) and value.strip().lower() in choices:
        return value.strip().lower()
    raise ValidationError(f"{label} must be one of: {', '.join(choices)}.", field)


def _clean_dream_field(name, value, *, editing):
    """Validate one dream field. Optional fields accept None or "" to mean 'no value'."""
    if name == "content":
        return _required_text(value, "content", MAX_DREAM_LENGTH, "Dream text")
    if name == "title":
        return _optional_text(value, "title", MAX_TITLE_LENGTH, "Title")
    if name == "dream_date":
        return _clean_dream_date(value, default_today=not editing)
    if name == "dream_type":
        return _clean_choice(value, DREAM_TYPES, "dream_type", "Dream type")
    if name == "wake_mood":
        return _clean_choice(value, WAKE_MOODS, "wake_mood", "Wake mood")
    if name == "note":
        return _optional_text(value, "note", MAX_NOTE_LENGTH, "Note")
    raise ValidationError(f"'{name}' cannot be changed here.", name)


def _clean_score(value):
    """Emotion strength between 0 and 1, or None when unknown."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 1:
        raise ValidationError("Emotion score must be a number between 0 and 1.", "score")
    return float(value)


def _clean_page(limit, offset):
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= MAX_PAGE_SIZE:
        raise ValidationError(f"Limit must be a whole number from 1 to {MAX_PAGE_SIZE}.", "limit")
    if isinstance(offset, bool) or not isinstance(offset, int) \
            or not 0 <= offset <= SQLITE_MAX_INTEGER:
        raise ValidationError(
            f"Offset must be a whole number from 0 to {SQLITE_MAX_INTEGER}.", "offset")
    return limit, offset


def _is_valid_id(value):
    """True for a whole number that can be an SQLite row id (bool and text are not)."""
    return (isinstance(value, int) and not isinstance(value, bool)
            and 1 <= value <= SQLITE_MAX_INTEGER)


def _duplicate_user_field(error):
    """Return 'username' or 'email' if the IntegrityError is a UNIQUE violation."""
    message = str(error)
    if "UNIQUE" not in message:
        return None
    if "users.email" in message:
        return "email"
    if "users.username" in message:
        return "username"
    return None


# --------------------------------------------------------------------------
# Users (registration, login and profile are built on these by the auth module)
# --------------------------------------------------------------------------

def create_user(db, username, email, password_hash):
    """Insert a user and return it. The caller hashes the password first."""
    username = _clean_username(username)
    email = _clean_email(email)
    password_hash = _clean_password_hash(password_hash)
    try:
        cursor = db.execute(
            "INSERT INTO users (username, email, password_hash) VALUES (?, ?, ?)",
            (username, email, password_hash),
        )
    except sqlite3.IntegrityError as error:
        field = _duplicate_user_field(error)
        if field is None:
            raise
        raise DuplicateUserError(f"This {field} is already registered.", field) from error
    return get_user_by_id(db, cursor.lastrowid)


def get_user_by_id(db, user_id):
    if not _is_valid_id(user_id):
        return None
    row = db.execute(f"SELECT {USER_COLUMNS} FROM users WHERE id = ?", (user_id,)).fetchone()
    return _from_row(User, row) if row else None


def get_user_by_username(db, username):
    """Case-insensitive lookup ('Alice' finds 'alice')."""
    if not isinstance(username, str):
        return None
    row = db.execute(f"SELECT {USER_COLUMNS} FROM users WHERE username = ?",
                     (username.strip(),)).fetchone()
    return _from_row(User, row) if row else None


def get_user_by_email(db, email):
    """Case-insensitive lookup ('ALICE@example.test' finds 'alice@example.test')."""
    if not isinstance(email, str):
        return None
    row = db.execute(f"SELECT {USER_COLUMNS} FROM users WHERE email = ?",
                     (email.strip(),)).fetchone()
    return _from_row(User, row) if row else None


def get_password_hash(db, user_id):
    """Return the stored hash for login checks, or None if the user does not exist."""
    if not _is_valid_id(user_id):
        return None
    row = db.execute("SELECT password_hash FROM users WHERE id = ?", (user_id,)).fetchone()
    return row["password_hash"] if row else None


def update_user(db, user_id, *, username=None, email=None):
    """Change the username and/or e-mail. Returns the updated user, or None if not found."""
    if not _is_valid_id(user_id):
        return None
    try:
        if username is not None:
            db.execute("UPDATE users SET username = ? WHERE id = ?",
                       (_clean_username(username), user_id))
        if email is not None:
            db.execute("UPDATE users SET email = ? WHERE id = ?",
                       (_clean_email(email), user_id))
    except sqlite3.IntegrityError as error:
        field = _duplicate_user_field(error)
        if field is None:
            raise
        raise DuplicateUserError(f"This {field} is already registered.", field) from error
    return get_user_by_id(db, user_id)


def update_password_hash(db, user_id, password_hash):
    """Store a new password hash. Returns False if the user does not exist."""
    password_hash = _clean_password_hash(password_hash)
    if not _is_valid_id(user_id):
        return False
    cursor = db.execute("UPDATE users SET password_hash = ? WHERE id = ?",
                        (password_hash, user_id))
    return cursor.rowcount == 1


def delete_user(db, user_id):
    """Delete a user together with all of their dreams and AI results."""
    if not _is_valid_id(user_id):
        return False
    return db.execute("DELETE FROM users WHERE id = ?", (user_id,)).rowcount == 1


# --------------------------------------------------------------------------
# Dreams
# --------------------------------------------------------------------------

def save_dream(db, user_id, content, *, title=None, dream_date=None,
               dream_type=None, wake_mood=None, note=None):
    """Save a new dream for `user_id` and return it. Only `content` is required."""
    given = {"content": content, "title": title, "dream_date": dream_date,
             "dream_type": dream_type, "wake_mood": wake_mood, "note": note}
    values = {name: _clean_dream_field(name, value, editing=False)
              for name, value in given.items()}
    if not _is_valid_id(user_id):
        # The same error SQLite raises for a user id that does not exist.
        raise sqlite3.IntegrityError("FOREIGN KEY constraint failed")
    cursor = db.execute(
        """INSERT INTO dreams (user_id, content, title, dream_date, dream_type, wake_mood, note)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (user_id, values["content"], values["title"], values["dream_date"],
         values["dream_type"], values["wake_mood"], values["note"]),
    )
    return get_dream(db, user_id, cursor.lastrowid)


def update_dream(db, user_id, dream_id, changes):
    """Edit the user's dream and return it, or None if it is not the user's.

    `changes` is a dict with any of EDITABLE_DREAM_FIELDS. None or "" removes
    an optional value (title, dream_type, wake_mood, note). `updated_at` is set
    only when a value really changes. When the content changes, the dream's
    interpretations, symbols and emotions are marked as outdated.
    """
    if not isinstance(changes, dict) or not changes:
        raise ValidationError(f"Send at least one of: {', '.join(EDITABLE_DREAM_FIELDS)}.")
    cleaned = {name: _clean_dream_field(name, value, editing=True)
               for name, value in changes.items()}
    dream = get_dream(db, user_id, dream_id)
    if dream is None:
        return None
    changed = {name: value for name, value in cleaned.items() if getattr(dream, name) != value}
    if not changed:
        return dream
    # Column names come from EDITABLE_DREAM_FIELDS (checked above), never from the request.
    assignments = ", ".join(f"{name} = ?" for name in changed)
    db.execute(
        f"UPDATE dreams SET {assignments}, updated_at = {NOW_SQL} WHERE id = ? AND user_id = ?",
        (*changed.values(), dream_id, user_id),
    )
    if "content" in changed:
        _mark_ai_results_outdated(db, dream_id)
    return get_dream(db, user_id, dream_id)


def _mark_ai_results_outdated(db, dream_id):
    """The dream text changed, so its AI results no longer describe it."""
    for table in ("interpretations", "dream_symbols", "dream_emotions"):  # fixed names
        db.execute(f"UPDATE {table} SET is_outdated = 1 WHERE dream_id = ?", (dream_id,))


def set_favorite(db, user_id, dream_id, is_favorite):
    """Add the dream to (True) or remove it from (False) the user's favorites.

    Returns the dream, or None if it is not the user's. Marking a favorite is
    not an edit of the dream, so updated_at does not change.
    """
    if not isinstance(is_favorite, bool):
        raise ValidationError("is_favorite must be true or false.", "is_favorite")
    if not (_is_valid_id(user_id) and _is_valid_id(dream_id)):
        return None
    db.execute("UPDATE dreams SET is_favorite = ? WHERE id = ? AND user_id = ?",
               (int(is_favorite), dream_id, user_id))
    return get_dream(db, user_id, dream_id)


def get_dream(db, user_id, dream_id):
    """Return the dream if it exists and belongs to `user_id`, otherwise None."""
    if not (_is_valid_id(user_id) and _is_valid_id(dream_id)):
        return None
    row = db.execute(
        f"SELECT {DREAM_COLUMNS} FROM dreams WHERE id = ? AND user_id = ?",
        (dream_id, user_id),
    ).fetchone()
    return _from_row(Dream, row) if row else None


def _clean_filter_date(value, field, label):
    """None or "" -> None; otherwise a valid 'YYYY-MM-DD' date (future dates allowed)."""
    if value is None or value == "":
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d").date().isoformat()
    except (TypeError, ValueError):
        raise ValidationError(f"{label} must be a valid date in YYYY-MM-DD format.",
                              field) from None


def _escape_like(text):
    """Make % and _ in the search text match themselves instead of acting as wildcards."""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _dream_filters(*, favorites_only=False, search=None, date_from=None, date_to=None,
                   dream_type=None, wake_mood=None):
    """Validate the journal filters and turn them into extra WHERE conditions.

    list_dreams() and count_dreams() both use this one function, so a page of
    results and its total always describe exactly the same dreams.

    favorites_only: True -> only favorite dreams.
    search:         text found in the title or content (case-insensitive for
                    A-Z; % and _ are matched literally).
    date_from/to:   'YYYY-MM-DD', inclusive range of dream_date.
    dream_type:     one of DREAM_TYPES.     wake_mood: one of WAKE_MOODS.
    None or "" means "no filter" for every value except favorites_only.

    Returns (sql, params): sql starts with " AND ..." (or is empty) and every
    value is a `?` parameter, never part of the SQL text.
    """
    if not isinstance(favorites_only, bool):
        raise ValidationError("favorites_only must be true or false.", "favorites_only")
    search = _optional_text(search, "search", MAX_SEARCH_LENGTH, "Search text")
    date_from = _clean_filter_date(date_from, "date_from", "Start date")
    date_to = _clean_filter_date(date_to, "date_to", "End date")
    if date_from and date_to and date_from > date_to:
        raise ValidationError("End date cannot be before the start date.", "date_to")
    dream_type = _clean_choice(dream_type, DREAM_TYPES, "dream_type", "Dream type")
    wake_mood = _clean_choice(wake_mood, WAKE_MOODS, "wake_mood", "Wake mood")

    conditions, params = [], []
    if favorites_only:
        conditions.append(FAVORITES_ONLY_SQL)
    if search is not None:
        pattern = f"%{_escape_like(search)}%"
        conditions.append("AND (title LIKE ? ESCAPE '\\' OR content LIKE ? ESCAPE '\\')")
        params += [pattern, pattern]
    if date_from is not None:
        conditions.append("AND dream_date >= ?")
        params.append(date_from)
    if date_to is not None:
        conditions.append("AND dream_date <= ?")
        params.append(date_to)
    if dream_type is not None:
        conditions.append("AND dream_type = ?")
        params.append(dream_type)
    if wake_mood is not None:
        conditions.append("AND wake_mood = ?")
        params.append(wake_mood)
    return "".join(f" {condition}" for condition in conditions), params


def list_dreams(db, user_id, *, limit=DEFAULT_PAGE_SIZE, offset=0, **filters):
    """Return one page of the user's dreams, most recent dream date first.

    `filters` are the journal filters of _dream_filters(): favorites_only,
    search, date_from, date_to, dream_type and wake_mood. Invalid values raise
    ValidationError.
    """
    limit, offset = _clean_page(limit, offset)
    filter_sql, filter_params = _dream_filters(**filters)
    if not _is_valid_id(user_id):
        return []
    rows = db.execute(
        f"""SELECT {DREAM_COLUMNS} FROM dreams
            WHERE user_id = ?{filter_sql}
            ORDER BY dream_date DESC, id DESC
            LIMIT ? OFFSET ?""",
        (user_id, *filter_params, limit, offset),
    )
    return [_from_row(Dream, row) for row in rows]


def count_dreams(db, user_id, **filters):
    """Number of the user's dreams that match `filters` (the same ones as list_dreams)."""
    filter_sql, filter_params = _dream_filters(**filters)
    if not _is_valid_id(user_id):
        return 0
    row = db.execute(f"SELECT count(*) FROM dreams WHERE user_id = ?{filter_sql}",
                     (user_id, *filter_params)).fetchone()
    return row[0]


def delete_dream(db, user_id, dream_id):
    """Delete the user's dream and its AI results. False if not found or not theirs."""
    if not (_is_valid_id(user_id) and _is_valid_id(dream_id)):
        return False
    cursor = db.execute("DELETE FROM dreams WHERE id = ? AND user_id = ?", (dream_id, user_id))
    return cursor.rowcount == 1


def _owns_dream(db, user_id, dream_id):
    if not (_is_valid_id(user_id) and _is_valid_id(dream_id)):
        return False
    row = db.execute("SELECT 1 FROM dreams WHERE id = ? AND user_id = ?",
                     (dream_id, user_id)).fetchone()
    return row is not None


# --------------------------------------------------------------------------
# AI results (the AI module produces them; these functions store and read them)
# --------------------------------------------------------------------------

def add_interpretation(db, user_id, dream_id, style, content, *, model=None):
    """Store one AI interpretation of the user's dream. None if the dream is not theirs.

    `style` is free text (normalized to lower case); the suggested values are in
    current_app.config["INTERPRETATION_STYLES"].
    """
    style = normalize_label(style, "style")
    content = _required_text(content, "content", MAX_INTERPRETATION_LENGTH, "Interpretation")
    model = _optional_text(model, "model", MAX_MODEL_NAME_LENGTH, "Model name")
    if not _owns_dream(db, user_id, dream_id):
        return None
    cursor = db.execute(
        "INSERT INTO interpretations (dream_id, style, content, model) VALUES (?, ?, ?, ?)",
        (dream_id, style, content, model),
    )
    row = db.execute(f"SELECT {INTERPRETATION_COLUMNS} FROM interpretations WHERE id = ?",
                     (cursor.lastrowid,)).fetchone()
    return _from_row(Interpretation, row)


def list_interpretations(db, user_id, dream_id):
    """All interpretations of the user's dream, newest first."""
    if not _owns_dream(db, user_id, dream_id):
        return []
    rows = db.execute(
        f"SELECT {INTERPRETATION_COLUMNS} FROM interpretations WHERE dream_id = ? ORDER BY id DESC",
        (dream_id,),
    )
    return [_from_row(Interpretation, row) for row in rows]


def set_dream_symbols(db, user_id, dream_id, symbols):
    """Replace the dream's symbols with the latest analysis result.

    symbols: list of dicts like {"symbol": "water", "meaning": "emotions"}
    ("meaning" is optional). Names are normalized and duplicates merged.
    Returns the stored symbols, or None if the dream is not the user's.
    """
    if not isinstance(symbols, (list, tuple)):
        raise ValidationError("Symbols must be a list.", "symbols")
    cleaned = {}
    for item in symbols:
        if not isinstance(item, dict):
            raise ValidationError("Each symbol must be an object.", "symbols")
        name = normalize_label(item.get("symbol"), "symbol")
        cleaned[name] = _optional_text(item.get("meaning"), "meaning",
                                       MAX_MEANING_LENGTH, "Symbol meaning")
    if not _owns_dream(db, user_id, dream_id):
        return None
    db.execute("DELETE FROM dream_symbols WHERE dream_id = ?", (dream_id,))
    db.executemany(
        "INSERT INTO dream_symbols (dream_id, symbol, meaning) VALUES (?, ?, ?)",
        [(dream_id, name, meaning) for name, meaning in cleaned.items()],
    )
    return list_dream_symbols(db, user_id, dream_id)


def list_dream_symbols(db, user_id, dream_id):
    if not _owns_dream(db, user_id, dream_id):
        return []
    rows = db.execute(
        "SELECT symbol, meaning, is_outdated FROM dream_symbols WHERE dream_id = ?"
        " ORDER BY symbol",
        (dream_id,),
    )
    return [_from_row(DreamSymbol, row) for row in rows]


def set_dream_emotions(db, user_id, dream_id, emotions):
    """Replace the dream's emotions with the latest analysis result.

    emotions: list of dicts like {"emotion": "fear", "score": 0.8}
    ("score" from 0 to 1 is optional). Emotion names are free text; the
    suggested values are in current_app.config["EMOTION_CATEGORIES"].
    Returns the stored emotions, or None if the dream is not the user's.
    """
    if not isinstance(emotions, (list, tuple)):
        raise ValidationError("Emotions must be a list.", "emotions")
    cleaned = {}
    for item in emotions:
        if not isinstance(item, dict):
            raise ValidationError("Each emotion must be an object.", "emotions")
        cleaned[normalize_label(item.get("emotion"), "emotion")] = _clean_score(item.get("score"))
    if not _owns_dream(db, user_id, dream_id):
        return None
    db.execute("DELETE FROM dream_emotions WHERE dream_id = ?", (dream_id,))
    db.executemany(
        "INSERT INTO dream_emotions (dream_id, emotion, score) VALUES (?, ?, ?)",
        [(dream_id, name, score) for name, score in cleaned.items()],
    )
    return list_dream_emotions(db, user_id, dream_id)


def list_dream_emotions(db, user_id, dream_id):
    """The dream's emotions, strongest first (unknown scores last)."""
    if not _owns_dream(db, user_id, dream_id):
        return []
    rows = db.execute(
        "SELECT emotion, score, is_outdated FROM dream_emotions WHERE dream_id = ?"
        " ORDER BY score DESC, emotion",
        (dream_id,),
    )
    return [_from_row(DreamEmotion, row) for row in rows]
