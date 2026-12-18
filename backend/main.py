"""Entry point: `uvicorn main:app`. Keeps the start command from the original project working."""
from app.main import create_app

app = create_app()
