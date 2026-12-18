"""Run the development server with `python -m app` (same as `flask run`)."""
from dotenv import load_dotenv

from . import create_app

if __name__ == "__main__":
    load_dotenv()  # read SECRET_KEY and GEMINI_API_KEY from .env
    create_app().run(port=5001)
