# AI-Powered Dream Interpreter

SENG 461 · Web Programming with Python and Git

This starter implements the SQLite storage layer and Flask journal endpoints.
Authentication, Gemini analysis and the user interface are pending.

## Local development

With Python 3.10+ on macOS or Linux, run `sh start.sh` from the project folder.
The script installs Flask in .venv, runs tests and starts the local backend at
http://127.0.0.1:5001/ with a temporary session key. The root returns JSON.
Restarting with a new key ends sessions. Keep secrets and instance data out of Git.

Run only the database tests with `python3 -m unittest tests.test_models -v`.
Tests use temporary databases. The development database is instance/dreams.sqlite3.

## Team integration

- Duygu Dağ — Flask setup, SQLite models, storage and database tests.
- Aslı Sıla Çaralan — authentication, profile and journal search. Pass a password hash to create_user. Set session["user_id"] after login and clear the session at logout.
- Berra Ersoy — Gemini interpretation and analytics. The save_dream helper accepts optional interpretation, style and emotion values. Connect these server-side after analysis.
- Simge Durak — pages, forms, charts and responsive UI. Use same-origin requests with the login session.

## Journal API

All endpoints require an authenticated session. Without login they return 401.

| Method | Path | Result |
| --- | --- | --- |
| GET | /api/dreams | Current user's entries, newest first |
| POST | /api/dreams | Send JSON `{"content":"I saw the moon"}` for a new entry (201) |
| DELETE | /api/dreams/42 | Delete own entry (204), missing or inaccessible (404) |

The server reads ownership from the session. Content must be 1–10000 characters after trimming.
