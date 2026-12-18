#!/bin/sh
# Quick start for macOS and Linux: install, test, prepare the database, run.
# Windows users: follow the "Windows" steps in README.md.
set -eu
cd "$(dirname "$0")"

[ -x .venv/bin/python ] || python3 -m venv .venv
.venv/bin/python -m pip install --quiet --disable-pip-version-check -r requirements.txt

if [ ! -f .env ]; then
    key=$(.venv/bin/python -c "import secrets; print(secrets.token_hex(32))")
    sed "s/^SECRET_KEY=.*/SECRET_KEY=$key/" .env.example > .env
    echo "Created .env with a new SECRET_KEY."
fi

.venv/bin/python -m unittest discover
.venv/bin/flask init-db      # safe to repeat: existing data is kept
exec .venv/bin/flask run
