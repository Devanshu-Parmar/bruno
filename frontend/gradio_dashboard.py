"""
BRUNO — Web Dashboard
FastAPI + WebSocket server for real-time voice & chat UI.
"""

import asyncio
import json
import time
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Request
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.responses import HTMLResponse
import uvicorn

from config import settings
from config.logging_config import get_logger

logger = get_logger("frontend.dashboard")

FRONTEND_DIR = Path(__file__).parent
TEMPLATES_DIR = FRONTEND_DIR / "templates"
STATIC_DIR = FRONTEND_DIR / "static"


class Dashboard:
    """BRUNO Web Dashboard with real-time voice and chat."""

    def __init__(self):
        self.app = FastAPI(title="BRUNO", docs_url=None, redoc_url=None)
        self.brain = None
        self.templates = Jinja2Templates(directory=str(TEMPLATES_DIR))
        self._active_connections: list = []
        self._setup_routes()
        self._setup_static()

    def _setup_static(self):
        """Mount static files."""
        if STATIC_DIR.exists():
            self.app.mount(
                "/static", StaticFiles(directory=str(STATIC_DIR)), name="static"
            )

    def _setup_routes(self):
        """Register all routes."""

        @self.app.get("/", response_class=HTMLResponse)
        async def index(request: Request):
            return self.templates.TemplateResponse("index.html", {
                "request": request,
                "user_name": settings.BRUNO_USER_NAME,
                "bruno_name": settings.BRUNO_NAME,
            })

        @self.app.get("/api/status")
        async def status():
            if self.brain:
                return self.brain.get_status()
            return {"initialized": False}

        @self.app.get("/api/tools")
        async def tools():
            if self.brain and self.brain.tool_registry:
                return {"tools": self.brain.tool_registry.list_tools()}
            return {"tools": []}

        @self.app.websocket("/ws/chat")
        async def websocket_chat(websocket: WebSocket):
            await websocket.accept()
            self._active_connections.append(websocket)
            logger.info("WebSocket client connected")

            try:
                while True:
                    data = await websocket.receive_text()
                    msg = json.loads(data)

                    if msg.get("type") == "chat":
                        user_text = msg.get("text", "").strip()
                        if not user_text:
                            continue

                        # Send "thinking" state
                        await websocket.send_text(json.dumps({
                            "type": "state",
                            "state": "thinking",
                        }))

                        # Process through Brain
                        start = time.time()
                        try:
                            if self.brain:
                                response = await self.brain.process(user_text)
                                response_text = response.text
                                intent = response.intent
                            else:
                                response_text = "Brain not initialized. Please wait..."
                                intent = "error"
                        except Exception as e:
                            logger.error(f"Processing error: {e}")
                            response_text = "Sorry, I ran into an issue. Try again."
                            intent = "error"

                        elapsed = time.time() - start

                        # Send response
                        await websocket.send_text(json.dumps({
                            "type": "response",
                            "text": response_text,
                            "intent": intent,
                            "elapsed": round(elapsed, 2),
                        }))

                        # Send "idle" state
                        await websocket.send_text(json.dumps({
                            "type": "state",
                            "state": "idle",
                        }))

                    elif msg.get("type") == "ping":
                        await websocket.send_text(json.dumps({"type": "pong"}))

            except WebSocketDisconnect:
                logger.info("WebSocket client disconnected")
            except Exception as e:
                logger.error(f"WebSocket error: {e}")
            finally:
                if websocket in self._active_connections:
                    self._active_connections.remove(websocket)

    async def initialize_brain(self):
        """Initialize the brain."""
        from core.brain import Brain
        self.brain = Brain()
        await self.brain.initialize()
        logger.info("Dashboard brain initialized")

    def run(self, host: str = "0.0.0.0", port: int = 7860):
        """Start the dashboard server."""
        @self.app.on_event("startup")
        async def startup():
            await self.initialize_brain()

        logger.info(f"Starting dashboard at http://localhost:{port}")
        uvicorn.run(self.app, host=host, port=port, log_level="warning")


def launch_dashboard():
    """Entry point for dashboard mode."""
    dashboard = Dashboard()
    port = getattr(settings, 'DASHBOARD_PORT', 7860)
    dashboard.run(port=port)