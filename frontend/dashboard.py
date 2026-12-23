"""
BRUNO — Web Dashboard
FastAPI + WebSocket for real-time chat & voice UI.
"""

import asyncio
import json
import time
from pathlib import Path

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

# ── Global brain reference ──
_brain = None


def create_app() -> FastAPI:
    """Create the FastAPI app."""
    app = FastAPI(title="BRUNO", docs_url=None, redoc_url=None)
    templates = Jinja2Templates(directory=str(TEMPLATES_DIR))
    connections = []

    # Mount static files
    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.on_event("startup")
    async def startup():
        global _brain
        from core.brain import Brain
        _brain = Brain()
        await _brain.initialize()

        # Connect memory to LLM
        if _brain.memory and _brain.llm:
            try:
                _brain.memory.set_model_manager(_brain.llm)
            except Exception:
                pass

        logger.info("Dashboard brain ready")
        print("\n  ✅ Brain initialized! Dashboard is ready.\n")

    @app.get("/", response_class=HTMLResponse)
    async def index(request: Request):
        return templates.TemplateResponse("index.html", {
            "request": request,
            "user_name": getattr(settings, "BRUNO_USER_NAME", "Boss"),
            "bruno_name": getattr(settings, "BRUNO_NAME", "Bruno"),
        })

    @app.get("/api/status")
    async def status():
        global _brain
        if _brain:
            try:
                return _brain.get_status()
            except Exception:
                return {"initialized": True}
        return {"initialized": False}

    @app.websocket("/ws/chat")
    async def ws_chat(ws: WebSocket):
        global _brain
        await ws.accept()
        connections.append(ws)
        logger.info("WebSocket connected")

        try:
            while True:
                raw = await ws.receive_text()
                msg = json.loads(raw)

                if msg.get("type") == "chat":
                    text = msg.get("text", "").strip()
                    if not text:
                        continue

                    # Thinking state
                    await ws.send_text(json.dumps({
                        "type": "state", "state": "thinking"
                    }))

                    # Process
                    start = time.time()
                    try:
                        if _brain:
                            resp = await _brain.process(text)
                            resp_text = resp.text
                            intent = resp.intent
                        else:
                            resp_text = "Brain is still loading, please wait..."
                            intent = "loading"
                    except Exception as e:
                        logger.error(f"Process error: {e}")
                        resp_text = f"Sorry, something went wrong: {str(e)[:100]}"
                        intent = "error"

                    elapsed = round(time.time() - start, 2)

                    # Response
                    await ws.send_text(json.dumps({
                        "type": "response",
                        "text": resp_text,
                        "intent": intent,
                        "elapsed": elapsed,
                    }))

                    # Idle state
                    await ws.send_text(json.dumps({
                        "type": "state", "state": "idle"
                    }))

                elif msg.get("type") == "ping":
                    await ws.send_text(json.dumps({"type": "pong"}))

        except WebSocketDisconnect:
            logger.info("WebSocket disconnected")
        except Exception as e:
            logger.error(f"WS error: {e}")
        finally:
            if ws in connections:
                connections.remove(ws)

    return app


def launch_dashboard():
    """Entry point — called from main.py."""
    port = int(getattr(settings, "DASHBOARD_PORT", 7860))

    print(f"\n  🌐 Starting BRUNO Dashboard...")
    print(f"  🌐 Will be at: http://127.0.0.1:{port}")
    print(f"  🌐 (Wait for 'Brain initialized' message)\n")

    # Use uvicorn.run() directly — simplest, most reliable
    uvicorn.run(
        "frontend.dashboard:create_app",
        host="127.0.0.1",
        port=port,
        log_level="info",
        factory=True,
    )