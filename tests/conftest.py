"""One real server shared by every test."""
import os
import tempfile
import threading
import time

os.environ.setdefault("DATABASE_URL", f"sqlite:///{tempfile.mkdtemp()}/test.db")

import pytest
import uvicorn

from app import genie
from app.main import app


@pytest.fixture(scope="session")
def base():
    server = uvicorn.Server(uvicorn.Config(app, port=8765, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.05)
    genie.MCP_URL = "http://127.0.0.1:8765/mcp"
    yield "http://127.0.0.1:8765"
    server.should_exit = True
    thread.join(10)  # let the server stop before Python exits
