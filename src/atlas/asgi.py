"""ASGI entry point used by uvicorn and the container image."""

from atlas.main import create_app

app = create_app()
