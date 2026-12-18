# AI-Powered Dream Interpreter

SENG 461 · Web Programming with Python and Git · Term project

Users write down their dreams, get interpretations from Google Gemini, keep a
personal dream journal and discover recurring symbols and emotions.

**Status:** the backend foundation is ready: Flask application, SQLite database
with in-place upgrades, dream journal API (edit, favorites, personal notes,
dream type, wake mood) and tests. Authentication, Gemini analysis and the user
interface are built by the team in their own packages (see
[Team integration guide](#team-integration-guide)).

## Team

| Member | Area | Works in |
| --- | --- | --- |
| Duygu Dağ | Backend & Database | `app/db.py`, `app/schema.sql`, `app/models.py`, `app/dreams/`, `app/security.py`, `app/errors.py` |
| Aslı Sıla Çaralan | Authentication & Journal | `app/auth/` |
| Berra Ersoy | AI & Analytics | `app/ai/` |
| Simge Durak | Frontend & UX/UI | `app/pages/`, `app/templates/`, `app/static/` |

## Tech stack

Python 3.10+ (developed with 3.13) · Flask 3.1 · SQLite through Python's
built-in `sqlite3` module · python-dotenv · unittest · Google Gemini API
(AI module) · HTML, CSS and JavaScript (frontend).

## Project structure

```
app/
├── __init__.py        create_app(): settings, database, error handlers, blueprints
├── __main__.py        `python -m app` entry point
├── config.py          default settings and suggested AI categories
├── db.py              get_db(), transactions, schema upgrades, `flask init-db`
├── schema.sql         all tables for a new database (single source of truth)
├── models.py          dataclasses and database functions for every module
├── security.py        login_required, log_in_user, log_out_user, g.user
├── errors.py          JSON error responses for /api/ routes
├── dreams/            dream journal API: /api/dreams        (Duygu)
├── auth/              register, login, logout, profile      (Aslı)
├── ai/                Gemini, interpretations, statistics   (Berra)
└── pages/             HTML pages                            (Simge)
tests/
├── base.py            shared test cases with a temporary database
├── test_app.py        application factory, health check, session helpers
├── test_db.py         schema, upgrades, constraints, cascades, transactions, init-db
├── test_models.py     user, dream and AI result functions
├── test_dreams_api.py /api/dreams endpoints and JSON errors
└── schema_v1.sql      frozen copy of schema version 1, to test upgrades
.env.example           template for the secret settings (copy to .env)
.flaskenv              public settings for the `flask` command (app, port)
.gitattributes         line endings: start.sh keeps LF on Windows checkouts
requirements.txt       pinned dependencies
start.sh               one-command start for macOS and Linux
```

## Getting started

You need Python 3.10 or newer and Git. All commands run from the project folder.

### macOS / Linux: quick start

```bash
sh start.sh
```

The script creates `.venv`, installs the requirements, creates `.env` with a
random `SECRET_KEY` (first run only), runs the tests, creates the database and
starts the server at <http://127.0.0.1:5001>.

### macOS / Linux: step by step

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
python -c "import secrets; print(secrets.token_hex(32))"
```

Paste the printed key after `SECRET_KEY=` in `.env`, then:

```bash
flask init-db
flask run
```

### Windows (PowerShell or Command Prompt)

These commands call the programs inside `.venv` directly, so the environment
does not need to be activated and no PowerShell security setting has to change.
They work the same in PowerShell and in Command Prompt.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
copy .env.example .env
.\.venv\Scripts\python -c "import secrets; print(secrets.token_hex(32))"
```

Paste the printed key after `SECRET_KEY=` in `.env`, then:

```powershell
.\.venv\Scripts\flask init-db
.\.venv\Scripts\flask run
```

If the `py` launcher is missing, use `python -m venv .venv` for the first line.
Elsewhere in this README, `flask ...` and `python ...` mean
`.\.venv\Scripts\flask ...` and `.\.venv\Scripts\python ...` on Windows.

Optional: to type plain `flask` and `python`, activate the environment for the
current window only: in Command Prompt run `.venv\Scripts\activate.bat`; in
PowerShell run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass`
(applies to this window only and ends when it closes), then
`.\.venv\Scripts\Activate.ps1`.

### Check that it works

Open <http://127.0.0.1:5001/api/health>. It should show
`{"schema_version": 2, "status": "ok"}`.

The `flask` command reads `.flaskenv` (application and port) and `.env`
(secrets) by itself. `python -m app` starts the same server. Port 5001 is used
because macOS reserves port 5000 for AirPlay.

## Configuration

Secrets live in `.env`, which Git ignores. `.env.example` is the template.

| Variable | Needed by | Purpose |
| --- | --- | --- |
| `SECRET_KEY` | everyone | Signs the session cookie. Keep it secret; changing it logs everybody out. |
| `GEMINI_API_KEY` | AI module | Google Gemini API key. Read it with `current_app.config["GEMINI_API_KEY"]`. |

Other settings (request size limit, cookie options, suggested AI categories)
are in `app/config.py`.

## Database

The database is the file `instance/dreams.sqlite3`. It is not stored in Git, so
every computer creates its own:

| Command | What it does |
| --- | --- |
| `flask init-db` | Creates a new database, or upgrades an older one to the current schema. Safe to run at any time: existing data is kept, and a backup copy is written before an upgrade. |
| `flask init-db --reset` | Drops all tables and creates them again (asks first). If the database contains data, a backup copy `instance/dreams-backup-<date-time>.sqlite3` is written before anything is removed. |

After you pull a change to the schema (or `/api/health` answers `503`), run
`flask init-db` again. It upgrades your database and keeps your data. Only a
database from the very first prototype (before schema version 1) needs
`--reset`.

### Schema

```mermaid
erDiagram
    users ||--o{ dreams : writes
    dreams ||--o{ interpretations : "is interpreted in"
    dreams ||--o{ dream_symbols : contains
    dreams ||--o{ dream_emotions : evokes

    users {
        INTEGER id PK
        TEXT username UK "3-30 chars, case-insensitive"
        TEXT email UK "case-insensitive"
        TEXT password_hash
        TEXT created_at "UTC ISO 8601"
    }
    dreams {
        INTEGER id PK
        INTEGER user_id FK
        TEXT title "optional, max 120"
        TEXT content "1-10000 chars"
        TEXT dream_date "YYYY-MM-DD"
        TEXT created_at "UTC ISO 8601"
        TEXT dream_type "optional: normal, nightmare, lucid, recurring"
        TEXT wake_mood "optional, chosen by the user"
        TEXT note "optional personal note, max 5000"
        INTEGER is_favorite "0 or 1, default 0"
        TEXT updated_at "UTC ISO 8601, null until edited"
    }
    interpretations {
        INTEGER id PK
        INTEGER dream_id FK
        TEXT style "free text, lower case"
        TEXT content
        TEXT model "AI model name, optional"
        TEXT created_at "UTC ISO 8601"
        INTEGER is_outdated "0 or 1"
    }
    dream_symbols {
        INTEGER dream_id PK,FK
        TEXT symbol PK "free text, lower case"
        TEXT meaning "optional"
        INTEGER is_outdated "0 or 1"
    }
    dream_emotions {
        INTEGER dream_id PK,FK
        TEXT emotion PK "free text, lower case"
        REAL score "0-1, optional"
        INTEGER is_outdated "0 or 1"
    }
```

- **Relationships:** a user has many dreams; a dream has many interpretations
  (one per request, in any style), symbols and emotions.
- **Deleting:** every foreign key uses `ON DELETE CASCADE`. Deleting a user
  removes their dreams; deleting a dream removes its AI results.
- **Ownership:** only `dreams` stores `user_id`. The other tables reach the
  owner through their dream, so ownership has one source of truth.
- **Ids are never reused** (`AUTOINCREMENT`), so an old session cookie can never
  point to a new account.
- **Time:** `created_at` and `updated_at` are set by the database in UTC, e.g.
  `2026-12-18T09:30:00Z`; JavaScript reads them with `new Date(value)`.
  `updated_at` stays `null` until the user really changes a value; adding or
  removing a favorite does not count as an edit.
  `dream_date` is the calendar day of the dream. It defaults to the server's
  date and cannot be in the future; the frontend should send the user's local
  date.
- **Flexible AI categories:** styles, symbols and emotions are stored as
  lower-case free text (maximum 50 characters). The suggested lists
  `INTERPRETATION_STYLES` and `EMOTION_CATEGORIES` in `app/config.py` can change
  at any time without a schema change.
- **Dream type and wake mood** are stored as short English codes. The allowed
  values are `DREAM_TYPES` and `WAKE_MOODS` in `app/models.py`; the database only
  checks the length, so a new choice needs no schema change.
- **Wake mood is not the AI's emotion analysis.** `dreams.wake_mood` is what
  the user felt on waking (one value, chosen by the user). `dream_emotions` is
  what the AI found in the text (several values with scores). They are kept
  apart and never overwrite each other.
- **Outdated AI results:** when the dream's `content` changes, its
  interpretations, symbols and emotions get `is_outdated = 1`. They are kept so
  the user can still read them; new AI results start with `is_outdated = 0`.
  Changing only the title, date, type, mood or note keeps them current.
- **Booleans** (`is_favorite`, `is_outdated`) are `INTEGER` 0 or 1 in SQLite and
  `true` / `false` in Python and JSON.
- **Indexes:** `dreams (user_id, dream_date, id)` for the journal list and
  `interpretations (dream_id)`; the primary keys of `dream_symbols` and
  `dream_emotions` already index `dream_id`.

**Changing the schema** (in one pull request, reviewed by Duygu):

1. Add the new column at the end of its table in `app/schema.sql` (used for new
   databases) and increase the `PRAGMA user_version` line at the end.
2. Add a step to `MIGRATIONS` in `app/db.py` with the same definition, e.g.
   `3: "ALTER TABLE dreams ADD COLUMN mood_score INTEGER;"`, and increase
   `SCHEMA_VERSION`. Never edit a step that is already merged.
3. Run the tests: `test_upgraded_database_matches_a_new_one` fails if the two
   definitions differ.

After the merge, everyone runs `flask init-db`: existing databases are upgraded
in one transaction (all or nothing) after a backup copy is written.

## Dream API

Every `/api/dreams` endpoint needs a logged-in session (the session cookie is
sent automatically by the browser). The owner always comes from the session:
another user's dream behaves exactly like a missing one (`404`).

| Method | Path | Request body | Success |
| --- | --- | --- | --- |
| GET | `/api/health` | – | `200` `{"status": "ok", "schema_version": 2}` |
| GET | `/api/dreams?limit=20&offset=0` | – | `200` `{"dreams": [...], "total": 42, "limit": 20, "offset": 0}` |
| GET | `/api/dreams/favorites?limit=20&offset=0` | – | `200` same shape, favorite dreams only |
| POST | `/api/dreams` | `{"content": "...", "title": "...", "dream_date": "YYYY-MM-DD", "dream_type": "...", "wake_mood": "...", "note": "..."}` | `201` the new dream |
| GET | `/api/dreams/<id>` | – | `200` the dream with `interpretations`, `symbols`, `emotions` |
| PATCH | `/api/dreams/<id>` | any of `title`, `content`, `dream_date`, `dream_type`, `wake_mood`, `note` | `200` the updated dream |
| PUT | `/api/dreams/<id>/favorite` | – | `200` the dream, now a favorite |
| DELETE | `/api/dreams/<id>/favorite` | – | `200` the dream, no longer a favorite |
| DELETE | `/api/dreams/<id>` | – | `204` (no body) |

- `content` is required: 1 to 10,000 characters after trimming spaces.
- Optional: `title` (up to 120 characters), `dream_date` (default: today),
  `dream_type` (`normal`, `nightmare`, `lucid`, `recurring`), `wake_mood`
  (`happy`, `sad`, `scared`, `peaceful`, `anxious`, `confused`) and `note`
  (the user's own thoughts, up to 5,000 characters).
- **PATCH** changes only the fields it receives. `null` or `""` removes an
  optional value (`{"note": null}` deletes the note); `content` and
  `dream_date` cannot be removed. Any other field (`user_id`, `is_favorite`,
  ...) gives `400`. If `content` changes, the dream's AI results are marked
  `is_outdated: true`.
- **Favorites:** `PUT` and `DELETE` on `/favorite` can be repeated safely.
- `limit` is 1–100 (default 20), `offset` is 0 to 2^63−1 (SQLite's integer
  limit); other values give `400`. `total` counts all matching dreams, so the
  frontend can show page numbers. Lists are ordered by `dream_date`, newest
  first.
- A dream id that is not a whole number from 1 to 2^63−1 gives `404`, like any
  missing dream.

A dream:

```json
{
  "id": 7,
  "user_id": 1,
  "title": "Flight",
  "content": "I was flying over Ankara.",
  "dream_date": "2026-12-17",
  "dream_type": "lucid",
  "wake_mood": "happy",
  "note": "I want to remember this one.",
  "is_favorite": true,
  "created_at": "2026-12-18T06:12:40Z",
  "updated_at": null
}
```

`GET /api/dreams/7` adds the AI results:

```json
{
  "id": 7, "user_id": 1, "title": "Flight", "content": "I was flying over Ankara.",
  "...": "the other dream fields",
  "interpretations": [
    {"id": 3, "dream_id": 7, "style": "psychological", "content": "...",
     "model": "gemini-...", "created_at": "2026-12-18T06:13:02Z", "is_outdated": false}
  ],
  "symbols": [{"symbol": "flying", "meaning": "desire for freedom", "is_outdated": false}],
  "emotions": [{"emotion": "joy", "score": 0.8, "is_outdated": false}]
}
```

### Errors

Every error from an `/api/` route has the same JSON shape:

```json
{"error": "validation_error", "message": "Dream text must contain 1 to 10000 characters.", "field": "content"}
```

`error` is a stable code for program logic, `message` is text to show people,
and `field` (only for invalid input) names the input to highlight.

| Status | `error` | When |
| --- | --- | --- |
| 400 | `validation_error` | Invalid input (see `field`) |
| 400 | `bad_request` | Malformed JSON |
| 401 | `unauthorized` | Not logged in, or the account no longer exists |
| 404 | `not_found` | Missing, or belongs to another user |
| 405 | `method_not_allowed` | Wrong HTTP method |
| 409 | `conflict` | Username or e-mail already registered |
| 413 | `request_entity_too_large` | Body larger than 1 MB |
| 415 | `unsupported_media_type` | Body is not `application/json` |
| 500 | `internal_server_error` | Unexpected server error (details go to the server log) |
| 503 | `database_not_ready` | `/api/health` only: run `flask init-db` |

## Running the tests

```bash
python -m unittest discover -v
```

On Windows without activation: `.\.venv\Scripts\python -m unittest discover -v`.
The tests create temporary databases with invented users; they never touch
`instance/dreams.sqlite3`. Add tests for your module as
`tests/test_<module>.py` and reuse `DatabaseTestCase` or `ApiTestCase` from
`tests/base.py`.

## Team integration guide

### Shared rules

1. **Database:** `db = get_db()` (from `app.db`) returns the request's
   connection. Wrap every write in `with db:`. The block commits if it succeeds
   and rolls back all of its changes if an exception is raised. Functions in
   `app/models.py` never commit on their own, so several of them can form one
   transaction.
2. **Login:** protect views with `@login_required` (from `app.security`) and use
   `g.user` (a `User`, or `None` when logged out; templates can read it too).
   After checking a password call `log_in_user(user)`; to log out call
   `log_out_user()`.
3. **Ownership:** pass `g.user.id` to the model functions. Never take a user id
   from the request. For ids in URLs use `<id:dream_id>` (not `<int:...>`): it
   accepts at most 19 digits. The model functions treat any id outside
   SQLite's range (or `True`, `"1"`, `None`) as missing, so such input never
   causes a server error.
4. **Errors:** raise `ValidationError("message", "field")` (from `app.models`)
   or `abort(404, description="...")`. `/api/` routes answer with the JSON
   error format automatically. `error_response(status, code, message)` from
   `app.errors` builds a custom one.
5. **Secrets:** read them from `current_app.config`; never write them in code.
6. **Schema:** propose new tables or columns as a pull request that follows
   [Changing the schema](#schema) (reviewed by Duygu).
7. **Blueprints:** all four blueprints are already registered in
   `create_app()`. Add your routes inside your own package and you will not
   need to edit shared files.

### Aslı Sıla Çaralan: authentication and journal (`app/auth/`)

| Function (`app.models`) | Returns |
| --- | --- |
| `create_user(db, username, email, password_hash)` | `User`. Raises `ValidationError`, or `DuplicateUserError` (409) if the username or e-mail is taken |
| `get_user_by_id / get_user_by_username / get_user_by_email(db, value)` | `User` or `None` (case-insensitive) |
| `get_password_hash(db, user_id)` | the stored hash or `None` |
| `update_user(db, user_id, username=..., email=...)` | updated `User` or `None` |
| `update_password_hash(db, user_id, password_hash)` | `True` / `False` |
| `delete_user(db, user_id)` | `True` / `False` (also deletes the user's dreams) |
| `list_dreams(db, user_id, limit=20, offset=0, favorites_only=False)` | one page of the user's dreams |
| `count_dreams(db, user_id, favorites_only=False)` | number of the user's dreams |

Hash passwords with `werkzeug.security` (installed with Flask):

```python
from werkzeug.security import check_password_hash, generate_password_hash

with db:
    user = create_user(db, username, email, generate_password_hash(password))

user = get_user_by_email(db, email)
if user and check_password_hash(get_password_hash(db, user.id), password):
    log_in_user(user)
```

For journal search and filters, add a function such as `search_dreams` to
`app/models.py` in a pull request. It must filter by `user_id` and pass the
search text as a parameter: `"... AND content LIKE ?", ("%" + text + "%",)`.
Useful filters already in the table: `dream_type`, `wake_mood`, `is_favorite`
and `dream_date`. The history can show `updated_at` ("edited") and the note.
`login_required` answers 401; HTML pages may prefer a redirect to the login
page, which can be added in `app/security.py`.

### Berra Ersoy: AI and analytics (`app/ai/`)

Settings: `GEMINI_API_KEY`, `INTERPRETATION_STYLES`, `EMOTION_CATEGORIES`
in `current_app.config`. The lists are suggestions: validate against them in
your routes if you want a fixed set; the database accepts any lower-case label.

```python
db = get_db()
dream = get_dream(db, g.user.id, dream_id)
if dream is None:
    abort(404, description="Dream not found.")
result = ...  # call Gemini here, before the transaction (it is slow)
with db:      # all results are saved together, or none of them
    add_interpretation(db, g.user.id, dream.id, style, text, model="gemini-...")
    set_dream_symbols(db, g.user.id, dream.id, [{"symbol": "water", "meaning": "..."}])
    set_dream_emotions(db, g.user.id, dream.id, [{"emotion": "fear", "score": 0.8}])
```

`set_dream_symbols` and `set_dream_emotions` replace the dream's previous
results. These functions and `add_interpretation` return `None` when the dream
does not belong to the user. `list_interpretations`, `list_dream_symbols` and
`list_dream_emotions` read them back.

When the user edits the dream text, the old results get `is_outdated = True`.
A new analysis replaces the outdated symbols and emotions and adds a current
interpretation. `dreams.wake_mood` is the user's own answer, not an AI result:
compare it with the AI emotions in statistics if you like, but never write to
it from the AI module.

Write statistics queries in `app/ai/` and always join through `dreams` and
filter by its `user_id`, for example the most frequent symbols:

```sql
SELECT s.symbol, COUNT(*) AS times
FROM dream_symbols AS s JOIN dreams AS d ON d.id = s.dream_id
WHERE d.user_id = ?
GROUP BY s.symbol ORDER BY times DESC LIMIT 10;
```

Add `AND s.is_outdated = 0` to count only results that match the current dream
text. `dream_type` and `wake_mood` in `dreams` are ready for statistics such as
"nightmares per month".

In tests, replace the Gemini call with a fake (`unittest.mock`) so the tests
never use the real API or the API key.

### Simge Durak: frontend (`app/pages/`, `app/templates/`, `app/static/`)

Add page routes to the `pages` blueprint and render templates from
`app/templates/`; static files go in `app/static/`. Call the API with
same-origin `fetch`:

```js
const response = await fetch("/api/dreams", {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({ content: text, dream_date: "2026-12-18" }),
});
if (response.status === 401) { window.location = "/login"; }
const data = await response.json();
if (!response.ok) { showError(data.message, data.field); }
```

- `DELETE /api/dreams/<id>` returns `204` with no body: do not call
  `response.json()` on it.
- Build the dream type and wake mood drop-downs from the codes listed in
  [Dream API](#dream-api) (`app.models.DREAM_TYPES` and `WAKE_MOODS`) and show
  your own labels, e.g. `nightmare` → "Kâbus". Send `null` for "not chosen".
- Favorite star: `PUT` / `DELETE` `/api/dreams/<id>/favorite`; the favorites
  page uses `GET /api/dreams/favorites`.
- Edit form and personal note: `PATCH /api/dreams/<id>` with the changed
  fields only. Show a hint such as "Interpretation is outdated" when an AI
  result has `is_outdated: true`.
- Show dream and AI text with `textContent` or Jinja's `{{ value }}` (escaped
  automatically), never with `innerHTML`, to prevent cross-site scripting.
- `created_at` is UTC: format it with `new Date(value).toLocaleString()`.
- Send `dream_date` as the user's local date in `YYYY-MM-DD` format.

## Git workflow

- `main` must always work. Create a branch for each task:
  `feature/<area>-<topic>`, e.g. `feature/auth-login`.
- Open a pull request to `main`. At least one teammate reviews it and all
  tests pass before merging.
- Never commit `.env`, `instance/` or `.venv/` (already in `.gitignore`).
- Write short, imperative commit messages, e.g. `Add login route`.

## Security notes

- Passwords are stored only as hashes, and `User` objects never contain them.
- All SQL uses `?` parameters, never string formatting with user input.
- Every dream query checks `user_id`; other users' dreams answer `404`.
- The session cookie is `HttpOnly` and `SameSite=Lax`. When the app is deployed
  with HTTPS, also set `SESSION_COOKIE_SECURE = True`.
- Sessions of deleted accounts are cleared automatically, and user ids are
  never reused.
- Request bodies larger than 1 MB are rejected.
